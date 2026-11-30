export interface User {
	id: string;
	email: string;
	full_name: string;
	base_currency: string;
	fiscal_start_day: number;
	role: 'user' | 'admin';
	is_active: boolean;
	ai_token_limit: number;
	ai_tokens_used: number;
	has_unlimited_ai: boolean;
	created_at: string;
}

export interface AuthTokenResponse {
	access_token: string;
	refresh_token: string;
	token_type: string;
	expires_in: number;
	user: User;
}

export type AccountType = 'checking' | 'savings' | 'credit' | 'cash' | 'investment' | 'loan';

export interface Account {
	id: string;
	name: string;
	type: AccountType;
	currency: string;
	initial_balance: string;
	current_balance: string;
	institution: string | null;
	color: string;
	is_archived: boolean;
	created_at: string;
	updated_at: string;
}

export type CategoryKind = 'income' | 'expense' | 'transfer';

export interface Category {
	id: string;
	name: string;
	kind: CategoryKind;
	icon: string;
	color: string;
	parent_id: string | null;
	is_system: boolean;
}

export interface CategorizationRule {
	id: string;
	match_pattern: string;
	match_type: 'contains' | 'exact' | 'regex';
	category_id: string;
	merchant_override: string | null;
	priority: number;
	is_active: boolean;
}

export type TransactionDirection = 'inflow' | 'outflow';

export interface Transaction {
	id: string;
	account_id: string;
	category_id: string | null;
	amount: string;
	currency: string;
	base_amount: string;
	fx_rate: string;
	direction: TransactionDirection;
	occurred_at: string;
	merchant_raw: string;
	merchant_clean: string;
	description: string | null;
	notes: string | null;
	tags: string[];
	is_transfer: boolean;
	is_business?: boolean;
	is_reverse_charge_vat?: boolean;
	transfer_peer_id: string | null;
	source_document_id: string | null;
	ai_confidence: string | null;
	created_at: string;
}

export interface TransactionListResponse {
	items: Transaction[];
	total: number;
	limit: number;
	offset: number;
}

export interface MonthlyCashFlowPoint {
	month: string;
	income: string;
	expenses: string;
	net: string;
}

export interface CategorySpendItem {
	category_id: string | null;
	category_name: string;
	color: string;
	total: string;
	percentage: number;
	transaction_count: number;
}

export interface DashboardSummary {
	base_currency: string;
	total_assets: string;
	total_liabilities: string;
	net_worth: string;
	period_income: string;
	period_expenses: string;
	period_net: string;
	savings_rate: number;
	monthly_cash_flow: MonthlyCashFlowPoint[];
	category_breakdown: CategorySpendItem[];
	recent_transactions: Transaction[];
	pending_review_batches: number;
}

export interface StagedTransaction {
	id: string;
	batch_id: string;
	occurred_at: string;
	amount: string;
	currency: string;
	direction: TransactionDirection;
	merchant_raw: string;
	merchant_clean: string;
	description: string | null;
	suggested_category_id: string | null;
	confidence: string;
	categorization_source: string;
	is_duplicate: boolean;
	needs_review: boolean;
	user_approved: boolean;
}

export interface ImportBatch {
	id: string;
	document_id: string;
	account_id: string;
	langgraph_thread_id: string;
	filename: string;
	doc_type: string;
	status: 'processing' | 'needs_review' | 'committed' | 'failed';
	total_rows: number;
	duplicate_rows: number;
	needs_review_rows: number;
	committed_rows: number;
	balance_reconciled: boolean | null;
	reconciliation_note: string | null;
	error_message: string | null;
	created_at: string;
}

export interface ImportBatchDetail extends ImportBatch {
	staged_transactions: StagedTransaction[];
}

export interface DeleteImportBatchResponse {
	deleted_batch_id: string;
	deleted_transactions: number;
	recalculated_account_id: string | null;
	new_account_balance: string | null;
}

export interface SystemStatus {
	database: string;
	storage_backend: string;
	upstash_vector_connected: boolean;
	llm_provider: string;
	llm_model_fast: string;
	llm_model_vision: string;
	llm_configured: boolean;
	langsmith_tracing: boolean;
	langsmith_project: string;
}

// --- Phase 3: Budgets, Recurring, Net Worth, Goals & Simulators ---

export type BudgetPeriod = 'monthly' | 'quarterly' | 'yearly';

export interface BudgetStatus {
	id: string;
	category_id: string;
	category_name: string;
	category_color: string;
	period: BudgetPeriod;
	amount: string;
	rollover: boolean;
	rollover_carry: string;
	effective_limit: string;
	spent: string;
	remaining: string;
	percent_used: number;
	pace_pct: number;
	alert_threshold_pct: number;
	status: 'on_track' | 'pacing_fast' | 'warning' | 'over_budget';
	is_active: boolean;
}

export interface BudgetOverview {
	month: string;
	days_elapsed: number;
	days_in_month: number;
	pace_pct: number;
	total_budgeted: string;
	total_spent: string;
	total_remaining: string;
	budgets: BudgetStatus[];
}

export type RecurringCadence = 'weekly' | 'biweekly' | 'monthly' | 'quarterly' | 'yearly';

