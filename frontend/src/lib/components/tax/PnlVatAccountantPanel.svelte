<script lang="ts">
	import { untrack } from 'svelte';
	import { api, ApiError } from '$lib/api/client';
	import type { AccountingPnlResponse, VatRadarResponse } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		FileSpreadsheet,
		Archive,
		Mail,
		Wand2,
		ShieldAlert,
		CheckCircle2,
		Scale,
		TrendingUp
	} from 'lucide-svelte';

	let {
		year = new Date().getFullYear(),
		accountantEmailDefault = ''
	}: {
		year?: number;
		accountantEmailDefault?: string;
	} = $props();

	let selectedMonth = $state<number | null>(null);
	let pnl = $state<AccountingPnlResponse | null>(null);
	let vat = $state<VatRadarResponse | null>(null);
	let loading = $state(true);
	let tagging = $state(false);
	let exporting = $state(false);
	let emailing = $state(false);
	let accountantEmail = $state('');
	let toast = $state<string | null>(null);
	let error = $state<string | null>(null);

	let lastLoadKey = '';

	async function loadAll(y = year, m = selectedMonth) {
		loading = true;
		error = null;
		try {
			const [pnlRes, vatRes] = await Promise.all([
				api.getAccountingPnl(y, m),
				api.getVatRadar()
			]);
			pnl = pnlRes;
			vat = vatRes;
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load P&L & VAT Radar';
		} finally {
			loading = false;
		}
	}

	async function handleAutoTag() {
		tagging = true;
		error = null;
		toast = null;
		try {
			const res = await api.autoTagBusinessExpenses();
			toast = `Scanned ${res.scanned_transactions} outflows — tagged ${res.newly_tagged_business} business SaaS/cloud costs & ${res.newly_tagged_reverse_charge_vat} foreign B2B reverse-charge VAT items!`;
			await loadAll();
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Auto-tag failed';
		} finally {
			tagging = false;
		}
	}

	async function handleDownloadPack(fmt: 'xlsx' | 'zip') {
		exporting = true;
		error = null;
		try {
			const blob = await api.downloadAccountantPack(year, selectedMonth, fmt);
			const url = URL.createObjectURL(blob);
			const a = document.createElement('a');
			a.href = url;
			const tag = selectedMonth ? `${year}_${String(selectedMonth).padStart(2, '0')}` : `${year}_full`;
			a.download = `Financinio_Accountant_Pack_${tag}.${fmt}`;
			a.click();
			URL.revokeObjectURL(url);
			toast = `Downloaded Accountant Pack (.${fmt.toUpperCase()})!`;
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Export failed';
		} finally {
			exporting = false;
		}
	}

	async function handleEmailAccountant(e: SubmitEvent) {
		e.preventDefault();
		const target = (accountantEmail || accountantEmailDefault).trim();
		if (!target) {
			error = 'Enter your accountant email address.';
			return;
		}
		emailing = true;
		error = null;
		try {
			const res = await api.emailAccountantPack({
				year,
				month: selectedMonth,
				recipient_email: target
			});
			toast = res.sent
				? `Monthly Accountant Pack emailed to ${res.recipient}!`
				: `Prepared pack for ${res.recipient} (${res.detail}).`;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not send email';
		} finally {
			emailing = false;
		}
	}

	$effect(() => {
		const y = year;
		const m = selectedMonth;
		const key = `${y}:${m ?? 'all'}`;
		if (key === lastLoadKey) return;
		lastLoadKey = key;
		untrack(() => {
			if (!accountantEmail && accountantEmailDefault) {
				accountantEmail = accountantEmailDefault;
			}
			loadAll(y, m);
		});
	});
</script>

