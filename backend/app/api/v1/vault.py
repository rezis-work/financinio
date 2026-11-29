"""Receipts & Statements Document Vault + Warranty/Return Radar API."""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.security import sanitize_rag_chunk, sanitize_untrusted_field
from app.api.deps import get_current_user, get_storage_dep, get_vector_dep
from app.core.database import get_db
from app.core.storage import StorageBackend
from app.models.finance import Transaction
from app.models.ingestion import UploadedDocument
from app.models.user import User
from app.services.vector_service import VectorMemoryBackend

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/vault", tags=["Receipts & Document Vault"])

MAX_VAULT_BYTES = 15 * 1024 * 1024  # 15 MB


class VaultDocumentUpdate(BaseModel):
    merchant_name: str | None = Field(default=None, max_length=160)
    total_amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)
    document_date: date | None = None
    return_by_date: date | None = None
    warranty_expires_at: date | None = None
    notes: str | None = Field(default=None, max_length=1000)
    link_transaction_id: UUID | None = None


def _doc_to_dict(
    doc: UploadedDocument,
    *,
    linked_tx_count: int = 0,
    linked_transaction_ids: list[str] | None = None,
    semantic_score: float | None = None,
) -> dict:
    today = date.today()

    def _status_for(d: date | None) -> tuple[str | None, int | None]:
        if d is None:
            return None, None
        delta = (d - today).days
        if delta < 0:
            return "expired", delta
        if delta <= 14:
            return "expiring_soon", delta
        return "active", delta

    ret_status, ret_days = _status_for(doc.return_by_date)
    war_status, war_days = _status_for(doc.warranty_expires_at)
    is_previewable = doc.mime_type.startswith("image/") or doc.mime_type == "application/pdf"

    return {
        "id": str(doc.id),
        "filename": doc.filename,
        "mime_type": doc.mime_type,
        "file_size": doc.file_size,
        "doc_type": doc.doc_type,
        "merchant_name": doc.merchant_name,
        "total_amount": f"{doc.total_amount:.2f}" if doc.total_amount is not None else None,
        "currency": doc.currency,
        "document_date": doc.document_date.isoformat() if doc.document_date else None,
        "return_by_date": doc.return_by_date.isoformat() if doc.return_by_date else None,
        "return_status": ret_status,
        "return_days_left": ret_days,
        "warranty_expires_at": doc.warranty_expires_at.isoformat() if doc.warranty_expires_at else None,
        "warranty_status": war_status,
        "warranty_days_left": war_days,
        "notes": doc.notes,
        "extracted_excerpt": (doc.extracted_text or "")[:280],
        "linked_transactions_count": linked_tx_count,
        "linked_transaction_ids": linked_transaction_ids or [],
        "is_previewable": is_previewable,
        "semantic_score": semantic_score,
        "created_at": doc.created_at.isoformat(),
    }


def _detect_vault_doc_type(filename: str, mime_type: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".heic") or mime_type.startswith("image/"):
        return "receipt"
    if ext == ".pdf" or mime_type == "application/pdf":
        return "pdf_statement"
    if ext == ".csv":
        return "csv"
    if ext in (".xlsx", ".xls"):
        return "xlsx"
    return "receipt"