export interface RecurringItem {
	id: string;
	account_id: string | null;
	category_id: string | null;
	merchant_name: string;
	amount: string;
	previous_amount: string | null;
	currency: string;
	direction: TransactionDirection;
	cadence: RecurringCadence;
	next_due_date: string;
	last_seen_date: string | null;
	is_subscription: boolean;
	is_active: boolean;
	auto_detected: boolean;
	price_change_pct: string | null;
	monthly_equivalent: string;
}

export interface RecurringOverview {
	monthly_recurring_expenses: string;
	annual_recurring_expenses: string;
	monthly_recurring_income: string;
	upcoming_30d_total: string;
	price_hike_alerts: RecurringItem[];
	items: RecurringItem[];
}

export interface DetectRecurringResponse {
	detected_new: number;
	updated_existing: number;
	price_hikes_found: number;
	overview: RecurringOverview;
}

export interface NetWorthSnapshot {
	id: string;
	snapshot_date: string;
	total_assets: string;
	total_liabilities: string;
	net_worth: string;
	breakdown: Record<string, { name: string; type: string; balance: string; classification: string }>;
	created_at: string;
}

export interface NetWorthAccountBreakdown {
	account_id: string;
	name: string;
	type: string;
	currency: string;
	balance: string;
	classification: 'asset' | 'liability';
}

export interface NetWorthOverview {
	base_currency: string;
	current_assets: string;
	current_liabilities: string;
	current_net_worth: string;
	change_amount: string | null;
	change_pct: number | null;
	accounts: NetWorthAccountBreakdown[];
	snapshots: NetWorthSnapshot[];
}

export type GoalType =
	| 'emergency_fund'
	| 'savings'
	| 'debt_payoff'
	| 'investment'
	| 'purchase'
	| 'retirement';

export interface FinancialGoal {
	id: string;
	linked_account_id: string | null;
	name: string;
	goal_type: GoalType;
	target_amount: string;
	current_amount: string;
	monthly_contribution: string;
	target_date: string | null;
	color: string;
	is_completed: boolean;
	progress_pct: number;
	remaining_amount: string;
	required_monthly: string | null;
	projected_completion_date: string | null;
}

export interface DebtInput {
	name: string;
	balance: string;
	apr: string;
	min_payment: string;
}

export interface DebtStrategyResult {
	strategy: 'snowball' | 'avalanche';
	months_to_payoff: number;
	total_interest_paid: string;
	total_paid: string;
	payoff_order: string[];
	monthly_balance_curve: Array<{ month: number; total_balance: number }>;
}

export interface DebtPayoffComparison {
	snowball: DebtStrategyResult;
	avalanche: DebtStrategyResult;
	recommended_strategy: 'snowball' | 'avalanche';
	interest_saved_by_avalanche: string;
	months_saved_by_avalanche: number;
}

export interface WhatIfPoint {
	month_index: number;
	label: string;
	baseline_balance: string;
	scenario_balance: string;
	difference: string;
}

export interface WhatIfResponse {
	baseline_monthly_net: string;
	scenario_monthly_net: string;
	baseline_end_balance: string;
	scenario_end_balance: string;
	net_impact: string;
	scenario_runway_months: number | null;
	points: WhatIfPoint[];
}

// --- Phase 4: Luna Multi-Agent AI Advisor & Proactive Insights ---

export interface ChatCitation {
	source: string;
	label: string;
	url?: string;
	domain?: string;
}

export interface ChatMessage {
	id: string;
	thread_id: string;
	role: 'user' | 'assistant';
	content: string;
	active_agent: string | null;
	citations: ChatCitation[];
	pending_action: Record<string, unknown> | null;
	action_status: 'none' | 'pending' | 'executed' | 'rejected';
	created_at: string;
}

export interface ChatThread {
	id: string;
	langgraph_thread_id: string;
	title: string;
	last_message_at: string;
	created_at: string;
}

export interface ChatThreadDetail extends ChatThread {
	messages: ChatMessage[];
}

export interface ActionDecisionResponse {
	message: ChatMessage;
	executed_result: Record<string, unknown> | null;
}

export interface UserMemoryItem {
	id: string;
	fact: string;
	category: string;
	score: number | null;
}

export interface ProactiveInsight {
	id: string;
	insight_type: string;
	severity: 'info' | 'warning' | 'alert';
	title: string;
	summary: string;
	data: Record<string, unknown>;
	is_read: boolean;
	is_dismissed: boolean;
	created_at: string;
}

export interface FinancialHealthPillar {
	score: number;
	max: number;
}

