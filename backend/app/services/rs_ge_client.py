"""Native Async Python SOAP Client for Georgia's Revenue Service (rs.ge).

Ported directly from `rezis-work/rs-mcp` SOAP envelopes for multi-tenant SaaS use:
  1. WayBill Service   — https://services.rs.ge/WayBillService/WayBillService.asmx
  2. Invoice (NTOS)    — https://www.revenue.mof.ge/ntosservice/ntosservice.asmx
  3. TaxPayer Service  — https://services.rs.ge/taxservice/taxpayerservice.asmx

Security:
  - All outbound XML values are escaped via `xml.sax.saxutils.escape`.
  - All inbound SOAP XML is parsed via `defusedxml.ElementTree` (XXE-safe).
  - Credentials (`su`, `sp`) are scoped strictly to a single request and never logged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import defusedxml.ElementTree as SafeET
import httpx

from app.core.config import get_settings

TEMPURI_NS = "http://tempuri.org/"
TAX_NS = "services.rs.ge"


class RsGeSoapError(RuntimeError):
    """Raised when an rs.ge SOAP endpoint returns a network, HTTP, or SOAP fault error."""


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _xml_element_to_python(elem: Any) -> Any:
    """Recursively convert an XML Element into plain Python dicts/lists/strings."""
    children = list(elem)
    if not children:
        text = (elem.text or "").strip()
        return text

    result: dict[str, Any] = {}
    for child in children:
        key = _strip_ns(child.tag)
        # Skip XML schema definitions inside ADO.NET DataSet responses
        if key == "schema":
            continue
        val = _xml_element_to_python(child)
        if key in result:
            if not isinstance(result[key], list):
                result[key] = [result[key]]
            result[key].append(val)
        else:
            result[key] = val
    return result


def parse_soap_response(xml_text: str, method: str) -> Any:
    """Safely parse a SOAP XML response using defusedxml and unwrap `<method>Result`."""
    try:
        root = SafeET.fromstring(xml_text.encode("utf-8"))
    except Exception as exc:
        raise RsGeSoapError(f"Failed to parse rs.ge SOAP XML for {method}: {exc}") from exc

    parsed = _xml_element_to_python(root)
    if not isinstance(parsed, dict):
        return parsed

    body = parsed.get("Body", parsed)
    if isinstance(body, dict) and "Fault" in body:
        fault = body["Fault"]
        fault_msg = (
            fault.get("faultstring") or fault.get("Reason") or str(fault)
            if isinstance(fault, dict)
            else str(fault)
        )
        raise RsGeSoapError(f"rs.ge SOAP Fault ({method}): {fault_msg}")

    response_key = f"{method}Response"
    resp = body.get(response_key) if isinstance(body, dict) else None
    if resp is None:
        return body

    if isinstance(resp, dict):
        result_key = f"{method}Result"
        # If there are multiple return fields (e.g. chek_service_user returns s_user_id + un_id + Result)
        if len(resp) > 1:
            return resp
        return resp.get(result_key, resp)
    return resp


def extract_rows(data: Any) -> list[dict[str, Any]]:
    """Normalize nested ADO.NET diffgram / RS.ge XML tables into a flat list of dicts."""
    if data is None or data == "":
        return []
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if not isinstance(data, dict):
        return []

    # Unwrap common ADO.NET / RS.ge wrappers
    for wrapper in (
        "diffgram",
        "DocumentElement",
        "NewDataSet",
        "RESULT",
        "WAYBILL_LIST",
        "INVOICES",
        "INVOICE_DESCS",
        "GOODS_LIST",
        "DATA",
        "Table",
        "Table1",
        "WAYBILL",
        "INVOICE",
        "INVOICE_DESC",
        "GOODS",
    ):
        if wrapper in data:
            inner = data[wrapper]
            if isinstance(inner, list):
                return [r for r in inner if isinstance(r, dict)]
            if isinstance(inner, dict):
                # If inner itself wraps a list/table, recurse once
                sub = extract_rows(inner)
                if sub:
                    return sub
                return [inner]

    # Check if there is a single dict/list child representing rows
    if len(data) == 1:
        only_val = next(iter(data.values()))
        if isinstance(only_val, list):
            return [r for r in only_val if isinstance(r, dict)]
        if isinstance(only_val, dict):
            sub = extract_rows(only_val)
            if sub:
                return sub
            return [only_val]

    return [data]


def _build_soap_envelope(
    method: str,
    namespace: str,
    params: dict[str, Any],
    raw_xml_params: dict[str, str] | None = None,
) -> str:
    parts: list[str] = []
    for k, v in params.items():
        if v is None or v == "":
            continue
        escaped = xml_escape(str(v), {'"': "&quot;"})
        parts.append(f"<{k}>{escaped}</{k}>")

    if raw_xml_params:
        for k, raw in raw_xml_params.items():
            parts.append(f"<{k}>{raw}</{k}>")

    param_xml = "".join(parts)
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"\n'
        '  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"\n'
        '  xmlns:xsd="http://www.w3.org/2001/XMLSchema">\n'
        "<soap:Body>\n"
        f'<{method} xmlns="{namespace}">\n'
        f"{param_xml}\n"
        f"</{method}>\n"
        "</soap:Body>\n"
        "</soap:Envelope>"
    )


@dataclass
class RsGeClient:
    """Per-user async RS.ge SOAP client supporting WayBill, Invoice (NTOS), and TaxPayer APIs."""

    su: str
    sp: str
    user_id: int = 0
    waybill_url: str = ""
    invoice_url: str = ""
    taxpayer_url: str = ""
    timeout_seconds: float = 15.0

    def __post_init__(self) -> None:
        settings = get_settings()
        if not self.waybill_url:
            self.waybill_url = settings.rs_waybill_url
        if not self.invoice_url:
            self.invoice_url = settings.rs_invoice_url
        if not self.taxpayer_url:
            self.taxpayer_url = settings.rs_taxpayer_url

    async def _post_soap(
        self,
        *,
        url: str,
        method: str,
        namespace: str,
        soap_action: str,
        params: dict[str, Any],
        raw_xml_params: dict[str, str] | None = None,
    ) -> Any:
        envelope = _build_soap_envelope(method, namespace, params, raw_xml_params=raw_xml_params)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    url,
                    content=envelope.encode("utf-8"),
                    headers={
                        "Content-Type": "text/xml; charset=utf-8",
                        "SOAPAction": soap_action,
                    },
                )
        except httpx.HTTPError as exc:
            raise RsGeSoapError(f"Network error calling rs.ge {method}: {exc}") from exc

        if resp.status_code >= 400:
            raise RsGeSoapError(f"rs.ge {method} returned HTTP {resp.status_code}")

        return parse_soap_response(resp.text, method)

    async def call_waybill(
        self,
        method: str,
        extra_params: dict[str, Any] | None = None,
        raw_xml_params: dict[str, str] | None = None,
    ) -> Any:
        params: dict[str, Any] = {"su": self.su, "sp": self.sp}
        if extra_params:
            params.update(extra_params)
        return await self._post_soap(
            url=self.waybill_url,
            method=method,
            namespace=TEMPURI_NS,
            soap_action=f"{TEMPURI_NS}{method}",
            params=params,
            raw_xml_params=raw_xml_params,
        )

    async def call_invoice(self, method: str, extra_params: dict[str, Any] | None = None) -> Any:
        params: dict[str, Any] = {"su": self.su, "sp": self.sp}
        if extra_params:
            params.update(extra_params)
        return await self._post_soap(
            url=self.invoice_url,
            method=method,
            namespace=TEMPURI_NS,
            soap_action=f"{TEMPURI_NS}{method}",
            params=params,
        )

    async def call_taxpayer(self, method: str, params: dict[str, Any]) -> Any:
        return await self._post_soap(
            url=self.taxpayer_url,
            method=method,
            namespace=TAX_NS,
            soap_action=f"{TAX_NS}/{method}",
            params=params,
        )

    # --- Auth & Helpers ---

    async def check_service_user(self) -> Any:
        return await self.call_waybill("chek_service_user")

    async def check_ntos(self) -> Any:
        return await self.call_invoice("chek")

    async def get_un_id_from_user_id(self) -> Any:
        return await self.call_invoice("get_un_id_from_user_id", {"user_id": self.user_id})

    async def get_un_id_from_tin(self, tin: str) -> Any:
        return await self.call_invoice("get_un_id_from_tin", {"user_id": self.user_id, "tin": tin})

    async def get_name_from_tin(self, tin: str) -> Any:
        return await self.call_waybill("get_name_from_tin", {"tin": tin})

    # --- TaxPayer Info & Reports ---

    async def get_tp_info_public(self, tp_code: str) -> Any:
        return await self.call_taxpayer(
            "GetTPInfoPublic",
            {"Username": self.su, "Password": self.sp, "TP_Code": tp_code},
        )

    async def get_tp_contacts(self, tp_code: str) -> Any:
        return await self.call_taxpayer(
            "GetTPInfoPublicContacts",
            {"Username": self.su, "Password": self.sp, "TP_Code": tp_code},
        )

    async def get_legal_person_info(self, said_code: str) -> Any:
        return await self.call_taxpayer(
            "Get_LegalPerson_Info",
            {"inUserName": self.su, "inPassword": self.sp, "inSaidCode": said_code},
        )

    async def get_payer_nace_info(self, said_code: str) -> Any:
        return await self.call_taxpayer(
            "Get_Payer_Nace_Info",
            {"inUserName": self.su, "inPassword": self.sp, "inSaidCode": said_code},
        )

    async def get_payer_info(self, said_code: str) -> Any:
        return await self.call_taxpayer(
            "Get_Payer_Info",
            {"userName": self.su, "password": self.sp, "saidCode": said_code},
        )

    async def get_income_amount(self, year: int) -> Any:
        return await self.call_taxpayer(
            "Get_Income_Amount",
            {"UserName": self.su, "Password": self.sp, "Year": year},
        )

    async def get_quick_cash_info(self) -> Any:
        return await self.call_taxpayer(
            "Get_QuickCash_Info",
            {"user": self.su, "password": self.sp},
        )

    async def get_comp_act_new(self, said_code: str, start_date: str, end_date: str) -> Any:
        return await self.call_taxpayer(
            "Get_comp_act_new",
            {
                "userName": self.su,
                "password": self.sp,
                "saidCode": said_code,
                "start_date": start_date,
                "end_date": end_date,
            },
        )

    async def get_z_report_sum(self, start_date: str, end_date: str) -> Any:
        return await self.call_taxpayer(
            "Get_Z_Report_Sum",
            {
                "userName": self.su,
                "password": self.sp,
                "startDate": start_date,
                "endDate": end_date,
            },
        )

    # --- TaxPayer SMS 2FA Activation ---

    async def payer_info_activation(self, said_code: str, status: int = 1) -> Any:
        return await self.call_taxpayer(
            "Payer_Info_Activation",
            {
                "userName": self.su,
                "password": self.sp,
                "saidCode": said_code,
                "status": status,
            },
        )

    async def tp_sms_verification(self, said_code: str, sms_code: str) -> Any:
        return await self.call_taxpayer(
            "Tp_sms_verification",
            {
                "userName": self.su,
                "password": self.sp,
                "saidCode": said_code,
                "smsCode": sms_code,
            },
        )

    # --- Invoices (NTOS) Read & Write ---

    async def get_seller_invoices(
        self, un_id: int, *, s_dt: str = "", e_dt: str = "", op_s_dt: str = "", op_e_dt: str = ""
    ) -> Any:
        return await self.call_invoice(
            "get_seller_invoices",
            {
                "user_id": self.user_id,
                "un_id": un_id,
                "s_dt": s_dt,
                "e_dt": e_dt,
                "op_s_dt": op_s_dt,
                "op_e_dt": op_e_dt,
                "invoice_no": "",
                "sa_ident_no": "",
                "desc": "",
                "doc_mos_nom": "",
            },
        )

    async def get_buyer_invoices(
        self, un_id: int, *, s_dt: str = "", e_dt: str = "", op_s_dt: str = "", op_e_dt: str = ""
    ) -> Any:
        return await self.call_invoice(
            "get_buyer_invoices",
            {
                "user_id": self.user_id,
                "un_id": un_id,
                "s_dt": s_dt,
                "e_dt": e_dt,
                "op_s_dt": op_s_dt,
                "op_e_dt": op_e_dt,
                "invoice_no": "",
                "sa_ident_no": "",
                "desc": "",
                "doc_mos_nom": "",
            },
        )

    async def get_buyer_invoices_r(self, un_id: int, status: int = 1) -> Any:
        return await self.call_invoice(
            "get_buyer_invoices_r",
            {"user_id": self.user_id, "un_id": un_id, "status": status},
        )

    async def get_seller_invoices_r(self, un_id: int, status: int = 1) -> Any:
        return await self.call_invoice(
            "get_seller_invoices_r",
            {"user_id": self.user_id, "un_id": un_id, "status": status},
        )

    async def get_invoice(self, invois_id: int) -> Any:
        return await self.call_invoice(
            "get_invoice", {"user_id": self.user_id, "invois_id": invois_id}
        )

    async def get_invoice_desc(self, invois_id: int) -> Any:
        return await self.call_invoice(
            "get_invoice_desc", {"user_id": self.user_id, "invois_id": invois_id}
        )

    async def save_invoice_n(
        self,
        *,
        invois_id: int,
        operation_date: str,
        seller_un_id: int,
        buyer_un_id: int,
        note: str = "",
    ) -> Any:
        return await self.call_invoice(
            "save_invoice_n",
            {
                "user_id": self.user_id,
                "invois_id": invois_id,
                "operation_date": operation_date,
                "seller_un_id": seller_un_id,
                "buyer_un_id": buyer_un_id,
                "overhead_no": "",
                "overhead_dt": "2000-01-01T00:00:00",
                "b_s_user_id": 0,
                "note": note,
            },
        )

    async def save_invoice_desc(
        self,
        *,
        invois_id: int,
        goods: str,
        g_unit: str,
        g_number: float,
        full_amount: float,
        drg_amount: float = -1.0,
        line_id: int = 0,
    ) -> Any:
        return await self.call_invoice(
            "save_invoice_desc",
            {
                "user_id": self.user_id,
                "id": line_id,
                "invois_id": invois_id,
                "goods": goods,
                "g_unit": g_unit,
                "g_number": g_number,
                "full_amount": full_amount,
                "drg_amount": drg_amount,
                "aqcizi_amount": 0,
                "akciz_id": 0,
            },
        )

    async def change_invoice_status(self, inv_id: int, status: int) -> Any:
        return await self.call_invoice(
            "change_invoice_status",
            {"user_id": self.user_id, "inv_id": inv_id, "status": status},
        )

    async def accept_invoice_status(self, inv_id: int, status: int = 2) -> Any:
        return await self.call_invoice(
            "acsept_invoice_status",
            {"user_id": self.user_id, "inv_id": inv_id, "status": status},
        )

    async def reject_invoice_status(self, inv_id: int, ref_text: str) -> Any:
        return await self.call_invoice(
            "ref_invoice_status",
            {"user_id": self.user_id, "inv_id": inv_id, "ref_text": ref_text},
        )

    # --- WayBills Read & Write ---

    async def get_waybill(self, waybill_id: int) -> Any:
        return await self.call_waybill("get_waybill", {"waybill_id": waybill_id})

    async def get_waybills_ex(
        self,
        *,
        create_date_s: str = "",
        create_date_e: str = "",
        is_confirmed: int = 0,
    ) -> Any:
        return await self.call_waybill(
            "get_waybills_ex",
            {
                "create_date_s": create_date_s,
                "create_date_e": create_date_e,
                "is_confirmed": is_confirmed,
            },
        )

    async def get_buyer_waybills_ex(
        self,
        *,
        create_date_s: str = "",
        create_date_e: str = "",
        is_confirmed: int = 0,
    ) -> Any:
        return await self.call_waybill(
            "get_buyer_waybills_ex",
            {
                "create_date_s": create_date_s,
                "create_date_e": create_date_e,
                "is_confirmed": is_confirmed,
            },
        )

    async def get_buyer_waybills(self, *, create_date_s: str = "", create_date_e: str = "") -> Any:
        return await self.call_waybill(
            "get_buyer_waybills",
            {"create_date_s": create_date_s, "create_date_e": create_date_e},
        )

    async def get_waybills(self, *, create_date_s: str = "", create_date_e: str = "") -> Any:
        return await self.call_waybill(
            "get_waybills",
            {"create_date_s": create_date_s, "create_date_e": create_date_e},
        )

    async def confirm_waybill(self, waybill_id: int) -> Any:
        return await self.call_waybill("confirm_waybill", {"waybill_id": waybill_id})

    async def reject_waybill(self, waybill_id: int) -> Any:
        return await self.call_waybill("reject_waybill", {"waybill_id": waybill_id})

    async def close_waybill(self, waybill_id: int) -> Any:
        return await self.call_waybill("close_waybill", {"waybill_id": waybill_id})
