<script lang="ts">
	import { untrack } from 'svelte';
	import { api, ApiError } from '$lib/api/client';
	import type {
		Account,
		ComplianceCalendarItem,
		ComplianceCalendarResponse,
		PaymentSplitResponse
	} from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		CalendarCheck2,
		CheckCircle2,
		AlertTriangle,
		Clock,
		Split,
		ArrowRightLeft,
		X
	} from 'lucide-svelte';

	let {
		year = new Date().getFullYear()
	}: {
		year?: number;
	} = $props();

	let calendar = $state<ComplianceCalendarResponse | null>(null);
	let accounts = $state<Account[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let toast = $state<string | null>(null);

	// Filing Archive edit modal
	let editingItem = $state<ComplianceCalendarItem | null>(null);
	let editStatus = $state<'upcoming' | 'filed' | 'not_applicable'>('filed');
	let editConfNo = $state('');
	let editTaxGel = $state('0.00');
	let editNotes = $state('');
	let savingFiling = $state(false);

	// #6: Owner's Safe Draw Payment Split Calculator
	let splitAmount = $state('5000');
	let splitCurrency = $state('USD');
	let splitResult = $state<PaymentSplitResponse | null>(null);
	let splitLoading = $state(false);
	let fromAccId = $state('');
	let toAccId = $state('');
	let transferBusy = $state(false);

	let lastLoadedYear: number | null = null;

	async function loadCalendar(y = year) {
		loading = true;
		error = null;
		try {
			const [calRes, accRes] = await Promise.all([
				api.getComplianceCalendar(y),
				api.listAccounts().catch(() => [])
			]);
			calendar = calRes;
			accounts = accRes.filter((a) => !a.is_archived);
			if (accounts.length >= 2 && !fromAccId) {
				fromAccId = accounts[0].id;
				toAccId = accounts[1].id;
			}
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load Georgian Tax Calendar';
		} finally {
			loading = false;
		}
	}

	async function runSplitPreview() {
		const num = Number.parseFloat(splitAmount);
		if (!num || num <= 0) return;
		splitLoading = true;
		try {
			splitResult = await api.previewPaymentSplit(num.toFixed(2), splitCurrency);
		} catch {
			splitResult = null;
		} finally {
			splitLoading = false;
		}
	}

	async function handleLogTaxTransfer() {
		if (!splitResult || !fromAccId || !toAccId) return;
		const taxBucket = splitResult.buckets.find((b) => b.key === 'tax_reserve');
		if (!taxBucket) return;
		transferBusy = true;
		error = null;
		try {
			await api.logTaxReserveTransfer({
				from_account_id: fromAccId,
				to_account_id: toAccId,
				amount: taxBucket.gel_amount,
				note: `RS.ge Tax Reserve (${taxBucket.pct}% of ${splitResult.input_amount} ${splitResult.currency})`
			});
			toast = `Logged ₾${taxBucket.gel_amount} internal transfer into your Tax Reserve account!`;
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Transfer failed';
		} finally {
			transferBusy = false;
		}
	}

	function openEdit(item: ComplianceCalendarItem) {
		editingItem = item;
		editStatus = item.status === 'upcoming' ? 'filed' : item.status;
		editConfNo = item.rs_confirmation_number || '';
		editTaxGel = item.tax_amount_gel;
		editNotes = item.notes || '';
	}

	async function handleSaveFiling(e: SubmitEvent) {
		e.preventDefault();
		if (!editingItem) return;
		savingFiling = true;
		error = null;
		try {
			await api.upsertComplianceFiling(editingItem.period_key, {
				filing_type: editingItem.filing_type,
				title: editingItem.title,
				due_date: editingItem.due_date,
				status: editStatus,
				rs_confirmation_number: editConfNo.trim() || null,
				tax_amount_gel: editTaxGel || '0.00',
				notes: editNotes.trim() || null
			});
			toast = `Saved filing status for "${editingItem.title}".`;
			editingItem = null;
			await loadCalendar(year);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not update filing record';
		} finally {
			savingFiling = false;
		}
	}

	$effect(() => {
		const y = year;
		if (y === lastLoadedYear) return;
		lastLoadedYear = y;
		untrack(() => {
			loadCalendar(y);
			runSplitPreview();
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

	<!-- #6: Client Payment Split & Tax-Reserve Autopilot ("Owner's Safe Draw") -->
	<div class="card-surface rounded-2xl p-5 border-emerald-500/25 space-y-4">
		<div class="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
			<div>
				<h2 class="text-sm font-bold text-white flex items-center gap-2">
					<Split class="w-4 h-4 text-emerald-400" /> Client Payment Split &amp; Owner's Safe Draw Autopilot
				</h2>
				<p class="text-[11px] text-slate-400 mt-0.5">
					Enter any incoming client payment to calculate exact RS.ge tax reserve, operating buffer, savings &amp; guilt-free personal draw (customize % in Tax Settings ⚙).
				</p>
			</div>

			<div class="flex items-center gap-2">
				<input
					type="number"
					step="100"
					bind:value={splitAmount}
					onchange={runSplitPreview}
					class="w-28 px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white font-mono-num"
				/>
				<select
					bind:value={splitCurrency}
					onchange={runSplitPreview}
					class="px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-white"
				>
					<option value="USD">USD</option>
					<option value="EUR">EUR</option>
					<option value="GEL">GEL</option>
					<option value="GBP">GBP</option>
				</select>
				<button
					type="button"
					disabled={splitLoading}
					onclick={runSplitPreview}
					class="px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer"
				>
					Split
				</button>
			</div>
		</div>

		{#if splitResult}
			<div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
				{#each splitResult.buckets as b}
					<div class="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 space-y-1">
						<div class="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-slate-400">
							<span>{b.label}</span>
							<span class="font-mono-num text-white">{b.pct}%</span>
						</div>
						<div class="text-base font-bold font-mono-num {b.key === 'personal_draw' ? 'text-emerald-400' : b.key === 'tax_reserve' ? 'text-amber-300' : 'text-cyan-300'}">
							{formatMoney(b.gel_amount, 'GEL')}
						</div>
						{#if splitResult.currency !== 'GEL'}
							<div class="text-[10px] font-mono-num text-slate-500">
								≈ {formatMoney(b.native_amount, splitResult.currency)}
							</div>
						{/if}
					</div>
				{/each}
			</div>

			{#if accounts.length >= 2}
				<div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-xs">
					<span class="text-slate-400">1-click log RS.ge Tax Reserve transfer:</span>
					<div class="flex flex-wrap items-center gap-2">
						<select bind:value={fromAccId} class="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-white">
							{#each accounts as acc}<option value={acc.id}>From: {acc.name}</option>{/each}
						</select>
						<select bind:value={toAccId} class="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-white">
							{#each accounts as acc}<option value={acc.id}>To: {acc.name}</option>{/each}
						</select>
						<button
							type="button"
							disabled={transferBusy || fromAccId === toAccId}
							onclick={handleLogTaxTransfer}
							class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/35 text-xs font-bold text-amber-200 cursor-pointer disabled:opacity-50"
						>
							<ArrowRightLeft class="w-3.5 h-3.5" /> {transferBusy ? 'Logging...' : 'Log Reserve Transfer'}
						</button>
					</div>
				</div>
			{/if}
		{/if}
	</div>

	<!-- #5: Georgian Tax Compliance Calendar & Filing Archive -->
	<div class="card-surface rounded-2xl overflow-hidden">
		<div class="px-5 py-4 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
			<div>
				<h3 class="text-sm font-bold text-white flex items-center gap-2">
					<CalendarCheck2 class="w-4 h-4 text-cyan-400" /> Georgian Tax Compliance Calendar &amp; Filing Archive ({year})
				</h3>
				<p class="text-[11px] text-slate-400 mt-0.5">
					Monthly 15th 1% IE &amp; VAT deadlines, March 31 Annual Income, and Nov 1/15 Property Tax — store RS.ge confirmation #s for audit proof.
				</p>
			</div>
			{#if calendar}
				<div class="flex items-center gap-2 text-xs font-mono-num">
					<span class="px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-300 font-bold">
						{calendar.filed_count}/{calendar.total_deadlines} Filed
					</span>
					{#if calendar.property_tax_40k_applies}
						<span class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[10px] font-sans font-bold">
							<AlertTriangle class="w-3 h-3" /> &gt;₾40k Income: Check Nov 1 Property Tax!
						</span>
					{/if}
				</div>
			{/if}
		</div>

		{#if loading && !calendar}
			<div class="py-12 text-center text-xs text-slate-400">Loading compliance deadlines...</div>
		{:else if calendar}
			<div class="divide-y divide-slate-800/70">
				{#each calendar.items as item}
					<div class="px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-slate-900/40">
						<div class="space-y-0.5 min-w-0">
							<div class="flex items-center gap-2 flex-wrap">
								<span class="text-xs font-bold text-white">{item.title}</span>
								{#if item.status === 'filed'}
									<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 text-[10px] font-bold">
										<CheckCircle2 class="w-3 h-3" /> Filed {item.rs_confirmation_number ? `· #${item.rs_confirmation_number}` : ''}
									</span>
								{:else if item.status === 'not_applicable'}
									<span class="px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 text-[10px]">N/A</span>
								{:else if item.is_overdue}
									<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-300 text-[10px] font-bold">
										<AlertTriangle class="w-3 h-3" /> Past Due
									</span>
								{:else}
									<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 text-[10px] font-bold">
										<Clock class="w-3 h-3" /> {item.days_until_due}d left
									</span>
								{/if}
							</div>
							<p class="text-[11px] text-slate-400">{item.guidance}</p>
						</div>

						<div class="flex items-center gap-3 shrink-0">
							<div class="text-right font-mono-num text-xs">
								<div class="text-white font-semibold">{item.due_date}</div>
								{#if Number(item.tax_amount_gel) > 0}
									<div class="text-[10px] text-amber-300">{formatMoney(item.tax_amount_gel, 'GEL')}</div>
								{/if}
							</div>
							<button
								type="button"
								onclick={() => openEdit(item)}
								class="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-slate-200 cursor-pointer"
							>
								{item.status === 'filed' ? 'Edit Proof' : 'Mark Filed'}
							</button>
						</div>
					</div>
				{/each}
			</div>
		{/if}
	</div>
</div>

<!-- Filing Confirmation Modal -->
{#if editingItem}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (editingItem = null)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<form onsubmit={handleSaveFiling} class="relative z-10 w-full max-w-md rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-3.5 shadow-2xl">
			<div class="flex items-center justify-between">
				<h3 class="text-sm font-bold text-white truncate pr-2">{editingItem.title}</h3>
				<button type="button" onclick={() => (editingItem = null)} class="text-slate-400 hover:text-white cursor-pointer"><X class="w-4 h-4" /></button>
			</div>

			<div class="grid grid-cols-2 gap-3 text-xs">
				<label class="space-y-1">
					<span class="text-slate-400">Filing Status</span>
					<select bind:value={editStatus} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white">
						<option value="filed">Filed on RS.ge</option>
						<option value="upcoming">Upcoming / Pending</option>
						<option value="not_applicable">Not Applicable</option>
					</select>
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">Tax Paid (GEL)</span>
					<input bind:value={editTaxGel} type="number" step="0.01" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
				</label>
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">RS.ge Declaration Confirmation #</span>
				<input bind:value={editConfNo} placeholder="e.g. RS-2026-11-882910" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
			</label>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Notes</span>
				<input bind:value={editNotes} placeholder="Paid via BOG treasury code 101001000" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
			</label>

			<div class="flex justify-end gap-2 pt-1">
				<button type="button" onclick={() => (editingItem = null)} class="px-3.5 py-2 rounded-xl bg-slate-900 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={savingFiling} class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer">
					{savingFiling ? 'Saving...' : 'Save Archive'}
				</button>
			</div>
		</form>
	</div>
{/if}
