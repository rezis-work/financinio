<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type { TaxIncomeEntryItem, TaxSummaryResponse } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import RsGeHubPanel from '$lib/components/tax/RsGeHubPanel.svelte';
	import ClientInvoicesPanel from '$lib/components/tax/ClientInvoicesPanel.svelte';
	import PnlVatAccountantPanel from '$lib/components/tax/PnlVatAccountantPanel.svelte';
	import ComplianceCalendarPanel from '$lib/components/tax/ComplianceCalendarPanel.svelte';
	import {
		Landmark,
		Plus,
		RefreshCw,
		Download,
		CheckCircle2,
		Circle,
		Trash2,
		AlertTriangle,
		CalendarClock,
		Sparkles,
		X,
		Settings2,
		ShieldCheck,
		Search,
		FileText,
		Scale,
		CalendarCheck2
	} from 'lucide-svelte';

	let activeTab = $state<'ie' | 'rs_ge' | 'invoices' | 'pnl' | 'calendar'>('ie');
	let rsConnected = $state(false);
	let rsPendingCount = $state(0);
	let tinAutoFillBusy = $state(false);

	let year = $state<number>(new Date().getFullYear());
	let summary = $state<TaxSummaryResponse | null>(null);
	let loading = $state(true);
	let syncing = $state(false);
	let exporting = $state(false);
	let error = $state<string | null>(null);
	let toast = $state<string | null>(null);

	// Add invoice modal
	let showAdd = $state(false);
	let receivedDate = $state(new Date().toISOString().slice(0, 10));
	let clientName = $state('');
	let invoiceRef = $state('');
	let amount = $state('');
	let currency = $state('USD');
	let isGeorgianSource = $state(false);
	let previewRate = $state<string | null>(null);
	let loadingRate = $state(false);
	let notes = $state('');
	let saving = $state(false);

	// Settings modal (Tax Regime + Business Invoice Profile + Accountant + Reserve %)
	let showSettings = $state(false);
	let taxRateInput = $state('1.00');
	let thresholdInput = $state('500000.00');
	let taxpayerIdInput = $state('');
	let businessNameInput = $state('');
	let businessAddressInput = $state('');
	let bankNameInput = $state('');
	let ibanGelInput = $state('');
	let ibanUsdInput = $state('');
	let ibanEurInput = $state('');
	let swiftCodeInput = $state('');
	let accountantEmailInput = $state('');
	let reserveTaxPctInput = $state('1.00');
	let reserveOpsPctInput = $state('15.00');
	let reserveSavingsPctInput = $state('20.00');
	let savingSettings = $state(false);

	async function loadTax(selectedYear = year) {
		loading = true;
		error = null;
		try {
			const res = await api.getTaxSummary(selectedYear);
			summary = res;
			taxRateInput = res.settings.tax_rate_pct;
			thresholdInput = res.settings.annual_threshold_gel;
			taxpayerIdInput = res.settings.taxpayer_id || '';
			businessNameInput = res.settings.business_name || '';
			businessAddressInput = res.settings.business_address || '';
			bankNameInput = res.settings.bank_name || '';
			ibanGelInput = res.settings.iban_gel || '';
			ibanUsdInput = res.settings.iban_usd || '';
			ibanEurInput = res.settings.iban_eur || '';
			swiftCodeInput = res.settings.swift_code || '';
			accountantEmailInput = res.settings.accountant_email || '';
			reserveTaxPctInput = res.settings.reserve_tax_pct || '1.00';
			reserveOpsPctInput = res.settings.reserve_ops_pct || '15.00';
			reserveSavingsPctInput = res.settings.reserve_savings_pct || '20.00';
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load Tax & IE data';
		} finally {
			loading = false;
		}
	}

	async function fetchRatePreview() {
		if (!receivedDate) return;
		if (currency === 'GEL') {
			previewRate = '1.000000';
			return;
		}
		loadingRate = true;
		try {
			const res = await api.previewTaxNbgRate(currency, receivedDate);
			previewRate = res.nbg_rate;
		} catch {
			previewRate = null;
		} finally {
			loadingRate = false;
		}
	}

	async function handleSyncInflows() {
		syncing = true;
		error = null;
		toast = null;
		try {
			const res = await api.syncTaxInflows(year);
			toast =
				res.imported_count > 0
					? `Imported ${res.imported_count} client inflow${res.imported_count === 1 ? '' : 's'} with official NBG payment-date rates!`
					: `Scanned ${res.scanned_inflows} inflows — all are already synced for ${year}.`;
			await loadTax(year);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Inflow sync failed';
		} finally {
			syncing = false;
		}
	}

	async function handleAddEntry(e: SubmitEvent) {
		e.preventDefault();
		if (!clientName.trim() || !amount) return;
		saving = true;
		error = null;
		try {
			await api.createTaxEntry({
				received_date: receivedDate,
				client_name: clientName.trim(),
				invoice_ref: invoiceRef.trim() || null,
				amount,
				currency,
				is_georgian_source: isGeorgianSource,
				notes: notes.trim() || null
			});
			showAdd = false;
			clientName = '';
			invoiceRef = '';
			amount = '';
			isGeorgianSource = false;
			notes = '';
			toast = 'Invoice logged with official NBG GEL conversion & 1% tax calculated!';
			await loadTax(year);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Failed to save entry';
		} finally {
			saving = false;
		}
	}

	async function toggleDeclared(entry: TaxIncomeEntryItem) {
		try {
			await api.updateTaxEntry(entry.id, { is_declared: !entry.is_declared });
			await loadTax(year);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not update status';
		}
	}

	async function handleDelete(entry: TaxIncomeEntryItem) {
		try {
			await api.deleteTaxEntry(entry.id);
			await loadTax(year);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Delete failed';
		}
	}

	async function toggleGeorgianSource(entry: TaxIncomeEntryItem) {
		try {
			await api.updateTaxEntry(entry.id, { is_georgian_source: !entry.is_georgian_source });
			await loadTax(year);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not update source';
		}
	}

	async function handleSaveSettings(e: SubmitEvent) {
		e.preventDefault();
		savingSettings = true;
		try {
			await api.updateTaxSettings({
				tax_rate_pct: taxRateInput,
				annual_threshold_gel: thresholdInput,
				taxpayer_id: taxpayerIdInput.trim() || null,
				business_name: businessNameInput.trim() || null,
				business_address: businessAddressInput.trim() || null,
				bank_name: bankNameInput.trim() || null,
				iban_gel: ibanGelInput.trim() || null,
				iban_usd: ibanUsdInput.trim() || null,
				iban_eur: ibanEurInput.trim() || null,
				swift_code: swiftCodeInput.trim() || null,
				accountant_email: accountantEmailInput.trim() || null,
				reserve_tax_pct: reserveTaxPctInput,
				reserve_ops_pct: reserveOpsPctInput,
				reserve_savings_pct: reserveSavingsPctInput
			});
			showSettings = false;
			toast = 'Accounting & IE Tax settings saved.';
			await loadTax(year);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not update settings';
		} finally {
			savingSettings = false;
		}
	}

	async function exportCsv(monthNum?: number) {
		exporting = true;
		try {
			const blob = await api.downloadTaxRsCsv(year, monthNum);
			const url = URL.createObjectURL(blob);
			const a = document.createElement('a');
			a.href = url;
			a.download = `financinio_rs_ge_ie_${year}${monthNum ? `_${String(monthNum).padStart(2, '0')}` : ''}.csv`;
			a.click();
			URL.revokeObjectURL(url);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'CSV export failed';
		} finally {
			exporting = false;
		}
	}

	let estGelPreview = $derived.by(() => {
		const a = Number.parseFloat(amount) || 0;
		const r = Number.parseFloat(previewRate || '0') || 0;
		const pct = Number.parseFloat(summary?.settings.tax_rate_pct || '1') || 1;
		if (a <= 0 || r <= 0) return null;
		const gel = a * r;
		return { gel, tax: (gel * pct) / 100 };
	});

	async function handleTinAutofillClient() {
		const digits = clientName.replace(/\D/g, '');
		if (digits.length < 6) return;
		tinAutoFillBusy = true;
		try {
			const res = await api.lookupRsTin(digits);
			if (res.found && res.name) {
				clientName = res.name;
			}
		} catch {
			// Ignore if RS.ge not connected
		} finally {
			tinAutoFillBusy = false;
		}
	}

	onMount(() => {
		loadTax(year);
		api
			.getRsStatus()
			.then((st) => {
				rsConnected = st.connected;
				const snap = (st.cached_snapshot || {}) as Record<string, unknown>;
				rsPendingCount =
					Number(snap.pending_invoices_count || 0) + Number(snap.pending_waybills_count || 0);
			})
			.catch(() => {});
	});