export interface FinancialHealthProfile {
	as_of: string;
	base_currency: string;
	health_score: {
		overall: number;
		grade: string;
		pillars: {
			cash_flow_and_savings: FinancialHealthPillar;
			emergency_runway: FinancialHealthPillar;
			debt_health: FinancialHealthPillar;
			budget_and_goals: FinancialHealthPillar;
		};
		top_priority: string;
	};
	balance_sheet: {
		liquid_cash: string;
		invested_assets: string;
		total_assets: string;
		total_debt: string;
		credit_card_debt: string;
		net_worth: string;
	};
	cash_flow_ratios: {
		months_analyzed: number;
		avg_monthly_income: string;
		avg_monthly_expenses: string;
		avg_monthly_surplus: string;
		savings_rate_pct: number;
		emergency_runway_months: number;
		fixed_recurring_ratio_pct: number;
		monthly_recurring_burn: string;
		safe_to_spend_remaining_this_month: string;
		mtd_income: string;
		mtd_expenses: string;
		prev_month_expenses: string;
	};
	spending_leaks_mom: Array<{
		category: string;
		current_month: string;
		previous_month: string;
		increase_pct: number;
	}>;
	top_categories_90d: Record<string, string>;
	frequent_merchants_90d: Array<{
		merchant: string;
		total_90d: string;
		visits_90d: number;
		monthly_avg: string;
	}>;
	over_budget_categories: Array<{
		category: string;
		spent: string;
		limit: string;
		percent_used: number;
	}>;
	subscription_price_hikes: Array<{
		merchant: string;
		previous: string | null;
		current: string;
		increase_pct: string;
	}>;
	active_goals_count: number;
	total_goal_monthly_commitment: string;
}

// --- Phase 5: Audit Logs & Privacy ---

export interface AuditLog {
	id: string;
	action: string;
	resource_type: string;
	resource_id: string | null;
	ip_address: string | null;
	details: Record<string, unknown>;
	created_at: string;
}

// --- Admin Dashboard & AI Token Quotas ---

export interface AdminUserSummary {
	id: string;
	email: string;
	full_name: string;
	base_currency: string;
	role: 'user' | 'admin';
	is_active: boolean;
	ai_token_limit: number;
	ai_tokens_used: number;
	has_unlimited_ai: boolean;
	accounts_count: number;
	transactions_count: number;
	created_at: string;
}

export interface AIUsageEvent {
	id: string;
	user_id: string;
	user_email: string | null;
	feature: string;
	provider: string;
	model: string;
	prompt_tokens: number;
	completion_tokens: number;
	total_tokens: number;
	created_at: string;
}

export interface AdminOverview {
	total_users: number;
	active_users: number;
	admin_users: number;
	unlimited_users: number;
	suspended_users: number;
	total_ai_tokens_used: number;
	tokens_used_last_7d: number;
	total_accounts: number;
	total_transactions: number;
	default_token_limit: number;
	recent_ai_usage: AIUsageEvent[];
}

// --- Markets, Forex & AI Trader Bot ---

export type MarketSignal = 'STRONG_BUY' | 'BUY' | 'HOLD' | 'WATCH_SELL' | 'AVOID';
export type MarketRiskProfile = 'conservative' | 'balanced' | 'aggressive';

export interface NbgForexRate {
	code: string;
	name: string;
	quantity: number;
	rate: number;
	rate_per_unit: number;
	diff: number;
	diff_pct: number;
	valid_from: string;
}

export interface CandlePoint {
	date: string;
	open: number;
	high: number;
	low: number;
	close: number;
	volume: number;
	sma_20: number | null;
	sma_50: number | null;
}

export interface QuantSignal {
	symbol: string;
	display_name: string;
	asset_type: string;
	currency: string;
	price: number;
	change: number;
	change_pct: number;
	quant_score: number;
	signal: MarketSignal;
	trend_label: string;
	rsi_14: number | null;
	sma_20: number | null;
	sma_50: number | null;
	sma_200: number | null;
	macd: number | null;
	macd_signal: number | null;
	macd_hist: number | null;
	atr_14: number | null;
	volatility_pct: number | null;
	return_1w_pct: number | null;
	return_1m_pct: number | null;
	return_3m_pct: number | null;
	fifty_two_week_high: number | null;
	fifty_two_week_low: number | null;
	entry_zone_low: number;
	entry_zone_high: number;
	stop_loss: number;
	take_profit: number;
	risk_reward_ratio: number;
	risk_level: 'Low' | 'Medium' | 'High';
	suggested_max_allocation_usd: number | null;
	cfo_guardrail_note: string | null;
	reasons: string[];
}

export interface QuoteDetail {
	analysis: QuantSignal;
	candles: CandlePoint[];
	fetched_at: string;
}

export interface SymbolSearchHit {
	symbol: string;
	display_name: string;
	asset_type: string;
	exchange: string;
}

export interface WatchlistItem {
	id: string;
	symbol: string;
	display_name: string;
	asset_type: string;
	target_buy_price: string | null;
	target_sell_price: string | null;
	alert_enabled: boolean;
	notify_email?: boolean;
	notes: string | null;
	live_price: number | null;
	change_pct: number | null;
	currency: string;
	quant_score: number | null;
	signal: string | null;
	alert_triggered: 'none' | 'buy_target_hit' | 'sell_target_hit';
	created_at: string;
}

export interface MarketsOverview {
	nbg_forex_rates: NbgForexRate[];
	ticker_quotes: QuantSignal[];
	triggered_alerts: WatchlistItem[];
	owned_holdings?: Record<string, string>;
	cfo_runway_months: number;
	cfo_liquid_cash: number;
	base_currency: string;
	risk_profile: MarketRiskProfile;
}

export interface MarketScannerResponse {
	risk_profile: MarketRiskProfile;
	category: string;
	cfo_runway_months: number;
	cfo_liquid_cash: number;
	items: QuantSignal[];
}

