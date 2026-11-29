<script lang="ts">
	import { goto } from '$app/navigation';
	import { notificationsStore } from '$lib/stores/notifications.svelte';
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

	let filter = $state<'all' | 'unread'>('all');

	let visibleItems = $derived(
		filter === 'unread'
			? notificationsStore.items.filter((n) => !n.is_read)
			: notificationsStore.items
	);

	async function handleItemClick(n: UserNotificationItem) {
		await notificationsStore.markRead(n);
		if (n.action_url) {
			notificationsStore.closeDrawer();
			goto(n.action_url);
		}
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

	function handleKeydown(e: KeyboardEvent) {
		if (e.key === 'Escape' && notificationsStore.open) {
			notificationsStore.closeDrawer();
		}
	}
</script>

<svelte:window onkeydown={handleKeydown} />

{#if notificationsStore.open}
	<div class="fixed inset-0 z-[110] flex justify-end isolate">
		<button
			type="button"
			onclick={() => notificationsStore.closeDrawer()}
			class="fixed inset-0 bg-slate-950/80 backdrop-blur-sm cursor-pointer"
			aria-label="Close notifications backdrop"
		></button>

		<aside class="relative z-10 w-full max-w-md bg-slate-950 border-l border-slate-800 h-dvh flex flex-col shadow-2xl overflow-hidden">
			<div class="p-5 border-b border-slate-800/90 flex items-center justify-between gap-3 shrink-0 bg-slate-950">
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
					onclick={() => notificationsStore.closeDrawer()}
					class="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
					aria-label="Close"
				>
					<X class="w-4 h-4" />
				</button>
			</div>

			<div class="px-5 py-3 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2 bg-slate-900/60 shrink-0">
				<div class="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-xs">
					<button
						type="button"
						onclick={() => (filter = 'all')}
						class="px-2.5 py-1 rounded-md font-medium transition cursor-pointer {filter === 'all'
							? 'bg-emerald-500/20 text-emerald-300'
							: 'text-slate-400 hover:text-slate-200'}"
					>
						All ({notificationsStore.items.length})
					</button>
					<button
						type="button"
						onclick={() => (filter = 'unread')}
						class="px-2.5 py-1 rounded-md font-medium transition cursor-pointer {filter === 'unread'
							? 'bg-emerald-500/20 text-emerald-300'
							: 'text-slate-400 hover:text-slate-200'}"
					>
						Unread ({notificationsStore.unreadCount})
					</button>
				</div>

				<div class="flex items-center gap-1.5">
					<button
						type="button"
						disabled={notificationsStore.evaluating}
						onclick={() => notificationsStore.evaluateNow(false)}
						class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 disabled:opacity-50 cursor-pointer"
						title="Scan markets, budgets, bills & warranties now"
					>
						<RefreshCw class="w-3.5 h-3.5 {notificationsStore.evaluating ? 'animate-spin' : ''}" />
						Scan Now
					</button>
					{#if notificationsStore.unreadCount > 0}
						<button
							type="button"
							onclick={() => notificationsStore.markAllRead()}
							class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-xs font-medium text-emerald-300 cursor-pointer"
						>
							<CheckCheck class="w-3.5 h-3.5" />
							Read All
						</button>
					{/if}
				</div>
			</div>

			{#if notificationsStore.statusMsg}
				<div class="mx-5 mt-3 px-3 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 shrink-0">
					{notificationsStore.statusMsg}
				</div>
			{/if}

			<div class="flex-1 overflow-y-auto p-4 space-y-2.5 bg-slate-950">
				{#if notificationsStore.loading}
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
									onclick={() => handleItemClick(n)}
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
									onclick={() => notificationsStore.dismiss(n.id)}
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

			<div class="p-4 border-t border-slate-800/90 bg-slate-900/70 flex items-center justify-between gap-2 shrink-0">
				<button
					type="button"
					disabled={notificationsStore.evaluating}
					onclick={() => notificationsStore.evaluateNow(true)}
					class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-xs font-semibold text-emerald-300 disabled:opacity-50 cursor-pointer"
				>
					<Mail class="w-3.5 h-3.5" />
					Scan & Email Triggers
				</button>
				<button
					type="button"
					onclick={() => {
						notificationsStore.closeDrawer();
						goto('/settings');
					}}
					class="text-xs text-slate-400 hover:text-white cursor-pointer"
				>
					Alert Settings →
				</button>
			</div>
		</aside>
	</div>
{/if}
