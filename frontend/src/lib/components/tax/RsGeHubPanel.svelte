<script lang="ts">
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type {
		RsGeDocumentItem,
		RsGeInvoiceDetail,
		RsGeOverviewResponse,
		RsGeTinLookupResult,
		RsGeWaybillDetail
	} from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		ShieldCheck,
		Link2,
		Unlink,
		RefreshCw,
		AlertTriangle,
		CheckCircle2,
		XCircle,
		FileText,
		Truck,
		Search,
		Plus,
		Eye,
		Sparkles,
		KeyRound,
		Building2,
		X,
		Lock,
		ArrowRightLeft
	} from 'lucide-svelte';

	let {
		year = new Date().getFullYear(),
		onStatusChange
	}: {
		year?: number;
		onStatusChange?: (connected: boolean, pendingCount: number) => void;
	} = $props();

	let overview = $state<RsGeOverviewResponse | null>(null);
	let syncedDocs = $state<RsGeDocumentItem[]>([]);
	let loading = $state(true);
	let refreshing = $state(false);
	let syncingDocs = $state(false);
	let error = $state<string | null>(null);
	let toast = $state<string | null>(null);

	// Connect form
	let suInput = $state('');
	let spInput = $state('');
	let rsUserIdInput = $state('');
	let connecting = $state(false);

	// SMS 2FA Activation
	let showSms2fa = $state(false);
	let smsCodeInput = $state('');
	let smsBusy = $state(false);

	// TIN Lookup bar
	let tinQuery = $state('');
	let tinLoading = $state(false);
	let tinResult = $state<RsGeTinLookupResult | null>(null);

	// Inspect modal
	let inspectKind = $state<'invoice' | 'waybill' | null>(null);
	let inspectedInvoice = $state<RsGeInvoiceDetail | null>(null);
	let inspectedWaybill = $state<RsGeWaybillDetail | null>(null);
	let inspecting = $state(false);

	// HITL Confirm / Reject modal
	let pendingAction = $state<{
		kind: 'invoice' | 'waybill';
		action: 'confirm' | 'reject';
		doc: RsGeDocumentItem;
	} | null>(null);
	let rejectReason = $state('');
	let executingAction = $state(false);

	// Draft Invoice modal
	let showDraftModal = $state(false);
	let draftBuyerTin = $state('');
	let draftBuyerInfo = $state<RsGeTinLookupResult | null>(null);
	let draftDate = $state(new Date().toISOString().slice(0, 10));
	let draftGoods = $state('Software Engineering & Consulting');
	let draftQty = $state('1');
	let draftUnit = $state('service');
	let draftAmount = $state('');
	let draftVatMode = $state<'non_taxable' | 'zero' | 'standard_18'>('non_taxable');
	let draftNote = $state('');
	let drafting = $state(false);

	function emitStatus(ov: RsGeOverviewResponse | null) {
		const pending =
			(ov?.pending_invoices?.length || 0) + (ov?.pending_waybills?.length || 0);
		onStatusChange?.(Boolean(ov?.connected), pending);
	}

	async function loadOverview(silent = false) {
		if (!silent) loading = true;
		else refreshing = true;
		error = null;
		try {
			const [ov, docsRes] = await Promise.all([
				api.getRsOverview(year),
				api.listRsDocuments().catch(() => ({ items: [], count: 0 }))
			]);
			overview = ov;
			syncedDocs = docsRes.items;
			emitStatus(ov);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load RS.ge portal data';
		} finally {
			loading = false;
			refreshing = false;
		}
	}

	async function handleConnect(e: SubmitEvent) {
		e.preventDefault();
		if (!suInput.trim() || !spInput.trim()) return;
		connecting = true;
		error = null;
		toast = null;
		try {
			await api.connectRs({
				su: suInput.trim(),
				sp: spInput.trim(),
				rs_user_id: Number.parseInt(rsUserIdInput.trim(), 10) || 0
			});
			spInput = '';
			toast = 'RS.ge service account verified & encrypted securely!';
			await loadOverview(true);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'RS.ge connection failed';
		} finally {
			connecting = false;
		}
	}

	async function handleDisconnect() {
		if (!confirm('Disconnect RS.ge and delete your encrypted RS.ge credentials from Financinio?')) {
			return;
		}
		try {
			await api.disconnectRs();
			toast = 'RS.ge credentials removed.';
			await loadOverview(true);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not disconnect RS.ge';
		}
	}

	async function handleSyncAndMatch() {
		syncingDocs = true;
		error = null;
		toast = null;
		try {
			const res = await api.syncRsDocuments(90);
			syncedDocs = res.documents;
			toast = `Synced ${res.synced_count} RS.ge invoices & waybills (${res.newly_matched_count} matched to bank transactions).`;
			await loadOverview(true);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'RS.ge document sync failed';
		} finally {
			syncingDocs = false;
		}
	}

	async function handleTinLookup(e?: SubmitEvent) {
		e?.preventDefault();
		const clean = tinQuery.replace(/\D/g, '');
		if (clean.length < 6) return;
		tinLoading = true;
		error = null;
		try {
			tinResult = await api.lookupRsTin(clean);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'TIN lookup failed';
			tinResult = null;
		} finally {
			tinLoading = false;
		}
	}

	async function lookupDraftBuyer() {
		const clean = draftBuyerTin.replace(/\D/g, '');
		if (clean.length < 6) return;
		try {
			draftBuyerInfo = await api.lookupRsTin(clean);
		} catch {
			draftBuyerInfo = null;
		}
	}

	async function openInspect(kind: 'invoice' | 'waybill', doc: RsGeDocumentItem) {
		const numId = Number.parseInt(doc.rs_doc_id, 10);
		if (!numId) return;
		inspectKind = kind;
		inspectedInvoice = null;
		inspectedWaybill = null;
		inspecting = true;
		try {
			if (kind === 'invoice') {
				inspectedInvoice = await api.inspectRsInvoice(numId);
			} else {
				inspectedWaybill = await api.inspectRsWaybill(numId);
			}
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not load document details';
			inspectKind = null;
		} finally {
			inspecting = false;
		}
	}

	async function executeConfirmedAction() {
		if (!pendingAction) return;
		const numId = Number.parseInt(pendingAction.doc.rs_doc_id, 10);
		if (!numId) return;
		executingAction = true;
		error = null;
		try {
			if (pendingAction.kind === 'invoice') {
				if (pendingAction.action === 'confirm') {
					await api.confirmRsInvoice(numId);
					toast = `Confirmed RS.ge invoice #${numId}!`;
				} else {
					await api.rejectRsInvoice(numId, rejectReason.trim() || 'Rejected via Financinio');
					toast = `Rejected RS.ge invoice #${numId}.`;
				}
			} else {
				if (pendingAction.action === 'confirm') {
					await api.confirmRsWaybill(numId);
					toast = `Confirmed RS.ge waybill #${numId}!`;
				} else {
					await api.rejectRsWaybill(numId);
					toast = `Rejected RS.ge waybill #${numId}.`;
				}
			}
			pendingAction = null;
			rejectReason = '';
			await loadOverview(true);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'RS.ge action failed';
		} finally {
			executingAction = false;
		}
	}

	async function handleCreateDraft(e: SubmitEvent) {
		e.preventDefault();
		const amt = Number.parseFloat(draftAmount);
		if (!draftBuyerTin.trim() || !amt || amt <= 0) return;
		drafting = true;
		error = null;
		try {
			const res = await api.draftRsInvoice({
				buyer_tin: draftBuyerTin.trim(),
				operation_date: draftDate,
				goods_name: draftGoods.trim(),
				quantity: Number.parseFloat(draftQty) || 1,
				unit: draftUnit.trim() || 'service',
				full_amount_gel: amt,
				vat_mode: draftVatMode,
				note: draftNote.trim()
			});
			showDraftModal = false;
			toast = `Saved DRAFT RS.ge invoice #${res.invoice_id} (₾${res.full_amount_gel}) — review & send on RS.ge when ready.`;
			await loadOverview(true);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not draft RS.ge invoice';
		} finally {
			drafting = false;
		}
	}

	async function handleRequestSms() {
		smsBusy = true;
		error = null;
		try {
			await api.requestRsSms2fa();
			toast = 'RS.ge SMS activation code requested — enter the code you receive below.';
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not trigger RS.ge SMS';
		} finally {
			smsBusy = false;
		}
	}

	async function handleVerifySms(e: SubmitEvent) {
		e.preventDefault();
		if (!smsCodeInput.trim()) return;
		smsBusy = true;
		error = null;
		try {
			await api.verifyRsSms2fa(smsCodeInput.trim());
			smsCodeInput = '';
			showSms2fa = false;
			toast = 'RS.ge 2-step SMS payer access activated!';
			await loadOverview(true);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'SMS verification failed';
		} finally {
			smsBusy = false;
		}
	}

	let lastLoadedYear: number | null = null;

	$effect(() => {
		const targetYear = year;
		if (targetYear === lastLoadedYear) return;
		const isReload = lastLoadedYear !== null;
		lastLoadedYear = targetYear;
		untrack(() => {
			loadOverview(isReload);
		});
	});