export interface PaperPosition {
	id: string;
	symbol: string;
	display_name: string;
	asset_type: string;
	quantity: string;
	avg_entry_price: string;
	live_price: number;
	market_value: string;
	cost_basis: string;
	unrealized_pnl: string;
	unrealized_pnl_pct: number;
	stop_loss: string | null;
	take_profit: string | null;
	signal: string | null;
	quant_score: number | null;
}

export interface PaperTrade {
	id: string;
	symbol: string;
	display_name: string;
	asset_type: string;
	side: 'buy' | 'sell';
	quantity: string;
	price: string;
	total_value: string;
	realized_pnl: string | null;
	signal_at_trade: string | null;
	rationale: string | null;
	executed_at: string;
}

export interface PaperPortfolio {
	id: string;
	currency: string;
	risk_profile: MarketRiskProfile;
	starting_cash: string;
	cash_balance: string;
	invested_value: string;
	total_equity: string;
	total_pnl: string;
	total_return_pct: number;
	realized_pnl_total: string;
	win_rate_pct: number | null;
	closed_trades_count: number;
	positions: PaperPosition[];
	recent_trades: PaperTrade[];
}

// --- Voice-to-Ledger & Talk to Luna ---

export type VoiceLanguage = 'auto' | 'en' | 'ka';

export interface VoiceTranscribeResult {
	transcript: string;
	language: string;
	provider: string;
}

export interface ParsedVoiceTransaction {
	intent: 'log_transaction' | 'ask_luna';
	transcript: string;
	amount: string | null;
	currency: string;
	direction: 'inflow' | 'outflow';
	merchant: string;
	occurred_at: string;
	account_id: string | null;
	account_name: string | null;
	category_id: string | null;
	category_name: string | null;
	notes: string | null;
	confidence: number;
}

// --- Scheduled Email Digests (Resend) ---

export type EmailDigestType = 'weekly' | 'monthly';

export interface EmailPreferences {
	email: string;
	email_weekly_briefing: boolean;
	email_monthly_wrapped: boolean;
	last_weekly_briefing_sent_at: string | null;
	last_monthly_wrapped_sent_at: string | null;
	resend_configured: boolean;
	sender_address: string;
}

export interface EmailDigestPreview {
	digest_type: EmailDigestType;
	subject: string;
	preheader: string;
	html: string;
	metrics: Record<string, unknown>;
}

export interface SendEmailDigestResult {
	sent: boolean;
	digest_type: EmailDigestType;
	recipient: string;
	subject: string;
	resend_email_id: string | null;
	detail: string;
}

// --- Global Finance Newsroom ---

export type NewsCategory = 'all' | 'for_you' | 'markets' | 'macro_fx' | 'georgia' | 'crypto_gold';
export type NewsSentiment = 'bullish' | 'bearish' | 'neutral';

export interface NewsArticle {
	id: string;
	title: string;
	summary: string;
	url: string;
	source: string;
	category: 'markets' | 'macro_fx' | 'georgia' | 'crypto_gold' | 'for_you';
	sentiment: NewsSentiment;
	tickers: string[];
	published_at: string;
	image_url: string | null;
}

export interface NewsFeedResponse {
	category: NewsCategory;
	total: number;
	counts: Record<string, number>;
	portfolio_symbols: string[];
	updated_at: string;
	articles: NewsArticle[];
}

export interface NewsBriefingResponse {
	category: NewsCategory;
	headline: string;
	bullets: string[];
	personal_takeaway: string;
	articles_analyzed: number;
	generated_at: string;
}

// --- Feature #1: Live Multi-Currency FX Engine ---

export interface FxTickerPair {
	pair: string;
	rate: number;
	diff: number;
	diff_pct: number;
}

export interface FxRatesTable {
	base_currency: string;
	source: string;
	valid_from: string;
	supported_currencies: string[];
	rates_to_base: Record<string, number>;
	rates_from_base: Record<string, number>;
	ticker: FxTickerPair[];
}

export interface AccountFxItem {
	account_id: string;
	name: string;
	type: string;
	currency: string;
	native_balance: string;
	fx_rate: string;
	converted_balance: string;
	daily_fx_delta: string;
	is_foreign: boolean;
}

export interface AccountsFxSummary {
	display_currency: string;
	source: string;
	valid_from: string;
	total_net_converted: string;
	total_daily_fx_pnl: string;
	currency_exposure: Array<{ currency: string; converted_total: string; share_pct: number }>;
	accounts: AccountFxItem[];
}

// --- Feature #2: 30-Day Cash Flow Calendar ---

export interface CashFlowCalendarEvent {
	recurring_id: string;
	merchant_name: string;
	direction: 'inflow' | 'outflow';
	amount: string;
	currency: string;
	base_amount: string;
	cadence: string;
	is_overdue: boolean;
	original_due_date: string;
}

export interface CashFlowCalendarDay {
	date: string;
	weekday: string;
	day_num: number;
	is_today: boolean;
	inflow: string;
	outflow: string;
	net: string;
	projected_balance: string;
	is_low_balance: boolean;
	events: CashFlowCalendarEvent[];
}

export interface CashFlowCalendarResponse {
	base_currency: string;
	days: number;
	starting_liquid_cash: string;
	ending_projected_balance: string;
	lowest_projected_balance: string;
	lowest_balance_date: string;
	low_balance_threshold: string;
	crunch_days_count: number;
	total_upcoming_inflows: string;
	total_upcoming_outflows: string;
	net_period_delta: string;
	safe_buffer: string;
	calendar: CashFlowCalendarDay[];
}

