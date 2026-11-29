<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type { PortfolioHoldingItem, PortfolioHoldingsOverview } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		Briefcase,
		Plus,
		RefreshCw,
		Trash2,
		TrendingUp,
		TrendingDown,
		Sparkles,
		X,
		Pencil
	} from 'lucide-svelte';

	let { privacyMode = false }: { privacyMode?: boolean } = $props();

	let overview = $state<PortfolioHoldingsOverview | null>(null);
	let loading = $state(true);
	let refreshing = $state(false);
	let error = $state<string | null>(null);

	// Modal state
	let showModal = $state(false);
	let editingItem = $state<PortfolioHoldingItem | null>(null);
	let symbol = $state('');
	let displayName = $state('');
	let assetType = $state('stock');
	let quantity = $state('');
	let avgCost = $state('');
	let currency = $state('USD');
	let notes = $state('');
	let saving = $state(false);

	const TYPE_COLORS: Record<string, string> = {
		stock: '#10b981',
		etf: '#22d3ee',
		crypto: '#f59e0b',
		commodity: '#eab308',
		forex: '#8b5cf6',
		bond: '#6366f1'
	};

	const QUICK_PRESETS = [
		{ sym: 'VOO', name: 'Vanguard S&P 500 ETF', type: 'etf' },
		{ sym: 'NVDA', name: 'NVIDIA Corp.', type: 'stock' },
		{ sym: 'AAPL', name: 'Apple Inc.', type: 'stock' },
		{ sym: 'BTC-USD', name: 'Bitcoin', type: 'crypto' },
		{ sym: 'GC=F', name: 'Gold (XAU)', type: 'commodity' }
	];

	function money(v: string | number, ccy?: string): string {
		if (privacyMode) return '••••';
		return formatMoney(v, ccy || overview?.base_currency || 'USD');
	}

	async function loadHoldings(forceRefresh = false) {
		if (forceRefresh) refreshing = true;
		else loading = true;
		error = null;
		try {
			overview = await api.listHoldings(forceRefresh);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load real portfolio holdings';
		} finally {
			loading = false;
			refreshing = false;
		}
	}

	function openCreate(preset?: { sym: string; name: string; type: string }) {
		editingItem = null;
		symbol = preset?.sym || '';
		displayName = preset?.name || '';
		assetType = preset?.type || 'stock';
		quantity = '';
		avgCost = '';
		currency = 'USD';
		notes = '';
		showModal = true;
	}

	function openEdit(item: PortfolioHoldingItem) {
		editingItem = item;
		symbol = item.symbol;
		displayName = item.display_name;
		assetType = item.asset_type;
		quantity = item.quantity;
		avgCost = item.avg_cost;
		currency = item.currency;
		notes = item.notes || '';
		showModal = true;
	}

	async function handleSave(e: SubmitEvent) {
		e.preventDefault();
		if (!symbol.trim() || !quantity || !avgCost) return;
		saving = true;
		error = null;
		try {
			if (editingItem) {
				await api.updateHolding(editingItem.id, {
					display_name: displayName.trim() || undefined,
					asset_type: assetType,
					quantity,
					avg_cost: avgCost,
					currency,
					notes: notes.trim() || null
				});
			} else {
				await api.addHolding({
					symbol: symbol.trim().toUpperCase(),
					display_name: displayName.trim() || undefined,
					asset_type: assetType,
					quantity,
					avg_cost: avgCost,
					currency,
					notes: notes.trim() || null
				});
			}
			showModal = false;
			await loadHoldings(false);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not save holding';
		} finally {
			saving = false;
		}
	}

	async function handleDelete(item: PortfolioHoldingItem) {
		try {
			await api.deleteHolding(item.id);
			await loadHoldings(false);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not remove holding';
		}
	}

	function askLunaReview() {
		const syms = (overview?.holdings || []).map((h) => h.symbol).slice(0, 6).join(', ');
		const q = syms
			? `Review my real investment portfolio (${syms}) with total market value ${overview?.total_market_value} ${overview?.base_currency} and unrealized P&L ${overview?.total_unrealized_pnl}. Check concentration risk and suggest rebalancing ideas.`
			: 'How should I structure a diversified beginner ETF & cash portfolio based on my current financial health?';
		goto(`/advisor?q=${encodeURIComponent(q)}`);
	}

	onMount(() => {
		loadHoldings(false);
	});
