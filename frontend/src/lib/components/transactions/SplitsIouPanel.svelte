<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api/client';
	import type { Account, SplitExpenseItem, SplitsOverviewResponse } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		Users,
		Plus,
		CheckCircle2,
		Trash2,
		X,
		ArrowDownLeft,
		ArrowUpRight,
		HandCoins
	} from 'lucide-svelte';

	let {
		accounts = [],
		privacyMode = false,
		onSettled
	}: {
		accounts?: Account[];
		privacyMode?: boolean;
		onSettled?: () => void;
	} = $props();

	let overview = $state<SplitsOverviewResponse | null>(null);
	let loading = $state(true);
	let statusFilter = $state<'all' | 'open' | 'settled'>('open');
	let error = $state<string | null>(null);
	let toast = $state<string | null>(null);

	// New split modal
	let showCreate = $state(false);
	let title = $state('');
	let totalAmount = $state('');
	let currency = $state('GEL');
	let direction = $state<'owed_to_me' | 'i_owe'>('owed_to_me');
	let includeSelf = $state(true);
	let splitMode = $state<'equal' | 'custom'>('equal');
	let participants = $state<Array<{ counterparty: string; share_amount: string }>>([
		{ counterparty: '', share_amount: '' }
	]);
	let notes = $state('');
	let saving = $state(false);

	// Settle modal
	let settlingItem = $state<SplitExpenseItem | null>(null);
	let settleAmount = $state('');
	let settleAccountId = $state('');
	let settling = $state(false);

	function money(val: string | number, ccy?: string): string {
		if (privacyMode) return '••••';
		return formatMoney(val, ccy || overview?.base_currency || 'GEL');
	}

	async function loadSplits() {
		loading = true;
		error = null;
		try {
			overview = await api.listSplits(statusFilter);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load splits & IOUs';
		} finally {
			loading = false;
		}
	}

	function addParticipantRow() {
		participants = [...participants, { counterparty: '', share_amount: '' }];
	}

	function removeParticipantRow(idx: number) {
		if (participants.length <= 1) return;
		participants = participants.filter((_, i) => i !== idx);
	}

	async function handleCreate(e: SubmitEvent) {
		e.preventDefault();
		const valid = participants.filter((p) => p.counterparty.trim());
		if (!title.trim() || !totalAmount || valid.length === 0) return;
		saving = true;
		error = null;
		try {
			await api.createSplit({
				title: title.trim(),
				total_amount: totalAmount,
				currency,
				direction,
				include_self_in_equal_split: includeSelf,
				participants: valid.map((p) => ({
					counterparty: p.counterparty.trim(),
					share_amount: splitMode === 'custom' && p.share_amount ? p.share_amount : null
				})),
				notes: notes.trim() || null
			});
			showCreate = false;
			title = '';
			totalAmount = '';
			participants = [{ counterparty: '', share_amount: '' }];
			notes = '';
			toast = 'Split / IOU added!';
			await loadSplits();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not create split';
		} finally {
			saving = false;
		}
	}

	function openSettle(item: SplitExpenseItem) {
		settlingItem = item;
		settleAmount = item.remaining_amount;
		const matchingAcc =
			accounts.find((a) => !a.is_archived && a.currency.toUpperCase() === item.currency.toUpperCase()) ||
			accounts.find((a) => !a.is_archived);
		settleAccountId = matchingAcc?.id || '';
	}

	async function confirmSettle(e: SubmitEvent) {
		e.preventDefault();
		if (!settlingItem) return;
		settling = true;
		error = null;
		try {
			await api.settleSplit(settlingItem.id, {
				amount: settleAmount || null,
				record_reimbursement_account_id: settleAccountId || null
			});
			toast = `Recorded settlement with ${settlingItem.counterparty}!`;
			settlingItem = null;
			await loadSplits();
			onSettled?.();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Settlement failed';
		} finally {
			settling = false;
		}
	}

	async function handleDelete(item: SplitExpenseItem) {
		try {
			await api.deleteSplit(item.id);
			await loadSplits();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Delete failed';
		}
	}

	onMount(() => {
		loadSplits();
	});