// --- Feature #3: Real Portfolio Holdings ---

export interface PortfolioHoldingItem {
	id: string;
	account_id: string | null;
	symbol: string;
	display_name: string;
	asset_type: string;
	quantity: string;
	avg_cost: string;
	currency: string;
	live_price: string;
	day_change_pct: number;
	native_market_value: string;
	market_value_base: string;
	cost_basis_base: string;
	unrealized_pnl_base: string;
	unrealized_pnl_pct: number;
	day_pnl_base: string;
	weight_pct: number;
	notes: string | null;
	quote_live: boolean;
}

export interface PortfolioHoldingsOverview {
	base_currency: string;
	total_market_value: string;
	total_cost_basis: string;
	total_unrealized_pnl: string;
	total_unrealized_pnl_pct: number;
	total_day_pnl: string;
	holdings_count: number;
	allocation: Array<{ asset_type: string; market_value_base: string; weight_pct: number }>;
	holdings: PortfolioHoldingItem[];
}

// --- Feature #4: Receipts & Statements Vault ---

export interface VaultDocument {
	id: string;
	filename: string;
	mime_type: string;
	file_size: number;
	doc_type: string;
	merchant_name: string | null;
	total_amount: string | null;
	currency: string | null;
	document_date: string | null;
	return_by_date: string | null;
	return_status: 'active' | 'expiring_soon' | 'expired' | null;
	return_days_left: number | null;
	warranty_expires_at: string | null;
	warranty_status: 'active' | 'expiring_soon' | 'expired' | null;
	warranty_days_left: number | null;
	notes: string | null;
	extracted_excerpt: string;
	linked_transactions_count: number;
	linked_transaction_ids: string[];
	is_previewable: boolean;
	semantic_score: number | null;
	created_at: string;
}

export interface VaultListResponse {
	total: number;
	total_vault_documents: number;
	expiring_soon_count: number;
	warranty_tracked_count: number;
	items: VaultDocument[];
}

// --- Feature #5: Live Notification Center ---

export interface UserNotificationItem {
	id: string;
	kind: 'price_alert' | 'budget_alert' | 'bill_due' | 'anomaly' | 'warranty_expiring' | 'system';
	severity: 'info' | 'warning' | 'alert' | 'success';
	title: string;
	body: string;
	action_url: string | null;
	is_read: boolean;
	emailed_at: string | null;
	data: Record<string, unknown>;
	created_at: string;
}

export interface NotificationPreferences {
	email_instant_alerts: boolean;
	email_price_alerts: boolean;
	email_budget_alerts: boolean;
}

export interface NotificationFeedResponse {
	unread_count: number;
	preferences: NotificationPreferences;
	items: UserNotificationItem[];
}

// --- Tax & Georgian 1% IE Autopilot ---

export interface TaxSettingsData {
	regime: string;
	tax_rate_pct: string;
	annual_threshold_gel: string;
	taxpayer_id: string | null;
	auto_tag_inflows: boolean;
	business_name?: string | null;
	business_address?: string | null;
	bank_name?: string | null;
	iban_gel?: string | null;
	iban_usd?: string | null;
	iban_eur?: string | null;
	swift_code?: string | null;
	accountant_email?: string | null;
	vat_threshold_gel?: string;
	reserve_tax_pct?: string;
	reserve_ops_pct?: string;
	reserve_savings_pct?: string;
}

export interface TaxMonthlyRow {
	month: string;
	label: string;
	entries_count: number;
	gel_turnover: string;
	tax_due_gel: string;
	undeclared_count: number;
	filing_due_date: string;
	is_fully_declared: boolean;
}

export interface TaxIncomeEntryItem {
	id: string;
	transaction_id: string | null;
	received_date: string;
	client_name: string;
	invoice_ref: string | null;
	amount: string;
	currency: string;
	nbg_rate: string;
	gel_amount: string;
	tax_rate_pct: string;
	tax_due_gel: string;
	is_declared: boolean;
	is_georgian_source?: boolean;
	notes: string | null;
}

export interface TaxSummaryResponse {
	year: number;
	settings: TaxSettingsData;
	ytd_gel_turnover: string;
	annual_threshold_gel: string;
	threshold_pct: number;
	threshold_warning: boolean;
	remaining_until_cap_gel: string;
	ytd_tax_gel: string;
	unpaid_tax_reserve_gel: string;
	current_month_gel: string;
	current_month_tax_gel: string;
	next_filing_deadline: string;
	days_until_filing: number;
	filing_period_label: string;
	monthly_breakdown: TaxMonthlyRow[];
	entries: TaxIncomeEntryItem[];
}

// --- Split Bills & Who Owes Me? IOU Tracker ---

export interface SplitExpenseItem {
	id: string;
	transaction_id: string | null;
	title: string;
	counterparty: string;
	direction: 'owed_to_me' | 'i_owe';
	total_amount: string;
	share_amount: string;
	settled_amount: string;
	remaining_amount: string;
	currency: string;
	occurred_at: string;
	status: 'open' | 'partial' | 'settled';
	settled_at: string | null;
	notes: string | null;
}

