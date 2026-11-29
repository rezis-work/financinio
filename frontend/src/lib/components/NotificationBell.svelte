<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { api } from '$lib/api/client';
	import type { UserNotificationItem } from '$lib/api/types';
	import {
		Bell,
		X,
		CheckCheck,
		RefreshCw,
		TrendingUp,
		PieChart,
		CalendarClock,
		AlertTriangle,
		ShieldAlert,
		Trash2,
		Mail,
		ArrowRight
	} from 'lucide-svelte';

	let { compact = false }: { compact?: boolean } = $props();

	let open = $state(false);
	let loading = $state(false);
	let evaluating = $state(false);
	let filter = $state<'all' | 'unread'>('all');
	let unreadCount = $state(0);
	let items = $state<UserNotificationItem[]>([]);
	let statusMsg = $state<string | null>(null);

	let visibleItems = $derived(
		filter === 'unread' ? items.filter((n) => !n.is_read) : items
	);

	async function loadFeed(silent = true) {
		if (!silent) loading = true;
		try {
			const res = await api.listNotifications(false);
			unreadCount = res.unread_count;
			items = res.items;
		} catch {
			// keep UI clean on transient network hiccup
		} finally {
			loading = false;
		}
	}

	async function evaluateNow(sendEmail = false) {
		evaluating = true;
		statusMsg = null;
		try {
			const res = await api.evaluateNotifications(sendEmail);
			await loadFeed(true);
			if (res.created_count > 0) {
				statusMsg =
					res.emailed_count > 0
						? `Found ${res.created_count} new alert${res.created_count === 1 ? '' : 's'} & emailed ${res.emailed_count}.`
						: `Found ${res.created_count} new alert${res.created_count === 1 ? '' : 's'}.`;
			} else {
				statusMsg = 'All clear — no new triggers right now.';
			}
		} catch {
			statusMsg = 'Alert scan failed. Please try again.';
		} finally {
			evaluating = false;
		}
	}

	async function handleOpen() {
		open = true;
		await loadFeed(false);
	}

	async function markRead(n: UserNotificationItem) {
		if (!n.is_read) {
			n.is_read = true;
			unreadCount = Math.max(0, unreadCount - 1);
			await api.markNotificationRead(n.id).catch(() => {});
		}
		if (n.action_url) {
			open = false;
			goto(n.action_url);
		}
	}

	async function markAllRead() {
		items = items.map((n) => ({ ...n, is_read: true }));
		unreadCount = 0;
		await api.markAllNotificationsRead().catch(() => {});
	}

	async function dismiss(id: string) {
		const target = items.find((n) => n.id === id);
		items = items.filter((n) => n.id !== id);
		if (target && !target.is_read) unreadCount = Math.max(0, unreadCount - 1);
		await api.deleteNotification(id).catch(() => {});
	}

	function severityAccent(sev: UserNotificationItem['severity']): string {
		if (sev === 'alert') return 'border-l-rose-400 bg-rose-500/5';
		if (sev === 'warning') return 'border-l-amber-400 bg-amber-500/5';
		if (sev === 'success') return 'border-l-emerald-400 bg-emerald-500/5';
		return 'border-l-cyan-400 bg-cyan-500/5';
	}

	function iconFor(kind: UserNotificationItem['kind']) {
		if (kind === 'price_alert') return TrendingUp;
		if (kind === 'budget_alert') return PieChart;
		if (kind === 'bill_due') return CalendarClock;
		if (kind === 'warranty_expiring') return ShieldAlert;
		return AlertTriangle;
	}

	onMount(() => {
		loadFeed(true);
		api
			.evaluateNotifications(false)
			.then((res) => {
				if (res.created_count > 0 || res.unread_count !== unreadCount) {
					loadFeed(true);
				}
			})
			.catch(() => {});
	});
</script>

<button
	type="button"
	onclick={handleOpen}
	class="relative inline-flex items-center justify-center gap-2 {compact
		? 'p-2 rounded-xl bg-slate-900/90 border border-slate-800 text-slate-300 hover:text-white'
		: 'w-full px-3 py-2 rounded-xl bg-slate-900/80 hover:bg-slate-800/80 border border-slate-800 text-xs font-medium text-slate-200 justify-between'} transition cursor-pointer"
	title="Live Alerts & Notifications"
	aria-label="Open Notification Center"