</script>

<div class="space-y-5">
	{#if toast}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between gap-2">
			<span>{toast}</span>
			<button type="button" onclick={() => (toast = null)} class="text-slate-400 hover:text-white cursor-pointer">✕</button>
		</div>
	{/if}
	{#if error}
		<div class="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-center justify-between gap-2">
			<span>{error}</span>
			<button type="button" onclick={() => (error = null)} class="text-slate-400 hover:text-white cursor-pointer">✕</button>
		</div>
	{/if}

	{#if loading && !overview}
		<div class="py-16 text-center text-xs text-slate-400">Connecting to RS.ge Live Portal...</div>
	{:else if !overview?.connected}
		<!-- Disconnected: Connect RS.ge Onboarding Card -->
		<div class="card-surface rounded-2xl p-6 max-w-2xl border-emerald-500/25 space-y-5">
			<div class="flex items-start gap-3.5">
				<div class="h-11 w-11 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 flex items-center justify-center shrink-0">
					<Link2 class="w-5 h-5" />
				</div>
				<div>
					<h2 class="text-lg font-bold text-white flex items-center gap-2">
						Connect Georgia RS.ge Service Account
						<span class="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 text-[10px] font-bold">
							AES-256 Encrypted
						</span>
					</h2>
					<p class="text-xs text-slate-400 mt-1 leading-relaxed">
						Connect your <strong class="text-slate-200">rs.ge service sub-user</strong> (created in eservices.rs.ge → Service Users) to unlock live Tax Balance &amp; Penalty Radar, Bank vs. RS.ge Income Reconciliation, Pending Invoices/Waybills Inbox, TIN Lookup in <kbd class="px-1 py-0.5 rounded bg-slate-800 text-[10px]">⌘K</kbd>, and Luna RS.ge Copilot.
					</p>
				</div>
			</div>

			<form onsubmit={handleConnect} class="space-y-3.5">
				<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
					<div>
						<label class="block text-[11px] font-medium text-slate-300 mb-1" for="rs-su">
							Service Username (<code class="text-emerald-300">username:TIN</code>)
						</label>
						<input
							id="rs-su"
							type="text"
							required
							bind:value={suInput}
							placeholder="myserviceuser:01024012345"
							class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num"
						/>
					</div>
					<div>
						<label class="block text-[11px] font-medium text-slate-300 mb-1" for="rs-sp">
							Service Password
						</label>
						<input
							id="rs-sp"
							type="password"
							required
							bind:value={spInput}
							placeholder="••••••••••••"
							class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white"
						/>
					</div>
				</div>

				<div>
					<label class="block text-[11px] font-medium text-slate-300 mb-1" for="rs-uid">
						E-Declaration Numeric User ID <span class="text-slate-500">(optional — auto-detected for NTOS invoices)</span>
					</label>
					<input
						id="rs-uid"
						type="number"
						bind:value={rsUserIdInput}
						placeholder="e.g. 135184 (leave blank to auto-resolve)"
						class="w-full sm:w-72 px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num"
					/>
				</div>

				<div class="flex flex-wrap items-center justify-between gap-3 pt-2">
					<div class="flex items-center gap-1.5 text-[11px] text-slate-400">
						<Lock class="w-3.5 h-3.5 text-emerald-400" />
						Credentials are encrypted per-user in Neon and never exposed to the browser or AI prompts.
					</div>
					<button
						type="submit"
						disabled={connecting}
						class="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer disabled:opacity-50"
					>
						<ShieldCheck class="w-4 h-4" />
						{connecting ? 'Verifying with RS.ge...' : 'Verify & Connect RS.ge'}
					</button>
				</div>
			</form>
		</div>
	{:else}
		{@const conn = overview.connection}
		{@const card = overview.tax_card}
		{@const recon = overview.reconciliation}

		<!-- Connected Taxpayer Profile Header -->
		<div class="card-surface rounded-2xl p-5 border-emerald-500/25 space-y-4">
			<div class="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
				<div class="space-y-1">
					<div class="flex items-center gap-2 flex-wrap">
						<span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-[11px] font-bold text-emerald-300">
							<ShieldCheck class="w-3.5 h-3.5" /> RS.ge Connected
						</span>
						<span class="text-base font-bold text-white">
							{conn.taxpayer_name || `TIN ${conn.tin}`}
						</span>
						<span class="text-xs font-mono-num text-slate-400">TIN: {conn.tin}</span>
						{#if conn.is_vat_payer === true}
							<span class="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-[10px] font-bold text-amber-300">
								VAT Payer (დღგ)
							</span>
						{:else if conn.is_vat_payer === false}
							<span class="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-[10px] font-bold text-cyan-300">
								Non-VAT Payer
							</span>
						{/if}
						{#if conn.taxpayer_status}
							<span class="px-2 py-0.5 rounded-full bg-slate-800 text-[10px] text-slate-300">
								{conn.taxpayer_status}
							</span>
						{/if}
					</div>
					<div class="text-[11px] text-slate-400 flex flex-wrap items-center gap-x-3 gap-y-1">
						<span>Service User: <code class="text-slate-300">{conn.service_user_masked}</code></span>
						{#if conn.un_id}
							<span>NTOS UN_ID: <code class="text-slate-300">{conn.un_id}</code></span>
						{/if}
						{#if conn.nace_codes.length > 0}
							<span>NACE: {conn.nace_codes.slice(0, 2).map((n) => `${n.code} ${n.name}`).join(' · ')}</span>
						{/if}
					</div>
				</div>

				<div class="flex flex-wrap items-center gap-2">
					<button
						type="button"
						onclick={() => (showDraftModal = true)}
						class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer"
					>
						<Plus class="w-3.5 h-3.5" /> Draft Invoice
					</button>
					<button
						type="button"
						disabled={syncingDocs}
						onclick={handleSyncAndMatch}
						class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-300 cursor-pointer disabled:opacity-50"
					>
						<ArrowRightLeft class="w-3.5 h-3.5 {syncingDocs ? 'animate-spin' : ''}" />
						{syncingDocs ? 'Syncing...' : 'Sync & Match Ledger'}
					</button>
					<button
						type="button"
						disabled={refreshing}
						onclick={() => loadOverview(true)}
						class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-200 cursor-pointer"
					>
						<RefreshCw class="w-3.5 h-3.5 {refreshing ? 'animate-spin' : ''}" /> Refresh
					</button>
					<button
						type="button"
						onclick={() => (showSms2fa = !showSms2fa)}
						class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs text-slate-300 cursor-pointer"
						title="RS.ge SMS 2FA Activation"
					>
						<KeyRound class="w-3.5 h-3.5 text-amber-400" /> 2FA
					</button>
					<button
						type="button"
						onclick={handleDisconnect}
						class="p-1.5 rounded-xl bg-slate-900 hover:bg-rose-500/20 border border-slate-800 text-slate-400 hover:text-rose-300 cursor-pointer"
						title="Disconnect RS.ge"
					>
						<Unlink class="w-3.5 h-3.5" />
					</button>
				</div>
			</div>

			<!-- 1% IE Eligibility Guard warnings -->
			{#if conn.eligibility_guard.warnings.length > 0}
				<div class="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-1">
					<div class="text-[11px] font-bold text-amber-300 flex items-center gap-1.5">
						<AlertTriangle class="w-3.5 h-3.5" /> 1% Small Business Eligibility Guard
					</div>
					{#each conn.eligibility_guard.warnings as warn}
						<p class="text-[11px] text-amber-200/90">• {warn}</p>
					{/each}
				</div>
			{/if}

			<!-- Collapsible SMS 2FA Activation Panel -->
			{#if showSms2fa || card?.needs_sms_2fa}
				<div class="p-3.5 rounded-xl bg-slate-900/90 border border-amber-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
					<div class="text-xs text-slate-300">
						<span class="font-bold text-amber-300">RS.ge 2-Step SMS Payer Access:</span>
						Required by RS.ge for Comparison Act &amp; full Taxpayer reports if your sub-user returned an authorization error.
					</div>
					<div class="flex items-center gap-2 shrink-0">
						<button
							type="button"
							disabled={smsBusy}
							onclick={handleRequestSms}
							class="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-xs font-semibold text-amber-200 cursor-pointer"
						>
							1. Send SMS
						</button>
						<form onsubmit={handleVerifySms} class="flex items-center gap-1.5">
							<input
								type="text"
								bind:value={smsCodeInput}
								placeholder="SMS code"
								class="w-24 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-white font-mono-num"
							/>
							<button
								type="submit"
								disabled={smsBusy || !smsCodeInput.trim()}
								class="px-3 py-1.5 rounded-lg bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer disabled:opacity-50"
							>
								2. Verify
							</button>
						</form>
					</div>
				</div>
			{/if}
		</div>

		<!-- Live Tax Card (Comparison Act) + Reconciliation -->
		{#if card && recon}
			<div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
				<div class="card-surface rounded-2xl p-4 {Number(card.unpaid_tax_gel) > 0 ? 'border-rose-500/40' : ''}">
					<div class="text-[11px] text-slate-400 uppercase tracking-wider">RS.ge Unpaid Tax</div>
					<div class="text-xl font-bold font-mono-num mt-1 {Number(card.unpaid_tax_gel) > 0 ? 'text-rose-400' : 'text-emerald-400'}">
						{formatMoney(card.unpaid_tax_gel, 'GEL')}
					</div>
					<div class="text-[10px] text-slate-500 mt-0.5">Comparison Act (შედარების აქტი)</div>
				</div>

				<div class="card-surface rounded-2xl p-4 {Number(card.penalties_gel) > 0 ? 'border-rose-500/50' : ''}">
					<div class="text-[11px] text-slate-400 uppercase tracking-wider">Accrued Penalties</div>
					<div class="text-xl font-bold font-mono-num mt-1 {Number(card.penalties_gel) > 0 ? 'text-rose-400' : 'text-white'}">
						{formatMoney(card.penalties_gel, 'GEL')}
					</div>
					<div class="text-[10px] text-slate-500 mt-0.5">Markups &amp; fines (საურავი)</div>
				</div>

				<div class="card-surface rounded-2xl p-4">
					<div class="text-[11px] text-slate-400 uppercase tracking-wider">RS.ge Overpayment</div>
					<div class="text-xl font-bold text-emerald-300 font-mono-num mt-1">
						{formatMoney(card.overpayment_gel, 'GEL')}
					</div>
					<div class="text-[10px] text-slate-500 mt-0.5">Credit balance (ზედმეტობა)</div>
				</div>

				<div class="card-surface rounded-2xl p-4">
					<div class="text-[11px] text-slate-400 uppercase tracking-wider">Z-Report Cash Box</div>
					<div class="text-xl font-bold text-cyan-300 font-mono-num mt-1">
						{formatMoney(overview.z_report_total_gel, 'GEL')}
					</div>
					<div class="text-[10px] text-slate-500 mt-0.5">{year} cash register total</div>
				</div>
			</div>

			<!-- Bank vs RS.ge Income Reconciliation Bar -->
			<div class="card-surface rounded-2xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
				<div class="space-y-1">
					<div class="flex items-center gap-2 flex-wrap">
						<h3 class="text-sm font-bold text-white">Bank Inflows vs. Official RS.ge Reconciliation ({year})</h3>
						<span class="px-2 py-0.5 rounded-full text-[10px] font-bold {recon.status === 'matched'
							? 'bg-emerald-500/15 text-emerald-300'
							: recon.status === 'undeclared_gap'
								? 'bg-amber-500/15 text-amber-300'
								: 'bg-cyan-500/15 text-cyan-300'}">
							{recon.status.replace('_', ' ').toUpperCase()}
						</span>
					</div>
					<p class="text-xs text-slate-400">{recon.note}</p>
				</div>

				<div class="flex flex-wrap items-center gap-5 shrink-0 font-mono-num text-xs">
					<div>
						<div class="text-[10px] text-slate-500">Financinio YTD</div>
						<div class="text-sm font-bold text-white">{formatMoney(recon.financinio_ytd_gel, 'GEL')}</div>
					</div>
					<div>
						<div class="text-[10px] text-slate-500">RS.ge Declared/Invoiced</div>
						<div class="text-sm font-bold text-cyan-300">{formatMoney(recon.rs_reference_total_gel, 'GEL')}</div>
					</div>
					<div>
						<div class="text-[10px] text-slate-500">Variance</div>
						<div class="text-sm font-bold {Number(recon.variance_gel) > 5 ? 'text-amber-300' : 'text-emerald-400'}">
							{Number(recon.variance_gel) > 0 ? '+' : ''}{formatMoney(recon.variance_gel, 'GEL')}
						</div>
					</div>
					<button
						type="button"
						onclick={() =>
							goto(
								`/advisor?q=${encodeURIComponent(
									`Audit my live RS.ge status for ${year}: check my tax penalties, compare Financinio YTD inflows vs RS.ge declared income, and list any pending invoices or waybills I need to confirm.`
								)}`
							)}
						class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-xs font-bold text-emerald-300 cursor-pointer"
					>
						<Sparkles class="w-3.5 h-3.5" /> Ask Luna
					</button>
				</div>
			</div>
		{/if}

		<!-- Pending Action Inbox + Instant TIN Lookup -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5">
			<!-- Pending Invoices & Waybills Inbox -->
			<div class="xl:col-span-7 card-surface rounded-2xl overflow-hidden">
				<div class="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
					<h3 class="text-sm font-bold text-white flex items-center gap-2">
						Needs Your Action on RS.ge
						<span class="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 text-[10px] font-mono-num">
							{overview.pending_invoices.length + overview.pending_waybills.length}
						</span>
					</h3>
					<span class="text-[11px] text-slate-500">Explicit confirmation required for every write</span>
				</div>

				{#if overview.pending_invoices.length === 0 && overview.pending_waybills.length === 0}
					<div class="p-8 text-center space-y-1.5">
						<CheckCircle2 class="w-7 h-7 text-emerald-400 mx-auto" />
						<p class="text-xs font-semibold text-white">Inbox zero on RS.ge!</p>
						<p class="text-[11px] text-slate-500">No unconfirmed supplier invoices or waybills awaiting your action.</p>
					</div>
				{:else}
					<div class="divide-y divide-slate-800/70 max-h-[380px] overflow-y-auto">
						{#each overview.pending_invoices as inv}
							<div class="px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
								<div class="flex items-center gap-2.5 min-w-0">
									<div class="h-8 w-8 rounded-lg bg-cyan-500/15 text-cyan-300 flex items-center justify-center shrink-0">
										<FileText class="w-4 h-4" />
									</div>
									<div class="min-w-0">
										<div class="font-semibold text-white truncate">
											Invoice {inv.doc_number} · {inv.counterparty_name || inv.counterparty_tin || 'Supplier'}
										</div>
										<div class="text-[10px] text-slate-400 font-mono-num">
											ID #{inv.rs_doc_id} · {inv.doc_date || '—'} · {formatMoney(inv.amount_gel, 'GEL')}
										</div>
									</div>
								</div>
								<div class="flex items-center gap-1.5">
									<button
										type="button"
										onclick={() => openInspect('invoice', inv)}
										class="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-300 cursor-pointer"
										title="Inspect line items"
									>
										<Eye class="w-3.5 h-3.5" />
									</button>
									<button
										type="button"
										onclick={() => (pendingAction = { kind: 'invoice', action: 'confirm', doc: inv })}
										class="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-[11px] font-bold text-emerald-300 cursor-pointer"
									>
										Confirm
									</button>
									<button
										type="button"
										onclick={() => (pendingAction = { kind: 'invoice', action: 'reject', doc: inv })}
										class="px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-[11px] font-bold text-rose-300 cursor-pointer"
									>
										Reject
									</button>
								</div>
							</div>
						{/each}

						{#each overview.pending_waybills as wb}
							<div class="px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
								<div class="flex items-center gap-2.5 min-w-0">
									<div class="h-8 w-8 rounded-lg bg-amber-500/15 text-amber-300 flex items-center justify-center shrink-0">
										<Truck class="w-4 h-4" />
									</div>
									<div class="min-w-0">
										<div class="font-semibold text-white truncate">
											WayBill {wb.doc_number} · {wb.counterparty_name || wb.counterparty_tin || 'Supplier'}
										</div>
										<div class="text-[10px] text-slate-400 font-mono-num">
											ID #{wb.rs_doc_id} · {wb.doc_date || '—'} · {formatMoney(wb.amount_gel, 'GEL')}
										</div>
									</div>
								</div>
								<div class="flex items-center gap-1.5">
									<button
										type="button"
										onclick={() => openInspect('waybill', wb)}
										class="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-300 cursor-pointer"
										title="Inspect goods"
									>
										<Eye class="w-3.5 h-3.5" />
									</button>
									<button
										type="button"
										onclick={() => (pendingAction = { kind: 'waybill', action: 'confirm', doc: wb })}
										class="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-[11px] font-bold text-emerald-300 cursor-pointer"
									>
										Confirm
									</button>
									<button
										type="button"
										onclick={() => (pendingAction = { kind: 'waybill', action: 'reject', doc: wb })}
										class="px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-[11px] font-bold text-rose-300 cursor-pointer"
									>
										Reject
									</button>
								</div>
							</div>
						{/each}
					</div>
				{/if}
			</div>

			<!-- Instant Counterparty TIN Lookup -->
			<div class="xl:col-span-5 card-surface rounded-2xl p-5 space-y-4">
				<div>
					<h3 class="text-sm font-bold text-white flex items-center gap-2">
						<Building2 class="w-4 h-4 text-cyan-400" /> Instant Georgian TIN Lookup
					</h3>
					<p class="text-[11px] text-slate-400 mt-0.5">
						Verify any 9–11 digit Georgian TIN for legal name, VAT registration, status &amp; contacts (also works in <kbd class="px-1 py-0.5 rounded bg-slate-800 text-[10px]">⌘K</kbd>).
					</p>
				</div>

				<form onsubmit={handleTinLookup} class="flex gap-2">
					<input
						type="text"
						bind:value={tinQuery}
						placeholder="e.g. 204554815"
						class="flex-1 px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num"
					/>
					<button
						type="submit"
						disabled={tinLoading || tinQuery.replace(/\D/g, '').length < 6}
						class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold cursor-pointer disabled:opacity-50"
					>
						<Search class="w-3.5 h-3.5" />
						{tinLoading ? '...' : 'Lookup'}
					</button>
				</form>

				{#if tinResult}
					<div class="p-3.5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-1.5 text-xs">
						{#if tinResult.found}
							<div class="flex items-center justify-between gap-2">
								<span class="font-bold text-white">{tinResult.name}</span>
								{#if tinResult.is_vat_payer === true}
									<span class="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 text-[10px] font-bold">VAT Payer</span>
								{:else if tinResult.is_vat_payer === false}
									<span class="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-bold">Non-VAT</span>
								{/if}
							</div>
							<div class="text-[11px] text-slate-400 space-y-0.5">
								<div>TIN: <span class="font-mono-num text-slate-200">{tinResult.tin}</span> {tinResult.legal_form ? `· ${tinResult.legal_form}` : ''}</div>
								{#if tinResult.status}<div>Status: <span class="text-slate-200">{tinResult.status}</span></div>{/if}
								{#if tinResult.address}<div>Address: <span class="text-slate-300">{tinResult.address}</span></div>{/if}
								{#if tinResult.phone || tinResult.email}
									<div>Contact: <span class="text-slate-300">{[tinResult.phone, tinResult.email].filter(Boolean).join(' · ')}</span></div>
								{/if}
							</div>
							<div class="pt-1.5">
								<button
									type="button"
									onclick={() => {
										draftBuyerTin = tinResult?.tin || '';
										draftBuyerInfo = tinResult;
										showDraftModal = true;
									}}
									class="text-[11px] font-semibold text-emerald-300 hover:text-emerald-200 cursor-pointer"
								>
									+ Draft RS.ge Invoice to this counterparty →
								</button>
							</div>
						{:else}
							<div class="text-slate-400">No taxpayer found on RS.ge for TIN <span class="font-mono-num text-white">{tinResult.tin}</span>.</div>
						{/if}
					</div>
				{/if}
			</div>
		</div>

		<!-- Synced & Auto-Matched RS.ge Documents Table -->
		<div class="card-surface rounded-2xl overflow-hidden">
			<div class="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
				<div>
					<h3 class="text-sm font-bold text-white">Synced RS.ge Invoices &amp; WayBills ({syncedDocs.length})</h3>
					<p class="text-[11px] text-slate-400">
						Auto-matched to Financinio bank transactions ({overview.matched_documents_count} linked) — linked docs appear inside the Transaction Inspector drawer.
					</p>
				</div>
			</div>

			{#if syncedDocs.length === 0}
				<div class="p-8 text-center text-xs text-slate-500">
					Click <strong class="text-cyan-300">Sync &amp; Match Ledger</strong> above to import your last 90 days of RS.ge invoices &amp; waybills and match them to your bank transactions.
				</div>
			{:else}
				<div class="overflow-x-auto max-h-[360px] overflow-y-auto">
					<table class="w-full text-xs">
						<thead class="bg-slate-900/80 text-slate-400 text-[10px] uppercase sticky top-0">
							<tr>
								<th class="text-left px-4 py-2.5">Document</th>
								<th class="text-left px-3 py-2.5">Counterparty</th>
								<th class="text-left px-3 py-2.5">Date</th>
								<th class="text-right px-3 py-2.5">Amount (GEL)</th>
								<th class="text-left px-3 py-2.5">Status</th>
								<th class="text-left px-4 py-2.5">Bank Match</th>
							</tr>
						</thead>
						<tbody class="divide-y divide-slate-800/60">
							{#each syncedDocs as d}
								<tr class="hover:bg-slate-900/40">
									<td class="px-4 py-2.5">
										<span class="font-semibold text-white">{d.doc_number || `#${d.rs_doc_id}`}</span>
										<span class="ml-1.5 px-1.5 py-0.5 rounded bg-slate-800 text-[9px] uppercase text-slate-300">
											{d.doc_kind} · {d.direction}
										</span>
									</td>
									<td class="px-3 py-2.5 text-slate-300">
										<div>{d.counterparty_name || '—'}</div>
										{#if d.counterparty_tin}
											<div class="text-[10px] text-slate-500 font-mono-num">{d.counterparty_tin}</div>
										{/if}
									</td>
									<td class="px-3 py-2.5 font-mono-num text-slate-400">{d.doc_date || '—'}</td>
									<td class="px-3 py-2.5 text-right font-mono-num font-semibold text-white">
										{formatMoney(d.amount_gel, 'GEL')}
									</td>
									<td class="px-3 py-2.5">
										<span class="px-2 py-0.5 rounded-full text-[10px] {d.needs_action ? 'bg-amber-500/15 text-amber-300' : 'bg-slate-800 text-slate-300'}">
											{d.status_label || d.status_code || 'Synced'}
										</span>
									</td>
									<td class="px-4 py-2.5">
										{#if d.transaction_id}
											<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 text-[10px] font-semibold">
												<CheckCircle2 class="w-3 h-3" /> Matched {d.match_confidence ? `${Math.round(d.match_confidence * 100)}%` : ''}
											</span>
										{:else}
											<span class="text-[10px] text-slate-500">Unlinked</span>
										{/if}
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		</div>
	{/if}
</div>

<!-- Inspect Line Items Modal -->
{#if inspectKind}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (inspectKind = null)} class="fixed inset-0 bg-black/70 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<div class="relative z-10 w-full max-w-lg rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-4 shadow-2xl max-h-[80vh] overflow-y-auto">
			<div class="flex items-center justify-between">
				<h3 class="text-sm font-bold text-white">
					RS.ge {inspectKind === 'invoice' ? `Invoice #${inspectedInvoice?.invoice_id ?? ''}` : `WayBill #${inspectedWaybill?.waybill_id ?? ''}`} Line Items
				</h3>
				<button type="button" onclick={() => (inspectKind = null)} class="text-slate-400 hover:text-white cursor-pointer">
					<X class="w-4 h-4" />
				</button>
			</div>

			{#if inspecting}
				<div class="py-10 text-center text-xs text-slate-400">Fetching live details from RS.ge...</div>
			{:else if inspectKind === 'invoice' && inspectedInvoice}
				{#if inspectedInvoice.items.length === 0}
					<p class="text-xs text-slate-400">No goods/service line items returned.</p>
				{:else}
					<div class="divide-y divide-slate-800 text-xs">
						{#each inspectedInvoice.items as it}
							<div class="py-2.5 flex items-center justify-between gap-2">
								<div>
									<div class="font-semibold text-white">{it.goods}</div>
									<div class="text-[10px] text-slate-400">{it.quantity} {it.unit} · VAT: {formatMoney(it.vat_amount_gel, 'GEL')}</div>
								</div>
								<div class="font-mono-num font-bold text-emerald-300">{formatMoney(it.full_amount_gel, 'GEL')}</div>
							</div>
						{/each}
					</div>
				{/if}
			{:else if inspectKind === 'waybill' && inspectedWaybill}
				{#if inspectedWaybill.goods.length === 0}
					<p class="text-xs text-slate-400">No goods lines returned for this waybill.</p>
				{:else}
					<div class="divide-y divide-slate-800 text-xs">
						{#each inspectedWaybill.goods as g}
							<div class="py-2.5 flex items-center justify-between gap-2">
								<div>
									<div class="font-semibold text-white">{g.name}</div>
									<div class="text-[10px] text-slate-400">{g.quantity} {g.unit} × {formatMoney(g.price_gel, 'GEL')}</div>
								</div>
								<div class="font-mono-num font-bold text-emerald-300">{formatMoney(g.amount_gel, 'GEL')}</div>
							</div>
						{/each}
					</div>
				{/if}
			{/if}
		</div>
	</div>
{/if}

<!-- HITL Confirm / Reject Action Modal -->
{#if pendingAction}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (pendingAction = null)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<div class="relative z-10 w-full max-w-md rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-4 shadow-2xl">
			<div class="flex items-center gap-2.5">
				{#if pendingAction.action === 'confirm'}
					<CheckCircle2 class="w-5 h-5 text-emerald-400" />
				{:else}
					<XCircle class="w-5 h-5 text-rose-400" />
				{/if}
				<h3 class="text-sm font-bold text-white">
					{pendingAction.action === 'confirm' ? 'Confirm' : 'Reject'} RS.ge {pendingAction.kind === 'invoice' ? 'Invoice' : 'WayBill'} #{pendingAction.doc.rs_doc_id}
				</h3>
			</div>
			<p class="text-xs text-slate-300 leading-relaxed">
				This will send a live SOAP request to <strong class="text-white">rs.ge</strong> for
				<strong class="text-white">{pendingAction.doc.doc_number}</strong>
				({pendingAction.doc.counterparty_name || pendingAction.doc.counterparty_tin || 'Counterparty'} ·
				<span class="font-mono-num">{formatMoney(pendingAction.doc.amount_gel, 'GEL')}</span>).
			</p>

			{#if pendingAction.kind === 'invoice' && pendingAction.action === 'reject'}
				<div>
					<label class="block text-[11px] text-slate-400 mb-1" for="rs-reject-reason">Rejection Reason (required by RS.ge)</label>
					<input
						id="rs-reject-reason"
						type="text"
						bind:value={rejectReason}
						placeholder="e.g. Incorrect amount or duplicate invoice"
						class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white"
					/>
				</div>
			{/if}

			<div class="flex justify-end gap-2 pt-1">
				<button
					type="button"
					onclick={() => (pendingAction = null)}
					class="px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-300 cursor-pointer"
				>
					Cancel
				</button>
				<button
					type="button"
					disabled={executingAction}
					onclick={executeConfirmedAction}
					class="px-4 py-2 rounded-xl text-xs font-bold cursor-pointer disabled:opacity-50 {pendingAction.action === 'confirm'
						? 'bg-emerald-500 hover:bg-emerald-400 text-slate-950'
						: 'bg-rose-500 hover:bg-rose-400 text-white'}"
				>
					{executingAction ? 'Sending to RS.ge...' : `Yes, ${pendingAction.action === 'confirm' ? 'Confirm' : 'Reject'} on RS.ge`}
				</button>
			</div>
		</div>
	</div>
{/if}

<!-- Draft New RS.ge Tax Invoice Modal -->
{#if showDraftModal}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (showDraftModal = false)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<form
			onsubmit={handleCreateDraft}
			class="relative z-10 w-full max-w-md rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-3.5 shadow-2xl"
		>
			<div class="flex items-center justify-between">
				<h3 class="text-sm font-bold text-white">Draft RS.ge Tax Invoice (Saved, Unsent)</h3>
				<button type="button" onclick={() => (showDraftModal = false)} class="text-slate-400 hover:text-white cursor-pointer">
					<X class="w-4 h-4" />
				</button>
			</div>

			<div>
				<label class="block text-[11px] text-slate-400 mb-1" for="draft-tin">Buyer Georgian TIN</label>
				<div class="flex gap-2">
					<input
						id="draft-tin"
						type="text"
						required
						bind:value={draftBuyerTin}
						placeholder="e.g. 204554815"
						class="flex-1 px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num"
					/>
					<button
						type="button"
						onclick={lookupDraftBuyer}
						class="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-cyan-300 cursor-pointer"
					>
						Verify TIN
					</button>
				</div>
				{#if draftBuyerInfo?.found}
					<div class="mt-1 text-[11px] text-emerald-300">
						✓ {draftBuyerInfo.name} {draftBuyerInfo.is_vat_payer ? '(VAT Payer)' : '(Non-VAT)'}
					</div>
				{/if}
			</div>

			<div class="grid grid-cols-2 gap-3">
				<div>
					<label class="block text-[11px] text-slate-400 mb-1" for="draft-date">Operation Date</label>
					<input
						id="draft-date"
						type="date"
						required
						bind:value={draftDate}
						class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white"
					/>
				</div>
				<div>
					<label class="block text-[11px] text-slate-400 mb-1" for="draft-amt">Total Amount (GEL)</label>
					<input
						id="draft-amt"
						type="number"
						step="0.01"
						required
						bind:value={draftAmount}
						placeholder="3500.00"
						class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num"
					/>
				</div>
			</div>

			<div>
				<label class="block text-[11px] text-slate-400 mb-1" for="draft-goods">Service / Goods Description</label>
				<input
					id="draft-goods"
					type="text"
					required
					bind:value={draftGoods}
					class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white"
				/>
			</div>

			<div class="grid grid-cols-3 gap-2">
				<div>
					<label class="block text-[11px] text-slate-400 mb-1" for="draft-qty">Qty</label>
					<input id="draft-qty" type="number" step="0.01" bind:value={draftQty} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num" />
				</div>
				<div>
					<label class="block text-[11px] text-slate-400 mb-1" for="draft-unit">Unit</label>
					<input id="draft-unit" type="text" bind:value={draftUnit} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white" />
				</div>
				<div>
					<label class="block text-[11px] text-slate-400 mb-1" for="draft-vat">VAT Mode</label>
					<select id="draft-vat" bind:value={draftVatMode} class="w-full px-2 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white">
						<option value="non_taxable">Non-VAT</option>
						<option value="zero">0% Export</option>
						<option value="standard_18">18% VAT</option>
					</select>
				</div>
			</div>

			<div>
				<label class="block text-[11px] text-slate-400 mb-1" for="draft-note">Note (optional)</label>
				<input id="draft-note" type="text" bind:value={draftNote} placeholder="Invoice reference / project" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white" />
			</div>

			<div class="flex justify-end gap-2 pt-2">
				<button type="button" onclick={() => (showDraftModal = false)} class="px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-300 cursor-pointer">
					Cancel
				</button>
				<button
					type="submit"
					disabled={drafting}
					class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer disabled:opacity-50"
				>
					{drafting ? 'Saving Draft...' : 'Save Draft to RS.ge'}
				</button>
			</div>
		</form>
	</div>
{/if}