export interface SplitsOverviewResponse {
	base_currency: string;
	total_owed_to_me: string;
	total_i_owe: string;
	net_balance: string;
	open_count: number;
	by_person: Array<{
		counterparty: string;
		net_base: string;
		direction: 'owes_you' | 'you_owe';
		open_items: number;
	}>;
	items: SplitExpenseItem[];
}

// --- 365-Day Spending Heatmap, Merchant Intelligence & CFO Report ---

export interface HeatmapDayPoint {
	date: string;
	weekday: number;
	amount: string;
	count: number;
	level: 0 | 1 | 2 | 3 | 4;
}

export interface WeekdaySpendRow {
	weekday: string;
	total: string;
	avg_per_day: string;
	share_pct: number;
	is_weekend: boolean;
}

export interface MerchantIntelItem {
	merchant: string;
	category: string;
	order_count: number;
	total_spent: string;
	avg_ticket: string;
	last_visit: string;
	qoq_change_pct: number | null;
	share_pct: number;
}

export interface AnalyticsOverviewResponse {
	base_currency: string;
	days: number;
	total_spent: string;
	avg_daily_spend: string;
	total_transactions: number;
	total_no_spend_days: number;
	longest_no_spend_streak: number;
	current_no_spend_streak: number;
	peak_day: { date: string; amount: string } | null;
	weekend_premium_pct: number;
	weekday_breakdown: WeekdaySpendRow[];
	heatmap: HeatmapDayPoint[];
	merchants: MerchantIntelItem[];
}

export interface ExecutiveCfoReportResponse {
	generated_at: string;
	period: string;
	period_label: string;
	user: { full_name: string; email: string; base_currency: string };
	cash_flow: {
		income: string;
		expenses: string;
		net: string;
		savings_rate_pct: number;
		transaction_count: number;
	};
	net_worth: { assets: string; liabilities: string; net_worth: string };
	health_score: {
		overall: number;
		grade: string;
		top_priority: string;
		pillars?: Array<{ name: string; score: number; max: number }>;
	};
	cash_flow_ratios: {
		savings_rate_pct: number;
		emergency_runway_months: number;
		avg_monthly_surplus: string;
		safe_to_spend_remaining_this_month: string;
	};
	top_categories: Array<{ name: string; amount: string; share_pct: number }>;
	top_merchants: Array<{ merchant: string; amount: string }>;
	budgets_summary: {
		total_budgeted: string;
		total_spent: string;
		over_budget_count: number;
	};
	recurring_monthly_burn: string;
	goals: Array<{ name: string; current: string; target: string; progress_pct: number }>;
	tax_ie: {
		ytd_gel_turnover: string;
		ytd_tax_gel: string;
		threshold_pct: number;
		unpaid_tax_reserve_gel: string;
	};
}

// --- Georgia RS.ge Live Portal Integration ---

export interface RsGeNaceItem {
	code: string;
	name: string;
}

export interface RsGeConnectionStatus {
	connected: boolean;
	service_user_masked: string | null;
	tin: string | null;
	rs_user_id: number;
	un_id: number | null;
	taxpayer_name: string | null;
	legal_form: string | null;
	taxpayer_status: string | null;
	is_vat_payer: boolean | null;
	address: string | null;
	nace_codes: RsGeNaceItem[];
	sms_2fa_activated: boolean;
	eligibility_guard: {
		status: 'ok' | 'review_recommended';
		warnings: string[];
	};
	last_verified_at: string | null;
	last_synced_at: string | null;
	last_error: string | null;
	cached_snapshot: Record<string, unknown>;
}

export interface RsGeTaxCard {
	unpaid_tax_gel: string;
	overpayment_gel: string;
	penalties_gel: string;
	net_liability_gel: string;
	needs_sms_2fa: boolean;
	line_items: Array<{
		label: string;
		unpaid_gel: string;
		overpayment_gel: string;
		penalty_gel: string;
	}>;
	quick_cash: Record<string, string>;
}

export interface RsGeReconciliation {
	year: number;
	financinio_ytd_gel: string;
	rs_declared_income_gel: string;
	rs_seller_invoiced_gel: string;
	rs_z_report_gel: string;
	rs_reference_total_gel: string;
	variance_gel: string;
	status: 'no_data' | 'rs_pending' | 'matched' | 'undeclared_gap' | 'rs_higher';
	note: string;
}

export interface RsGeDocumentItem {
	id?: string;
	transaction_id?: string | null;
	doc_kind: 'invoice' | 'waybill';
	rs_doc_id: string;
	doc_number: string | null;
	direction: 'seller' | 'buyer';
	counterparty_tin: string | null;
	counterparty_name: string | null;
	doc_date: string | null;
	amount_gel: string;
	status_code: string | null;
	status_label: string | null;
	needs_action: boolean;
	is_confirmed?: boolean;
	match_confidence?: number | null;
}

export interface RsGeOverviewResponse {
	connected: boolean;
	connection: RsGeConnectionStatus;
	tax_card: RsGeTaxCard | null;
	reconciliation: RsGeReconciliation | null;
	pending_invoices: RsGeDocumentItem[];
	pending_waybills: RsGeDocumentItem[];
	z_report_total_gel: string;
	synced_documents_count: number;
	matched_documents_count: number;
}

