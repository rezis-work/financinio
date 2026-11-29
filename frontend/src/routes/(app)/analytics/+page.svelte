<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type {
		AnalyticsOverviewResponse,
		ExecutiveCfoReportResponse,
		HeatmapDayPoint
	} from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		BarChart3,
		Flame,
		Store,
		Printer,
		Sparkles,
		TrendingUp,
		TrendingDown,
		Search,
		X,
		Calendar
	} from 'lucide-svelte';

	let days = $state<number>(365);
	let analytics = $state<AnalyticsOverviewResponse | null>(null);
	let report = $state<ExecutiveCfoReportResponse | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let merchantSearch = $state('');
	let hoveredDay = $state<HeatmapDayPoint | null>(null);
	let showReportModal = $state(false);
	let loadingReport = $state(false);
	let reportMonth = $state(new Date().toISOString().slice(0, 7));

	async function loadAnalytics(horizon = days) {
		loading = true;
		error = null;
		try {
			analytics = await api.getAnalyticsOverview(horizon);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load spending analytics';
		} finally {
			loading = false;
		}
	}

	async function openCfoReport(monthStr = reportMonth) {
		showReportModal = true;
		loadingReport = true;
		try {
			report = await api.getExecutiveCfoReport(monthStr);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to build Executive CFO Report';
		} finally {
			loadingReport = false;
		}
	}

	function printReportPdf() {
		if (typeof window !== 'undefined') {
			window.print();
		}
	}

	// Arrange heatmap points into columns of 7 (weeks) like GitHub contributions
	let heatmapWeeks = $derived.by(() => {
		const pts = analytics?.heatmap ?? [];
		if (!pts.length) return [] as Array<Array<HeatmapDayPoint | null>>;
		const weeks: Array<Array<HeatmapDayPoint | null>> = [];
		let col: Array<HeatmapDayPoint | null> = Array(7).fill(null);
		for (const p of pts) {
			col[p.weekday] = p;
			if (p.weekday === 6) {
				weeks.push(col);
				col = Array(7).fill(null);
			}
		}
		if (col.some((c) => c !== null)) weeks.push(col);
		return weeks;
	});

	let maxWeekdayAvg = $derived.by(() => {
		const rows = analytics?.weekday_breakdown ?? [];
		return Math.max(1, ...rows.map((r) => Number.parseFloat(r.avg_per_day) || 0));
	});

	let filteredMerchants = $derived.by(() => {
		const list = analytics?.merchants ?? [];
		const q = merchantSearch.trim().toLowerCase();
		if (!q) return list;
		return list.filter(
			(m) => m.merchant.toLowerCase().includes(q) || m.category.toLowerCase().includes(q)
		);
	});

	function levelClass(level: number): string {
		if (level === 0) return 'bg-slate-900 border-slate-800/80';
		if (level === 1) return 'bg-emerald-500/25 border-emerald-500/30';
		if (level === 2) return 'bg-emerald-500/50 border-emerald-400/40';
		if (level === 3) return 'bg-amber-500/65 border-amber-400/50';
		return 'bg-rose-500/80 border-rose-400/60';
	}

	onMount(() => {
		loadAnalytics(days);
	});
</script>

