<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, ApiError } from '$lib/api/client';
	import type { Account, Category, RsGeDocumentItem, Transaction } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		X,
		Save,
		Trash2,
		Sparkles,
		ArrowUpRight,
		ArrowDownRight,
		ArrowLeftRight,
		Tag,
		Plus,
		Wand2,
		FileText,
		CheckCircle2,
		Paperclip,
		Eye,
		UploadCloud,
		Users,
		ShieldCheck
	} from 'lucide-svelte';

	let {
		transaction = null,
		accounts,
		categories,
		privacyMode = false,
		onClose,
		onSaved,
		onRequestDelete
	}: {
		transaction: Transaction | null;
		accounts: Account[];
		categories: Category[];
		privacyMode?: boolean;
		onClose: () => void;
		onSaved: (updated: Transaction) => void;
		onRequestDelete: (tx: Transaction) => void;
	} = $props();

	let merchantClean = $state('');
	let amount = $state('');
	let direction = $state<'inflow' | 'outflow'>('outflow');
	let occurredAt = $state('');
	let accountId = $state('');
	let categoryId = $state('');
	let notes = $state('');
	let tags = $state<string[]>([]);
	let newTag = $state('');
	let isTransfer = $state(false);
	let isBusiness = $state(false);
	let isReverseChargeVat = $state(false);

	let saving = $state(false);
	let creatingRule = $state(false);
	let ruleCreated = $state(false);
	let error = $state<string | null>(null);
	let uploadingReceipt = $state(false);
	let receiptDocId = $state<string | null>(null);
	let receiptPreviewUrl = $state<string | null>(null);
	let receiptPreviewMime = $state('');
	let splitOpen = $state(false);
	let splitNamesRaw = $state('');
	let splitting = $state(false);
	let splitCreatedMsg = $state<string | null>(null);
	let linkedRsDocs = $state<RsGeDocumentItem[]>([]);

	$effect(() => {
		if (transaction) {
			const txId = transaction.id;
			linkedRsDocs = [];
			api
				.listRsDocuments({ transaction_id: txId })
				.then((r) => (linkedRsDocs = r.items))
				.catch(() => {});
			splitOpen = false;
			splitNamesRaw = '';
			splitCreatedMsg = null;
			receiptDocId = transaction.source_document_id;
			if (receiptPreviewUrl) {
				URL.revokeObjectURL(receiptPreviewUrl);
				receiptPreviewUrl = null;
			}
			merchantClean = transaction.merchant_clean;
			amount = transaction.amount;
			direction = transaction.direction;
			occurredAt = transaction.occurred_at;
			accountId = transaction.account_id;
			categoryId = transaction.category_id ?? '';
			notes = transaction.notes ?? '';
			tags = [...(transaction.tags ?? [])];
			newTag = '';
			isTransfer = transaction.is_transfer;
			isBusiness = Boolean(transaction.is_business);
			isReverseChargeVat = Boolean(transaction.is_reverse_charge_vat);
			error = null;
			ruleCreated = false;
		}
	});

	let selectedCategory = $derived(categories.find((c) => c.id === categoryId) ?? null);

	function addTag() {
		const clean = newTag.trim().toLowerCase().replace(/\s+/g, '-');
		if (!clean) return;
		if (!tags.includes(clean)) {
			tags = [...tags, clean];
		}
		newTag = '';
	}

	function removeTag(tag: string) {
		tags = tags.filter((t) => t !== tag);
	}

	async function handleSave(e: SubmitEvent) {
		e.preventDefault();
		if (!transaction) return;
		const num = Number.parseFloat(amount);
		if (!num || num <= 0) {
			error = 'Amount must be a positive number.';
			return;
		}
		saving = true;
		error = null;
		try {
			const updated = await api.updateTransaction(transaction.id, {
				account_id: accountId,
				category_id: categoryId || null,
				merchant_clean: merchantClean.trim(),
				amount: num.toFixed(2),
				direction,
				occurred_at: occurredAt,
				notes: notes.trim() || null,
				tags,
				is_transfer: isTransfer,
				is_business: isBusiness || isReverseChargeVat,
				is_reverse_charge_vat: isReverseChargeVat
			});
			onSaved(updated);
			onClose();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Failed to update transaction';
		} finally {
			saving = false;
		}
	}

	async function handleCreateAutoRule() {
		if (!transaction || !categoryId) return;
		creatingRule = true;
		error = null;
		try {
			await api.createRule({
				match_pattern: merchantClean.trim() || transaction.merchant_clean,
				match_type: 'contains',
				category_id: categoryId,
				merchant_override: merchantClean.trim() || undefined,
				priority: 50
			});
			ruleCreated = true;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Failed to create categorization rule';
		} finally {
			creatingRule = false;
		}
	}
	async function handleAttachReceipt(e: Event) {
		const inp = e.currentTarget as HTMLInputElement;
		const file = inp.files?.[0];
		if (!file || !transaction) return;
		uploadingReceipt = true;
		error = null;
		try {
			const form = new FormData();
			form.append('file', file);
			form.append('merchant_name', transaction.merchant_clean);
			form.append('total_amount', transaction.amount);
			form.append('currency', transaction.currency);
			form.append('document_date', transaction.occurred_at);
			form.append('transaction_id', transaction.id);
			const doc = await api.uploadVaultReceipt(form);
			receiptDocId = doc.id;
			onSaved({ ...transaction, source_document_id: doc.id });
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Receipt upload failed';
		} finally {
			uploadingReceipt = false;
			inp.value = '';
		}
	}

	async function openReceiptPreview() {
		if (!receiptDocId) return;
		try {
			const { blob, contentType } = await api.fetchVaultFileBlob(receiptDocId);
			if (receiptPreviewUrl) URL.revokeObjectURL(receiptPreviewUrl);
			receiptPreviewMime = contentType;
			receiptPreviewUrl = URL.createObjectURL(blob);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not preview receipt';
		}
	}
	async function handleQuickSplit() {
		if (!transaction || !splitNamesRaw.trim()) return;
		const names = splitNamesRaw
			.split(',')
			.map((s) => s.trim())
			.filter(Boolean);
		if (names.length === 0) return;
		splitting = true;
		error = null;
		try {
			await api.createSplit({
				transaction_id: transaction.id,
				title: transaction.merchant_clean,
				total_amount: transaction.amount,
				currency: transaction.currency,
				direction: 'owed_to_me',
				occurred_at: transaction.occurred_at,
				include_self_in_equal_split: true,
				participants: names.map((counterparty) => ({ counterparty }))
			});
			splitCreatedMsg = `Split equally with ${names.join(', ')} (${names.length + 1} ways)!`;
			splitNamesRaw = '';
			splitOpen = false;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not create split';
		} finally {
			splitting = false;
		}
	}
