<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type {
		LoanBenchmarksResponse,
		LoanCompareResponse,
		LoanLumpSumInput,
		LoanPresetItem,
		LoanSimulationPayload,
		LoanSimulationResponse,
		TrackedLoanItem
	} from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		Building2,
		Calculator,
		Scale,
		ShieldCheck,
		AlertTriangle,
		Sparkles,
		Download,
		Plus,
		Trash2,
		CheckCircle2,
		TrendingUp,
		Layers,
		Wallet,
		X,
		Landmark
	} from 'lucide-svelte';

	let activeTab = $state<'calculator' | 'compare' | 'tracked'>('calculator');
	let benchmarks = $state<LoanBenchmarksResponse | null>(null);
	let sim = $state<LoanSimulationResponse | null>(null);
	let trackedLoans = $state<TrackedLoanItem[]>([]);
	let loadingSim = $state(false);
	let error = $state<string | null>(null);
	let toast = $state<string | null>(null);

	// Ultra-flexible calculator inputs
	let scenarioName = $state('BOG Tbilisi Apartment Mortgage');
	let lenderName = $state('Bank of Georgia (BOG)');
	let loanType = $state<'mortgage' | 'consumer' | 'auto' | 'business' | 'custom'>('mortgage');
	let currency = $state('GEL');
	let assetPrice = $state(300000);
	let downPayment = $state(50000);
	let termMonths = $state(180);
	let repaymentMethod = $state<'annuity' | 'differentiated'>('annuity');
	let rateType = $state<'fixed' | 'floating' | 'hybrid'>('floating');
	let nominalRatePct = $state(11.5);
	let indexName = $state<'nbg_refi' | 'sofr' | 'euribor' | 'none'>('nbg_refi');
	let indexRatePct = $state(8.25);
	let spreadPct = $state(3.25);
	let hybridFixedMonths = $state(60);
	let hybridFollowupRatePct = $state(11.75);

	// Hidden Fees & Grace Period
	let originationFeePct = $state(0.5);
	let originationFeeFlat = $state(0);
	let notaryAppraisalFee = $state(450);
	let monthlyInsurancePct = $state(0.035);
	let earlyRepaymentFeePct = $state(2.0);
	let graceMonths = $state(0);
	let graceMode = $state<'interest_only' | 'deferred_capitalized'>('interest_only');
	let startDate = $state(new Date().toISOString().slice(0, 10));
	let paymentDay = $state(15);

	// Extra payments & Lump sums
	let extraMonthlyPayment = $state(0);
	let extraPaymentStrategy = $state<'shorten_term' | 'reduce_payment'>('shorten_term');
	let lumpSums = $state<LoanLumpSumInput[]>([]);
	let newLumpMonth = $state(12);
	let newLumpAmount = $state(10000);
	let newLumpLabel = $state('Annual Bonus');

	// Schedule view toggle
	let scheduleView = $state<'yearly' | 'monthly'>('yearly');

	// Offer comparison slots (up to 3)
	let stagedOffers = $state<LoanSimulationPayload[]>([]);
	let compareResult = $state<LoanCompareResponse | null>(null);
	let comparing = $state(false);

	// Save / Activate loan modal
	let showSaveModal = $state(false);
	let activateInLedger = $state(true);
	let loanNotes = $state('');
	let savingLoan = $state(false);

	// Extra payment modal on a tracked loan
	let extraPayTarget = $state<TrackedLoanItem | null>(null);
	let extraPayAmt = $state('');
	let extraPayNote = $state('Early principal prepayment');
	let recordingExtra = $state(false);

	let principal = $derived(Math.max(100, assetPrice - downPayment));
	let downPct = $derived(assetPrice > 0 ? Math.round((downPayment / assetPrice) * 100) : 0);

	let debounceTimer: ReturnType<typeof setTimeout> | null = null;

	function buildPayload(): LoanSimulationPayload {
		const effectiveNominal =
			rateType === 'floating' ? Number((indexRatePct + spreadPct).toFixed(3)) : nominalRatePct;
		return {
			name: scenarioName.trim() || 'Loan Scenario',
			lender_name: lenderName.trim() || 'Bank Offer',
			loan_type: loanType,
			currency,
			principal,
			down_payment: Math.max(0, downPayment),
			term_months: Math.max(1, Math.min(480, termMonths)),
			repayment_method: repaymentMethod,
			rate_type: rateType,
			nominal_rate_pct: effectiveNominal,
			index_name: rateType === 'fixed' ? 'none' : indexName,
			index_rate_pct: rateType === 'fixed' ? 0 : indexRatePct,
			spread_pct: rateType === 'fixed' ? 0 : spreadPct,
			hybrid_fixed_months: rateType === 'hybrid' ? hybridFixedMonths : 0,
			hybrid_followup_rate_pct: rateType === 'hybrid' ? hybridFollowupRatePct : 0,
			origination_fee_pct: originationFeePct,
			origination_fee_flat: originationFeeFlat,
			notary_appraisal_fee: notaryAppraisalFee,
			monthly_insurance_pct: monthlyInsurancePct,
			early_repayment_fee_pct: earlyRepaymentFeePct,
			grace_months: graceMonths,
			grace_mode: graceMode,
			start_date: startDate,
			payment_day: paymentDay,
			extra_monthly_payment: extraMonthlyPayment,
			extra_payment_strategy: extraPaymentStrategy,
			lump_sum_payments: lumpSums
		};
	}

	async function runSimulation() {
		loadingSim = true;
		error = null;
		try {
			sim = await api.simulateLoan(buildPayload());
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Simulation failed';
		} finally {
			loadingSim = false;
		}
	}

	function scheduleSim() {
		if (debounceTimer) clearTimeout(debounceTimer);
		debounceTimer = setTimeout(() => {
			runSimulation();
		}, 240);
	}

	function applyPreset(p: LoanPresetItem) {
		scenarioName = p.name;
		lenderName = p.lender;
		loanType = p.loan_type;
		currency = p.currency;
		downPayment = p.loan_type === 'mortgage' ? Math.round(p.principal * 0.2) : 0;
		assetPrice = p.principal + downPayment;
		termMonths = p.term_months;
		repaymentMethod = p.repayment_method;
		rateType = p.rate_type;
		indexName = p.index_name;
		indexRatePct = p.index_rate_pct;
		spreadPct = p.spread_pct;
		nominalRatePct = p.nominal_rate_pct;
		hybridFixedMonths = p.hybrid_fixed_months ?? 60;
		hybridFollowupRatePct = p.hybrid_followup_rate_pct ?? p.nominal_rate_pct;
		originationFeePct = p.origination_fee_pct;
		originationFeeFlat = 0;
		notaryAppraisalFee = p.notary_appraisal_fee;
		monthlyInsurancePct = p.monthly_insurance_pct;
		earlyRepaymentFeePct = p.early_repayment_fee_pct;
		graceMonths = 0;
		extraMonthlyPayment = 0;
		lumpSums = [];
		runSimulation();
	}

	function handleIndexChange(idx: 'nbg_refi' | 'sofr' | 'euribor' | 'none') {
		indexName = idx;
		if (!benchmarks) return;
		if (idx === 'nbg_refi') indexRatePct = benchmarks.nbg_refinancing_pct;
		else if (idx === 'sofr') indexRatePct = benchmarks.sofr_pct;
		else if (idx === 'euribor') indexRatePct = benchmarks.euribor_6m_pct;
		scheduleSim();
	}

	function addLumpSum() {
		if (newLumpMonth < 1 || newLumpAmount <= 0) return;
		lumpSums = [
			...lumpSums,
			{ month: newLumpMonth, amount: newLumpAmount, label: newLumpLabel.trim() || `Month ${newLumpMonth}` }
		];
		runSimulation();
	}

	function removeLumpSum(idx: number) {
		lumpSums = lumpSums.filter((_, i) => i !== idx);
		runSimulation();
	}

	async function exportCsv() {
		try {
			const blob = await api.exportLoanCsv(buildPayload());
			const url = URL.createObjectURL(blob);
			const a = document.createElement('a');
			a.href = url;
			a.download = `financinio_loan_${currency.toLowerCase()}_${termMonths}m.csv`;
			a.click();
			URL.revokeObjectURL(url);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'CSV export failed';
		}
	}

	async function addToCompare() {
		const payload = buildPayload();
		if (stagedOffers.length >= 3) {
			stagedOffers = [...stagedOffers.slice(1), payload];
		} else {
			stagedOffers = [...stagedOffers, payload];
		}
		toast = `Added "${payload.name}" to Offer Comparator (${stagedOffers.length}/3).`;
		if (stagedOffers.length >= 2) {
			await runCompare();
		}
	}

	async function loadSampleCompare() {
		if (!benchmarks || benchmarks.presets.length < 3) return;
		const picks = benchmarks.presets.slice(0, 3);
		stagedOffers = picks.map((p) => ({
			name: p.name,
			lender_name: p.lender,
			loan_type: p.loan_type,
			currency: p.currency,
			principal: p.principal,
			down_payment: Math.round(p.principal * 0.2),
			term_months: p.term_months,
			repayment_method: p.repayment_method,
			rate_type: p.rate_type,
			nominal_rate_pct: p.nominal_rate_pct,
			index_name: p.index_name,
			index_rate_pct: p.index_rate_pct,
			spread_pct: p.spread_pct,
			hybrid_fixed_months: p.hybrid_fixed_months ?? 0,
			hybrid_followup_rate_pct: p.hybrid_followup_rate_pct ?? 0,
			origination_fee_pct: p.origination_fee_pct,
			origination_fee_flat: 0,
			notary_appraisal_fee: p.notary_appraisal_fee,
			monthly_insurance_pct: p.monthly_insurance_pct,
			early_repayment_fee_pct: p.early_repayment_fee_pct,
			grace_months: 0,
			grace_mode: 'interest_only',
			start_date: startDate,
			payment_day: 15,
			extra_monthly_payment: 0,
			extra_payment_strategy: 'shorten_term',
			lump_sum_payments: []
		}));
		await runCompare();
	}

	async function runCompare() {
		if (stagedOffers.length < 2) return;
		comparing = true;
		error = null;
		try {
			compareResult = await api.compareLoanOffers(stagedOffers);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Offer comparison failed';
		} finally {
			comparing = false;
		}
	}

	async function loadTrackedLoans() {
		try {
			const res = await api.listTrackedLoans();
			trackedLoans = res.items;
		} catch {
			// ignore
		}
	}

	async function handleSaveLoan(e: SubmitEvent) {
		e.preventDefault();
		savingLoan = true;
		error = null;
		try {
			await api.createTrackedLoan({
				...buildPayload(),
				activate_in_ledger: activateInLedger,
				notes: loanNotes.trim() || null
			});
			showSaveModal = false;
			loanNotes = '';
			toast = activateInLedger
				? 'Loan activated! Liability account & monthly Cash Flow Calendar bill created automatically.'
				: 'Saved as a draft loan offer.';
			await loadTrackedLoans();
			activeTab = 'tracked';
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not save loan';
		} finally {
			savingLoan = false;
		}
	}

	async function handleRecordExtra(e: SubmitEvent) {
		e.preventDefault();
		if (!extraPayTarget || !extraPayAmt) return;
		recordingExtra = true;
		error = null;
		try {
			await api.recordLoanExtraPayment(extraPayTarget.id, extraPayAmt, extraPayNote.trim() || undefined);
			toast = `Logged ${formatMoney(extraPayAmt, extraPayTarget.currency)} extra principal payment!`;
			extraPayTarget = null;
			extraPayAmt = '';
			await loadTrackedLoans();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not record payment';
		} finally {
			recordingExtra = false;
		}
	}

	async function handleDeleteTracked(loan: TrackedLoanItem) {
		if (!confirm(`Delete tracked loan "${loan.name}"?`)) return;
		try {
			await api.deleteTrackedLoan(loan.id);
			await loadTrackedLoans();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Delete failed';
		}
	}

	onMount(async () => {
		try {
			const [bRes] = await Promise.all([api.getLoanBenchmarks(), loadTrackedLoans()]);
			benchmarks = bRes;
			indexRatePct = bRes.nbg_refinancing_pct;
		} catch {
			// fallback defaults already set
		}
		await runSimulation();
	});