<div class="space-y-6 pb-12 print:hidden">
	<!-- Header -->
	<div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
		<div>
			<h1 class="text-2xl sm:text-3xl font-bold tracking-tight text-white flex items-center gap-2.5">
				<BarChart3 class="w-6 h-6 text-cyan-400" />
				Spending Analytics & CFO Scorecard
			</h1>
			<p class="text-xs sm:text-sm text-slate-400 mt-1">
				365-day spending heatmap, no-spend streaks, weekday habits, merchant leaderboard & printable Executive CFO PDF report.
			</p>
		</div>

		<div class="flex flex-wrap items-center gap-2">
			<div class="inline-flex p-1 rounded-xl bg-slate-900 border border-slate-800 text-xs">
				{#each [90, 180, 365] as d}
					<button
						type="button"
						onclick={() => {
							days = d;
							loadAnalytics(d);
						}}
						class="px-2.5 py-1 rounded-lg font-semibold transition cursor-pointer {days === d
							? 'bg-cyan-500/20 text-cyan-300'
							: 'text-slate-400 hover:text-white'}"
					>
						{d}d
					</button>
				{/each}
			</div>

			<button
				type="button"
				onclick={() => openCfoReport(reportMonth)}
				class="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer shadow-sm"
			>
				<Printer class="w-4 h-4" />
				Executive CFO Report (PDF)
			</button>
		</div>
	</div>

	{#if error}
		<div class="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	{#if loading && !analytics}
		<div class="py-16 text-center text-xs text-slate-400">Analyzing spending patterns...</div>
	{:else if analytics}
		<!-- KPI Strip -->
		<div class="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
			<div class="card-surface rounded-2xl p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Total Spent ({analytics.days}d)</div>
				<div class="text-xl font-bold text-white font-mono-num mt-1">
					{formatMoney(analytics.total_spent, analytics.base_currency)}
				</div>
				<div class="text-[11px] text-slate-400 mt-0.5 font-mono-num">
					Avg {formatMoney(analytics.avg_daily_spend, analytics.base_currency)}/day
				</div>
			</div>

			<div class="card-surface rounded-2xl p-4 border-emerald-500/25">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider flex items-center gap-1">
					<Flame class="w-3.5 h-3.5 text-emerald-400" /> No-Spend Days
				</div>
				<div class="text-xl font-bold text-emerald-400 font-mono-num mt-1">
					{analytics.total_no_spend_days}
					<span class="text-xs font-normal text-slate-400">/ {analytics.days}d</span>
				</div>
				<div class="text-[11px] text-emerald-300 mt-0.5">
					Best streak: <strong>{analytics.longest_no_spend_streak}d</strong> · Now: {analytics.current_no_spend_streak}d
				</div>
			</div>

			<div class="card-surface rounded-2xl p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Weekend vs Weekday</div>
				<div class="text-xl font-bold font-mono-num mt-1 {analytics.weekend_premium_pct > 10 ? 'text-amber-300' : 'text-cyan-300'}">
					{analytics.weekend_premium_pct >= 0 ? '+' : ''}{analytics.weekend_premium_pct}%
				</div>
				<div class="text-[11px] text-slate-400 mt-0.5">
					{analytics.weekend_premium_pct >= 0 ? 'Higher spend on Sat–Sun' : 'Lower spend on weekends'}
				</div>
			</div>

			<div class="card-surface rounded-2xl p-4">
				<div class="text-[11px] text-slate-400 uppercase tracking-wider">Peak Spend Day</div>
				<div class="text-xl font-bold text-rose-400 font-mono-num mt-1">
					{analytics.peak_day ? formatMoney(analytics.peak_day.amount, analytics.base_currency) : '—'}
				</div>
				<div class="text-[11px] text-slate-400 mt-0.5">
					{analytics.peak_day?.date || 'No outflows recorded'}
				</div>
			</div>
		</div>

		<!-- GitHub-Style 365-Day Spending Heatmap -->
		<div class="card-surface rounded-2xl p-5 space-y-4">
			<div class="flex flex-wrap items-center justify-between gap-2">
				<div>
					<h2 class="text-sm font-bold text-white flex items-center gap-2">
						<Calendar class="w-4 h-4 text-emerald-400" />
						Daily Spending Heatmap ({analytics.days} Days)
					</h2>
					<p class="text-[11px] text-slate-400 mt-0.5">
						{#if hoveredDay}
							<strong class="text-white">{hoveredDay.date}</strong> —
							<span class="font-mono-num text-cyan-300 font-semibold">
								{formatMoney(hoveredDay.amount, analytics.base_currency)}
							</span>
							({hoveredDay.count} {hoveredDay.count === 1 ? 'transaction' : 'transactions'})
						{:else}
							Hover any square to inspect exact daily spend · Dark cells = No-Spend Days
						{/if}
					</p>
				</div>
				<div class="flex items-center gap-1.5 text-[10px] text-slate-400">
					<span>No-spend</span>
					{#each [0, 1, 2, 3, 4] as lvl}
						<span class="w-3 h-3 rounded-[3px] border {levelClass(lvl)}"></span>
					{/each}
					<span>Peak</span>
				</div>
			</div>

			<div class="overflow-x-auto pb-1">
				<div class="inline-flex gap-1 min-w-max">
					{#each heatmapWeeks as week}
						<div class="flex flex-col gap-1">
							{#each week as cell}
								{#if cell}
									<button
										type="button"
										onmouseenter={() => (hoveredDay = cell)}
										onfocus={() => (hoveredDay = cell)}
										class="w-3 h-3 rounded-[3px] border transition hover:scale-125 cursor-pointer {levelClass(cell.level)}"
										title="{cell.date}: {formatMoney(cell.amount, analytics.base_currency)} ({cell.count} tx)"
										aria-label="{cell.date}: {cell.amount}"
									></button>
								{:else}
									<div class="w-3 h-3"></div>
								{/if}
							{/each}
						</div>
					{/each}
				</div>
			</div>
		</div>

		<!-- Weekday Habits + Merchant Intelligence Leaderboard -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5">
			<!-- Weekday Bar Chart -->
			<div class="xl:col-span-4 card-surface rounded-2xl p-5 space-y-4">
				<div>
					<h2 class="text-sm font-bold text-white">Spending by Day of Week</h2>
					<p class="text-[11px] text-slate-400 mt-0.5">Average spend per weekday across {analytics.days}d</p>
				</div>
				<div class="space-y-3">
					{#each analytics.weekday_breakdown as row}
						{@const avgNum = Number.parseFloat(row.avg_per_day) || 0}
						{@const widthPct = Math.max(4, Math.round((avgNum / maxWeekdayAvg) * 100))}
						<div class="space-y-1">
							<div class="flex items-center justify-between text-xs">
								<span class="font-semibold {row.is_weekend ? 'text-amber-300' : 'text-slate-200'}">
									{row.weekday}
								</span>
								<span class="font-mono-num text-slate-300">
									{formatMoney(row.avg_per_day, analytics.base_currency)}/day
									<span class="text-slate-500 text-[10px]">({row.share_pct}%)</span>
								</span>
							</div>
							<div class="h-2 rounded-full bg-slate-800 overflow-hidden">
								<div
									class="h-full rounded-full {row.is_weekend ? 'bg-amber-400' : 'bg-cyan-400'}"
									style="width: {widthPct}%"
								></div>
							</div>
						</div>
					{/each}
				</div>
			</div>

			<!-- Merchant Intelligence Leaderboard -->
			<div class="xl:col-span-8 card-surface rounded-2xl overflow-hidden">
				<div class="px-5 py-4 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
					<div>
						<h2 class="text-sm font-bold text-white flex items-center gap-2">
							<Store class="w-4 h-4 text-emerald-400" />
							Merchant Intelligence Leaderboard
						</h2>
						<p class="text-[11px] text-slate-400 mt-0.5">
							Order count, average ticket size & 90-day Quarter-over-Quarter trend
						</p>
					</div>
					<div class="relative w-56">
						<Search class="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
						<input
							bind:value={merchantSearch}
							placeholder="Filter merchant..."
							class="w-full pl-8 pr-3 py-1.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white outline-none focus:border-cyan-500"
						/>
					</div>
				</div>

				{#if filteredMerchants.length === 0}
					<div class="p-10 text-center text-xs text-slate-400">No merchants recorded in this period yet.</div>
				{:else}
					<div class="overflow-x-auto">
						<table class="w-full text-left border-collapse text-xs">
							<thead>
								<tr class="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
									<th class="py-2.5 px-4">Merchant</th>
									<th class="py-2.5 px-3 text-right">Orders</th>
									<th class="py-2.5 px-3 text-right">Avg Ticket</th>
									<th class="py-2.5 px-3 text-right">Total Spent</th>
									<th class="py-2.5 px-3 text-right">90d Trend</th>
									<th class="py-2.5 px-4 text-right">Luna</th>
								</tr>
							</thead>
							<tbody class="divide-y divide-slate-800/70">
								{#each filteredMerchants as m}
									<tr class="hover:bg-slate-800/35 transition">
										<td class="py-2.5 px-4">
											<div class="font-semibold text-white">{m.merchant}</div>
											<div class="text-[10px] text-slate-400">{m.category} · Last {m.last_visit}</div>
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num text-slate-200">{m.order_count}</td>
										<td class="py-2.5 px-3 text-right font-mono-num text-slate-400">
											{formatMoney(m.avg_ticket, analytics.base_currency)}
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num font-bold text-white">
											{formatMoney(m.total_spent, analytics.base_currency)}
											<span class="text-[10px] font-normal text-slate-500">({m.share_pct}%)</span>
										</td>
										<td class="py-2.5 px-3 text-right font-mono-num">
											{#if m.qoq_change_pct !== null}
												<span class="inline-flex items-center gap-0.5 font-semibold {m.qoq_change_pct > 5 ? 'text-rose-400' : m.qoq_change_pct < -5 ? 'text-emerald-400' : 'text-slate-400'}">
													{#if m.qoq_change_pct >= 0}
														<TrendingUp class="w-3 h-3" /> +{m.qoq_change_pct}%
													{:else}
														<TrendingDown class="w-3 h-3" /> {m.qoq_change_pct}%
													{/if}
												</span>
											{:else}
												<span class="text-slate-600">—</span>
											{/if}
										</td>
										<td class="py-2.5 px-4 text-right">
											<button
												type="button"
												onclick={() =>
													goto(
														`/advisor?q=${encodeURIComponent(
															`I spent ${m.total_spent} ${analytics?.base_currency} across ${m.order_count} orders at "${m.merchant}" (avg ${m.avg_ticket}/order). Help me evaluate this habit and set a realistic monthly cap.`
														)}`
													)}
												class="p-1.5 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-300 cursor-pointer"
												title="Analyze merchant with Luna"
											>
												<Sparkles class="w-3.5 h-3.5" />
											</button>
										</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				{/if}
			</div>
		</div>
	{/if}
</div>

<!-- Printable Executive CFO PDF Report Modal -->
{#if showReportModal}
	<div class="fixed inset-0 z-[120] flex items-center justify-center p-4 print:static print:p-0 print:block isolate">
		<button
			type="button"
			onclick={() => (showReportModal = false)}
			class="fixed inset-0 bg-slate-950/85 backdrop-blur-sm print:hidden"
			aria-label="Close report"
		></button>

		<div class="relative z-10 w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-2xl bg-white text-slate-900 shadow-2xl print:max-w-none print:max-h-none print:shadow-none print:rounded-none">
			<!-- Non-printable toolbar -->
			<div class="sticky top-0 z-10 px-6 py-3.5 bg-slate-900 text-white border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 print:hidden">
				<div class="flex items-center gap-3">
					<span class="text-sm font-bold">Executive CFO Monthly Scorecard</span>
					<input
						type="month"
						bind:value={reportMonth}
						onchange={() => openCfoReport(reportMonth)}
						class="px-2.5 py-1 rounded-lg bg-slate-800 border border-slate-700 text-xs text-white"
					/>
				</div>
				<div class="flex items-center gap-2">
					<button
						type="button"
						onclick={printReportPdf}
						class="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer"
					>
						<Printer class="w-3.5 h-3.5" />
						Print / Save as PDF
					</button>
					<button
						type="button"
						onclick={() => (showReportModal = false)}
						class="p-1.5 rounded-lg text-slate-400 hover:text-white cursor-pointer"
					>
						<X class="w-4 h-4" />
					</button>
				</div>
			</div>

			{#if loadingReport || !report}
				<div class="p-16 text-center text-sm text-slate-500">Generating Executive CFO Scorecard...</div>
			{:else}
				{@const ccy = report.user.base_currency}
				<div class="p-8 space-y-6">
					<div class="flex items-start justify-between border-b-2 border-slate-900 pb-4">
						<div>
							<div class="text-xs font-bold uppercase tracking-widest text-emerald-700">
								Financinio · Personal CFO Executive Report
							</div>
							<h2 class="text-2xl font-extrabold text-slate-950 mt-1">
								{report.period_label} Financial Scorecard
							</h2>
							<div class="text-xs text-slate-600 mt-1">
								Prepared for <strong>{report.user.full_name}</strong> ({report.user.email}) · Generated {report.generated_at}
							</div>
						</div>
						<div class="text-right">
							<div class="text-xs uppercase text-slate-500 font-semibold">Health Score</div>
							<div class="text-3xl font-extrabold text-emerald-700 font-mono-num">
								{report.health_score.overall}/100
							</div>
							<div class="text-xs font-bold text-slate-700">Grade {report.health_score.grade}</div>
						</div>
					</div>

					<!-- Top 4 Metrics -->
					<div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
						<div class="p-3.5 rounded-xl bg-slate-100 border border-slate-200">
							<div class="text-[10px] uppercase font-bold text-slate-500">Net Worth</div>
							<div class="text-lg font-extrabold font-mono-num text-slate-950 mt-0.5">
								{formatMoney(report.net_worth.net_worth, ccy)}
							</div>
						</div>
						<div class="p-3.5 rounded-xl bg-slate-100 border border-slate-200">
							<div class="text-[10px] uppercase font-bold text-slate-500">Period Income</div>
							<div class="text-lg font-extrabold font-mono-num text-emerald-700 mt-0.5">
								{formatMoney(report.cash_flow.income, ccy)}
							</div>
						</div>
						<div class="p-3.5 rounded-xl bg-slate-100 border border-slate-200">
							<div class="text-[10px] uppercase font-bold text-slate-500">Period Expenses</div>
							<div class="text-lg font-extrabold font-mono-num text-rose-700 mt-0.5">
								{formatMoney(report.cash_flow.expenses, ccy)}
							</div>
						</div>
						<div class="p-3.5 rounded-xl bg-slate-100 border border-slate-200">
							<div class="text-[10px] uppercase font-bold text-slate-500">Savings Rate</div>
							<div class="text-lg font-extrabold font-mono-num text-slate-950 mt-0.5">
								{report.cash_flow.savings_rate_pct}%
							</div>
						</div>
					</div>

					<div class="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-950">
						<strong>Luna CFO Top Priority:</strong> {report.health_score.top_priority}
					</div>

					<div class="grid grid-cols-1 sm:grid-cols-2 gap-6">
						<div>
							<h3 class="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">Top Spending Categories</h3>
							<table class="w-full text-xs border-collapse">
								<tbody>
									{#each report.top_categories as c}
										<tr class="border-b border-slate-200">
											<td class="py-1.5 font-semibold text-slate-800">{c.name}</td>
											<td class="py-1.5 text-right font-mono-num">{formatMoney(c.amount, ccy)} ({c.share_pct}%)</td>
										</tr>
									{/each}
								</tbody>
							</table>
						</div>
						<div>
							<h3 class="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">Top Merchants</h3>
							<table class="w-full text-xs border-collapse">
								<tbody>
									{#each report.top_merchants as m}
										<tr class="border-b border-slate-200">
											<td class="py-1.5 font-semibold text-slate-800">{m.merchant}</td>
											<td class="py-1.5 text-right font-mono-num">{formatMoney(m.amount, ccy)}</td>
										</tr>
									{/each}
								</tbody>
							</table>
						</div>
					</div>

					<div class="grid grid-cols-2 gap-4 pt-2 border-t border-slate-200 text-xs text-slate-700">
						<div>
							<strong>Emergency Runway:</strong> {report.cash_flow_ratios.emergency_runway_months} months<br />
							<strong>Recurring Monthly Burn:</strong> {formatMoney(report.recurring_monthly_burn, ccy)}
						</div>
						<div>
							<strong>Georgian 1% IE YTD Turnover:</strong> {formatMoney(report.tax_ie.ytd_gel_turnover, 'GEL')} ({report.tax_ie.threshold_pct}% of cap)<br />
							<strong>Unpaid IE Tax Reserve:</strong> {formatMoney(report.tax_ie.unpaid_tax_reserve_gel, 'GEL')}
						</div>
					</div>
				</div>
			{/if}
		</div>
	</div>
{/if}