export interface RsGeTinLookupResult {
	tin: string;
	found: boolean;
	name: string | null;
	legal_form: string | null;
	status: string | null;
	is_vat_payer: boolean | null;
	address: string | null;
	phone: string | null;
	email: string | null;
	un_id: number | null;
}

export interface RsGeInvoiceDetail {
	invoice_id: number;
	header: unknown;
	items: Array<{
		id: string;
		goods: string;
		unit: string;
		quantity: string;
		full_amount_gel: string;
		vat_amount_gel: string;
	}>;
}

export interface RsGeWaybillDetail {
	waybill_id: number;
	raw: unknown;
	goods: Array<{
		name: string;
		quantity: string;
		price_gel: string;
		amount_gel: string;
		unit: string;
	}>;
}

// --- Georgian Accounting & Bookkeeping Suite (All 6 Features) ---

export interface ClientInvoiceLineItem {
	description: string;
	quantity: number;
	unit: string;
	unit_price: string;
	line_total?: string;
}

export interface ClientInvoiceItem {
	id: string;
	invoice_number: string;
	language: 'bilingual' | 'en' | 'ka';
	status: 'draft' | 'sent' | 'paid' | 'overdue' | 'cancelled';
	client_name: string;
	client_email: string | null;
	client_tin: string | null;
	client_address: string | null;
	is_georgian_client: boolean;
	issue_date: string;
	due_date: string;
	paid_at: string | null;
	days_overdue: number;
	currency: string;
	subtotal: string;
	vat_rate_pct: string;
	vat_amount: string;
	total_amount: string;
	items: ClientInvoiceLineItem[];
	notes: string | null;
	tax_income_entry_id: string | null;
	rs_invoice_id: number | null;
}

export interface ClientInvoicesOverview {
	count: number;
	outstanding_gel: string;
	overdue_gel: string;
	overdue_count: number;
	paid_ytd_gel: string;
	items: ClientInvoiceItem[];
}

export interface AccountingPnlResponse {
	year: number;
	month: number | null;
	gross_revenue_gel: string;
	business_expenses_gel: string;
	personal_expenses_gel: string;
	net_profit_gel: string;
	profit_margin_pct: number;
	business_tx_count: number;
	expense_breakdown: Array<{ category: string; amount_gel: string; share_pct: number }>;
	regime_comparison: Array<{
		key: string;
		name: string;
		tax_gel: string;
		effective_rate_pct: number;
		net_after_tax_gel: string;
		note: string;
	}>;
	recommended_regime: string;
}

export interface VatRadarResponse {
	rolling_window_start: string;
	rolling_window_end: string;
	vat_threshold_gel: string;
	domestic_taxable_12m_gel: string;
	foreign_export_12m_gel: string;
	vat_threshold_pct: number;
	vat_remaining_gel: string;
	vat_alert_level: 'safe' | 'warning' | 'critical';
	reverse_charge_month_base_gel: string;
	reverse_charge_month_vat_gel: string;
	reverse_charge_ytd_base_gel: string;
	reverse_charge_ytd_vat_gel: string;
	reverse_charge_items: Array<{
		transaction_id: string;
		date: string;
		vendor: string;
		native_amount: string;
		currency: string;
		gel_amount: string;
		reverse_vat_18_gel: string;
	}>;
}

export interface ComplianceCalendarItem {
	period_key: string;
	filing_type: string;
	title: string;
	due_date: string;
	days_until_due: number;
	is_overdue: boolean;
	status: 'upcoming' | 'filed' | 'not_applicable';
	filed_at: string | null;
	rs_confirmation_number: string | null;
	tax_amount_gel: string;
	vault_document_id: string | null;
	notes: string | null;
	guidance: string;
}

export interface ComplianceCalendarResponse {
	year: number;
	ytd_income_gel: string;
	property_tax_40k_applies: boolean;
	filed_count: number;
	overdue_count: number;
	total_deadlines: number;
	items: ComplianceCalendarItem[];
}

export interface PaymentSplitResponse {
	input_amount: string;
	currency: string;
	nbg_rate: string;
	rate_source: string;
	total_gel: string;
	buckets: Array<{
		key: string;
		label: string;
		pct: number;
		native_amount: string;
		gel_amount: string;
		color: string;
	}>;
}

// --- Ultra-Flexible Bank Loan, Mortgage & Refinancing Studio ---

export interface LoanPresetItem {
	id: string;
	lender: string;
	name: string;
	loan_type: 'mortgage' | 'consumer' | 'auto' | 'business' | 'custom';
	currency: string;
	principal: number;
	term_months: number;
	repayment_method: 'annuity' | 'differentiated';
	rate_type: 'fixed' | 'floating' | 'hybrid';
	index_name: 'nbg_refi' | 'sofr' | 'euribor' | 'none';
	index_rate_pct: number;
	spread_pct: number;
	nominal_rate_pct: number;
	hybrid_fixed_months?: number;
	hybrid_followup_rate_pct?: number;
	origination_fee_pct: number;
	notary_appraisal_fee: number;
	monthly_insurance_pct: number;
	early_repayment_fee_pct: number;
}

