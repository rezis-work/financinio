<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '$lib/api/client';
	import { auth } from '$lib/stores/auth.svelte';
	import { currencyStore } from '$lib/stores/currency.svelte';
	import type { Account, RsGeTinLookupResult, Transaction, VaultDocument } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		Search,
		X,
		ArrowRight,
		Sparkles,
		Calculator,
		PlusCircle,
		LayoutDashboard,
		Wallet,
		ArrowLeftRight,
		PieChart,
		Repeat,
		Target,
		TrendingUp,
		Newspaper,
		UploadCloud,
		Settings,
		Landmark,
		BarChart3,
		Copy,
		Check,
		FileText,
		Building2
	} from 'lucide-svelte';

	let {
		open = $bindable(false)
	}: {
		open?: boolean;
	} = $props();

	let query = $state('');
	let inputEl = $state<HTMLInputElement | null>(null);
	let searching = $state(false);
	let matchedTxs = $state<Transaction[]>([]);
	let matchedAccounts = $state<Account[]>([]);
	let matchedDocs = $state<VaultDocument[]>([]);
	let allAccounts = $state<Account[]>([]);
	let loggingQuick = $state(false);
	let quickResultMsg = $state<string | null>(null);
	let copiedFx = $state(false);
	let tinLookupResult = $state<RsGeTinLookupResult | null>(null);
	let tinLookupLoading = $state(false);
	let tinLookupError = $state<string | null>(null);
	let accountsFetched = false;
	let debounceTimer: ReturnType<typeof setTimeout> | null = null;

	const NAV_PAGES = [
		{ href: '/', label: 'Dashboard', keywords: 'home overview kpi cfo', icon: LayoutDashboard },
		{ href: '/advisor', label: 'Luna AI Advisor', keywords: 'chat ai assistant ask', icon: Sparkles },
		{ href: '/analytics', label: 'Analytics & CFO Report', keywords: 'heatmap merchants pdf scorecard', icon: BarChart3 },
		{ href: '/tax', label: 'Tax & 1% IE Autopilot', keywords: 'rs.ge georgia freelancer 1% tax invoice', icon: Landmark },
		{ href: '/loans', label: 'Bank Loans & Mortgage Studio', keywords: 'loan mortgage bank bog tbc apr nbg pti refinance calculator', icon: Building2 },
		{ href: '/accounts', label: 'Accounts & FX', keywords: 'bank bog tbc balance currency', icon: Wallet },
		{ href: '/transactions', label: 'Transactions & Splits', keywords: 'ledger spending iou split bills', icon: ArrowLeftRight },
		{ href: '/budgets', label: 'Budgets', keywords: 'limits monthly pacing', icon: PieChart },
		{ href: '/recurring', label: 'Recurring & 30d Forecast', keywords: 'bills subscriptions calendar runway', icon: Repeat },
		{ href: '/wealth', label: 'Wealth, Portfolio & Goals', keywords: 'net worth stocks etf crypto holdings fire', icon: Target },
		{ href: '/markets', label: 'Markets & AI Trader Bot', keywords: 'stocks forex nbg paper trade rsi', icon: TrendingUp },
		{ href: '/news', label: 'Global Finance News', keywords: 'headlines rss macro market pulse', icon: Newspaper },
		{ href: '/imports', label: 'AI Imports & Receipt Vault', keywords: 'bog pdf csv receipt warranty vault', icon: UploadCloud },
		{ href: '/settings', label: 'Settings & Alerts', keywords: 'email resend digests preferences', icon: Settings }
	];

	function handleGlobalKeydown(e: KeyboardEvent) {
		if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
			e.preventDefault();
			open = !open;
		} else if (e.key === 'Escape' && open) {
			open = false;
		}
	}

	$effect(() => {
		if (open) {
			query = '';
			quickResultMsg = null;
			matchedTxs = [];
			matchedDocs = [];
			tinLookupResult = null;
			tinLookupError = null;
			currencyStore.loadRates(auth.user?.base_currency || 'GEL');
			if (!accountsFetched) {
				accountsFetched = true;
				api.listAccounts().then((a) => (allAccounts = a)).catch(() => {});
			}
			setTimeout(() => inputEl?.focus(), 30);
		}
	});

	// 1. Live FX math detector: e.g. "500 usd to gel" or "120 eur in usd"
	let fxCalc = $derived.by(() => {
		const m = query
			.trim()
			.match(/^(\d+(?:[.,]\d+)?)\s*(usd|gel|eur|gbp|chf|try|aed|jpy|cad|aud)\s*(?:to|in|->|=)\s*(usd|gel|eur|gbp|chf|try|aed|jpy|cad|aud)$/i);
		if (!m || !currencyStore.ratesTable) return null;
		const amt = Number.parseFloat(m[1].replace(',', '.'));
		const from = m[2].toUpperCase();
		const to = m[3].toUpperCase();
		if (Number.isNaN(amt) || amt <= 0) return null;
		const converted = currencyStore.convert(amt, from, to);
		const unitRate = currencyStore.convert(1, from, to);
		return { amt, from, to, converted, unitRate };
	});

	// 2. Quick 1-line expense/income logger: e.g. "+18 gel entree coffee" or "-45 usd wolt"
	let quickLogParsed = $derived.by(() => {
		const m = query
			.trim()
			.match(/^([+-])\s*(\d+(?:[.,]\d{1,2})?)\s*(gel|usd|eur|gbp)?\s+(.{2,})$/i);
		if (!m) return null;
		const sign = m[1];
		const amount = Number.parseFloat(m[2].replace(',', '.'));
		if (Number.isNaN(amount) || amount <= 0) return null;
		const currency = (m[3] || auth.user?.base_currency || 'GEL').toUpperCase();
		const merchant = m[4].trim();
		// Note: "+18 gel entree" is natural shorthand for adding an expense unless words like salary/income/received appear
		const isInflow =
			sign === '+' &&
			/\b(salary|income|paid|client|refund|bonus|deposit|freelance)\b/i.test(merchant);
		return {
			amount: amount.toFixed(2),
			currency,
			merchant,
			direction: (isInflow ? 'inflow' : 'outflow') as 'inflow' | 'outflow'
		};
	});

	// 3. Georgian TIN lookup detector: e.g. "204554815" or "tin 204554815"
	let detectedTin = $derived.by(() => {
		const m = query.trim().match(/^(?:tin\s*[:#]?\s*)?(\d{9,11})$/i);
		return m ? m[1] : null;
	});

	let filteredPages = $derived.by(() => {
		const q = query.trim().toLowerCase();
		if (!q) return NAV_PAGES.slice(0, 8);
		return NAV_PAGES.filter(
			(p) => p.label.toLowerCase().includes(q) || p.keywords.includes(q)
		).slice(0, 6);
	});

	function scheduleLiveSearch() {
		if (debounceTimer) clearTimeout(debounceTimer);
		const q = query.trim();
		quickResultMsg = null;
		tinLookupResult = null;
		tinLookupError = null;
		if (detectedTin) {
			matchedTxs = [];
			matchedAccounts = [];
			matchedDocs = [];
			const tinToFetch = detectedTin;
			debounceTimer = setTimeout(async () => {
				tinLookupLoading = true;
				try {
					tinLookupResult = await api.lookupRsTin(tinToFetch);
				} catch {
					tinLookupError = 'Connect RS.ge in Tax → RS.ge Live Portal to enable live TIN lookups.';
				} finally {
					tinLookupLoading = false;
				}
			}, 260);
			return;
		}
		if (q.length < 2 || fxCalc || quickLogParsed) {
			matchedTxs = [];
			matchedAccounts = [];
			matchedDocs = [];
			return;
		}
		matchedAccounts = allAccounts
			.filter(
				(a) =>
					a.name.toLowerCase().includes(q.toLowerCase()) ||
					(a.institution || '').toLowerCase().includes(q.toLowerCase())
			)
			.slice(0, 3);

		debounceTimer = setTimeout(async () => {
			searching = true;
			try {
				const [txRes, vaultRes] = await Promise.all([
					api.listTransactions({ search: q, limit: 4 }).catch(() => null),
					api.listVaultDocuments({ q }).catch(() => null)
				]);
				matchedTxs = txRes?.items ?? [];
				matchedDocs = (vaultRes?.items ?? []).slice(0, 3);
			} finally {
				searching = false;
			}
		}, 240);
	}

	async function executeQuickLog() {
		if (!quickLogParsed || loggingQuick) return;
		const acc =
			allAccounts.find((a) => a.currency.toUpperCase() === quickLogParsed.currency && !a.is_archived) ||
			allAccounts.find((a) => !a.is_archived);
		if (!acc) {
			quickResultMsg = 'Create an account first to quick-log transactions.';
			return;
		}
		loggingQuick = true;
		try {
			await api.createTransaction({
				account_id: acc.id,
				amount: quickLogParsed.amount,
				currency: quickLogParsed.currency,
				direction: quickLogParsed.direction,
				occurred_at: new Date().toISOString().slice(0, 10),
				merchant: quickLogParsed.merchant
			});
			quickResultMsg = `Logged ${quickLogParsed.direction === 'inflow' ? '+' : '-'}${formatMoney(quickLogParsed.amount, quickLogParsed.currency)} at "${quickLogParsed.merchant}" into ${acc.name}!`;
			query = '';
		} catch {
			quickResultMsg = 'Could not log transaction. Try again.';
		} finally {
			loggingQuick = false;
		}
	}

	function copyFxResult() {
		if (!fxCalc || typeof navigator === 'undefined') return;
		navigator.clipboard?.writeText(fxCalc.converted.toFixed(2));
		copiedFx = true;
		setTimeout(() => (copiedFx = false), 1500);
	}

	function jump(href: string) {
		open = false;
		goto(href);
	}

	function askLunaNow() {
		const q = query.trim();
		if (!q) return;
		open = false;
		goto(`/advisor?q=${encodeURIComponent(q)}`);
	}
</script>

<svelte:window onkeydown={handleGlobalKeydown} />

{#if open}
	<div class="fixed inset-0 z-[120] flex items-start justify-center pt-[10vh] px-4 isolate">
		<button
			type="button"
			onclick={() => (open = false)}
			class="fixed inset-0 bg-slate-950/80 backdrop-blur-sm cursor-pointer"
			aria-label="Close command palette"
		></button>

		<div class="relative z-10 w-full max-w-xl rounded-2xl bg-slate-950 border border-slate-800 shadow-2xl overflow-hidden flex flex-col max-h-[78vh]">
			<!-- Input bar -->
			<div class="px-4 py-3.5 border-b border-slate-800 flex items-center gap-3 bg-slate-900/60">
				<Search class="w-4 h-4 text-emerald-400 shrink-0" />
				<input
					bind:this={inputEl}
					bind:value={query}
					oninput={scheduleLiveSearch}
					onkeydown={(e) => {
						if (e.key === 'Enter') {
							e.preventDefault();
							if (quickLogParsed) executeQuickLog();
							else if (fxCalc) copyFxResult();
							else if (filteredPages.length === 1 && !matchedTxs.length) jump(filteredPages[0].href);
							else if (query.trim().length > 2) askLunaNow();
						}
					}}
					placeholder='Jump to page, search ledger, "500 usd to gel", "+18 gel coffee", Georgian TIN, or ask Luna...'
					class="flex-1 bg-transparent text-sm text-white placeholder:text-slate-500 outline-none"
				/>
				<kbd class="hidden sm:inline-block px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-mono-num text-slate-400">
					ESC
				</kbd>
				<button
					type="button"
					onclick={() => (open = false)}
					class="p-1 rounded-lg text-slate-400 hover:text-white cursor-pointer"
					aria-label="Close"
				>
					<X class="w-4 h-4" />
				</button>
			</div>

			{#if quickResultMsg}
				<div class="mx-4 mt-3 px-3.5 py-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/35 text-xs text-emerald-200 font-medium">
					{quickResultMsg}
				</div>
			{/if}

			<div class="flex-1 overflow-y-auto p-3 space-y-3">
				<!-- Instant Georgian RS.ge TIN Lookup -->
				{#if detectedTin}
					<div class="p-4 rounded-xl bg-gradient-to-r from-cyan-500/15 to-slate-900 border border-cyan-500/35 space-y-2">
						<div class="flex items-center justify-between gap-2">
							<div class="flex items-center gap-2 text-xs font-bold text-cyan-300">
								<Building2 class="w-4 h-4" />
								RS.ge Georgian TIN Lookup · <span class="font-mono-num">{detectedTin}</span>
							</div>
							{#if tinLookupResult?.is_vat_payer === true}
								<span class="px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 text-[10px] font-bold">VAT Payer</span>
							{:else if tinLookupResult?.is_vat_payer === false}
								<span class="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">Non-VAT</span>
							{/if}
						</div>
						{#if tinLookupLoading}
							<div class="text-xs text-slate-400">Querying RS.ge TaxPayer registry...</div>
						{:else if tinLookupResult?.found}
							<div class="text-sm font-bold text-white">{tinLookupResult.name}</div>
							<div class="text-[11px] text-slate-400">
								{[tinLookupResult.legal_form, tinLookupResult.status, tinLookupResult.address].filter(Boolean).join(' · ')}
							</div>
							<div class="flex items-center gap-2 pt-1">
								<button
									type="button"
									onclick={() => jump('/tax')}
									class="px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-[11px] font-semibold text-emerald-200 cursor-pointer"
								>
									Open RS.ge Portal →
								</button>
								<button
									type="button"
									onclick={askLunaNow}
									class="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] font-semibold text-slate-200 cursor-pointer"
								>
									Ask Luna
								</button>
							</div>
						{:else if tinLookupError}
							<div class="flex items-center justify-between gap-2 text-xs text-amber-200">
								<span>{tinLookupError}</span>
								<button type="button" onclick={() => jump('/tax')} class="px-2.5 py-1 rounded-lg bg-amber-500/20 text-[11px] font-bold text-amber-200 cursor-pointer">
									Connect →
								</button>
							</div>
						{:else if tinLookupResult}
							<div class="text-xs text-slate-400">No RS.ge taxpayer record found for TIN {detectedTin}.</div>
						{/if}
					</div>
				{/if}

				<!-- Instant FX Calculator Result -->
				{#if fxCalc}
					<div class="p-4 rounded-xl bg-gradient-to-r from-cyan-500/15 to-emerald-500/15 border border-cyan-500/35 flex items-center justify-between gap-3">
						<div class="flex items-center gap-3">
							<div class="h-9 w-9 rounded-xl bg-cyan-500/20 text-cyan-300 flex items-center justify-center shrink-0">
								<Calculator class="w-4 h-4" />
							</div>
							<div>
								<div class="text-[11px] text-cyan-300 font-semibold uppercase tracking-wider">
									Live NBG FX Conversion
								</div>
								<div class="text-base font-bold text-white font-mono-num">
									{formatMoney(fxCalc.amt, fxCalc.from)} = {formatMoney(fxCalc.converted, fxCalc.to)}
								</div>
								<div class="text-[11px] text-slate-400 font-mono-num">
									1 {fxCalc.from} = {fxCalc.unitRate.toFixed(4)} {fxCalc.to}
								</div>
							</div>
						</div>
						<button
							type="button"
							onclick={copyFxResult}
							class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-white cursor-pointer"
						>
							{#if copiedFx}
								<Check class="w-3.5 h-3.5 text-emerald-400" /> Copied
							{:else}
								<Copy class="w-3.5 h-3.5" /> Copy
							{/if}
						</button>
					</div>
				{/if}

				<!-- Quick 1-Line Expense / Income Logger -->
				{#if quickLogParsed}
					<button
						type="button"
						disabled={loggingQuick}
						onclick={executeQuickLog}
						class="w-full p-3.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 flex items-center justify-between gap-3 text-left transition cursor-pointer"
					>
						<div class="flex items-center gap-3">
							<PlusCircle class="w-5 h-5 text-emerald-400 shrink-0" />
							<div>
								<div class="text-xs font-bold text-emerald-200">
									Quick-Log {quickLogParsed.direction === 'inflow' ? 'Income' : 'Expense'}: {quickLogParsed.merchant}
								</div>
								<div class="text-[11px] text-slate-300 font-mono-num mt-0.5">
									{quickLogParsed.direction === 'inflow' ? '+' : '-'}{formatMoney(quickLogParsed.amount, quickLogParsed.currency)} · Today · Press Enter to save
								</div>
							</div>
						</div>
						<span class="px-2.5 py-1 rounded-lg bg-emerald-500 text-slate-950 text-xs font-bold">
							{loggingQuick ? 'Saving...' : 'Log Now'}
						</span>
					</button>
				{/if}

				<!-- Ask Luna Direct Action -->
				{#if query.trim().length > 2 && !fxCalc && !quickLogParsed}
					<button
						type="button"
						onclick={askLunaNow}
						class="w-full px-3.5 py-2.5 rounded-xl bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 flex items-center justify-between gap-2 text-left transition cursor-pointer"
					>
						<span class="inline-flex items-center gap-2.5 text-xs font-semibold text-emerald-200 min-w-0">
							<Sparkles class="w-4 h-4 text-emerald-400 shrink-0" />
							<span class="truncate">Ask Luna: "{query.trim()}"</span>
						</span>
						<ArrowRight class="w-3.5 h-3.5 text-emerald-400 shrink-0" />
					</button>
				{/if}

				<!-- Live Matching Transactions -->
				{#if matchedTxs.length > 0}
					<div class="space-y-1">
						<div class="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-500">
							Transactions
						</div>
						{#each matchedTxs as tx}
							<button
								type="button"
								onclick={() => jump(`/transactions?search=${encodeURIComponent(tx.merchant_clean)}`)}
								class="w-full px-3 py-2 rounded-xl hover:bg-slate-900 flex items-center justify-between gap-2 text-xs text-left cursor-pointer"
							>
								<div class="min-w-0">
									<div class="font-semibold text-white truncate">{tx.merchant_clean}</div>
									<div class="text-[10px] text-slate-500">{tx.occurred_at}</div>
								</div>
								<span class="font-mono-num font-bold {tx.direction === 'inflow' ? 'text-emerald-400' : 'text-slate-200'}">
									{tx.direction === 'inflow' ? '+' : '-'}{formatMoney(tx.amount, tx.currency)}
								</span>
							</button>
						{/each}
					</div>
				{/if}

				<!-- Live Matching Vault Documents -->
				{#if matchedDocs.length > 0}
					<div class="space-y-1">
						<div class="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-500">
							Receipt & Statement Vault
						</div>
						{#each matchedDocs as doc}
							<button
								type="button"
								onclick={() => jump('/imports')}
								class="w-full px-3 py-2 rounded-xl hover:bg-slate-900 flex items-center justify-between gap-2 text-xs text-left cursor-pointer"
							>
								<span class="inline-flex items-center gap-2 min-w-0">
									<FileText class="w-3.5 h-3.5 text-cyan-400 shrink-0" />
									<span class="text-white font-medium truncate">{doc.merchant_name || doc.filename}</span>
								</span>
								<span class="text-[10px] text-slate-400">{doc.doc_type}</span>
							</button>
						{/each}
					</div>
				{/if}

				<!-- Matching Accounts -->
				{#if matchedAccounts.length > 0}
					<div class="space-y-1">
						<div class="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-500">
							Accounts
						</div>
						{#each matchedAccounts as acc}
							<button
								type="button"
								onclick={() => jump('/accounts')}
								class="w-full px-3 py-2 rounded-xl hover:bg-slate-900 flex items-center justify-between gap-2 text-xs text-left cursor-pointer"
							>
								<span class="text-white font-medium">{acc.name}</span>
								<span class="font-mono-num text-emerald-300 font-semibold">
									{formatMoney(acc.current_balance, acc.currency)}
								</span>
							</button>
						{/each}
					</div>
				{/if}

				<!-- Navigation Pages -->
				{#if filteredPages.length > 0}
					<div class="space-y-1">
						<div class="px-2 text-[10px] font-bold uppercase tracking-wider text-slate-500 flex items-center justify-between">
							<span>Quick Navigation</span>
							{#if searching}<span class="text-cyan-400">Searching...</span>{/if}
						</div>
						<div class="grid grid-cols-1 sm:grid-cols-2 gap-1">
							{#each filteredPages as item}
								{@const Icon = item.icon}
								<button
									type="button"
									onclick={() => jump(item.href)}
									class="px-3 py-2 rounded-xl hover:bg-slate-900 border border-transparent hover:border-slate-800 flex items-center justify-between gap-2 text-xs text-slate-200 transition cursor-pointer"
								>
									<span class="inline-flex items-center gap-2.5 truncate">
										<Icon class="w-3.5 h-3.5 text-emerald-400 shrink-0" />
										<span class="font-medium truncate">{item.label}</span>
									</span>
									<ArrowRight class="w-3 h-3 text-slate-500 shrink-0" />
								</button>
							{/each}
						</div>
					</div>
				{/if}
			</div>

			<div class="px-4 py-2.5 border-t border-slate-800/80 bg-slate-900/50 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400">
				<span>Tips: <code class="text-cyan-300">500 usd to gel</code> · <code class="text-emerald-300">+18 gel entree</code></span>
				<span>Press <kbd class="px-1 py-0.5 rounded bg-slate-800 text-slate-300">⌘K</kbd> anytime</span>
			</div>
		</div>
	</div>
{/if}
