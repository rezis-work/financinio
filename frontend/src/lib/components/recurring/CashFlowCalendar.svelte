<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type { CashFlowCalendarDay, CashFlowCalendarResponse } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		CalendarDays,
		AlertTriangle,
		CheckCircle2,
		Sparkles,
		ArrowUpRight,
		ArrowDownRight,
		RefreshCw,
		ShieldCheck
	} from 'lucide-svelte';

	let {
		privacyMode = false,
		onPaid
	}: {
		privacyMode?: boolean;
		onPaid?: () => void;
	} = $props();

	let days = $state<number>(30);
	let data = $state<CashFlowCalendarResponse | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let selectedDay = $state<CashFlowCalendarDay | null>(null);
	let markingId = $state<string | null>(null);
	let toast = $state<string | null>(null);

	function money(val: string | number, ccy?: string): string {
		if (privacyMode) return '••••';
		return formatMoney(val, ccy || data?.base_currency || 'USD');
	}

	async function loadCalendar(horizon = days) {
		loading = true;
		error = null;
		try {
			const res = await api.getCashflowCalendar(horizon);
			data = res;
			// Auto-select first day with events or today
			selectedDay =
				res.calendar.find((d) => d.events.length > 0) || res.calendar[0] || null;
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load cash flow calendar';
		} finally {
			loading = false;
		}
	}

	async function handleQuickMarkPaid(recurringId: string, merchant: string) {
		markingId = recurringId;
		toast = null;
		try {
			await api.markRecurringPaid(recurringId);
			toast = `Marked "${merchant}" paid & logged to your ledger.`;
			await loadCalendar(days);
			onPaid?.();
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not mark bill paid';
		} finally {
			markingId = null;
		}
	}

	function askLunaAboutGap() {
		if (!data) return;
		const q = `My 30-day cash flow forecast shows a lowest projected checking balance of ${data.lowest_projected_balance} ${data.base_currency} on ${data.lowest_balance_date} with ${data.total_upcoming_outflows} ${data.base_currency} in upcoming bills. How should I budget and cover this gap?`;
		goto(`/advisor?q=${encodeURIComponent(q)}`);
	}

	// Build SVG polyline points for projected daily balance curve
	let chartGeom = $derived.by(() => {
		const pts = data?.calendar ?? [];
		if (pts.length < 2) return null;
		const W = 720;
		const H = 150;
		const padX = 12;
		const padY = 16;
		const vals = pts.map((p) => Number.parseFloat(p.projected_balance) || 0);
		const thresh = Number.parseFloat(data?.low_balance_threshold || '0') || 0;
		const minV = Math.min(...vals, thresh, 0);
		const maxV = Math.max(...vals, thresh + 100);
		const span = Math.max(1, maxV - minV);

		const toX = (idx: number) => padX + (idx / (pts.length - 1)) * (W - padX * 2);
		const toY = (v: number) => H - padY - ((v - minV) / span) * (H - padY * 2);

		const coords = pts.map((p, idx) => ({
			x: toX(idx),
			y: toY(Number.parseFloat(p.projected_balance) || 0),
			day: p
		}));

		const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
		const areaPath = `M ${coords[0].x.toFixed(1)},${H - padY} L ${coords
			.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`)
			.join(' L ')} L ${coords[coords.length - 1].x.toFixed(1)},${H - padY} Z`;
		const threshY = toY(thresh);

		return { W, H, coords, linePoints, areaPath, threshY };
	});

	onMount(() => {
		loadCalendar(days);
	});
</script>

<div class="space-y-5">
	<!-- Top controls -->
	<div class="flex flex-wrap items-center justify-between gap-3">
		<div>
			<h2 class="text-base font-bold text-white flex items-center gap-2">
				<CalendarDays class="w-4 h-4 text-cyan-400" />
				{days}-Day Cash Flow Forecast & Low-Balance Radar
			</h2>
			<p class="text-xs text-slate-400 mt-0.5">
				Day-by-day projected liquid checking balance across all upcoming bills & scheduled income
			</p>
		</div>

		<div class="flex items-center gap-2">
			<div class="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-0.5 text-xs">
				{#each [14, 30, 60] as d}
					<button
						type="button"
						onclick={() => {
							days = d;
							loadCalendar(d);
						}}
						class="px-2.5 py-1 rounded-lg font-semibold transition cursor-pointer {days === d
							? 'bg-cyan-500/20 text-cyan-300'
							: 'text-slate-400 hover:text-slate-200'}"
					>
						{d}d
					</button>
				{/each}
			</div>
			<button
				type="button"
				onclick={() => loadCalendar(days)}
				class="p-2 rounded-xl bg-slate-900 border border-slate-800 text-slate-400 hover:text-white cursor-pointer"
				title="Refresh forecast"
			>
				<RefreshCw class="w-3.5 h-3.5 {loading ? 'animate-spin' : ''}" />
			</button>
		</div>
	</div>

	{#if toast}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2">
			<CheckCircle2 class="w-4 h-4 text-emerald-400 shrink-0" />
			<span>{toast}</span>
		</div>
	{/if}

	{#if error}
		<div class="px-4 py-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">
			{error}
		</div>
	{:else if loading && !data}
		<div class="py-12 text-center text-xs text-slate-400">Building projected balance curve...</div>
	{:else if data}
		<!-- Crunch Warning Banner -->
		{#if data.crunch_days_count > 0}
			<div class="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/35 flex flex-wrap items-center justify-between gap-3">
				<div class="flex items-start gap-3">
					<AlertTriangle class="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
					<div>
						<div class="text-sm font-bold text-amber-200">
							Low-Balance Alert: {data.crunch_days_count} crunch day{data.crunch_days_count === 1 ? '' : 's'} detected
						</div>
						<p class="text-xs text-amber-100/80 mt-0.5">
							Projected liquid balance dips to <strong class="font-mono-num">{money(data.lowest_projected_balance)}</strong> on
							<strong>{data.lowest_balance_date}</strong> (below your {money(data.low_balance_threshold)} safety floor).
						</p>
					</div>
				</div>
				<button
					type="button"
					onclick={askLunaAboutGap}
					class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 text-xs font-bold transition cursor-pointer"
				>
					<Sparkles class="w-3.5 h-3.5" />
					Ask Luna how to cover this gap
				</button>
			</div>
		{:else}
			<div class="p-3.5 rounded-2xl bg-emerald-500/10 border border-emerald-500/25 flex flex-wrap items-center justify-between gap-3">
				<div class="flex items-center gap-2.5 text-xs text-emerald-200">
					<ShieldCheck class="w-4 h-4 text-emerald-400 shrink-0" />
					<span>
						<strong>Healthy Runway:</strong> Lowest projected balance stays at
						<span class="font-mono-num font-bold">{money(data.lowest_projected_balance)}</span>
						({money(data.safe_buffer)} above safety buffer).
					</span>
				</div>
			</div>
		{/if}

		<!-- KPI Summary Row -->
		<div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Starting Liquid Cash</div>
				<div class="text-lg font-bold text-white font-mono-num mt-1">
					{money(data.starting_liquid_cash)}
				</div>
			</div>
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Upcoming Bills ({days}d)</div>
				<div class="text-lg font-bold text-rose-400 font-mono-num mt-1">
					-{money(data.total_upcoming_outflows)}
				</div>
			</div>
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Scheduled Income ({days}d)</div>
				<div class="text-lg font-bold text-emerald-400 font-mono-num mt-1">
					+{money(data.total_upcoming_inflows)}
				</div>
			</div>
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Projected End Balance</div>
				<div class="text-lg font-bold text-cyan-300 font-mono-num mt-1">
					{money(data.ending_projected_balance)}
				</div>
			</div>
		</div>

		<!-- Projected Balance Curve SVG -->
		{#if chartGeom}
			<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-4 space-y-2">
				<div class="flex items-center justify-between text-xs">
					<span class="font-semibold text-slate-200">Projected Daily Liquid Balance Curve</span>
					<span class="text-slate-400 text-[11px]">
						Dashed line = safety floor ({money(data.low_balance_threshold)})
					</span>
				</div>
				<svg viewBox="0 0 {chartGeom.W} {chartGeom.H}" class="w-full h-36 overflow-visible">
					<defs>
						<linearGradient id="cfBalGrad" x1="0" y1="0" x2="0" y2="1">
							<stop offset="0%" stop-color="#22d3ee" stop-opacity="0.28" />
							<stop offset="100%" stop-color="#22d3ee" stop-opacity="0.02" />
						</linearGradient>
					</defs>
					<line
						x1="12"
						x2={chartGeom.W - 12}
						y1={chartGeom.threshY}
						y2={chartGeom.threshY}
						stroke="#f59e0b"
						stroke-dasharray="4 4"
						stroke-width="1.2"
						opacity="0.7"
					/>
					<path d={chartGeom.areaPath} fill="url(#cfBalGrad)" />
					<polyline
						points={chartGeom.linePoints}
						fill="none"
						stroke="#22d3ee"
						stroke-width="2.2"
						stroke-linejoin="round"
					/>
					{#each chartGeom.coords as pt}
						{#if pt.day.events.length > 0 || pt.day.is_low_balance}
							<circle
								cx={pt.x}
								cy={pt.y}
								r={selectedDay?.date === pt.day.date ? 5 : 3.5}
								fill={pt.day.is_low_balance ? '#fb7185' : '#10b981'}
								stroke="#020617"
								stroke-width="1.5"
								class="cursor-pointer"
								onclick={() => (selectedDay = pt.day)}
								role="button"
								tabindex="0"
								onkeydown={(e) => {
									if (e.key === 'Enter') selectedDay = pt.day;
								}}
							/>
						{/if}
					{/each}
				</svg>
			</div>
		{/if}

		<!-- Calendar Grid + Selected Day Detail -->
		<div class="grid grid-cols-1 xl:grid-cols-3 gap-4">
			<div class="xl:col-span-2 grid grid-cols-2 sm:grid-cols-5 gap-2">
				{#each data.calendar as day (day.date)}
					{@const isSelected = selectedDay?.date === day.date}
					<button
						type="button"
						onclick={() => (selectedDay = day)}
						class="text-left p-2.5 rounded-xl border transition cursor-pointer {isSelected
							? 'bg-cyan-500/15 border-cyan-400/60 ring-1 ring-cyan-400/40'
							: day.is_low_balance
								? 'bg-rose-500/10 border-rose-500/35 hover:border-rose-400/60'
								: day.events.length > 0
									? 'bg-slate-900/90 border-slate-700/80 hover:border-slate-600'
									: 'bg-slate-950/60 border-slate-800/70 hover:border-slate-700'}"
					>
						<div class="flex items-center justify-between text-[11px]">
							<span class="font-semibold {day.is_today ? 'text-emerald-400' : 'text-slate-300'}">
								{day.weekday} {day.day_num}
							</span>
							{#if day.is_today}
								<span class="text-[9px] uppercase px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-300 font-bold">
									Today
								</span>
							{:else if day.is_low_balance}
								<AlertTriangle class="w-3 h-3 text-rose-400" />
							{/if}
						</div>

						<div class="mt-1.5 text-xs font-bold font-mono-num {day.is_low_balance ? 'text-rose-300' : 'text-white'}">
							{money(day.projected_balance)}
						</div>

						{#if day.events.length > 0}
							<div class="mt-1.5 space-y-0.5">
								{#each day.events.slice(0, 2) as ev}
									<div class="text-[10px] truncate {ev.direction === 'inflow' ? 'text-emerald-300' : 'text-rose-300'}">
										{ev.direction === 'inflow' ? '+' : '-'}{ev.merchant_name}
									</div>
								{/each}
								{#if day.events.length > 2}
									<div class="text-[10px] text-slate-400">+{day.events.length - 2} more</div>
								{/if}
							</div>
						{/if}
					</button>
				{/each}
			</div>

			<!-- Day Inspector -->
			<div class="rounded-2xl bg-slate-900/80 border border-slate-800/90 p-4 space-y-4 h-fit sticky top-6">
				{#if selectedDay}
					<div class="flex items-center justify-between border-b border-slate-800 pb-3">
						<div>
							<div class="text-xs text-slate-400">{selectedDay.weekday}</div>
							<div class="text-base font-bold text-white">{selectedDay.date}</div>
						</div>
						<div class="text-right">
							<div class="text-[10px] text-slate-400 uppercase">Projected EOD</div>
							<div class="text-sm font-bold font-mono-num {selectedDay.is_low_balance ? 'text-rose-400' : 'text-cyan-300'}">
								{money(selectedDay.projected_balance)}
							</div>
						</div>
					</div>

					{#if selectedDay.events.length === 0}
						<p class="text-xs text-slate-400 py-4 text-center">
							No recurring bills or income scheduled for this date.
						</p>
					{:else}
						<div class="space-y-2.5">
							{#each selectedDay.events as ev}
								<div class="p-3 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2">
									<div class="flex items-start justify-between gap-2">
										<div class="min-w-0">
											<div class="text-xs font-semibold text-white truncate flex items-center gap-1.5">
												{#if ev.direction === 'inflow'}
													<ArrowUpRight class="w-3.5 h-3.5 text-emerald-400 shrink-0" />
												{:else}
													<ArrowDownRight class="w-3.5 h-3.5 text-rose-400 shrink-0" />
												{/if}
												{ev.merchant_name}
											</div>
											<div class="text-[11px] text-slate-400 capitalize mt-0.5">
												{ev.cadence}{ev.is_overdue ? ' · Overdue' : ''}
											</div>
										</div>
										<div class="text-xs font-bold font-mono-num {ev.direction === 'inflow' ? 'text-emerald-400' : 'text-rose-300'}">
											{ev.direction === 'inflow' ? '+' : '-'}{money(ev.amount, ev.currency)}
										</div>
									</div>
									<button
										type="button"
										disabled={markingId === ev.recurring_id}
										onclick={() => handleQuickMarkPaid(ev.recurring_id, ev.merchant_name)}
										class="w-full py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-[11px] font-semibold text-emerald-300 disabled:opacity-50 cursor-pointer"
									>
										{markingId === ev.recurring_id ? 'Logging...' : 'Mark Paid & Advance Due Date'}
									</button>
								</div>
							{/each}
						</div>
					{/if}
				{/if}
			</div>
		</div>
	{/if}
</div>