<div class="space-y-5">
	{#if toast}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between">
			<span>{toast}</span>
			<button type="button" onclick={() => (toast = null)} class="text-slate-400 hover:text-white cursor-pointer">✕</button>
		</div>
	{/if}
	{#if error}
		<div class="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	<!-- #2: 1-Click Monthly Accountant Pack Bar -->
	<div class="card-surface rounded-2xl p-5 border-cyan-500/25 flex flex-col xl:flex-row xl:items-center justify-between gap-4">
		<div class="space-y-1">
			<h2 class="text-sm font-bold text-white flex items-center gap-2">
				<FileSpreadsheet class="w-4 h-4 text-emerald-400" /> 1-Click Monthly Accountant Pack ({year})
			</h2>
			<p class="text-[11px] text-slate-400">
				4-sheet Excel workbook (Summary &amp; P&amp;L, Income with NBG payment-date rates, Business Expenses + Reverse-Charge VAT, RS.ge Invoices/WayBills) or full ZIP bundle.
			</p>
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<select
				bind:value={selectedMonth}
				class="px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white outline-none"
			>
				<option value={null}>Full Year {year}</option>
				{#each ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as mName, idx}
					<option value={idx + 1}>{mName} {year}</option>
				{/each}
			</select>

			<button
				type="button"
				disabled={exporting}
				onclick={() => handleDownloadPack('xlsx')}
				class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer disabled:opacity-50"
			>
				<FileSpreadsheet class="w-3.5 h-3.5" /> Excel (.xlsx)
			</button>

			<button
				type="button"
				disabled={exporting}
				onclick={() => handleDownloadPack('zip')}
				class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-300 cursor-pointer disabled:opacity-50"
			>
				<Archive class="w-3.5 h-3.5" /> ZIP Bundle
			</button>

			<form onsubmit={handleEmailAccountant} class="flex items-center gap-1.5">
				<input
					type="email"
					bind:value={accountantEmail}
					placeholder={accountantEmailDefault || 'accountant@firm.ge'}
					class="w-44 px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white"
				/>
				<button
					type="submit"
					disabled={emailing}
					class="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-xs font-bold text-cyan-200 cursor-pointer"
				>
					<Mail class="w-3.5 h-3.5" /> {emailing ? '...' : 'Email'}
				</button>
			</form>
		</div>
	</div>

	{#if loading && !pnl}
		<div class="py-12 text-center text-xs text-slate-400">Calculating Business P&amp;L, Tax Regimes &amp; Georgia VAT Radar...</div>
	{:else if pnl && vat}
		<!-- #4: Georgia 100,000 GEL Rolling 12-Month VAT Radar & 18% Reverse-Charge VAT -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5">
			<div class="xl:col-span-6 card-surface rounded-2xl p-5 space-y-3 {vat.vat_alert_level !== 'safe' ? 'border-amber-500/40' : ''}">
				<div class="flex items-center justify-between gap-2">
					<div>
						<div class="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
							<ShieldAlert class="w-3.5 h-3.5 {vat.vat_alert_level === 'critical' ? 'text-rose-400' : vat.vat_alert_level === 'warning' ? 'text-amber-400' : 'text-emerald-400'}" />
							Georgia 100,000 ₾ Rolling 12-Month VAT Radar
						</div>
						<div class="text-xl font-bold font-mono-num text-white mt-1">
							{formatMoney(vat.domestic_taxable_12m_gel, 'GEL')}
							<span class="text-xs font-normal text-slate-400">
								/ {formatMoney(vat.vat_threshold_gel, 'GEL')} ({vat.vat_threshold_pct}%)
							</span>
						</div>
					</div>
					<div class="text-right font-mono-num">
						<div class="text-[10px] text-slate-400">Foreign Exports (0% VAT scope)</div>
						<div class="text-xs font-bold text-cyan-300">{formatMoney(vat.foreign_export_12m_gel, 'GEL')}</div>
					</div>
				</div>
				<div class="h-2.5 rounded-full bg-slate-800 overflow-hidden">
					<div
						class="h-full rounded-full {vat.vat_threshold_pct >= 95 ? 'bg-rose-500' : vat.vat_threshold_pct >= 80 ? 'bg-amber-400' : 'bg-emerald-500'}"
						style="width: {Math.min(100, Math.max(2, vat.vat_threshold_pct))}%"
					></div>
				</div>
				<p class="text-[11px] text-slate-400 leading-relaxed">
					Rolling window <span class="font-mono-num text-slate-300">{vat.rolling_window_start} → {vat.rolling_window_end}</span>.
					Tag Georgian domestic client receipts in <strong>1% IE Autopilot</strong> to keep your 100k ₾ mandatory VAT headroom accurate (remaining: <strong class="text-emerald-300">{formatMoney(vat.vat_remaining_gel, 'GEL')}</strong>).
				</p>
			</div>

			<div class="xl:col-span-6 card-surface rounded-2xl p-5 space-y-3">
				<div class="flex items-center justify-between gap-2">
					<div>
						<div class="text-[11px] font-bold uppercase tracking-wider text-slate-400">
							18% Reverse-Charge VAT (უკუდაბეგვრა · Foreign B2B SaaS/Ads)
						</div>
						<div class="text-xl font-bold font-mono-num text-amber-300 mt-1">
							{formatMoney(vat.reverse_charge_ytd_vat_gel, 'GEL')}
							<span class="text-xs font-normal text-slate-400">
								YTD (This month: {formatMoney(vat.reverse_charge_month_vat_gel, 'GEL')})
							</span>
						</div>
					</div>
					<button
						type="button"
						disabled={tagging}
						onclick={handleAutoTag}
						class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-300 cursor-pointer shrink-0"
					>
						<Wand2 class="w-3.5 h-3.5" /> {tagging ? 'Scanning...' : 'Auto-Tag SaaS'}
					</button>
				</div>
				{#if vat.reverse_charge_items.length === 0}
					<p class="text-xs text-slate-500">
						No foreign B2B SaaS/ad spend flagged yet. Click <strong>Auto-Tag SaaS</strong> (detects AWS, OpenAI, GitHub, Figma, Meta/Google Ads) or toggle inside any Transaction Inspector.
					</p>
				{:else}
					<div class="max-h-28 overflow-y-auto divide-y divide-slate-800/70 text-[11px]">
						{#each vat.reverse_charge_items.slice(0, 6) as item}
							<div class="py-1.5 flex items-center justify-between gap-2">
								<span class="text-slate-200 font-medium truncate">{item.vendor} <span class="text-slate-500">({item.date})</span></span>
								<span class="font-mono-num text-slate-300 shrink-0">
									{formatMoney(item.gel_amount, 'GEL')} → <strong class="text-amber-300">+{formatMoney(item.reverse_vat_18_gel, 'GEL')} VAT</strong>
								</span>
							</div>
						{/each}
					</div>
				{/if}
			</div>
		</div>

		<!-- #3: Business vs Personal P&L Statement + Georgian Tax Regime Comparator -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5">
			<!-- Business P&L -->
			<div class="xl:col-span-5 card-surface rounded-2xl p-5 space-y-4">
				<div class="flex items-center justify-between">
					<h3 class="text-sm font-bold text-white flex items-center gap-2">
						<TrendingUp class="w-4 h-4 text-emerald-400" /> Business Profit &amp; Loss (P&amp;L)
					</h3>
					<span class="text-[11px] font-mono-num text-emerald-300 font-bold">
						{pnl.profit_margin_pct}% Margin
					</span>
				</div>

				<div class="space-y-2 text-xs font-mono-num">
					<div class="flex justify-between py-2 border-b border-slate-800/80">
						<span class="font-sans text-slate-300">Gross Business Revenue</span>
						<span class="font-bold text-white">{formatMoney(pnl.gross_revenue_gel, 'GEL')}</span>
					</div>
					<div class="flex justify-between py-2 border-b border-slate-800/80">
						<span class="font-sans text-slate-300">Business Operating Expenses ({pnl.business_tx_count} tx)</span>
						<span class="font-bold text-rose-300">-{formatMoney(pnl.business_expenses_gel, 'GEL')}</span>
					</div>
					<div class="flex justify-between py-2.5 text-sm">
						<span class="font-sans font-bold text-white">Net Business Profit</span>
						<span class="font-bold text-emerald-400">{formatMoney(pnl.net_profit_gel, 'GEL')}</span>
					</div>
					<div class="flex justify-between pt-2 border-t border-slate-800/60 text-[11px] text-slate-500">
						<span class="font-sans">Personal Spending (excluded from P&amp;L)</span>
						<span>{formatMoney(pnl.personal_expenses_gel, 'GEL')}</span>
					</div>
				</div>

				{#if pnl.expense_breakdown.length > 0}
					<div class="space-y-1.5 pt-2 border-t border-slate-800">
						<div class="text-[10px] font-bold uppercase text-slate-500">Business Expense Breakdown</div>
						{#each pnl.expense_breakdown.slice(0, 6) as row}
							<div class="flex items-center justify-between text-xs">
								<span class="text-slate-300">{row.category}</span>
								<span class="font-mono-num text-slate-200">{formatMoney(row.amount_gel, 'GEL')} ({row.share_pct}%)</span>
							</div>
						{/each}
					</div>
				{/if}
			</div>

			<!-- Georgian Tax Regime Comparator -->
			<div class="xl:col-span-7 card-surface rounded-2xl p-5 space-y-4">
				<div>
					<h3 class="text-sm font-bold text-white flex items-center gap-2">
						<Scale class="w-4 h-4 text-cyan-400" /> Georgian Tax Regime Comparator (Live Numbers)
					</h3>
					<p class="text-[11px] text-slate-400 mt-0.5">
						Compares your real P&amp;L across Georgia's 3 main structures so you see the exact tax savings.
					</p>
				</div>

				<div class="space-y-3">
					{#each pnl.regime_comparison as reg}
						{@const isBest = reg.key === pnl.recommended_regime}
						<div class="p-3.5 rounded-xl border {isBest ? 'bg-emerald-500/10 border-emerald-500/40' : 'bg-slate-900/70 border-slate-800'} space-y-1.5">
							<div class="flex flex-wrap items-center justify-between gap-2">
								<div class="flex items-center gap-2">
									<span class="text-xs font-bold text-white">{reg.name}</span>
									{#if isBest}
										<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">
											<CheckCircle2 class="w-3 h-3" /> Lowest Tax
										</span>
									{/if}
								</div>
								<div class="font-mono-num text-xs text-right">
									<span class="font-bold {isBest ? 'text-emerald-300' : 'text-amber-300'}">
										Tax: {formatMoney(reg.tax_gel, 'GEL')}
									</span>
									<span class="text-slate-400 ml-2">({reg.effective_rate_pct}% eff.)</span>
								</div>
							</div>
							<div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
								<span>{reg.note}</span>
								<span class="font-mono-num text-slate-200 shrink-0">
									Take-home: <strong>{formatMoney(reg.net_after_tax_gel, 'GEL')}</strong>
								</span>
							</div>
						</div>
					{/each}
				</div>
			</div>
		</div>
	{/if}
</div>