export interface LoanBenchmarksResponse {
	as_of: string;
	nbg_refinancing_pct: number;
	nbg_source: string;
	sofr_pct: number;
	sofr_date: string;
	sofr_source: string;
	euribor_6m_pct: number;
	euribor_source: string;
	fx: {
		USD_GEL: number;
		EUR_GEL: number;
		valid_from: string;
		source: string;
	};
	presets: LoanPresetItem[];
}

export interface LoanLumpSumInput {
	month: number;
	amount: number;
	label?: string;
}

export interface LoanSimulationPayload {
	name: string;
	lender_name: string;
	loan_type: 'mortgage' | 'consumer' | 'auto' | 'business' | 'custom';
	currency: string;
	principal: number;
	down_payment: number;
	term_months: number;
	repayment_method: 'annuity' | 'differentiated';
	rate_type: 'fixed' | 'floating' | 'hybrid';
	nominal_rate_pct: number;
	index_name: 'nbg_refi' | 'sofr' | 'euribor' | 'none';
	index_rate_pct: number;
	spread_pct: number;
	hybrid_fixed_months: number;
	hybrid_followup_rate_pct: number;
	origination_fee_pct: number;
	origination_fee_flat: number;
	notary_appraisal_fee: number;
	monthly_insurance_pct: number;
	early_repayment_fee_pct: number;
	grace_months: number;
	grace_mode: 'interest_only' | 'deferred_capitalized';
	start_date: string;
	payment_day: number;
	extra_monthly_payment: number;
	extra_payment_strategy: 'shorten_term' | 'reduce_payment';
	lump_sum_payments: LoanLumpSumInput[];
}

export interface LoanScheduleRow {
	month: number;
	date: string;
	rate_pct: number;
	payment: number;
	principal: number;
	interest: number;
	insurance: number;
	extra_payment: number;
	early_fee: number;
	total_outflow: number;
	remaining_balance: number;
}

export interface LoanYearlySummaryRow {
	year_num: number;
	calendar_year: number;
	principal: number;
	interest: number;
	insurance_and_fees: number;
	total_paid: number;
	ending_balance: number;
}

export interface LoanSimulationResponse {
	currency: string;
	principal: number;
	down_payment: number;
	asset_price: number;
	scheduled_term_months: number;
	actual_months: number;
	payoff_date: string;
	nominal_rate_pct: number;
	effective_apr_pct: number;
	monthly_payment: number;
	max_monthly_payment: number;
	min_monthly_payment: number;
	upfront_fees: number;
	total_interest: number;
	total_insurance: number;
	total_early_fees: number;
	total_extra_principal: number;
	total_paid: number;
	total_cost_of_credit: number;
	early_payoff_impact: {
		has_extras: boolean;
		interest_saved: number;
		months_saved: number;
		early_fees_paid: number;
		net_savings_after_fees: number;
	};
	stress_tests: {
		current_fx_to_gel: number;
		monthly_payment_gel: number;
		rate_shocks: Array<{
			shock_pct: number;
			new_rate_pct: number;
			new_monthly_payment: number;
			monthly_delta: number;
			extra_total_interest: number;
		}>;
		fx_shocks: Array<{
			depreciation_pct: number;
			new_fx_rate: number;
			monthly_payment_gel: number;
			monthly_delta_gel: number;
		}>;
	};
	affordability: {
		base_currency: string;
		avg_monthly_income_base: number;
		existing_monthly_debt_base: number;
		new_loan_monthly_base: number;
		total_pti_pct: number;
		nbg_max_pti_pct: number;
		is_fx_hedged: boolean;
		post_loan_monthly_surplus: number;
		post_loan_runway_months: number;
		approval_likelihood: 'high' | 'moderate' | 'low' | 'unknown';
		cfo_verdict: 'comfortable' | 'tight' | 'high_risk' | 'insufficient_data';
		reasons: string[];
	} | null;
	yearly_summary: LoanYearlySummaryRow[];
	schedule: LoanScheduleRow[];
}

export interface LoanCompareResponse {
	base_currency: string;
	offers: Array<{
		slot: number;
		name: string;
		lender_name: string;
		currency: string;
		rate_type: string;
		repayment_method: string;
		term_months: number;
		nominal_rate_pct: number;
		effective_apr_pct: number;
		monthly_payment: number;
		monthly_payment_base: number;
		total_interest: number;
		total_interest_base: number;
		total_paid: number;
		total_paid_base: number;
		upfront_fees: number;
		fx_risk: boolean;
		rate_risk: boolean;
	}>;
	winners: {
		lowest_monthly: number | null;
		lowest_total_cost: number | null;
		lowest_effective_apr: number | null;
	};
}

export interface TrackedLoanItem {
	id: string;
	account_id: string | null;
	recurring_item_id: string | null;
	name: string;
	lender_name: string;
	loan_type: string;
	currency: string;
	principal: string;
	down_payment: string;
	remaining_balance: string;
	paid_progress_pct: number;
	term_months: number;
	repayment_method: string;
	rate_type: string;
	nominal_rate_pct: string;
	index_name: string | null;
	start_date: string;
	payment_day: number;
	computed_monthly_payment: string;
	computed_effective_apr_pct: string;
	computed_total_interest: string;
	status: 'active' | 'paid_off' | 'draft_offer';
	notes: string | null;
}