@router.get("/documents")
async def list_vault_documents(
    q: str = Query(default="", max_length=140),
    doc_type: str = Query(default="all", max_length=32),
    warranty_only: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    vector_service: VectorMemoryBackend = Depends(get_vector_dep),
) -> dict:
    """List, filter, and semantically search uploaded receipts, invoices, and statements."""
    docs = (
        await db.scalars(
            select(UploadedDocument)
            .where(UploadedDocument.user_id == current_user.id)
            .order_by(UploadedDocument.created_at.desc())
            .limit(120)
        )
    ).all()

    # Count linked transactions per document
    tx_rows = (
        await db.execute(
            select(Transaction.source_document_id, Transaction.id).where(
                Transaction.user_id == current_user.id,
                Transaction.source_document_id.is_not(None),
            )
        )
    ).all()
    tx_ids_by_doc: dict[UUID, list[str]] = {}
    for doc_id, tx_id in tx_rows:
        if doc_id is not None:
            tx_ids_by_doc.setdefault(doc_id, []).append(str(tx_id))

    semantic_scores: dict[str, float] = {}
    needle = q.strip()
    if needle:
        try:
            matches = await vector_service.search_documents(current_user.id, needle, top_k=12)
            for m in matches:
                if m.document_id not in semantic_scores or m.score > semantic_scores[m.document_id]:
                    semantic_scores[m.document_id] = m.score
        except Exception as exc:
            logger.warning("Vault semantic search fallback to keyword: %s", exc)

    today = date.today()
    filtered: list[dict] = []
    for doc in docs:
        if doc_type != "all" and doc.doc_type != doc_type:
            continue
        if warranty_only and not (doc.return_by_date or doc.warranty_expires_at):
            continue

        score = semantic_scores.get(str(doc.id))
        if needle:
            hay = f"{doc.filename} {doc.merchant_name or ''} {doc.notes or ''} {doc.extracted_text or ''}".lower()
            if needle.lower() not in hay and score is None:
                continue

        tx_ids = tx_ids_by_doc.get(doc.id, [])
        filtered.append(
            _doc_to_dict(
                doc,
                linked_tx_count=len(tx_ids),
                linked_transaction_ids=tx_ids,
                semantic_score=score,
            )
        )

    if needle:
        filtered.sort(key=lambda d: (d["semantic_score"] or 0.0, d["created_at"]), reverse=True)

    expiring_soon_count = sum(
        1
        for d in docs
        if (d.return_by_date and 0 <= (d.return_by_date - today).days <= 14)
        or (d.warranty_expires_at and 0 <= (d.warranty_expires_at - today).days <= 30)
    )

    return {
        "total": len(filtered),
        "total_vault_documents": len(docs),
        "expiring_soon_count": expiring_soon_count,
        "warranty_tracked_count": sum(1 for d in docs if d.return_by_date or d.warranty_expires_at),
        "items": filtered,
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_vault_receipt(
    file: UploadFile = File(...),
    merchant_name: str | None = Form(default=None),
    total_amount: Decimal | None = Form(default=None),
    currency: str | None = Form(default=None),
    document_date: date | None = Form(default=None),
    return_by_date: date | None = Form(default=None),
    warranty_expires_at: date | None = Form(default=None),
    notes: str | None = Form(default=None),
    transaction_id: UUID | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_dep),
    vector_service: VectorMemoryBackend = Depends(get_vector_dep),
) -> dict:
    """Upload a receipt, invoice, or warranty document directly into the Vault and optionally link to a transaction."""
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(raw_bytes) > MAX_VAULT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds 15 MB limit.",
        )

    filename = sanitize_untrusted_field(file.filename or "receipt.png", max_chars=180) or "receipt.png"
    mime_type = file.content_type or "application/octet-stream"
    doc_type = _detect_vault_doc_type(filename, mime_type)

    storage_key = await storage.save(current_user.id, filename, raw_bytes)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    # Best-effort deterministic text extraction for PDFs / text receipts (0 LLM tokens!)
    extracted_text = ""
    if mime_type == "application/pdf" or filename.lower().endswith(".pdf"):
        try:
            from app.ai.parsers.multimodal import extract_pdf_text

            extracted_text = extract_pdf_text(raw_bytes)
        except Exception:
            extracted_text = ""
    elif mime_type.startswith("text/"):
        extracted_text = raw_bytes.decode("utf-8", errors="ignore")

    clean_merchant = sanitize_untrusted_field(merchant_name, max_chars=160) or None
    clean_notes = sanitize_untrusted_field(notes, max_chars=1000) or None

    # Build searchable summary text even for image receipts
    meta_parts = [
        f"Receipt/Document: {filename}",
        f"Merchant: {clean_merchant}" if clean_merchant else "",
        f"Amount: {total_amount} {(currency or current_user.base_currency).upper()}" if total_amount else "",
        f"Return By: {return_by_date.isoformat()}" if return_by_date else "",
        f"Warranty Expires: {warranty_expires_at.isoformat()}" if warranty_expires_at else "",
        f"Notes: {clean_notes}" if clean_notes else "",
        extracted_text,
    ]
    combined_text = "\n".join(p for p in meta_parts if p).strip()
    safe_text, _, _ = sanitize_rag_chunk(combined_text, max_chars=120_000)

    doc = UploadedDocument(
        user_id=current_user.id,
        filename=filename,
        mime_type=mime_type,
        file_size=len(raw_bytes),
        storage_key=storage_key,
        doc_type=doc_type,
        sha256=sha256,
        extracted_text=safe_text,
        merchant_name=clean_merchant,
        total_amount=total_amount.quantize(Decimal("0.01")) if total_amount is not None else None,
        currency=(currency or current_user.base_currency).upper()[:3] if (currency or total_amount) else None,
        document_date=document_date or date.today(),
        return_by_date=return_by_date,
        warranty_expires_at=warranty_expires_at,
        notes=clean_notes,
    )
    db.add(doc)
    await db.flush()

    linked_ids: list[str] = []
    if transaction_id is not None:
        tx = await db.scalar(
            select(Transaction).where(
                Transaction.id == transaction_id, Transaction.user_id == current_user.id
            )
        )
        if tx is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
        tx.source_document_id = doc.id
        if not doc.merchant_name:
            doc.merchant_name = tx.merchant_clean
        if doc.total_amount is None:
            doc.total_amount = tx.amount
            doc.currency = tx.currency
        if doc.document_date is None:
            doc.document_date = tx.occurred_at
        linked_ids.append(str(tx.id))

    await db.commit()
    await db.refresh(doc)

    if safe_text:
        chunks = [safe_text[i : i + 1200] for i in range(0, min(len(safe_text), 12000), 1050)]
        await vector_service.upsert_document_chunks(
            user_id=current_user.id,
            document_id=doc.id,
            chunks=chunks,
            metadata={"filename": doc.filename, "doc_type": doc.doc_type},
        )

    return _doc_to_dict(doc, linked_tx_count=len(linked_ids), linked_transaction_ids=linked_ids)


