<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { auth } from '$lib/stores/auth.svelte';
	import { theme } from '$lib/stores/theme.svelte';
	import { i18n } from '$lib/i18n/index.svelte';
	import FinancinioLoader from '$lib/components/FinancinioLoader.svelte';
	import VoiceLedgerModal from '$lib/components/VoiceLedgerModal.svelte';
	import NotificationBell from '$lib/components/NotificationBell.svelte';
	import NotificationDrawer from '$lib/components/NotificationDrawer.svelte';
	import CommandPalette from '$lib/components/CommandPalette.svelte';
	import {
		LayoutDashboard,
		Wallet,
		ArrowLeftRight,
		UploadCloud,
		PieChart,
		Repeat,
		Target,
		TrendingUp,
		Newspaper,
		Settings,
		ShieldCheck,
		Infinity as InfinityIcon,
		LogOut,
		Sparkles,
		Sun,
		Moon,
		Menu,
		X,
		Mic,
		BarChart3,
		Landmark,
		Building2,
		Search,
		Languages
	} from 'lucide-svelte';

	let { children } = $props();
	let mobileOpen = $state(false);
	let voiceModalOpen = $state(false);
	let cmdOpen = $state(false);

	let navItems = $derived([
		{ href: '/', label: 'Dashboard', icon: LayoutDashboard },
		{ href: '/advisor', label: 'Luna AI Advisor', icon: Sparkles },
		{ href: '/analytics', label: 'Analytics & PDF', icon: BarChart3 },
		{ href: '/tax', label: 'Tax & 1% IE', icon: Landmark },
		{ href: '/loans', label: 'Loans & Mortgage', icon: Building2 },
		{ href: '/accounts', label: 'Accounts', icon: Wallet },
		{ href: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
		{ href: '/budgets', label: 'Budgets', icon: PieChart },
		{ href: '/recurring', label: 'Recurring', icon: Repeat },
		{ href: '/wealth', label: 'Wealth & Goals', icon: Target },
		{ href: '/markets', label: 'Markets & Bot', icon: TrendingUp },
		{ href: '/news', label: 'Global News', icon: Newspaper },
		{ href: '/imports', label: 'AI Imports', icon: UploadCloud },
		{ href: '/settings', label: 'Settings', icon: Settings },
		...(auth.user?.role === 'admin'
			? [{ href: '/admin', label: 'Admin', icon: ShieldCheck }]
			: [])
	]);

	let tokenPct = $derived.by(() => {
		if (!auth.user || auth.user.has_unlimited_ai) return 0;
		if (auth.user.ai_token_limit <= 0) return 100;
		return Math.min(100, Math.round((auth.user.ai_tokens_used / auth.user.ai_token_limit) * 100));
	});

	let isAdvisorRoute = $derived(page.url.pathname.startsWith('/advisor'));

	$effect(() => {
		if (!auth.loading && !auth.user) {
			goto('/login');
		}
	});

	async function handleLogout() {
		await auth.logout();
		goto('/login');
	}

	function isActive(href: string): boolean {
		if (href === '/') return page.url.pathname === '/';
		return page.url.pathname.startsWith(href);
	}
</script>

{#if auth.loading}
	<FinancinioLoader fullscreen />
{:else if auth.user}
	<div class="min-h-screen flex bg-slate-950 text-slate-100">
		<!-- Desktop Sidebar -->
		<aside class="hidden md:flex md:w-64 md:flex-col border-r border-slate-800/80 bg-slate-950/90 p-5 justify-between sticky top-0 h-screen overflow-y-auto print:hidden">
			<div class="space-y-5">
				<a href="/" class="flex items-center gap-3 px-2">
					<div class="h-9 w-9 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
						<Sparkles class="w-4 h-4" />
					</div>
					<div>
						<div class="font-bold text-white tracking-tight">Financinio</div>
						<div class="text-[11px] text-slate-400">Personal Finance AI</div>
					</div>
				</a>

				<div class="space-y-2">
					<button
						type="button"
						onclick={() => (cmdOpen = true)}
						class="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-slate-900/90 hover:bg-slate-800/90 border border-slate-800 text-xs text-slate-400 hover:text-slate-200 transition cursor-pointer"
					>
						<span class="inline-flex items-center gap-2">
							<Search class="w-3.5 h-3.5 text-slate-400" />
							<span>Quick Search...</span>
						</span>
						<kbd class="text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 font-mono-num text-slate-300">⌘K</kbd>
					</button>

					<button
						type="button"
						onclick={() => (voiceModalOpen = true)}
						class="w-full flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl bg-gradient-to-r from-emerald-500/15 to-cyan-500/15 hover:from-emerald-500/25 hover:to-cyan-500/25 border border-emerald-500/35 text-xs font-semibold text-emerald-200 transition cursor-pointer"
					>
						<span class="inline-flex items-center gap-2">
							<Mic class="w-4 h-4 text-emerald-400" />
							Voice Quick-Log
						</span>
						<span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-950/70 text-cyan-300 font-mono-num">EN/KA</span>
					</button>

					<NotificationBell />
				</div>

				<nav class="space-y-1">
					{#each navItems as item}
						{@const Icon = item.icon}
						<a
							href={item.href}
							class="flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition {isActive(item.href)
								? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/25'
								: 'text-slate-400 hover:text-slate-100 hover:bg-slate-900/70 border border-transparent'}"
						>
							<Icon class="w-4 h-4" />
							{item.label}
						</a>
					{/each}
				</nav>
			</div>

			<div class="pt-4 border-t border-slate-800/80 space-y-3">
				<!-- AI Token Quota Meter -->
				<div class="px-3 py-2.5 rounded-xl bg-slate-900/80 border border-slate-800/80 space-y-1.5">
					{#if auth.user.has_unlimited_ai}
						<div class="flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300">
							<InfinityIcon class="w-3.5 h-3.5 text-emerald-400" />
							<span>Unlimited AI Access</span>
						</div>
						<div class="text-[10px] text-slate-400 font-mono-num">
							{auth.user.ai_tokens_used.toLocaleString()} tokens used
						</div>
					{:else}
						<div class="flex items-center justify-between text-[11px]">
							<span class="text-slate-400 font-medium">AI Tokens</span>
							<span class="font-mono-num {tokenPct >= 90 ? 'text-rose-400 font-semibold' : 'text-slate-200'}">
								{tokenPct}%
							</span>
						</div>
						<div class="h-1.5 rounded-full bg-slate-800 overflow-hidden">
							<div
								class="h-full rounded-full transition-all {tokenPct >= 90 ? 'bg-rose-400' : tokenPct >= 75 ? 'bg-amber-400' : 'bg-emerald-400'}"
								style="width: {tokenPct}%"
							></div>
						</div>
						<div class="text-[10px] text-slate-400 font-mono-num">
							{auth.user.ai_tokens_used.toLocaleString()} / {auth.user.ai_token_limit.toLocaleString()}
						</div>
					{/if}
				</div>

				<div class="px-2 flex items-center justify-between gap-2">
					<div class="min-w-0">
						<div class="text-sm font-medium text-white truncate">{auth.user.full_name}</div>
						<div class="text-xs text-slate-400 truncate">{auth.user.email}</div>
					</div>
					<div class="flex items-center gap-1 shrink-0">
						<button
							type="button"
							data-no-translate
							onclick={() => i18n.toggle()}
							class="px-2 py-1.5 rounded-lg text-[11px] font-semibold border transition cursor-pointer {i18n.locale === 'ka'
								? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
								: 'bg-slate-900/90 border-slate-800 text-slate-300 hover:text-white hover:border-slate-700'}"
							title={i18n.locale === 'ka' ? 'Switch to English' : 'ქართულზე გადართვა'}
							aria-label="Switch Language"
						>
							{i18n.locale === 'ka' ? 'EN' : 'ქარ'}
						</button>
						<button
							type="button"
							onclick={() => theme.toggle()}
							class="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/80 transition cursor-pointer shrink-0"
							title="Toggle Dark / Light Theme"
							aria-label="Toggle Dark / Light Theme"
						>
							{#if theme.mode === 'dark'}
								<Sun class="w-4 h-4" />
							{:else}
								<Moon class="w-4 h-4" />
							{/if}
						</button>
					</div>
				</div>
				<button
					type="button"
					onclick={handleLogout}
					class="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-rose-300 hover:bg-rose-500/10 transition cursor-pointer"
				>
					<LogOut class="w-4 h-4" />
					Sign Out
				</button>
			</div>
		</aside>

		<!-- Main content -->
		<div class="flex-1 flex flex-col min-w-0">
			<!-- Mobile header -->
			<header class="md:hidden flex items-center justify-between px-4 py-3 border-b border-slate-800/80 bg-slate-950/90 sticky top-0 z-30 print:hidden">
				<a href="/" class="flex items-center gap-2.5">
					<div class="h-8 w-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
						<Sparkles class="w-4 h-4" />
					</div>
					<span class="font-bold text-white">Financinio</span>
				</a>
				<div class="flex items-center gap-1.5">
					<button
						type="button"
						data-no-translate
						onclick={() => i18n.toggle()}
						class="px-2 py-1.5 rounded-xl text-[11px] font-semibold border transition cursor-pointer {i18n.locale === 'ka'
							? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
							: 'bg-slate-900/90 border-slate-800 text-slate-300 hover:text-white'}"
						aria-label="Switch Language"
					>
						{i18n.locale === 'ka' ? 'EN' : 'ქარ'}
					</button>
					<button
						type="button"
						onclick={() => (cmdOpen = true)}
						class="p-2 rounded-xl bg-slate-900/90 border border-slate-800 text-slate-300 hover:text-white cursor-pointer"
						aria-label="Open Command Palette"
					>
						<Search class="w-4 h-4" />
					</button>
					<NotificationBell compact />
					<button
						type="button"
						onclick={() => (voiceModalOpen = true)}
						class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-xs font-semibold cursor-pointer"
						aria-label="Open Voice-to-Ledger"
					>
						<Mic class="w-4 h-4" />
						<span>Voice</span>
					</button>
					<button
						type="button"
						onclick={() => (mobileOpen = !mobileOpen)}
						class="p-2 rounded-lg text-slate-300 hover:bg-slate-900"
						aria-label="Toggle Menu"
					>
						{#if mobileOpen}
							<X class="w-5 h-5" />
						{:else}
							<Menu class="w-5 h-5" />
						{/if}
					</button>
				</div>
			</header>

			{#if mobileOpen}
				<div class="md:hidden border-b border-slate-800 bg-slate-900/95 p-3 space-y-1">
					{#each navItems as item}
						{@const Icon = item.icon}
						<a
							href={item.href}
							onclick={() => (mobileOpen = false)}
							class="flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium {isActive(item.href)
								? 'bg-emerald-500/15 text-emerald-300'
								: 'text-slate-300 hover:bg-slate-800'}"
						>
							<Icon class="w-4 h-4" />
							{item.label}
						</a>
					{/each}
					<div class="pt-2 mt-1 border-t border-slate-800 flex items-center gap-2">
						<button
							type="button"
							data-no-translate
							onclick={() => i18n.toggle()}
							class="flex-1 inline-flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-700 bg-slate-950 text-slate-200 hover:border-emerald-500/40"
						>
							<Languages class="w-3.5 h-3.5 text-emerald-400" />
							{i18n.locale === 'ka' ? 'English (EN)' : 'ქართული (KA)'}
						</button>
						<button
							type="button"
							onclick={() => theme.toggle()}
							class="px-3 py-2 rounded-xl border border-slate-700 bg-slate-950 text-slate-300 hover:text-white"
							aria-label="Toggle Dark / Light Theme"
						>
							{#if theme.mode === 'dark'}
								<Sun class="w-4 h-4" />
							{:else}
								<Moon class="w-4 h-4" />
							{/if}
						</button>
					</div>
					<button
						type="button"
						onclick={handleLogout}
						class="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium text-rose-300 hover:bg-rose-500/10"
					>
						<LogOut class="w-4 h-4" />
						Sign Out
					</button>
				</div>
			{/if}

			{#if isAdvisorRoute}
				<main class="flex-1 min-h-0 flex flex-col">
					{@render children()}
				</main>
			{:else}
				<main class="flex-1 p-5 sm:p-8 max-w-7xl w-full mx-auto">
					{@render children()}
				</main>
			{/if}
		</div>
	</div>

	<VoiceLedgerModal open={voiceModalOpen} onClose={() => (voiceModalOpen = false)} />
	<NotificationDrawer />
	<CommandPalette bind:open={cmdOpen} />
{/if}