>
	<span class="inline-flex items-center gap-2">
		<Bell class="w-4 h-4 {unreadCount > 0 ? 'text-amber-400' : 'text-slate-400'}" />
		{#if !compact}
			<span>Alerts & Bell</span>
		{/if}
	</span>
	{#if unreadCount > 0}
		<span
			class="{compact
				? 'absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1'
				: 'px-1.5 py-0.5'} inline-flex items-center justify-center rounded-full bg-rose-500 text-[10px] font-bold text-white font-mono-num"
		>
			{unreadCount > 99 ? '99+' : unreadCount}
		</span>
	{:else if !compact}
		<span class="text-[10px] text-slate-500">0</span>
	{/if}
</button>

{#if open}
	<div class="fixed inset-0 z-50 flex justify-end">
		<button
			type="button"
			onclick={() => (open = false)}
			class="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
			aria-label="Close notifications backdrop"
		></button>

		<div class="relative z-10 w-full max-w-md bg-slate-950 border-l border-slate-800 h-full flex flex-col shadow-2xl">
			<div class="p-5 border-b border-slate-800/90 flex items-center justify-between gap-3">
				<div>
					<h2 class="text-base font-bold text-white flex items-center gap-2">
						<Bell class="w-4 h-4 text-emerald-400" />
						Live Alert Center
					</h2>
					<p class="text-xs text-slate-400 mt-0.5">
						Price targets, budgets, bills due, warranties & anomalies
					</p>
				</div>
				<button
					type="button"
					onclick={() => (open = false)}
					class="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
					aria-label="Close"
				>
					<X class="w-4 h-4" />
				</button>
			</div>

			<div class="px-5 py-3 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2 bg-slate-900/40">
				<div class="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5 text-xs">
					<button
						type="button"
						onclick={() => (filter = 'all')}
						class="px-2.5 py-1 rounded-md font-medium transition cursor-pointer {filter === 'all'
							? 'bg-emerald-500/20 text-emerald-300'
							: 'text-slate-400 hover:text-slate-200'}"
					>
						All ({items.length})
					</button>
					<button
						type="button"
						onclick={() => (filter = 'unread')}
						class="px-2.5 py-1 rounded-md font-medium transition cursor-pointer {filter === 'unread'
							? 'bg-emerald-500/20 text-emerald-300'
							: 'text-slate-400 hover:text-slate-200'}"
					>
						Unread ({unreadCount})
					</button>
				</div>

				<div class="flex items-center gap-1.5">
					<button
						type="button"
						disabled={evaluating}
						onclick={() => evaluateNow(false)}
						class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 disabled:opacity-50 cursor-pointer"
						title="Scan markets, budgets, bills & warranties now"
					>
						<RefreshCw class="w-3.5 h-3.5 {evaluating ? 'animate-spin' : ''}" />
						Scan Now
					</button>
					{#if unreadCount > 0}
						<button
							type="button"
							onclick={markAllRead}
							class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-xs font-medium text-emerald-300 cursor-pointer"
						>
							<CheckCheck class="w-3.5 h-3.5" />
							Read All
						</button>
					{/if}
				</div>
			</div>

			{#if statusMsg}
				<div class="mx-5 mt-3 px-3 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200">
					{statusMsg}
				</div>
			{/if}

			<div class="flex-1 overflow-y-auto p-4 space-y-2.5">
				{#if loading}
					<div class="py-12 text-center text-xs text-slate-400">Loading alerts...</div>
				{:else if visibleItems.length === 0}
					<div class="py-14 text-center space-y-2">
						<div class="w-10 h-10 rounded-2xl bg-slate-900 border border-slate-800 flex items-center justify-center mx-auto text-slate-500">
							<Bell class="w-5 h-5" />
						</div>
						<p class="text-sm font-medium text-slate-300">No alerts to show</p>
						<p class="text-xs text-slate-500 max-w-xs mx-auto">
							Hit <strong class="text-slate-300">Scan Now</strong> to check live price targets, budget pacing, upcoming bills, and expiring warranties.
						</p>
					</div>
				{:else}
					{#each visibleItems as n (n.id)}
						{@const Icon = iconFor(n.kind)}
						<div
							class="rounded-xl border border-slate-800/90 border-l-2 p-3.5 transition {severityAccent(n.severity)} {n.is_read
								? 'opacity-65'
								: 'shadow-sm'}"
						>
							<div class="flex items-start justify-between gap-2">
								<button
									type="button"
									onclick={() => markRead(n)}
									class="text-left flex-1 min-w-0 cursor-pointer group"
								>
									<div class="flex items-center gap-2">
										<Icon class="w-3.5 h-3.5 text-slate-300 shrink-0" />
										<span class="text-xs font-semibold text-white group-hover:text-emerald-300 transition truncate">
											{n.title}
										</span>
										{#if !n.is_read}
											<span class="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0"></span>
										{/if}
									</div>
									<p class="text-xs text-slate-400 mt-1 leading-relaxed">{n.body}</p>
									<div class="mt-2 flex items-center gap-3 text-[11px] text-slate-500">
										<span>{new Date(n.created_at).toLocaleDateString()}</span>
										{#if n.emailed_at}
											<span class="inline-flex items-center gap-1 text-emerald-400">
												<Mail class="w-3 h-3" /> Emailed
											</span>
										{/if}
										{#if n.action_url}
											<span class="inline-flex items-center gap-0.5 text-cyan-300 group-hover:translate-x-0.5 transition">
												Open <ArrowRight class="w-3 h-3" />
											</span>
										{/if}
									</div>
								</button>
								<button
									type="button"
									onclick={() => dismiss(n.id)}
									class="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer"
									title="Dismiss alert"
								>
									<Trash2 class="w-3.5 h-3.5" />
								</button>
							</div>
						</div>
					{/each}
				{/if}
			</div>

			<div class="p-4 border-t border-slate-800/90 bg-slate-900/50 flex items-center justify-between gap-2">
				<button
					type="button"
					disabled={evaluating}
					onclick={() => evaluateNow(true)}
					class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-xs font-semibold text-emerald-300 disabled:opacity-50 cursor-pointer"
				>
					<Mail class="w-3.5 h-3.5" />
					Scan & Email Triggers
				</button>
				<button
					type="button"
					onclick={() => {
						open = false;
						goto('/settings');
					}}
					class="text-xs text-slate-400 hover:text-white cursor-pointer"
				>
					Alert Settings →
				</button>
			</div>
		</div>
	</div>
{/if}