</script>

{#if transaction}
	<div class="fixed inset-0 z-50 flex justify-end">
		<button
			type="button"
			onclick={onClose}
			aria-label="Close transaction inspector"
			class="fixed inset-0 bg-black/65 backdrop-blur-xs cursor-pointer"
		></button>

		<aside class="relative z-10 w-full max-w-md bg-slate-950 border-l border-slate-800/90 h-dvh flex flex-col shadow-2xl overflow-hidden">
			<!-- Header -->
			<div class="p-5 border-b border-slate-800/80 flex items-start justify-between gap-3 shrink-0">
				<div class="min-w-0">
					<div class="flex items-center gap-2">
						<h2 class="text-base font-bold text-white truncate">Transaction Inspector</h2>
						{#if transaction.source_document_id}
							<span class="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-semibold">
								AI Import
							</span>
						{/if}
					</div>
					<div
						class="text-lg font-mono-num font-bold mt-1 {direction === 'inflow'
							? 'text-emerald-400'
							: 'text-white'} {privacyMode ? 'privacy-blur' : ''}"
					>
						{direction === 'inflow' ? '+' : '-'}{formatMoney(amount || transaction.amount, transaction.currency)}
					</div>
				</div>
				<button
					type="button"
					onclick={onClose}
					class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer shrink-0"
					aria-label="Close drawer"
				>
					<X class="w-5 h-5" />
				</button>
			</div>

			<!-- Scrollable Form + Metadata -->
			<form id="tx-edit-form" onsubmit={handleSave} class="flex-1 overflow-y-auto p-5 space-y-4">
				{#if error}
					<div class="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
						{error}
					</div>
				{/if}

				<!-- Direction Switch -->
				<div class="grid grid-cols-2 p-1 rounded-xl bg-slate-900 border border-slate-800">
					<button
						type="button"
						onclick={() => (direction = 'outflow')}
						class="py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition cursor-pointer {direction === 'outflow'
							? 'bg-rose-500/20 text-rose-300 border border-rose-500/35'
							: 'text-slate-400 hover:text-white border border-transparent'}"
					>
						<ArrowUpRight class="w-3.5 h-3.5" /> Expense
					</button>
					<button
						type="button"
						onclick={() => (direction = 'inflow')}
						class="py-2 rounded-lg text-xs font-semibold flex items-center justify-center gap-1.5 transition cursor-pointer {direction === 'inflow'
							? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/35'
							: 'text-slate-400 hover:text-white border border-transparent'}"
					>
						<ArrowDownRight class="w-3.5 h-3.5" /> Income
					</button>
				</div>

				<div>
					<label for="ed-merchant" class="block text-xs font-medium text-slate-300 mb-1">Merchant Name</label>
					<input
						id="ed-merchant"
						type="text"
						required
						bind:value={merchantClean}
						class="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-white focus:outline-none focus:border-emerald-500"
					/>
				</div>

				<div class="grid grid-cols-2 gap-3">
					<div>
						<label for="ed-amount" class="block text-xs font-medium text-slate-300 mb-1">
							Amount ({transaction.currency})
						</label>
						<input
							id="ed-amount"
							type="number"
							step="0.01"
							min="0.01"
							required
							bind:value={amount}
							class="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm font-mono-num font-semibold text-white focus:outline-none focus:border-emerald-500"
						/>
					</div>
					<div>
						<label for="ed-date" class="block text-xs font-medium text-slate-300 mb-1">Date</label>
						<input
							id="ed-date"
							type="date"
							required
							bind:value={occurredAt}
							class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-sm text-white focus:outline-none focus:border-emerald-500"
						/>
					</div>
				</div>

				<div class="grid grid-cols-2 gap-3">
					<div>
						<label for="ed-acc" class="block text-xs font-medium text-slate-300 mb-1">Account</label>
						<select
							id="ed-acc"
							bind:value={accountId}
							class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-white focus:outline-none focus:border-emerald-500"
						>
							{#each accounts as acc}
								<option value={acc.id}>{acc.name} ({acc.currency})</option>
							{/each}
						</select>
					</div>
					<div>
						<label for="ed-cat" class="block text-xs font-medium text-slate-300 mb-1">Category</label>
						<select
							id="ed-cat"
							bind:value={categoryId}
							class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-white focus:outline-none focus:border-emerald-500"
						>
							<option value="">Uncategorized</option>
							{#each categories as cat}
								<option value={cat.id}>{cat.name}</option>
							{/each}
						</select>
					</div>
				</div>

				<!-- 1-Click Automation Rule Card -->
				{#if selectedCategory && merchantClean.trim()}
					<div class="p-3 rounded-xl bg-cyan-500/8 border border-cyan-500/25 flex items-center justify-between gap-3">
						<div class="text-[11px] text-cyan-200 leading-snug">
							Always categorize <strong class="text-white">"{merchantClean.trim()}"</strong> as
							<strong class="text-cyan-300">{selectedCategory.name}</strong>?
						</div>
						{#if ruleCreated}
							<span class="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-300 shrink-0">
								<CheckCircle2 class="w-3.5 h-3.5" /> Rule Saved
							</span>
						{:else}
							<button
								type="button"
								disabled={creatingRule}
								onclick={handleCreateAutoRule}
								class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold cursor-pointer shrink-0 disabled:opacity-50"
							>
								<Wand2 class="w-3 h-3" />
								{creatingRule ? 'Saving...' : 'Create Rule'}
							</button>
						{/if}
					</div>
				{/if}

				<!-- Notes -->
				<div>
					<label for="ed-notes" class="block text-xs font-medium text-slate-300 mb-1">Notes</label>
					<textarea
						id="ed-notes"
						rows={2}
						bind:value={notes}
						placeholder="Add a personal memo, receipt reference, or split note..."
						class="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500 resize-none"
					></textarea>
				</div>

				<!-- Tags Editor -->
				<div class="space-y-2">
					<span class="flex items-center gap-1.5 text-xs font-medium text-slate-300">
						<Tag class="w-3.5 h-3.5 text-emerald-400" /> Tags
					</span>
					<div class="flex flex-wrap gap-1.5">
						{#each tags as t}
							<span class="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-slate-900 border border-slate-700 text-[11px] text-slate-200">
								#{t}
								<button
									type="button"
									onclick={() => removeTag(t)}
									class="text-slate-400 hover:text-rose-400 cursor-pointer"
									aria-label="Remove tag {t}"
								>
									×
								</button>
							</span>
						{/each}
					</div>
					<div class="flex items-center gap-2">
						<input
							type="text"
							bind:value={newTag}
							onkeydown={(e) => {
								if (e.key === 'Enter') {
									e.preventDefault();
									addTag();
								}
							}}
							placeholder="Add tag (e.g. work, reimbursable, travel)..."
							class="flex-1 px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
						/>
						<button
							type="button"
							onclick={addTag}
							class="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 font-medium cursor-pointer"
						>
							<Plus class="w-3.5 h-3.5" /> Add
						</button>
					</div>
				</div>

				<!-- Internal Transfer Toggle -->
				<label class="flex items-center justify-between gap-3 p-3 rounded-xl bg-slate-900/70 border border-slate-800 cursor-pointer">
					<div class="flex items-center gap-2.5 text-xs">
						<ArrowLeftRight class="w-4 h-4 text-slate-400" />
						<div>
							<div class="font-medium text-white">Internal Transfer</div>
							<div class="text-[11px] text-slate-400">Exclude from spending & income totals</div>
						</div>
					</div>
					<input type="checkbox" bind:checked={isTransfer} class="rounded border-slate-700" />
				</label>

				<!-- Business Expense & 18% Reverse-Charge VAT Toggles -->
				<div class="p-3 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5">
					<label class="flex items-center justify-between gap-3 cursor-pointer">
						<div class="text-xs">
							<div class="font-medium text-white">Business / Deductible Expense</div>
							<div class="text-[11px] text-slate-400">Include in Business P&amp;L &amp; Accountant Pack</div>
						</div>
						<input type="checkbox" bind:checked={isBusiness} class="rounded border-slate-700" />
					</label>
					<label class="flex items-center justify-between gap-3 pt-2 border-t border-slate-800/80 cursor-pointer">
						<div class="text-xs">
							<div class="font-medium text-amber-200">18% Reverse-Charge VAT (Foreign B2B)</div>
							<div class="text-[11px] text-slate-400">Foreign SaaS / cloud / ads (უკუდაბეგვრა)</div>
						</div>
						<input
							type="checkbox"
							bind:checked={isReverseChargeVat}
							onchange={() => {
								if (isReverseChargeVat) isBusiness = true;
							}}
							class="rounded border-slate-700"
						/>
					</label>
				</div>

				<!-- 1-Click Split Bill / IOU -->
				<div class="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5">
					<div class="flex items-center justify-between text-[11px] font-semibold text-slate-300 uppercase tracking-wider">
						<span class="inline-flex items-center gap-1.5">
							<Users class="w-3.5 h-3.5 text-emerald-400" /> Split Bill / Who Owes Me?
						</span>
						<button
							type="button"
							onclick={() => (splitOpen = !splitOpen)}
							class="text-emerald-300 hover:text-emerald-200 normal-case font-semibold cursor-pointer"
						>
							{splitOpen ? 'Hide' : 'Split'}
						</button>
					</div>
					{#if splitCreatedMsg}
						<div class="text-xs text-emerald-300 font-medium">{splitCreatedMsg}</div>
					{/if}
					{#if splitOpen}
						<div class="flex items-center gap-2">
							<input
								bind:value={splitNamesRaw}
								placeholder="Friends (comma-separated, e.g. Giorgi, Nino)"
								class="flex-1 px-3 py-1.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white outline-none focus:border-emerald-500"
							/>
							<button
								type="button"
								disabled={splitting || !splitNamesRaw.trim()}
								onclick={handleQuickSplit}
								class="px-3 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold disabled:opacity-50 cursor-pointer"
							>
								{splitting ? '...' : 'Split'}
							</button>
						</div>
					{/if}
				</div>

				<!-- Linked RS.ge Official Invoices / WayBills -->
				{#if linkedRsDocs.length > 0}
					<div class="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 space-y-2">
						<div class="flex items-center justify-between text-[11px] font-bold text-emerald-300 uppercase tracking-wider">
							<span class="inline-flex items-center gap-1.5">
								<ShieldCheck class="w-3.5 h-3.5" /> Linked RS.ge Official Document
							</span>
							<button
								type="button"
								onclick={() => goto('/tax')}
								class="text-[10px] normal-case text-cyan-300 hover:underline cursor-pointer"
							>
								Open RS.ge →
							</button>
						</div>
						{#each linkedRsDocs as doc}
							<div class="p-2.5 rounded-lg bg-slate-950/80 border border-slate-800 text-xs space-y-0.5">
								<div class="flex items-center justify-between gap-2">
									<span class="font-bold text-white">
										{doc.doc_kind === 'invoice' ? 'Invoice' : 'WayBill'} {doc.doc_number || `#${doc.rs_doc_id}`}
									</span>
									<span class="font-mono-num font-bold text-emerald-300">
										{formatMoney(doc.amount_gel, 'GEL')}
									</span>
								</div>
								<div class="text-[10px] text-slate-400">
									{doc.counterparty_name || 'Counterparty'}
									{doc.counterparty_tin ? ` (TIN ${doc.counterparty_tin})` : ''} · {doc.status_label || 'Synced'}
								</div>
							</div>
						{/each}
					</div>
				{/if}

				<!-- Receipt Vault Attachment -->
				<div class="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2.5">
					<div class="flex items-center justify-between text-[11px] font-semibold text-slate-300 uppercase tracking-wider">
						<span class="inline-flex items-center gap-1.5">
							<Paperclip class="w-3.5 h-3.5 text-cyan-400" /> Receipt & Warranty Vault
						</span>
						{#if receiptDocId}
							<button
								type="button"
								onclick={openReceiptPreview}
								class="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 normal-case font-semibold cursor-pointer"
							>
								<Eye class="w-3 h-3" /> Preview
							</button>
						{/if}
					</div>
					<label class="flex items-center justify-center gap-2 py-2 px-3 rounded-xl border border-dashed border-slate-700 hover:border-cyan-500/50 text-xs text-slate-300 hover:text-cyan-200 cursor-pointer transition">
						<UploadCloud class="w-3.5 h-3.5 text-cyan-400" />
						<span>
							{uploadingReceipt
								? 'Uploading to Vault...'
								: receiptDocId
									? 'Replace / Attach New Receipt'
									: 'Attach Receipt Photo or PDF'}
						</span>
						<input type="file" accept="image/*,.pdf" class="hidden" onchange={handleAttachReceipt} />
					</label>
					{#if receiptPreviewUrl}
						<div class="pt-1">
							{#if receiptPreviewMime.startsWith('image/')}
								<img src={receiptPreviewUrl} alt="Receipt" class="w-full max-h-56 object-contain rounded-lg border border-slate-800 bg-slate-950" />
							{:else}
								<iframe src={receiptPreviewUrl} title="Receipt PDF" class="w-full h-56 rounded-lg bg-white"></iframe>
							{/if}
						</div>
					{/if}
				</div>

				<!-- Raw Bank Memo Inspector -->
				<div class="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800/80 space-y-2">
					<div class="flex items-center justify-between text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
						<span class="flex items-center gap-1.5">
							<FileText class="w-3.5 h-3.5" /> Raw Bank Memo
						</span>
						{#if transaction.ai_confidence}
							<span class="font-mono-num text-emerald-400">
								AI {Math.round(Number.parseFloat(transaction.ai_confidence) * 100)}%
							</span>
						{/if}
					</div>
					<div class="text-xs font-mono-num text-slate-300 break-words">
						{transaction.merchant_raw}
					</div>
					{#if transaction.description && transaction.description !== transaction.merchant_raw}
						<div class="text-[11px] text-slate-400 leading-relaxed pt-1 border-t border-slate-800/80 break-words">
							{transaction.description}
						</div>
					{/if}
				</div>
			</form>

			<!-- Footer Actions -->
			<div class="p-4 border-t border-slate-800/80 bg-slate-950 flex items-center justify-between gap-2 shrink-0">
				<div class="flex items-center gap-1.5">
					<button
						type="button"
						onclick={() =>
							transaction &&
							goto(
								`/advisor?q=${encodeURIComponent(
									`Analyze all my spending history at "${transaction.merchant_clean}" — total spent, frequency, and whether it's trending up.`
								)}`
							)}
						class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-300 text-xs font-semibold cursor-pointer"
					>
						<Sparkles class="w-3.5 h-3.5" /> Ask Luna
					</button>
					<button
						type="button"
						onclick={() => transaction && onRequestDelete(transaction)}
						class="p-2 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-rose-300 cursor-pointer"
						title="Delete transaction"
						aria-label="Delete transaction"
					>
						<Trash2 class="w-4 h-4" />
					</button>
				</div>

				<button
					type="submit"
					form="tx-edit-form"
					disabled={saving}
					class="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-semibold cursor-pointer disabled:opacity-50"
				>
					<Save class="w-3.5 h-3.5" />
					{saving ? 'Saving...' : 'Save Changes'}
				</button>
			</div>
		</aside>
	</div>
{/if}
