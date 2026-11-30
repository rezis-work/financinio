<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { afterNavigate } from '$app/navigation';
	import { auth } from '$lib/stores/auth.svelte';
	import { theme } from '$lib/stores/theme.svelte';
	import { i18n } from '$lib/i18n/index.svelte';
	import TopNavProgress from '$lib/components/TopNavProgress.svelte';

	let { children } = $props();

	onMount(() => {
		theme.hydrate();
		i18n.hydrate();
		auth.hydrate();
		if ('serviceWorker' in navigator && import.meta.env.PROD) {
			navigator.serviceWorker.register('/sw.js').catch(() => {
				// ignore sw registration errors in restricted contexts
			});
		}
	});

	afterNavigate(() => {
		if (typeof document !== 'undefined' && i18n.locale === 'ka') {
			i18n.applyToTree(document.body);
		}
	});
</script>

<TopNavProgress />
{@render children()}