</script>

<div class="space-y-6 pb-12">
	<!-- Header -->
	<div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
		<div>
			<div class="flex items-center gap-2.5 flex-wrap">
				<h1 class="text-2xl sm:text-3xl font-bold tracking-tight text-white flex items-center gap-2.5">
					<Landmark class="w-6 h-6 text-emerald-400" />
					Tax & 1% IE Autopilot
				</h1>
				<span class="px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-[11px] font-bold text-emerald-300">
					RS.ge Helper · Georgia
				</span>
			</div>
			<p class="text-xs sm:text-sm text-slate-400 mt-1">
				Official payment-date NBG GEL conversion, 500,000 ₾ small-business cap tracker, monthly 15th deadline & RS.ge CSV export.
			</p>
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<select
				bind:value={year}
				onchange={() => loadTax(year)}
				class="px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs font-mono-num text-white outline-none"
			>
				{#each [new Date().getFullYear(), new Date().getFullYear() - 1, new Date().getFullYear() - 2] as y}
					<option value={y}>{y}</option>
				{/each}
			</select>

			<button
				type="button"
				disabled={syncing}
				onclick={handleSyncInflows}
				class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-300 cursor-pointer disabled:opacity-50"
			>
				<RefreshCw class="w-3.5 h-3.5 {syncing ? 'animate-spin' : ''}" />
				{syncing ? 'Syncing...' : 'Sync Bank Inflows'}
			</button>

			<button
				type="button"
				disabled={exporting}
				onclick={() => exportCsv()}
				class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-slate-200 cursor-pointer"
			>
				<Download class="w-3.5 h-3.5 text-emerald-400" />
				RS.ge CSV
			</button>

			<button
				type="button"
				onclick={() => (showSettings = true)}
				class="p-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-white cursor-pointer"
				title="Tax regime settings"
			>
				<Settings2 class="w-4 h-4" />
			</button>

			<button
				type="button"
				onclick={() => {
					showAdd = true;
					fetchRatePreview();
				}}
				class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer"
			>
				<Plus class="w-4 h-4" />
				Log Invoice
			</button>
		</div>
	</div>

	<!-- Primary Section Tabs: 5-Tab Georgian Accounting & Tax Command Center -->
	<div class="flex flex-wrap items-center gap-2 border-b border-slate-800/80 pb-3">
		<button
			type="button"
			onclick={() => (activeTab = 'ie')}
			class="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold transition cursor-pointer {activeTab === 'ie'
				? 'bg-emerald-500/15 border border-emerald-500/40 text-emerald-300'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<Landmark class="w-3.5 h-3.5" />
			1% IE Autopilot
		</button>
		<button
			type="button"
			onclick={() => (activeTab = 'rs_ge')}
			class="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold transition cursor-pointer {activeTab === 'rs_ge'
				? 'bg-cyan-500/15 border border-cyan-500/40 text-cyan-200'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<ShieldCheck class="w-3.5 h-3.5 {rsConnected ? 'text-emerald-400' : 'text-slate-400'}" />
			RS.ge Live Portal
			{#if rsConnected}
				<span class="px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 text-[9px] font-bold">LIVE</span>
			{/if}
			{#if rsPendingCount > 0}
				<span class="px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-[10px] font-mono-num">
					{rsPendingCount}
				</span>
			{/if}
		</button>
		<button
			type="button"
			onclick={() => (activeTab = 'invoices')}
			class="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold transition cursor-pointer {activeTab === 'invoices'
				? 'bg-emerald-500/15 border border-emerald-500/40 text-emerald-300'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<FileText class="w-3.5 h-3.5" />
			Client Invoices (EN/KA)
		</button>
		<button
			type="button"
			onclick={() => (activeTab = 'pnl')}
			class="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold transition cursor-pointer {activeTab === 'pnl'
				? 'bg-cyan-500/15 border border-cyan-500/40 text-cyan-200'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<Scale class="w-3.5 h-3.5" />
			P&amp;L, VAT &amp; Accountant Pack
		</button>
		<button
			type="button"
			onclick={() => (activeTab = 'calendar')}
			class="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold transition cursor-pointer {activeTab === 'calendar'
				? 'bg-amber-500/15 border border-amber-500/40 text-amber-200'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<CalendarCheck2 class="w-3.5 h-3.5" />
			Calendar &amp; Safe Draw
		</button>
	</div>

	{#if activeTab === 'rs_ge'}
		<RsGeHubPanel
			{year}
			onStatusChange={(connected, pending) => {
				rsConnected = connected;
				rsPendingCount = pending;
			}}
		/>
	{:else if activeTab === 'invoices'}
		<ClientInvoicesPanel onPaid={() => loadTax(year)} />
	{:else if activeTab === 'pnl'}
		<PnlVatAccountantPanel
			{year}
			accountantEmailDefault={summary?.settings.accountant_email || ''}
		/>
	{:else if activeTab === 'calendar'}
		<ComplianceCalendarPanel {year} />
	{:else}
		{#if toast}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between">
			<span>{toast}</span>
			<button type="button" onclick={() => (toast = null)} class="text-slate-400 hover:text-white cursor-pointer">✕</button>
		</div>
	{/if}
	{#if error}
		<div class="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	{#if loading && !summary}
		<div class="py-16 text-center text-xs text-slate-400">Loading Georgian 1% IE Tax dashboard...</div>
	{:else if summary}
		<!-- 500,000 GEL Annual Threshold Cap Meter -->
		<div class="card-surface rounded-2xl p-5 space-y-3 {summary.threshold_warning ? 'border-amber-500/40' : 'border-emerald-500/20'}">
			<div class="flex flex-wrap items-center justify-between gap-2">
				<div>
					<div class="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
						<span>{year} Small Business Annual Turnover Cap ({summary.settings.tax_rate_pct}% Regime)</span>
						{#if summary.threshold_warning}
							<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-[10px]">
								<AlertTriangle class="w-3 h-3" /> Approaching Cap
							</span>
						{/if}
					</div>
					<div class="text-xl sm:text-2xl font-bold font-mono-num text-white mt-1">
						{formatMoney(summary.ytd_gel_turnover, 'GEL')}
						<span class="text-sm font-normal text-slate-400">
							/ {formatMoney(summary.annual_threshold_gel, 'GEL')} ({summary.threshold_pct}%)
						</span>
					</div>
				</div>
				<div class="text-right">
					<div class="text-[11px] text-slate-400">Headroom Remaining</div>
					<div class="text-base font-bold font-mono-num text-emerald-400">
						{formatMoney(summary.remaining_until_cap_gel, 'GEL')}
					</div>
				</div>
			</div>
			<div class="h-3 rounded-full bg-slate-800 overflow-hidden">
				<div
					class="h-full rounded-full transition-all {summary.threshold_pct >= 85
						? 'bg-rose-500'
						: summary.threshold_pct >= 65
							? 'bg-amber-400'
							: 'bg-gradient-to-r from-emerald-500 to-cyan-400'}"
					style="width: {Math.min(100, Math.max(2, summary.threshold_pct))}%"
				></div>
			</div>
		</div>

		<!-- KPI Cards -->
		<div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
			<div class="card-surface rounded-2xl p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">YTD {summary.settings.tax_rate_pct}% Tax Total</div>
				<div class="text-xl font-bold text-white font-mono-num mt-1">
					{formatMoney(summary.ytd_tax_gel, 'GEL')}
				</div>
				<div class="text-[11px] text-slate-500 mt-0.5">{summary.entries.length} receipts logged</div>
			</div>

			<div class="card-surface rounded-2xl p-4 border-amber-500/25">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Unpaid Tax Reserve</div>
				<div class="text-xl font-bold text-amber-300 font-mono-num mt-1">
					{formatMoney(summary.unpaid_tax_reserve_gel, 'GEL')}
				</div>
				<div class="text-[11px] text-slate-400 mt-0.5">Set aside for RS.ge</div>
			</div>

			<div class="card-surface rounded-2xl p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">This Month Turnover</div>
				<div class="text-xl font-bold text-cyan-300 font-mono-num mt-1">
					{formatMoney(summary.current_month_gel, 'GEL')}
				</div>
				<div class="text-[11px] text-emerald-400 font-mono-num mt-0.5">
					Tax: {formatMoney(summary.current_month_tax_gel, 'GEL')}
				</div>
			</div>

			<div class="card-surface rounded-2xl p-4 border-cyan-500/25">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider flex items-center gap-1">
					<CalendarClock class="w-3.5 h-3.5 text-cyan-400" /> Next RS.ge Filing
				</div>
				<div class="text-xl font-bold text-white font-mono-num mt-1">
					{summary.next_filing_deadline}
				</div>
				<div class="text-[11px] text-cyan-300 mt-0.5">
					{summary.days_until_filing}d left · {summary.filing_period_label}
				</div>
			</div>
		</div>

		<!-- Monthly RS.ge Declaration Breakdown + Entries Table -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5">
			<!-- Monthly Breakdown -->
			<div class="xl:col-span-5 card-surface rounded-2xl overflow-hidden">
				<div class="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
					<h2 class="text-sm font-bold text-white">Monthly RS.ge Summary ({year})</h2>
					<button
						type="button"
						onclick={() =>
							goto(
								`/advisor?q=${encodeURIComponent(
									`Review my Georgian 1% IE tax status for ${year}: YTD turnover ${summary?.ytd_gel_turnover} GEL (${summary?.threshold_pct}% of 500k cap), unpaid tax reserve ${summary?.unpaid_tax_reserve_gel} GEL. Give me key compliance reminders and cash-reserve tips.`
								)}`
							)}
						class="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-300 hover:text-emerald-200 cursor-pointer"
					>
						<Sparkles class="w-3.5 h-3.5" /> Ask Luna
					</button>
				</div>
				<div class="divide-y divide-slate-800/70 max-h-[460px] overflow-y-auto">
					{#each summary.monthly_breakdown as m, idx}
						<div class="px-4 py-2.5 flex items-center justify-between gap-2 text-xs {m.entries_count === 0 ? 'opacity-45' : ''}">
							<div>
								<div class="font-semibold text-white flex items-center gap-2">
									<span>{m.label}</span>
									{#if m.is_fully_declared}
										<span class="text-[10px] px-1.5 py-0.2 rounded bg-emerald-500/15 text-emerald-300">Filed</span>
									{:else if m.undeclared_count > 0}
										<span class="text-[10px] px-1.5 py-0.2 rounded bg-amber-500/15 text-amber-300">
											{m.undeclared_count} pending
										</span>
									{/if}
								</div>
								<div class="text-[10px] text-slate-500">Due {m.filing_due_date}</div>
							</div>
							<div class="flex items-center gap-3">
								<div class="text-right font-mono-num">
									<div class="text-white font-semibold">{formatMoney(m.gel_turnover, 'GEL')}</div>
									<div class="text-[10px] text-amber-300">Tax {formatMoney(m.tax_due_gel, 'GEL')}</div>
								</div>
								{#if m.entries_count > 0}
									<button
										type="button"
										onclick={() => exportCsv(idx + 1)}
										class="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-white cursor-pointer"
										title="Export {m.label} CSV"
									>
										<Download class="w-3.5 h-3.5" />
									</button>
								{/if}
							</div>
						</div>
					{/each}
				</div>
			</div>

			<!-- Income Receipts Ledger -->
			<div class="xl:col-span-7 card-surface rounded-2xl overflow-hidden">
				<div class="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
					<h2 class="text-sm font-bold text-white">Taxable Client Receipts ({summary.entries.length})</h2>
					<span class="text-[11px] text-slate-400">Official NBG rate on payment date</span>
				</div>
				{#if summary.entries.length === 0}
					<div class="p-10 text-center space-y-2">
						<Landmark class="w-7 h-7 text-slate-500 mx-auto" />
						<div class="text-sm font-semibold text-slate-200">No IE income logged for {year} yet</div>
						<p class="text-xs text-slate-400 max-w-sm mx-auto">
							Click <strong>Sync Bank Inflows</strong> to auto-import incoming client payments from your ledger, or click <strong>Log Invoice</strong>.
						</p>
					</div>
				{:else}
					<div class="overflow-x-auto">
						<table class="w-full text-left border-collapse text-xs">
							<thead>
								<tr class="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
									<th class="py-2.5 px-4">Date & Client</th>
									<th class="py-2.5 px-3 text-right">Received</th>
									<th class="py-2.5 px-3 text-right">NBG Rate</th>
									<th class="py-2.5 px-3 text-right">GEL Turnover</th>
									<th class="py-2.5 px-3 text-right">1% Tax</th>
									<th class="py-2.5 px-4 text-right">RS.ge</th>
								</tr>
							</thead>
							<tbody class="divide-y divide-slate-800/70">
								{#each summary.entries as e (e.id)}
									<tr class="hover:bg-slate-800/35 transition">
										<td class="py-2.5 px-4">
											<div class="font-semibold text-white">{e.client_name}</div>
											<div class="text-[10px] text-slate-400">
												{e.received_date}{e.invoice_ref ? ` · ${e.invoice_ref}` : ''}
											</div>
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num text-slate-200">
											{formatMoney(e.amount, e.currency)}
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num text-slate-400">
											{Number.parseFloat(e.nbg_rate).toFixed(4)}
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num font-semibold text-white">
											{formatMoney(e.gel_amount, 'GEL')}
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num font-bold text-amber-300">
											{formatMoney(e.tax_due_gel, 'GEL')}
										</td>
										<td class="py-2.5 px-4 text-right">
											<div class="inline-flex items-center gap-1">
												<button
													type="button"
													onclick={() => toggleGeorgianSource(e)}
													class="px-1.5 py-1 rounded-lg text-[9px] font-bold cursor-pointer {e.is_georgian_source
														? 'bg-cyan-500/20 text-cyan-300'
														: 'bg-slate-800/80 text-slate-500 hover:text-slate-300'}"
													title="Toggle Georgian-source (counts toward 100k GEL VAT cap)"
												>
													{e.is_georgian_source ? 'GE VAT' : 'Export'}
												</button>
												<button
													type="button"
													onclick={() => toggleDeclared(e)}
													class="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[10px] font-semibold cursor-pointer {e.is_declared
														? 'bg-emerald-500/15 text-emerald-300'
														: 'bg-slate-800 text-slate-300 hover:text-white'}"
													title="Toggle declared on RS.ge"
												>
													{#if e.is_declared}
														<CheckCircle2 class="w-3 h-3" /> Filed
													{:else}
														<Circle class="w-3 h-3" /> Pending
													{/if}
												</button>
												<button
													type="button"
													onclick={() => handleDelete(e)}
													class="p-1 rounded-lg text-slate-500 hover:text-rose-400 cursor-pointer"
													title="Remove entry"
												>
													<Trash2 class="w-3.5 h-3.5" />
												</button>
											</div>
										</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				{/if}
			</div>
		</div>
	{/if}
	{/if}
</div>

<!-- Add Invoice Modal -->
{#if showAdd}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (showAdd = false)} class="fixed inset-0 bg-slate-950/80 backdrop-blur-xs" aria-label="Close"></button>
		<form onsubmit={handleAddEntry} class="relative z-10 w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4 shadow-2xl">
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">Log Freelance / IE Income Receipt</h3>
				<button type="button" onclick={() => (showAdd = false)} class="p-1 text-slate-400 hover:text-white cursor-pointer"><X class="w-4 h-4" /></button>
			</div>

			<div class="grid grid-cols-2 gap-3">
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Payment Date</span>
					<input bind:value={receivedDate} onchange={fetchRatePreview} type="date" required class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Invoice # (optional)</span>
					<input bind:value={invoiceRef} placeholder="INV-2026-11" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
				</label>
			</div>

			<div class="space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Client / Payer Name (or paste Georgian TIN)</span>
				<div class="flex gap-2">
					<input bind:value={clientName} required placeholder="e.g. Acme US Inc. or 204554815" class="flex-1 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
					{#if rsConnected && clientName.replace(/\D/g, '').length >= 6}
						<button
							type="button"
							disabled={tinAutoFillBusy}
							onclick={handleTinAutofillClient}
							class="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl bg-cyan-500/15 border border-cyan-500/35 text-[11px] font-bold text-cyan-300 cursor-pointer"
						>
							<Search class="w-3 h-3" /> {tinAutoFillBusy ? '...' : 'TIN'}
						</button>
					{/if}
				</div>
			</div>

			<div class="grid grid-cols-3 gap-2">
				<label class="col-span-2 space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Amount Received</span>
					<input bind:value={amount} type="number" step="0.01" min="0.01" required placeholder="4500.00" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Currency</span>
					<select bind:value={currency} onchange={fetchRatePreview} class="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none">
						<option value="USD">USD</option>
						<option value="EUR">EUR</option>
						<option value="GBP">GBP</option>
						<option value="GEL">GEL</option>
					</select>
				</label>
			</div>

			<label class="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
				<input type="checkbox" bind:checked={isGeorgianSource} class="rounded" />
				<span>Georgian-source domestic client (counts toward 100,000 ₾ VAT cap)</span>
			</label>

			<div class="p-3 rounded-xl bg-slate-950/90 border border-slate-800 text-xs space-y-1">
				<div class="flex items-center justify-between text-slate-400">
					<span>Official NBG Rate ({receivedDate})</span>
					<span class="font-mono-num text-cyan-300 font-semibold">
						{loadingRate ? 'Fetching...' : previewRate ? `${Number.parseFloat(previewRate).toFixed(4)} GEL` : 'Auto on save'}
					</span>
				</div>
				{#if estGelPreview}
					<div class="flex items-center justify-between text-slate-300 pt-1 border-t border-slate-800/80">
						<span>Est. GEL Turnover / 1% Tax</span>
						<span class="font-mono-num font-bold text-white">
							{formatMoney(estGelPreview.gel, 'GEL')} · <span class="text-amber-300">{formatMoney(estGelPreview.tax, 'GEL')}</span>
						</span>
					</div>
				{/if}
			</div>

			<div class="flex justify-end gap-2 pt-1">
				<button type="button" onclick={() => (showAdd = false)} class="px-4 py-2 rounded-xl bg-slate-800 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={saving} class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer">
					{saving ? 'Saving...' : 'Save Receipt'}
				</button>
			</div>
		</form>
	</div>
{/if}

<!-- Tax & Accounting Profile Settings Modal -->
{#if showSettings}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (showSettings = false)} class="fixed inset-0 bg-slate-950/80 backdrop-blur-xs" aria-label="Close"></button>
		<form onsubmit={handleSaveSettings} class="relative z-10 w-full max-w-lg rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4 shadow-2xl max-h-[88vh] overflow-y-auto">
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">Accounting, Invoice &amp; Tax Settings</h3>
				<button type="button" onclick={() => (showSettings = false)} class="p-1 text-slate-400 hover:text-white cursor-pointer"><X class="w-4 h-4" /></button>
			</div>
			<div class="grid grid-cols-2 gap-3 text-xs">
				<label class="space-y-1">
					<span class="text-slate-400 font-medium">Turnover Tax Rate (%)</span>
					<input bind:value={taxRateInput} type="number" step="0.01" min="0" max="50" required class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400 font-medium">Annual Cap Threshold (GEL)</span>
					<input bind:value={thresholdInput} type="number" step="1000" min="1000" required class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400 font-medium">Taxpayer / IE TIN</span>
					<input bind:value={taxpayerIdInput} placeholder="01024081234" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400 font-medium">Accountant Email</span>
					<input bind:value={accountantEmailInput} type="email" placeholder="accountant@firm.ge" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
				</label>
			</div>

			<div class="pt-2 border-t border-slate-800 space-y-2.5 text-xs">
				<div class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Invoice Seller &amp; Bank Details (EN/KA PDFs)</div>
				<div class="grid grid-cols-2 gap-2.5">
					<label class="space-y-1">
						<span class="text-slate-400">Business / IE Legal Name</span>
						<input bind:value={businessNameInput} placeholder="IE Revazi Karanadze" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
					</label>
					<label class="space-y-1">
						<span class="text-slate-400">Bank Name</span>
						<input bind:value={bankNameInput} placeholder="Bank of Georgia / TBC" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
					</label>
				</div>
				<label class="block space-y-1">
					<span class="text-slate-400">Business Address</span>
					<input bind:value={businessAddressInput} placeholder="Tbilisi, Georgia" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
				</label>
				<div class="grid grid-cols-2 gap-2.5">
					<label class="space-y-1">
						<span class="text-slate-400">IBAN (GEL)</span>
						<input bind:value={ibanGelInput} placeholder="GE29BG..." class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
					</label>
					<label class="space-y-1">
						<span class="text-slate-400">IBAN (USD)</span>
						<input bind:value={ibanUsdInput} placeholder="GE29BG..." class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
					</label>
					<label class="space-y-1">
						<span class="text-slate-400">IBAN (EUR)</span>
						<input bind:value={ibanEurInput} placeholder="GE29BG..." class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
					</label>
					<label class="space-y-1">
						<span class="text-slate-400">SWIFT / BIC</span>
						<input bind:value={swiftCodeInput} placeholder="BAGAGE22" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
					</label>
				</div>
			</div>

			<div class="pt-2 border-t border-slate-800 space-y-2 text-xs">
				<div class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Safe-Draw Payment Split Buckets (%)</div>
				<div class="grid grid-cols-3 gap-2.5">
					<label class="space-y-1">
						<span class="text-slate-400">Tax Reserve %</span>
						<input bind:value={reserveTaxPctInput} type="number" step="0.5" min="0" max="50" class="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num" />
					</label>
					<label class="space-y-1">
						<span class="text-slate-400">Business Ops %</span>
						<input bind:value={reserveOpsPctInput} type="number" step="1" min="0" max="80" class="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num" />
					</label>
					<label class="space-y-1">
						<span class="text-slate-400">Savings / Wealth %</span>
						<input bind:value={reserveSavingsPctInput} type="number" step="1" min="0" max="80" class="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num" />
					</label>
				</div>
			</div>

			<div class="flex justify-end gap-2 pt-2">
				<button type="button" onclick={() => (showSettings = false)} class="px-4 py-2 rounded-xl bg-slate-800 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={savingSettings} class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer">
					{savingSettings ? 'Saving...' : 'Save Settings'}
				</button>
			</div>
		</form>
	</div>
{/if}