</script>

<div class="space-y-5">
	<div class="flex flex-wrap items-center justify-between gap-3">
		<div>
			<h2 class="text-base font-bold text-white flex items-center gap-2">
				<Users class="w-4 h-4 text-emerald-400" />
				Split Bills & "Who Owes Me?" IOU Tracker
			</h2>
			<p class="text-xs text-slate-400 mt-0.5">
				Split dinners, rent, or trips equally or by custom shares — settle up and log reimbursements into your ledger
			</p>
		</div>

		<button
			type="button"
			onclick={() => (showCreate = true)}
			class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer"
		>
			<Plus class="w-4 h-4" />
			New Split / IOU
		</button>
	</div>

	{#if toast}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between">
			<span>{toast}</span>
			<button type="button" onclick={() => (toast = null)} class="text-slate-400 hover:text-white cursor-pointer">✕</button>
		</div>
	{/if}
	{#if error}
		<div class="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	{#if overview}
		{@const netBal = Number.parseFloat(overview.net_balance) || 0}
		<!-- Summary KPIs -->
		<div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
			<div class="rounded-2xl bg-slate-900/80 border border-emerald-500/25 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
					<ArrowDownLeft class="w-3.5 h-3.5 text-emerald-400" /> Friends Owe You
				</div>
				<div class="text-xl font-bold text-emerald-400 font-mono-num mt-1">
					+{money(overview.total_owed_to_me)}
				</div>
			</div>
			<div class="rounded-2xl bg-slate-900/80 border border-rose-500/25 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
					<ArrowUpRight class="w-3.5 h-3.5 text-rose-400" /> You Owe Others
				</div>
				<div class="text-xl font-bold text-rose-400 font-mono-num mt-1">
					-{money(overview.total_i_owe)}
				</div>
			</div>
			<div class="rounded-2xl bg-slate-900/80 border border-slate-800 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Net IOU Position</div>
				<div class="text-xl font-bold font-mono-num mt-1 {netBal >= 0 ? 'text-cyan-300' : 'text-amber-300'}">
					{netBal >= 0 ? '+' : ''}{money(overview.net_balance)}
				</div>
			</div>
		</div>

		<!-- Per-Person Balances Strip -->
		{#if overview.by_person.length > 0}
			<div class="rounded-2xl bg-slate-900/60 border border-slate-800/80 p-4 space-y-2.5">
				<div class="text-xs font-semibold text-white">Net Balance By Person</div>
				<div class="flex flex-wrap gap-2">
					{#each overview.by_person as p}
						<div class="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 flex items-center gap-2.5 text-xs">
							<span class="font-semibold text-white">{p.counterparty}</span>
							<span class="font-mono-num font-bold {p.direction === 'owes_you' ? 'text-emerald-400' : 'text-rose-400'}">
								{p.direction === 'owes_you' ? 'owes you ' : 'you owe '}
								{money(Math.abs(Number.parseFloat(p.net_base)))}
							</span>
						</div>
					{/each}
				</div>
			</div>
		{/if}
	{/if}

	<!-- Filter Pills -->
	<div class="inline-flex p-1 rounded-xl bg-slate-900 border border-slate-800 text-xs">
		{#each [['open', 'Open'], ['settled', 'Settled'], ['all', 'All']] as [val, lbl]}
			<button
				type="button"
				onclick={() => {
					statusFilter = val as 'all' | 'open' | 'settled';
					loadSplits();
				}}
				class="px-3 py-1.5 rounded-lg font-semibold transition cursor-pointer {statusFilter === val
					? 'bg-emerald-500/20 text-emerald-300'
					: 'text-slate-400 hover:text-white'}"
			>
				{lbl}
			</button>
		{/each}
	</div>

	{#if loading}
		<div class="py-10 text-center text-xs text-slate-400">Loading splits...</div>
	{:else if !overview || overview.items.length === 0}
		<div class="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center space-y-2">
			<HandCoins class="w-7 h-7 text-slate-500 mx-auto" />
			<div class="text-sm font-semibold text-slate-200">No {statusFilter === 'all' ? '' : statusFilter} splits right now</div>
			<p class="text-xs text-slate-400 max-w-sm mx-auto">
				Click <strong>New Split / IOU</strong> above or open any transaction in your Ledger to split a group bill in 2 clicks.
			</p>
		</div>
	{:else}
		<div class="space-y-2.5">
			{#each overview.items as item (item.id)}
				<div class="rounded-2xl bg-slate-900/80 border border-slate-800/90 p-4 flex flex-wrap items-center justify-between gap-3">
					<div class="min-w-0 space-y-1">
						<div class="flex items-center gap-2 flex-wrap">
							<span class="text-sm font-bold text-white">{item.counterparty}</span>
							<span class="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full {item.direction === 'owed_to_me'
								? 'bg-emerald-500/15 text-emerald-300'
								: 'bg-rose-500/15 text-rose-300'}">
								{item.direction === 'owed_to_me' ? 'Owes You' : 'You Owe'}
							</span>
							<span class="text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full {item.status === 'settled'
								? 'bg-slate-800 text-slate-400'
								: item.status === 'partial'
									? 'bg-amber-500/15 text-amber-300'
									: 'bg-cyan-500/15 text-cyan-300'}">
								{item.status}
							</span>
						</div>
						<div class="text-xs text-slate-300">
							{item.title} · <span class="text-slate-500">{item.occurred_at}</span>
						</div>
						<div class="text-[11px] text-slate-400 font-mono-num">
							Share: {money(item.share_amount, item.currency)} of {money(item.total_amount, item.currency)} total
							{#if Number.parseFloat(item.settled_amount) > 0}
								· Settled {money(item.settled_amount, item.currency)}
							{/if}
						</div>
					</div>

					<div class="flex items-center gap-2">
						<div class="text-right mr-2">
							<div class="text-[10px] text-slate-500 uppercase">Remaining</div>
							<div class="text-sm font-bold font-mono-num {item.status === 'settled' ? 'text-slate-500 line-through' : item.direction === 'owed_to_me' ? 'text-emerald-400' : 'text-rose-400'}">
								{money(item.remaining_amount, item.currency)}
							</div>
						</div>
						{#if item.status !== 'settled'}
							<button
								type="button"
								onclick={() => openSettle(item)}
								class="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-xs font-semibold text-emerald-300 cursor-pointer"
							>
								<CheckCircle2 class="w-3.5 h-3.5" /> Settle
							</button>
						{/if}
						<button
							type="button"
							onclick={() => handleDelete(item)}
							class="p-2 rounded-xl text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer"
							title="Delete split"
						>
							<Trash2 class="w-3.5 h-3.5" />
						</button>
					</div>
				</div>
			{/each}
		</div>
	{/if}
</div>

<!-- Create Split / IOU Modal -->
{#if showCreate}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (showCreate = false)} class="fixed inset-0 bg-slate-950/80 backdrop-blur-xs" aria-label="Close"></button>
		<form onsubmit={handleCreate} class="relative z-10 w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4 shadow-2xl max-h-[88vh] overflow-y-auto">
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">New Split Bill / IOU</h3>
				<button type="button" onclick={() => (showCreate = false)} class="p-1 text-slate-400 hover:text-white cursor-pointer"><X class="w-4 h-4" /></button>
			</div>

			<div class="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-slate-950 border border-slate-800 text-xs">
				<button type="button" onclick={() => (direction = 'owed_to_me')} class="py-1.5 rounded-lg font-semibold cursor-pointer {direction === 'owed_to_me' ? 'bg-emerald-500/20 text-emerald-300' : 'text-slate-400'}">
					They Owe Me
				</button>
				<button type="button" onclick={() => (direction = 'i_owe')} class="py-1.5 rounded-lg font-semibold cursor-pointer {direction === 'i_owe' ? 'bg-rose-500/20 text-rose-300' : 'text-slate-400'}">
					I Owe Them
				</button>
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Description / Bill</span>
				<input bind:value={title} required placeholder="e.g. Dinner at Shavi Lomi" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
			</label>

			<div class="grid grid-cols-3 gap-2">
				<label class="col-span-2 space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Total Bill Amount</span>
					<input bind:value={totalAmount} type="number" step="0.01" min="0.01" required placeholder="240.00" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Currency</span>
					<select bind:value={currency} class="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none">
						<option value="GEL">GEL</option>
						<option value="USD">USD</option>
						<option value="EUR">EUR</option>
					</select>
				</label>
			</div>

			<div class="flex items-center justify-between text-xs">
				<div class="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
					<button type="button" onclick={() => (splitMode = 'equal')} class="px-2.5 py-1 rounded font-medium cursor-pointer {splitMode === 'equal' ? 'bg-slate-800 text-white' : 'text-slate-400'}">Equal</button>
					<button type="button" onclick={() => (splitMode = 'custom')} class="px-2.5 py-1 rounded font-medium cursor-pointer {splitMode === 'custom' ? 'bg-slate-800 text-white' : 'text-slate-400'}">Custom</button>
				</div>
				{#if splitMode === 'equal'}
					<label class="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
						<input type="checkbox" bind:checked={includeSelf} class="rounded" />
						Include my share
					</label>
				{/if}
			</div>

			<div class="space-y-2">
				<div class="flex items-center justify-between text-xs">
					<span class="text-slate-400 font-medium">People</span>
					<button type="button" onclick={addParticipantRow} class="text-emerald-400 hover:text-emerald-300 font-semibold cursor-pointer">+ Add Person</button>
				</div>
				{#each participants as p, idx}
					<div class="flex items-center gap-2">
						<input bind:value={p.counterparty} required placeholder="Name (e.g. Giorgi)" class="flex-1 px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white outline-none" />
						{#if splitMode === 'custom'}
							<input bind:value={p.share_amount} type="number" step="0.01" min="0.01" required placeholder="Share" class="w-24 px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white font-mono-num outline-none" />
						{/if}
						{#if participants.length > 1}
							<button type="button" onclick={() => removeParticipantRow(idx)} class="p-1.5 text-slate-500 hover:text-rose-400 cursor-pointer"><X class="w-3.5 h-3.5" /></button>
						{/if}
					</div>
				{/each}
			</div>

			<div class="flex justify-end gap-2 pt-2">
				<button type="button" onclick={() => (showCreate = false)} class="px-4 py-2 rounded-xl bg-slate-800 text-xs font-semibold text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={saving} class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer">
					{saving ? 'Saving...' : 'Save Split'}
				</button>
			</div>
		</form>
	</div>
{/if}

<!-- Settle Modal -->
{#if settlingItem}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (settlingItem = null)} class="fixed inset-0 bg-slate-950/80 backdrop-blur-xs" aria-label="Close"></button>
		<form onsubmit={confirmSettle} class="relative z-10 w-full max-w-sm rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4 shadow-2xl">
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">Settle with {settlingItem.counterparty}</h3>
				<button type="button" onclick={() => (settlingItem = null)} class="p-1 text-slate-400 hover:text-white cursor-pointer"><X class="w-4 h-4" /></button>
			</div>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Settlement Amount ({settlingItem.currency})</span>
				<input bind:value={settleAmount} type="number" step="0.01" min="0.01" max={settlingItem.remaining_amount} required class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none" />
			</label>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Also record in Ledger Account (optional)</span>
				<select bind:value={settleAccountId} class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none">
					<option value="">Mark settled only (no ledger entry)</option>
					{#each accounts.filter((a) => !a.is_archived) as acc}
						<option value={acc.id}>{acc.name} ({acc.currency})</option>
					{/each}
				</select>
			</label>
			<div class="flex justify-end gap-2 pt-2">
				<button type="button" onclick={() => (settlingItem = null)} class="px-4 py-2 rounded-xl bg-slate-800 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={settling} class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer">
					{settling ? 'Settling...' : 'Confirm Settlement'}
				</button>
			</div>
		</form>
	</div>
{/if}