</script>

<div class="space-y-6 pb-12">
	<!-- Header + Live Benchmarks Ticker -->
	<div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
		<div>
			<div class="flex items-center gap-2.5 flex-wrap">
				<h1 class="text-2xl sm:text-3xl font-bold tracking-tight text-white flex items-center gap-2.5">
					<Building2 class="w-6 h-6 text-emerald-400" />
					Bank Loan &amp; Mortgage Studio
				</h1>
				<span class="px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-[11px] font-bold text-emerald-300">
					Official NBG · True Effective APR · PTI Check
				</span>
			</div>
			<p class="text-xs sm:text-sm text-slate-400 mt-1">
				Flexible fixed, floating &amp; hybrid loans, hidden-fee Effective APR (`ეფექტური %`), early-payoff lump sums, rate/FX stress tests &amp; live bank tracking.
			</p>
		</div>

		{#if benchmarks}
			<div class="flex flex-wrap items-center gap-2 text-[11px] font-mono-num">
				<span class="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-emerald-500/30 text-emerald-300">
					NBG Refi: <strong>{benchmarks.nbg_refinancing_pct}%</strong>
				</span>
				<span class="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-cyan-300">
					SOFR: <strong>{benchmarks.sofr_pct}%</strong>
				</span>
				<span class="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-200">
					EURIBOR 6M: <strong>{benchmarks.euribor_6m_pct}%</strong>
				</span>
				<span class="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-300">
					USD/GEL <strong>{benchmarks.fx.USD_GEL}</strong> · EUR/GEL <strong>{benchmarks.fx.EUR_GEL}</strong>
				</span>
			</div>
		{/if}
	</div>

	<!-- Primary Tabs -->
	<div class="flex flex-wrap items-center gap-2 border-b border-slate-800/80 pb-3">
		<button
			type="button"
			onclick={() => (activeTab = 'calculator')}
			class="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold cursor-pointer {activeTab === 'calculator'
				? 'bg-emerald-500/15 border border-emerald-500/40 text-emerald-300'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<Calculator class="w-3.5 h-3.5" /> Flexible Calculator
		</button>
		<button
			type="button"
			onclick={() => {
				activeTab = 'compare';
				if (stagedOffers.length === 0) loadSampleCompare();
			}}
			class="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold cursor-pointer {activeTab === 'compare'
				? 'bg-cyan-500/15 border border-cyan-500/40 text-cyan-200'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<Scale class="w-3.5 h-3.5" /> Compare Bank Offers ({stagedOffers.length}/3)
		</button>
		<button
			type="button"
			onclick={() => (activeTab = 'tracked')}
			class="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold cursor-pointer {activeTab === 'tracked'
				? 'bg-amber-500/15 border border-amber-500/40 text-amber-200'
				: 'bg-slate-900/70 border border-slate-800 text-slate-400 hover:text-white'}"
		>
			<Layers class="w-3.5 h-3.5" /> My Tracked Loans ({trackedLoans.length})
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

	{#if activeTab === 'calculator'}
		<!-- 1-Click Georgian Bank Presets -->
		{#if benchmarks}
			<div class="flex flex-wrap items-center gap-1.5">
				<span class="text-[11px] font-semibold text-slate-400 mr-1">Georgian Bank Presets:</span>
				{#each benchmarks.presets as preset}
					<button
						type="button"
						onclick={() => applyPreset(preset)}
						class="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 hover:border-emerald-500/40 text-[11px] text-slate-300 hover:text-white transition cursor-pointer"
					>
						{preset.name}
					</button>
				{/each}
			</div>
		{/if}

		<!-- Split-Screen Flexible Studio -->
		<div class="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
			<!-- Left Column: Ultra-Flexible Inputs -->
			<div class="xl:col-span-5 space-y-4">
				<!-- Core Loan Terms -->
				<div class="card-surface rounded-2xl p-5 space-y-4">
					<div class="flex items-center justify-between">
						<h2 class="text-sm font-bold text-white">1. Loan Terms &amp; Currency</h2>
						<div class="flex rounded-lg overflow-hidden border border-slate-700 text-[11px] font-bold">
							{#each ['GEL', 'USD', 'EUR'] as c}
								<button
									type="button"
									onclick={() => {
										currency = c;
										if (c === 'GEL' && rateType !== 'fixed') handleIndexChange('nbg_refi');
										else if (c === 'USD' && rateType !== 'fixed') handleIndexChange('sofr');
										else if (c === 'EUR' && rateType !== 'fixed') handleIndexChange('euribor');
										else scheduleSim();
									}}
									class="px-2.5 py-1 cursor-pointer {currency === c ? 'bg-emerald-500 text-slate-950' : 'bg-slate-900 text-slate-400 hover:text-white'}"
								>
									{c}
								</button>
							{/each}
						</div>
					</div>

					<div class="grid grid-cols-2 gap-3 text-xs">
						<label class="space-y-1">
							<span class="text-slate-400">Loan Name</span>
							<input bind:value={scenarioName} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Bank / Lender</span>
							<input bind:value={lenderName} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
						</label>
					</div>

					<div class="grid grid-cols-2 gap-3 text-xs">
						<label class="space-y-1">
							<span class="text-slate-400">Property / Total Price ({currency})</span>
							<input type="number" step="5000" min="1000" bind:value={assetPrice} oninput={scheduleSim} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Down Payment ({downPct}%)</span>
							<input type="number" step="1000" min="0" bind:value={downPayment} oninput={scheduleSim} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
					</div>

					<div class="flex items-center justify-between text-[11px] bg-slate-900/70 px-3 py-2 rounded-xl border border-slate-800">
						<span class="text-slate-400">Loan Principal Borrowed: <strong class="font-mono-num text-white">{formatMoney(principal, currency)}</strong></span>
						<div class="flex gap-1">
							{#each [0, 10, 20, 30] as pct}
								<button
									type="button"
									onclick={() => {
										downPayment = Math.round((assetPrice * pct) / 100);
										scheduleSim();
									}}
									class="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300 cursor-pointer"
								>
									{pct}%
								</button>
							{/each}
						</div>
					</div>

					<div class="space-y-1.5 text-xs">
						<div class="flex justify-between">
							<span class="text-slate-400">Loan Term</span>
							<span class="font-mono-num font-bold text-white">{termMonths} months ({(termMonths / 12).toFixed(1)} yrs)</span>
						</div>
						<input type="range" min="6" max="360" step="6" bind:value={termMonths} oninput={scheduleSim} class="w-full accent-emerald-500" />
					</div>

					<!-- Repayment Method -->
					<div class="grid grid-cols-2 gap-2 text-xs">
						<button
							type="button"
							onclick={() => {
								repaymentMethod = 'annuity';
								scheduleSim();
							}}
							class="p-2.5 rounded-xl border text-left cursor-pointer {repaymentMethod === 'annuity'
								? 'bg-emerald-500/15 border-emerald-500/40 text-white'
								: 'bg-slate-900/70 border-slate-800 text-slate-400'}"
						>
							<div class="font-bold">Annuity (ანუიტეტი)</div>
							<div class="text-[10px] text-slate-400">Equal monthly payments</div>
						</button>
						<button
							type="button"
							onclick={() => {
								repaymentMethod = 'differentiated';
								scheduleSim();
							}}
							class="p-2.5 rounded-xl border text-left cursor-pointer {repaymentMethod === 'differentiated'
								? 'bg-emerald-500/15 border-emerald-500/40 text-white'
								: 'bg-slate-900/70 border-slate-800 text-slate-400'}"
						>
							<div class="font-bold">Differentiated (დიფერენც.)</div>
							<div class="text-[10px] text-slate-400">Lower total interest</div>
						</button>
					</div>
				</div>

				<!-- Interest Rate Structure (Fixed / Floating / Hybrid) -->
				<div class="card-surface rounded-2xl p-5 space-y-3.5 text-xs">
					<div class="flex items-center justify-between">
						<h2 class="text-sm font-bold text-white">2. Interest Rate Structure</h2>
						<div class="flex rounded-lg overflow-hidden border border-slate-700 text-[10px] font-bold">
							{#each [
								{ id: 'fixed', label: 'Fixed' },
								{ id: 'floating', label: 'Floating' },
								{ id: 'hybrid', label: 'Hybrid Step' }
							] as rt}
								<button
									type="button"
									onclick={() => {
										rateType = rt.id as 'fixed' | 'floating' | 'hybrid';
										scheduleSim();
									}}
									class="px-2.5 py-1 cursor-pointer {rateType === rt.id ? 'bg-cyan-500 text-slate-950' : 'bg-slate-900 text-slate-400'}"
								>
									{rt.label}
								</button>
							{/each}
						</div>
					</div>

					{#if rateType === 'fixed'}
						<label class="block space-y-1">
							<span class="text-slate-400">Fixed Annual Nominal Rate (%)</span>
							<input type="number" step="0.1" min="0" max="60" bind:value={nominalRatePct} oninput={scheduleSim} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
					{:else if rateType === 'floating'}
						<div class="grid grid-cols-3 gap-2">
							<label class="space-y-1">
								<span class="text-slate-400">Index</span>
								<select
									value={indexName}
									onchange={(e) => handleIndexChange((e.currentTarget as HTMLSelectElement).value as 'nbg_refi' | 'sofr' | 'euribor' | 'none')}
									class="w-full px-2 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white"
								>
									<option value="nbg_refi">NBG Refi</option>
									<option value="sofr">SOFR (USD)</option>
									<option value="euribor">EURIBOR</option>
								</select>
							</label>
							<label class="space-y-1">
								<span class="text-slate-400">Index %</span>
								<input type="number" step="0.05" bind:value={indexRatePct} oninput={scheduleSim} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
							</label>
							<label class="space-y-1">
								<span class="text-slate-400">Bank Margin %</span>
								<input type="number" step="0.1" bind:value={spreadPct} oninput={scheduleSim} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
							</label>
						</div>
						<div class="text-[11px] text-cyan-300 font-mono-num">
							Active Starting Nominal Rate: <strong>{(indexRatePct + spreadPct).toFixed(2)}%</strong> ({indexName.toUpperCase()} + Spread)
						</div>
					{:else}
						<div class="grid grid-cols-3 gap-2">
							<label class="space-y-1">
								<span class="text-slate-400">Intro Fixed %</span>
								<input type="number" step="0.1" bind:value={nominalRatePct} oninput={scheduleSim} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
							</label>
							<label class="space-y-1">
								<span class="text-slate-400">Fixed Months</span>
								<input type="number" step="6" min="6" max="240" bind:value={hybridFixedMonths} oninput={scheduleSim} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
							</label>
							<label class="space-y-1">
								<span class="text-slate-400">Afterwards %</span>
								<input type="number" step="0.1" bind:value={hybridFollowupRatePct} oninput={scheduleSim} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
							</label>
						</div>
					{/if}
				</div>

				<!-- Hidden Fees, Insurance & Grace Period -->
				<div class="card-surface rounded-2xl p-5 space-y-3 text-xs">
					<h2 class="text-sm font-bold text-white">3. Bank Fees, Insurance &amp; Grace Period</h2>
					<div class="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
						<label class="space-y-1">
							<span class="text-slate-400">Origination %</span>
							<input type="number" step="0.1" min="0" bind:value={originationFeePct} oninput={scheduleSim} class="w-full px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Notary/Appraisal</span>
							<input type="number" step="50" min="0" bind:value={notaryAppraisalFee} oninput={scheduleSim} class="w-full px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Insurance %/mo</span>
							<input type="number" step="0.005" min="0" bind:value={monthlyInsurancePct} oninput={scheduleSim} class="w-full px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Early Payoff Fee %</span>
							<input type="number" step="0.25" min="0" max="5" bind:value={earlyRepaymentFeePct} oninput={scheduleSim} class="w-full px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Grace Months</span>
							<input type="number" min="0" max="24" bind:value={graceMonths} oninput={scheduleSim} class="w-full px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Grace Mode</span>
							<select bind:value={graceMode} onchange={scheduleSim} class="w-full px-2 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-white">
								<option value="interest_only">Interest Only</option>
								<option value="deferred_capitalized">Capitalized</option>
							</select>
						</label>
					</div>
				</div>

				<!-- Early Payoff & Lump-Sum Simulator -->
				<div class="card-surface rounded-2xl p-5 space-y-3 text-xs border-emerald-500/20">
					<h2 class="text-sm font-bold text-white">4. Early Payoff &amp; Lump-Sum Simulator (წინსწრებით დაფარვა)</h2>
					<div class="grid grid-cols-2 gap-2.5">
						<label class="space-y-1">
							<span class="text-slate-400">Extra Monthly ({currency})</span>
							<input type="number" step="100" min="0" bind:value={extraMonthlyPayment} oninput={scheduleSim} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
						</label>
						<label class="space-y-1">
							<span class="text-slate-400">Prepayment Strategy</span>
							<select bind:value={extraPaymentStrategy} onchange={scheduleSim} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white">
								<option value="shorten_term">Shorten Term (ვადა)</option>
								<option value="reduce_payment">Lower Monthly Payment</option>
							</select>
						</label>
					</div>

					<!-- Add Lump Sum -->
					<div class="pt-2 border-t border-slate-800 space-y-2">
						<div class="text-[11px] text-slate-400 font-semibold">One-Time Lump Sums (Bonuses / Savings)</div>
						<div class="grid grid-cols-12 gap-1.5">
							<input type="number" min="1" max={termMonths} bind:value={newLumpMonth} placeholder="Mo #" class="col-span-3 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono-num" />
							<input type="number" min="100" step="500" bind:value={newLumpAmount} placeholder="Amount" class="col-span-4 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono-num" />
							<input type="text" bind:value={newLumpLabel} placeholder="Label" class="col-span-3 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-white" />
							<button type="button" onclick={addLumpSum} class="col-span-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold cursor-pointer">
								+ Add
							</button>
						</div>
						{#if lumpSums.length > 0}
							<div class="space-y-1">
								{#each lumpSums as ls, idx}
									<div class="flex items-center justify-between px-2.5 py-1.5 rounded-lg bg-slate-900/90 border border-slate-800 text-[11px]">
										<span>Month <strong>#{ls.month}</strong> · {ls.label} · <strong class="font-mono-num text-emerald-300">{formatMoney(ls.amount, currency)}</strong></span>
										<button type="button" onclick={() => removeLumpSum(idx)} class="text-slate-500 hover:text-rose-400 cursor-pointer">✕</button>
									</div>
								{/each}
							</div>
						{/if}
					</div>
				</div>
			</div>

			<!-- Right Column: Live Executive Results, PTI Check, Stress Tests & Schedule -->
			<div class="xl:col-span-7 space-y-4">
				{#if sim}
					<!-- Action Toolbar -->
					<div class="flex flex-wrap items-center justify-between gap-2">
						<span class="text-xs text-slate-400">
							{loadingSim ? 'Recalculating exact IRR...' : `Payoff Date: ${sim.payoff_date} (${sim.actual_months} months)`}
						</span>
						<div class="flex flex-wrap items-center gap-2">
							<button
								type="button"
								onclick={addToCompare}
								class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-300 cursor-pointer"
							>
								<Scale class="w-3.5 h-3.5" /> + Compare
							</button>
							<button
								type="button"
								onclick={exportCsv}
								class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-slate-200 cursor-pointer"
							>
								<Download class="w-3.5 h-3.5" /> CSV
							</button>
							<button
								type="button"
								onclick={() => (showSaveModal = true)}
								class="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer"
							>
								<Plus class="w-3.5 h-3.5" /> Take / Track Loan
							</button>
						</div>
					</div>

					<!-- 4 Hero KPI Cards -->
					<div class="grid grid-cols-2 lg:grid-cols-4 gap-3">
						<div class="card-surface rounded-2xl p-4 border-emerald-500/30">
							<div class="text-[10px] uppercase tracking-wider text-slate-400">Monthly Payment</div>
							<div class="text-xl font-bold font-mono-num text-white mt-1">
								{formatMoney(sim.monthly_payment, sim.currency)}
							</div>
							{#if sim.currency !== 'GEL'}
								<div class="text-[10px] font-mono-num text-cyan-300 mt-0.5">
									≈ {formatMoney(sim.stress_tests.monthly_payment_gel, 'GEL')}/mo
								</div>
							{:else if repaymentMethod === 'differentiated'}
								<div class="text-[10px] font-mono-num text-slate-400 mt-0.5">
									Drops to {formatMoney(sim.min_monthly_payment, sim.currency)}
								</div>
							{:else}
								<div class="text-[10px] text-slate-500 mt-0.5">Incl. insurance</div>
							{/if}
						</div>

						<div class="card-surface rounded-2xl p-4 border-amber-500/25">
							<div class="text-[10px] uppercase tracking-wider text-slate-400">Effective APR (ეფექტური)</div>
							<div class="text-xl font-bold font-mono-num text-amber-300 mt-1">
								{sim.effective_apr_pct.toFixed(2)}%
							</div>
							<div class="text-[10px] font-mono-num text-slate-400 mt-0.5">
								Nominal: {sim.nominal_rate_pct.toFixed(2)}% (+{(sim.effective_apr_pct - sim.nominal_rate_pct).toFixed(2)}%)
							</div>
						</div>

						<div class="card-surface rounded-2xl p-4">
							<div class="text-[10px] uppercase tracking-wider text-slate-400">Total Cost of Credit</div>
							<div class="text-xl font-bold font-mono-num text-rose-300 mt-1">
								{formatMoney(sim.total_cost_of_credit, sim.currency)}
							</div>
							<div class="text-[10px] font-mono-num text-slate-400 mt-0.5">
								Int: {formatMoney(sim.total_interest, sim.currency)} · Fees: {formatMoney(sim.upfront_fees + sim.total_insurance, sim.currency)}
							</div>
						</div>

						<div class="card-surface rounded-2xl p-4 {sim.early_payoff_impact.has_extras ? 'border-emerald-500/40' : ''}">
							<div class="text-[10px] uppercase tracking-wider text-slate-400">
								{sim.early_payoff_impact.has_extras ? 'Early-Payoff Net Saved' : 'Total Repaid'}
							</div>
							{#if sim.early_payoff_impact.has_extras}
								<div class="text-xl font-bold font-mono-num text-emerald-400 mt-1">
									{formatMoney(sim.early_payoff_impact.net_savings_after_fees, sim.currency)}
								</div>
								<div class="text-[10px] text-emerald-300 mt-0.5">
									{sim.early_payoff_impact.months_saved} mo shaved off (after fees)
								</div>
							{:else}
								<div class="text-xl font-bold font-mono-num text-white mt-1">
									{formatMoney(sim.total_paid, sim.currency)}
								</div>
								<div class="text-[10px] text-slate-500 mt-0.5">Add extra payments to save</div>
							{/if}
						</div>
					</div>

					<!-- Real Financinio Affordability & NBG PTI Approval Check -->
					{#if sim.affordability}
						{@const aff = sim.affordability}
						<div class="card-surface rounded-2xl p-5 space-y-3 {aff.cfo_verdict === 'comfortable' ? 'border-emerald-500/35' : aff.cfo_verdict === 'high_risk' ? 'border-rose-500/40' : 'border-amber-500/35'}">
							<div class="flex flex-wrap items-center justify-between gap-2">
								<div class="flex items-center gap-2">
									{#if aff.cfo_verdict === 'comfortable'}
										<ShieldCheck class="w-4 h-4 text-emerald-400" />
									{:else}
										<AlertTriangle class="w-4 h-4 text-amber-400" />
									{/if}
									<h3 class="text-sm font-bold text-white">Live Financinio Affordability &amp; Georgia NBG PTI Check</h3>
								</div>
								<div class="flex items-center gap-2">
									<span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase {aff.cfo_verdict === 'comfortable'
										? 'bg-emerald-500/20 text-emerald-300'
										: aff.cfo_verdict === 'high_risk'
											? 'bg-rose-500/20 text-rose-300'
											: 'bg-amber-500/20 text-amber-300'}">
										{aff.cfo_verdict.replace('_', ' ')} · Bank Approval: {aff.approval_likelihood}
									</span>
									<button
										type="button"
										onclick={() =>
											goto(
												`/advisor?q=${encodeURIComponent(
													`Audit this ${lenderName} ${loanType} loan: principal ${principal} ${currency} for ${termMonths} months, nominal ${sim?.nominal_rate_pct}%, true effective APR ${sim?.effective_apr_pct}%, monthly payment ${sim?.monthly_payment} ${currency}. My PTI becomes ${aff.total_pti_pct}% vs NBG ${aff.nbg_max_pti_pct}% cap. Should I take it, negotiate fees, or change currency/term?`
												)}`
											)}
										class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-[11px] font-bold text-emerald-300 cursor-pointer"
									>
										<Sparkles class="w-3 h-3" /> Ask Luna
									</button>
								</div>
							</div>

							<div class="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono-num">
								<div class="p-2.5 rounded-xl bg-slate-900/70">
									<div class="text-[10px] font-sans text-slate-400">Your Avg Income</div>
									<div class="font-bold text-white mt-0.5">{formatMoney(aff.avg_monthly_income_base, aff.base_currency)}</div>
								</div>
								<div class="p-2.5 rounded-xl bg-slate-900/70">
									<div class="text-[10px] font-sans text-slate-400">Total PTI vs NBG Cap</div>
									<div class="font-bold mt-0.5 {aff.total_pti_pct > aff.nbg_max_pti_pct ? 'text-rose-400' : 'text-emerald-300'}">
										{aff.total_pti_pct}% / {aff.nbg_max_pti_pct}%
									</div>
								</div>
								<div class="p-2.5 rounded-xl bg-slate-900/70">
									<div class="text-[10px] font-sans text-slate-400">Post-Loan Surplus</div>
									<div class="font-bold mt-0.5 {aff.post_loan_monthly_surplus < 0 ? 'text-rose-400' : 'text-cyan-300'}">
										{formatMoney(aff.post_loan_monthly_surplus, aff.base_currency)}/mo
									</div>
								</div>
								<div class="p-2.5 rounded-xl bg-slate-900/70">
									<div class="text-[10px] font-sans text-slate-400">Post-Down-Pmt Runway</div>
									<div class="font-bold text-white mt-0.5">{aff.post_loan_runway_months} mo</div>
								</div>
							</div>

							<div class="space-y-1 text-[11px] text-slate-300">
								{#each aff.reasons as r}
									<div>• {r}</div>
								{/each}
							</div>
						</div>
					{/if}

					<!-- Stress Tests: Floating Rate Hikes & FX Depreciation -->
					{#if sim.stress_tests.rate_shocks.length > 0 || sim.stress_tests.fx_shocks.length > 0}
						<div class="grid grid-cols-1 md:grid-cols-2 gap-4">
							{#if sim.stress_tests.rate_shocks.length > 0}
								<div class="card-surface rounded-2xl p-4 space-y-2.5">
									<h3 class="text-xs font-bold text-white flex items-center gap-1.5">
										<TrendingUp class="w-3.5 h-3.5 text-amber-400" /> Floating Rate-Hike Stress Test
									</h3>
									<div class="space-y-1.5 text-[11px] font-mono-num">
										{#each sim.stress_tests.rate_shocks as rs}
											<div class="flex items-center justify-between px-2.5 py-1.5 rounded-lg bg-slate-900/80">
												<span class="text-amber-300 font-bold">+{rs.shock_pct}% ({rs.new_rate_pct}%)</span>
												<span class="text-white">{formatMoney(rs.new_monthly_payment, sim.currency)}/mo</span>
												<span class="text-rose-300">+{formatMoney(rs.monthly_delta, sim.currency)}</span>
											</div>
										{/each}
									</div>
								</div>
							{/if}

							{#if sim.stress_tests.fx_shocks.length > 0}
								<div class="card-surface rounded-2xl p-4 space-y-2.5">
									<h3 class="text-xs font-bold text-white flex items-center gap-1.5">
										<Landmark class="w-3.5 h-3.5 text-rose-400" /> GEL FX Depreciation Shock ({sim.currency}/GEL)
									</h3>
									<div class="space-y-1.5 text-[11px] font-mono-num">
										{#each sim.stress_tests.fx_shocks as fx}
											<div class="flex items-center justify-between px-2.5 py-1.5 rounded-lg bg-slate-900/80">
												<span class="text-rose-300 font-bold">+{fx.depreciation_pct}% ({fx.new_fx_rate})</span>
												<span class="text-white">{formatMoney(fx.monthly_payment_gel, 'GEL')}/mo</span>
												<span class="text-amber-300">+{formatMoney(fx.monthly_delta_gel, 'GEL')}</span>
											</div>
										{/each}
									</div>
								</div>
							{/if}
						</div>
					{/if}

					<!-- Visual Principal vs Interest Chart + Amortization Schedule -->
					<div class="card-surface rounded-2xl overflow-hidden">
						<div class="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
							<h3 class="text-sm font-bold text-white">Amortization Schedule &amp; Principal vs. Interest</h3>
							<div class="flex rounded-lg overflow-hidden border border-slate-700 text-[11px] font-bold">
								<button type="button" onclick={() => (scheduleView = 'yearly')} class="px-3 py-1 cursor-pointer {scheduleView === 'yearly' ? 'bg-emerald-500 text-slate-950' : 'bg-slate-900 text-slate-400'}">
									Year-by-Year ({sim.yearly_summary.length}y)
								</button>
								<button type="button" onclick={() => (scheduleView = 'monthly')} class="px-3 py-1 cursor-pointer {scheduleView === 'monthly' ? 'bg-emerald-500 text-slate-950' : 'bg-slate-900 text-slate-400'}">
									Month-by-Month ({sim.schedule.length}m)
								</button>
							</div>
						</div>

						<!-- Yearly Stacked Bar Visual -->
						{#if sim.yearly_summary.length > 0}
							{@const maxYrPaid = Math.max(...sim.yearly_summary.map((y) => y.total_paid), 1)}
							<div class="px-5 pt-4 pb-2 border-b border-slate-800/70 space-y-2">
								<div class="flex items-center gap-4 text-[10px] text-slate-400">
									<span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-xs bg-emerald-500"></span> Principal Paid</span>
									<span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-xs bg-rose-500/80"></span> Interest</span>
									<span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-xs bg-amber-400/80"></span> Insurance / Fees</span>
								</div>
								<div class="flex items-end gap-1.5 h-28 pt-2">
									{#each sim.yearly_summary.slice(0, 25) as yr}
										{@const pH = Math.max(2, (yr.principal / maxYrPaid) * 100)}
										{@const iH = Math.max(1, (yr.interest / maxYrPaid) * 100)}
										<div class="flex-1 flex flex-col justify-end h-full group relative" title="Year {yr.year_num} ({yr.calendar_year}): Principal {formatMoney(yr.principal, sim.currency)} · Interest {formatMoney(yr.interest, sim.currency)}">
											<div class="w-full bg-rose-500/75 rounded-t-xs" style="height: {iH}%"></div>
											<div class="w-full bg-emerald-500 rounded-b-xs" style="height: {pH}%"></div>
											<div class="text-[9px] text-slate-500 text-center mt-1 font-mono-num">Y{yr.year_num}</div>
										</div>
									{/each}
								</div>
							</div>
						{/if}

						<!-- Amortization Table -->
						<div class="overflow-x-auto max-h-[360px] overflow-y-auto">
							{#if scheduleView === 'yearly'}
								<table class="w-full text-xs">
									<thead class="bg-slate-900/90 text-slate-400 text-[10px] uppercase sticky top-0">
										<tr>
											<th class="text-left px-4 py-2">Year</th>
											<th class="text-right px-3 py-2">Principal Paid</th>
											<th class="text-right px-3 py-2">Interest Paid</th>
											<th class="text-right px-3 py-2">Ins. &amp; Fees</th>
											<th class="text-right px-4 py-2">Ending Balance</th>
										</tr>
									</thead>
									<tbody class="divide-y divide-slate-800/60 font-mono-num">
										{#each sim.yearly_summary as yr}
											<tr class="hover:bg-slate-900/40">
												<td class="px-4 py-2 font-sans font-semibold text-white">Year {yr.year_num} ({yr.calendar_year})</td>
												<td class="px-3 py-2 text-right text-emerald-300">{formatMoney(yr.principal, sim.currency)}</td>
												<td class="px-3 py-2 text-right text-rose-300">{formatMoney(yr.interest, sim.currency)}</td>
												<td class="px-3 py-2 text-right text-amber-300">{formatMoney(yr.insurance_and_fees, sim.currency)}</td>
												<td class="px-4 py-2 text-right font-bold text-white">{formatMoney(yr.ending_balance, sim.currency)}</td>
											</tr>
										{/each}
									</tbody>
								</table>
							{:else}
								<table class="w-full text-xs">
									<thead class="bg-slate-900/90 text-slate-400 text-[10px] uppercase sticky top-0">
										<tr>
											<th class="text-left px-3 py-2"># / Date</th>
											<th class="text-right px-2 py-2">Rate</th>
											<th class="text-right px-2 py-2">Payment</th>
											<th class="text-right px-2 py-2">Principal</th>
											<th class="text-right px-2 py-2">Interest</th>
											<th class="text-right px-2 py-2">Extra</th>
											<th class="text-right px-3 py-2">Balance</th>
										</tr>
									</thead>
									<tbody class="divide-y divide-slate-800/60 font-mono-num">
										{#each sim.schedule as row}
											<tr class="hover:bg-slate-900/40">
												<td class="px-3 py-1.5 text-slate-300">#{row.month} <span class="text-slate-500">{row.date}</span></td>
												<td class="px-2 py-1.5 text-right text-slate-400">{row.rate_pct}%</td>
												<td class="px-2 py-1.5 text-right text-white font-semibold">{formatMoney(row.payment, sim.currency)}</td>
												<td class="px-2 py-1.5 text-right text-emerald-300">{formatMoney(row.principal, sim.currency)}</td>
												<td class="px-2 py-1.5 text-right text-rose-300">{formatMoney(row.interest, sim.currency)}</td>
												<td class="px-2 py-1.5 text-right text-cyan-300">{row.extra_payment > 0 ? formatMoney(row.extra_payment, sim.currency) : '—'}</td>
												<td class="px-3 py-1.5 text-right text-white font-bold">{formatMoney(row.remaining_balance, sim.currency)}</td>
											</tr>
										{/each}
									</tbody>
								</table>
							{/if}
						</div>
					</div>
				{/if}
			</div>
		</div>
	{:else if activeTab === 'compare'}
		<!-- Side-by-Side Bank Offer Comparator -->
		<div class="card-surface rounded-2xl p-5 space-y-4">
			<div class="flex flex-wrap items-center justify-between gap-3">
				<div>
					<h2 class="text-base font-bold text-white">Compare Up to 3 Bank Offers Side-by-Side</h2>
					<p class="text-xs text-slate-400">
						Click <strong>+ Compare</strong> in the calculator to stage offers, or load 3 Georgian bank mortgages instantly.
					</p>
				</div>
				<div class="flex gap-2">
					<button
						type="button"
						onclick={loadSampleCompare}
						class="px-3 py-1.5 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-xs font-bold text-cyan-200 cursor-pointer"
					>
						Load BOG Float vs TBC Fixed vs EUR
					</button>
					{#if stagedOffers.length > 0}
						<button
							type="button"
							onclick={() => {
								stagedOffers = [];
								compareResult = null;
							}}
							class="px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-400 hover:text-white cursor-pointer"
						>
							Clear
						</button>
					{/if}
				</div>
			</div>

			{#if comparing}
				<div class="py-10 text-center text-xs text-slate-400">Comparing bank offers...</div>
			{:else if compareResult}
				<div class="grid grid-cols-1 md:grid-cols-3 gap-4">
					{#each compareResult.offers as off}
						<div class="p-4 rounded-2xl bg-slate-900/80 border {compareResult.winners.lowest_total_cost === off.slot ? 'border-emerald-500/50' : 'border-slate-800'} space-y-3">
							<div>
								<div class="flex items-center justify-between gap-1">
									<span class="text-[10px] font-bold uppercase text-slate-400">{off.lender_name}</span>
									{#if compareResult.winners.lowest_total_cost === off.slot}
										<span class="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">Cheapest Overall</span>
									{/if}
								</div>
								<div class="text-sm font-bold text-white mt-0.5">{off.name}</div>
							</div>

							<div class="space-y-1.5 text-xs font-mono-num">
								<div class="flex justify-between">
									<span class="font-sans text-slate-400">Monthly Payment</span>
									<strong class="text-white">{formatMoney(off.monthly_payment, off.currency)}</strong>
								</div>
								<div class="flex justify-between">
									<span class="font-sans text-slate-400">Monthly ({compareResult.base_currency})</span>
									<strong class="{compareResult.winners.lowest_monthly === off.slot ? 'text-emerald-400' : 'text-cyan-300'}">{formatMoney(off.monthly_payment_base, compareResult.base_currency)}</strong>
								</div>
								<div class="flex justify-between">
									<span class="font-sans text-slate-400">Nominal / Effective APR</span>
									<strong class="{compareResult.winners.lowest_effective_apr === off.slot ? 'text-emerald-400' : 'text-amber-300'}">{off.nominal_rate_pct}% / {off.effective_apr_pct}%</strong>
								</div>
								<div class="flex justify-between">
									<span class="font-sans text-slate-400">Total Interest</span>
									<strong class="text-rose-300">{formatMoney(off.total_interest, off.currency)}</strong>
								</div>
								<div class="flex justify-between pt-1.5 border-t border-slate-800">
									<span class="font-sans text-slate-300 font-semibold">Total Cost ({compareResult.base_currency})</span>
									<strong class="text-white">{formatMoney(off.total_paid_base, compareResult.base_currency)}</strong>
								</div>
							</div>

							<div class="flex flex-wrap gap-1.5 pt-1 text-[10px]">
								<span class="px-2 py-0.5 rounded bg-slate-800 text-slate-300 uppercase">{off.rate_type}</span>
								<span class="px-2 py-0.5 rounded bg-slate-800 text-slate-300 uppercase">{off.repayment_method}</span>
								{#if off.fx_risk}<span class="px-2 py-0.5 rounded bg-rose-500/15 text-rose-300">FX Risk</span>{/if}
								{#if off.rate_risk}<span class="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300">Rate Risk</span>{/if}
							</div>
						</div>
					{/each}
				</div>
			{:else}
				<div class="py-10 text-center text-xs text-slate-500">Stage at least 2 offers to compare side-by-side.</div>
			{/if}
		</div>
	{:else}
		<!-- My Tracked Loans -->
		<div class="space-y-4">
			{#if trackedLoans.length === 0}
				<div class="card-surface rounded-2xl p-10 text-center space-y-2">
					<Wallet class="w-8 h-8 text-slate-600 mx-auto" />
					<p class="text-sm font-bold text-white">No tracked bank loans yet</p>
					<p class="text-xs text-slate-400">
						Configure any loan in the Flexible Calculator and click <strong>Take / Track Loan</strong> to auto-add it to your Accounts, Net Worth, and 30-Day Cash Flow Calendar.
					</p>
				</div>
			{:else}
				<div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
					{#each trackedLoans as loan}
						<div class="card-surface rounded-2xl p-5 space-y-3.5">
							<div class="flex items-start justify-between gap-2">
								<div>
									<div class="flex items-center gap-2 flex-wrap">
										<h3 class="text-sm font-bold text-white">{loan.name}</h3>
										<span class="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase {loan.status === 'paid_off' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-cyan-500/15 text-cyan-300'}">
											{loan.status.replace('_', ' ')}
										</span>
									</div>
									<div class="text-[11px] text-slate-400 mt-0.5">
										{loan.lender_name} · {loan.rate_type} ({loan.nominal_rate_pct}% nom / <strong class="text-amber-300">{loan.computed_effective_apr_pct}% eff</strong>)
									</div>
								</div>
								<button type="button" onclick={() => handleDeleteTracked(loan)} class="p-1.5 text-slate-500 hover:text-rose-400 cursor-pointer" title="Delete loan">
									<Trash2 class="w-4 h-4" />
								</button>
							</div>

							<div class="space-y-1">
								<div class="flex justify-between text-xs font-mono-num">
									<span class="text-slate-400">Remaining: <strong class="text-white">{formatMoney(loan.remaining_balance, loan.currency)}</strong></span>
									<span class="text-emerald-300 font-bold">{loan.paid_progress_pct}% paid off</span>
								</div>
								<div class="h-2 rounded-full bg-slate-800 overflow-hidden">
									<div class="h-full bg-emerald-500 rounded-full" style="width: {Math.min(100, Math.max(2, loan.paid_progress_pct))}%"></div>
								</div>
							</div>

							<div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-xs">
								<div class="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
									<span class="font-mono-num text-white font-bold">{formatMoney(loan.computed_monthly_payment, loan.currency)}/mo</span>
									{#if loan.account_id}
										<span class="inline-flex items-center gap-1 text-emerald-300"><CheckCircle2 class="w-3 h-3" /> In Net Worth</span>
									{/if}
									{#if loan.recurring_item_id}
										<span class="inline-flex items-center gap-1 text-cyan-300"><CheckCircle2 class="w-3 h-3" /> On Calendar</span>
									{/if}
								</div>
								{#if loan.status !== 'paid_off'}
									<button
										type="button"
										onclick={() => {
											extraPayTarget = loan;
											extraPayAmt = '';
										}}
										class="px-3 py-1.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-[11px] font-bold text-emerald-300 cursor-pointer"
									>
										+ Log Extra Payment
									</button>
								{/if}
							</div>
						</div>
					{/each}
				</div>
			{/if}
		</div>
	{/if}
</div>

<!-- Save / Activate Tracked Loan Modal -->
{#if showSaveModal && sim}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (showSaveModal = false)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<form onsubmit={handleSaveLoan} class="relative z-10 w-full max-w-md rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-4 shadow-2xl">
			<div class="flex items-center justify-between">
				<h3 class="text-sm font-bold text-white">Take &amp; Track Loan in Financinio</h3>
				<button type="button" onclick={() => (showSaveModal = false)} class="text-slate-400 hover:text-white cursor-pointer"><X class="w-4 h-4" /></button>
			</div>
			<div class="p-3 rounded-xl bg-slate-900 border border-slate-800 text-xs space-y-1 font-mono-num">
				<div class="font-sans font-bold text-white">{scenarioName} ({lenderName})</div>
				<div class="text-slate-300">Principal: {formatMoney(sim.principal, sim.currency)} · {sim.actual_months} mo</div>
				<div class="text-emerald-300">Monthly: {formatMoney(sim.monthly_payment, sim.currency)} · Eff. APR: {sim.effective_apr_pct}%</div>
			</div>

			<label class="flex items-start gap-2.5 text-xs text-slate-200 cursor-pointer">
				<input type="checkbox" bind:checked={activateInLedger} class="mt-0.5 rounded" />
				<span>
					<strong>Activate in Financinio Ledger</strong> — auto-creates a Loan Liability account (updates Net Worth) and adds the monthly bill to your 30-Day Cash Flow Calendar &amp; Notification Bell.
				</span>
			</label>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Notes (optional)</span>
				<input bind:value={loanNotes} placeholder="Contract #, branch manager, collateral..." class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
			</label>

			<div class="flex justify-end gap-2">
				<button type="button" onclick={() => (showSaveModal = false)} class="px-3.5 py-2 rounded-xl bg-slate-900 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={savingLoan} class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer">
					{savingLoan ? 'Saving...' : activateInLedger ? 'Activate & Track Loan' : 'Save Draft Offer'}
				</button>
			</div>
		</form>
	</div>
{/if}

<!-- Record Extra Payment Modal -->
{#if extraPayTarget}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (extraPayTarget = null)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<form onsubmit={handleRecordExtra} class="relative z-10 w-full max-w-sm rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-3.5 shadow-2xl">
			<h3 class="text-sm font-bold text-white">Log Extra Principal Payment</h3>
			<p class="text-xs text-slate-400">
				Reduces remaining balance on <strong class="text-white">{extraPayTarget.name}</strong> (currently {formatMoney(extraPayTarget.remaining_balance, extraPayTarget.currency)}) and syncs your linked Liability account.
			</p>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Amount ({extraPayTarget.currency})</span>
				<input type="number" step="0.01" min="1" required bind:value={extraPayAmt} placeholder="5000.00" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
			</label>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Note</span>
				<input bind:value={extraPayNote} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
			</label>
			<div class="flex justify-end gap-2">
				<button type="button" onclick={() => (extraPayTarget = null)} class="px-3.5 py-2 rounded-xl bg-slate-900 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={recordingExtra} class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer">
					{recordingExtra ? 'Saving...' : 'Apply Payment'}
				</button>
			</div>
		</form>
	</div>
{/if}
