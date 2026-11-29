<script lang="ts">
	import { onMount } from 'svelte';
	import { notificationsStore } from '$lib/stores/notifications.svelte';
	import { Bell } from 'lucide-svelte';

	let { compact = false }: { compact?: boolean } = $props();

	onMount(() => {
		notificationsStore.init();
	});
</script>

<button
	type="button"
	onclick={() => notificationsStore.openDrawer()}
	class="relative inline-flex items-center justify-center gap-2 {compact
		? 'p-2 rounded-xl bg-slate-900/90 border border-slate-800 text-slate-300 hover:text-white'
		: 'w-full px-3 py-2 rounded-xl bg-slate-900/80 hover:bg-slate-800/80 border border-slate-800 text-xs font-medium text-slate-200 justify-between'} transition cursor-pointer"
	title="Live Alerts & Notifications"
	aria-label="Open Notification Center"
>
	<span class="inline-flex items-center gap-2">
		<Bell
			class="w-4 h-4 {notificationsStore.unreadCount > 0 ? 'text-amber-400' : 'text-slate-400'}"
		/>
		{#if !compact}
			<span>Alerts & Bell</span>
		{/if}
	</span>
	{#if notificationsStore.unreadCount > 0}
		<span
			class="{compact
				? 'absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1'
				: 'px-1.5 py-0.5'} inline-flex items-center justify-center rounded-full bg-rose-500 text-[10px] font-bold text-white font-mono-num"
		>
			{notificationsStore.unreadCount > 99 ? '99+' : notificationsStore.unreadCount}
		</span>
	{:else if !compact}
		<span class="text-[10px] text-slate-500">0</span>
	{/if}
</button>