@router.patch("/documents/{doc_id}")
async def update_vault_document(
    doc_id: UUID,
    payload: VaultDocumentUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    doc = await db.scalar(
        select(UploadedDocument).where(
            UploadedDocument.id == doc_id, UploadedDocument.user_id == current_user.id
        )
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if payload.merchant_name is not None:
        doc.merchant_name = sanitize_untrusted_field(payload.merchant_name, max_chars=160) or None
    if payload.total_amount is not None:
        doc.total_amount = payload.total_amount.quantize(Decimal("0.01"))
    if payload.currency is not None:
        doc.currency = payload.currency.upper()[:3]
    if payload.document_date is not None:
        doc.document_date = payload.document_date
    if payload.return_by_date is not None:
        doc.return_by_date = payload.return_by_date
    if payload.warranty_expires_at is not None:
        doc.warranty_expires_at = payload.warranty_expires_at
    if payload.notes is not None:
        doc.notes = sanitize_untrusted_field(payload.notes, max_chars=1000) or None

    if payload.link_transaction_id is not None:
        tx = await db.scalar(
            select(Transaction).where(
                Transaction.id == payload.link_transaction_id,
                Transaction.user_id == current_user.id,
            )
        )
        if tx is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
        tx.source_document_id = doc.id

    await db.commit()
    await db.refresh(doc)

    linked_count = (
        await db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == current_user.id,
                Transaction.source_document_id == doc.id,
            )
        )
        or 0
    )
    return _doc_to_dict(doc, linked_tx_count=linked_count)


@router.get("/documents/{doc_id}/file")
async def download_vault_document_file(
    doc_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_dep),
) -> Response:
    """Securely stream raw PDF/image bytes for authenticated inline preview or download."""
    doc = await db.scalar(
        select(UploadedDocument).where(
            UploadedDocument.id == doc_id, UploadedDocument.user_id == current_user.id
        )
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    try:
        data = await storage.load(doc.storage_key)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored file bytes could not be found in storage.",
        ) from exc

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", doc.filename)[:120] or "document"
    return Response(
        content=data,
        media_type=doc.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "Cache-Control": "private, max-age=300",
        },
    )


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vault_document(
    doc_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_dep),
    vector_service: VectorMemoryBackend = Depends(get_vector_dep),
) -> None:
    doc = await db.scalar(
        select(UploadedDocument).where(
            UploadedDocument.id == doc_id, UploadedDocument.user_id == current_user.id
        )
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    storage_key = doc.storage_key
    await db.delete(doc)
    await db.commit()

    try:
        await storage.delete(storage_key)
    except Exception as exc:
        logger.warning("Vault storage cleanup failed for %s: %s", storage_key, exc)

    try:
        await vector_service.delete_document_chunks(current_user.id, doc_id)
    except Exception as exc:
        logger.warning("Vault vector cleanup failed for %s: %s", doc_id, exc)