</script>

<div class="space-y-5">
	<div class="flex flex-wrap items-center justify-between gap-3">
		<div>
			<h2 class="text-base font-bold text-white flex items-center gap-2">
				<Briefcase class="w-4 h-4 text-emerald-400" />
				Real Portfolio & Investments Tracker
			</h2>
			<p class="text-xs text-slate-400 mt-0.5">
				Track your real stocks, ETFs, crypto & gold — auto-priced via Yahoo Finance + NBG FX and synced to Newsroom & Markets
			</p>
		</div>

		<div class="flex items-center gap-2">
			<button
				type="button"
				onclick={askLunaReview}
				class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-emerald-300 cursor-pointer"
			>
				<Sparkles class="w-3.5 h-3.5" />
				Luna Portfolio Audit
			</button>
			<button
				type="button"
				onclick={() => loadHoldings(true)}
				class="p-2 rounded-xl bg-slate-900 border border-slate-800 text-slate-400 hover:text-white cursor-pointer"
				title="Refresh live prices"
			>
				<RefreshCw class="w-4 h-4 {refreshing ? 'animate-spin' : ''}" />
			</button>
			<button
				type="button"
				onclick={() => openCreate()}
				class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold transition cursor-pointer"
			>
				<Plus class="w-3.5 h-3.5" />
				Add Holding
			</button>
		</div>
	</div>

	{#if error}
		<div class="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	{#if loading && !overview}
		<div class="py-12 text-center text-xs text-slate-400">Pricing live holdings...</div>
	{:else if overview}
		{@const totalPnl = Number.parseFloat(overview.total_unrealized_pnl) || 0}
		{@const dayPnl = Number.parseFloat(overview.total_day_pnl) || 0}

		<!-- KPI Cards -->
		<div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
			<div class="rounded-2xl bg-slate-900/80 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Portfolio Value</div>
				<div class="text-xl font-bold text-white font-mono-num mt-1">
					{money(overview.total_market_value)}
				</div>
				<div class="text-[11px] text-slate-400 mt-0.5">{overview.holdings_count} positions</div>
			</div>

			<div class="rounded-2xl bg-slate-900/80 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Total Cost Basis</div>
				<div class="text-xl font-bold text-slate-200 font-mono-num mt-1">
					{money(overview.total_cost_basis)}
				</div>
				<div class="text-[11px] text-slate-500 mt-0.5">Converted to {overview.base_currency}</div>
			</div>

			<div class="rounded-2xl bg-slate-900/80 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Unrealized P&L</div>
				<div class="text-xl font-bold font-mono-num mt-1 {totalPnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}">
					{totalPnl >= 0 ? '+' : ''}{money(overview.total_unrealized_pnl)}
				</div>
				<div class="text-[11px] font-mono-num mt-0.5 {totalPnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}">
					{overview.total_unrealized_pnl_pct >= 0 ? '+' : ''}{overview.total_unrealized_pnl_pct}% all-time
				</div>
			</div>

			<div class="rounded-2xl bg-slate-900/80 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Today's P&L</div>
				<div class="text-xl font-bold font-mono-num mt-1 {dayPnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}">
					{dayPnl >= 0 ? '+' : ''}{money(overview.total_day_pnl)}
				</div>
				<div class="text-[11px] text-slate-400 mt-0.5">Live Yahoo Finance</div>
			</div>
		</div>

		<!-- Asset Allocation Bar -->
		{#if overview.allocation.length > 0}
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-4 space-y-3">
				<div class="flex items-center justify-between text-xs">
					<span class="font-semibold text-white">Asset Allocation</span>
					<span class="text-slate-400">Live weight by asset class</span>
				</div>
				<div class="h-3 rounded-full bg-slate-800 overflow-hidden flex">
					{#each overview.allocation as seg}
						<div
							style="width: {Math.max(2, seg.weight_pct)}%; background-color: {TYPE_COLORS[seg.asset_type] || '#64748b'}"
							title="{seg.asset_type.toUpperCase()}: {seg.weight_pct}%"
						></div>
					{/each}
				</div>
				<div class="flex flex-wrap gap-3 text-xs">
					{#each overview.allocation as seg}
						<div class="inline-flex items-center gap-1.5">
							<span class="w-2.5 h-2.5 rounded-full" style="background-color: {TYPE_COLORS[seg.asset_type] || '#64748b'}"></span>
							<span class="capitalize text-slate-300 font-medium">{seg.asset_type}</span>
							<span class="text-slate-400 font-mono-num">{seg.weight_pct}% ({money(seg.market_value_base)})</span>
						</div>
					{/each}
				</div>
			</div>
		{/if}

		<!-- Holdings Table or Empty State -->
		{#if overview.holdings.length === 0}
			<div class="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-8 text-center space-y-4">
				<div class="w-11 h-11 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center mx-auto text-emerald-400">
					<Briefcase class="w-5 h-5" />
				</div>
				<div>
					<h3 class="text-sm font-bold text-white">Log Your First Real Holding</h3>
					<p class="text-xs text-slate-400 mt-1 max-w-md mx-auto">
						Add your stocks, ETFs, Bitcoin, or Gold lots. Prices update automatically, Newsroom's <strong>For You</strong> tab follows your holdings, and Markets flags tickers you own.
					</p>
				</div>
				<div class="flex flex-wrap justify-center gap-2">
					{#each QUICK_PRESETS as p}
						<button
							type="button"
							onclick={() => openCreate(p)}
							class="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 cursor-pointer"
						>
							+ {p.sym}
						</button>
					{/each}
				</div>
			</div>
		{:else}
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 overflow-x-auto">
				<table class="w-full text-left border-collapse">
					<thead>
						<tr class="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
							<th class="py-3 px-4">Asset</th>
							<th class="py-3 px-3 text-right">Qty</th>
							<th class="py-3 px-3 text-right">Avg Cost</th>
							<th class="py-3 px-3 text-right">Live Price</th>
							<th class="py-3 px-3 text-right">Value ({overview.base_currency})</th>
							<th class="py-3 px-3 text-right">Unrealized P&L</th>
							<th class="py-3 px-3 text-right">Weight</th>
							<th class="py-3 px-4 text-right">Actions</th>
						</tr>
					</thead>
					<tbody class="divide-y divide-slate-800/70 text-xs">
						{#each overview.holdings as h (h.id)}
							{@const pnl = Number.parseFloat(h.unrealized_pnl_base) || 0}
							<tr class="hover:bg-slate-800/40 transition">
								<td class="py-3 px-4">
									<div class="font-bold text-white flex items-center gap-2">
										<span>{h.symbol}</span>
										<span class="text-[10px] uppercase px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-medium">
											{h.asset_type}
										</span>
									</div>
									<div class="text-[11px] text-slate-400 truncate max-w-[180px]">{h.display_name}</div>
								</td>
								<td class="py-3 px-3 text-right font-mono-num text-slate-200">{h.quantity}</td>
								<td class="py-3 px-3 text-right font-mono-num text-slate-400">
									{money(h.avg_cost, h.currency)}
								</td>
								<td class="py-3 px-3 text-right font-mono-num">
									<div class="text-white font-semibold">{money(h.live_price, h.currency)}</div>
									<div class="text-[10px] inline-flex items-center gap-0.5 {h.day_change_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}">
										{#if h.day_change_pct >= 0}
											<TrendingUp class="w-2.5 h-2.5" />
										{:else}
											<TrendingDown class="w-2.5 h-2.5" />
										{/if}
										{h.day_change_pct >= 0 ? '+' : ''}{h.day_change_pct}%
									</div>
								</td>
								<td class="py-3 px-3 text-right font-mono-num font-bold text-white">
									{money(h.market_value_base)}
								</td>
								<td class="py-3 px-3 text-right font-mono-num">
									<div class="font-semibold {pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}">
										{pnl >= 0 ? '+' : ''}{money(h.unrealized_pnl_base)}
									</div>
									<div class="text-[10px] {pnl >= 0 ? 'text-emerald-300' : 'text-rose-300'}">
										{h.unrealized_pnl_pct >= 0 ? '+' : ''}{h.unrealized_pnl_pct}%
									</div>
								</td>
								<td class="py-3 px-3 text-right font-mono-num text-slate-300">{h.weight_pct}%</td>
								<td class="py-3 px-4 text-right">
									<div class="inline-flex items-center gap-1">
										<button
											type="button"
											onclick={() => openEdit(h)}
											class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
											title="Edit holding"
										>
											<Pencil class="w-3.5 h-3.5" />
										</button>
										<button
											type="button"
											onclick={() => handleDelete(h)}
											class="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer"
											title="Delete holding"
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
	{/if}
</div>

{#if showModal}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button
			type="button"
			onclick={() => (showModal = false)}
			class="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
			aria-label="Close modal"
		></button>
		<form
			onsubmit={handleSave}
			class="relative z-10 w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4 shadow-2xl"
		>
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">
					{editingItem ? `Edit ${editingItem.symbol}` : 'Add Real Portfolio Holding'}
				</h3>
				<button
					type="button"
					onclick={() => (showModal = false)}
					class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
				>
					<X class="w-4 h-4" />
				</button>
			</div>

			<div class="grid grid-cols-2 gap-3">
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Ticker Symbol</span>
					<input
						bind:value={symbol}
						disabled={Boolean(editingItem)}
						required
						placeholder="NVDA, VOO, BTC-USD"
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white uppercase focus:border-emerald-500 outline-none disabled:opacity-60"
					/>
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Asset Class</span>
					<select
						bind:value={assetType}
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white focus:border-emerald-500 outline-none"
					>
						<option value="stock">Stock</option>
						<option value="etf">ETF</option>
						<option value="crypto">Crypto</option>
						<option value="commodity">Commodity / Gold</option>
						<option value="bond">Bond</option>
					</select>
				</label>
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Display Name (optional)</span>
				<input
					bind:value={displayName}
					placeholder="e.g. Vanguard S&P 500 ETF"
					class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white focus:border-emerald-500 outline-none"
				/>
			</label>

			<div class="grid grid-cols-3 gap-3">
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Quantity</span>
					<input
						bind:value={quantity}
						type="number"
						step="any"
						min="0.000001"
						required
						placeholder="10"
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num focus:border-emerald-500 outline-none"
					/>
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Avg Cost</span>
					<input
						bind:value={avgCost}
						type="number"
						step="any"
						min="0.0001"
						required
						placeholder="120.50"
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num focus:border-emerald-500 outline-none"
					/>
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Currency</span>
					<select
						bind:value={currency}
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white focus:border-emerald-500 outline-none"
					>
						<option value="USD">USD</option>
						<option value="EUR">EUR</option>
						<option value="GBP">GBP</option>
						<option value="GEL">GEL</option>
					</select>
				</label>
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Broker / Notes (optional)</span>
				<input
					bind:value={notes}
					placeholder="e.g. IBKR long-term core"
					class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white focus:border-emerald-500 outline-none"
				/>
			</label>

			<div class="flex justify-end gap-2 pt-2">
				<button
					type="button"
					onclick={() => (showModal = false)}
					class="px-4 py-2 rounded-xl bg-slate-800 text-xs font-semibold text-slate-300 hover:text-white cursor-pointer"
				>
					Cancel
				</button>
				<button
					type="submit"
					disabled={saving}
					class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold disabled:opacity-50 cursor-pointer"
				>
					{saving ? 'Saving...' : editingItem ? 'Save Changes' : 'Add Holding'}
				</button>
			</div>
		</form>
	</div>
{/if}
