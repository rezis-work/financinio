<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api/client';
	import type { VaultDocument, VaultListResponse } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		FolderLock,
		Search,
		UploadCloud,
		ShieldAlert,
		FileText,
		Image as ImageIcon,
		Eye,
		Trash2,
		X,
		CalendarClock,
		Paperclip,
		Pencil,
		CheckCircle2
	} from 'lucide-svelte';

	let vault = $state<VaultListResponse | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let successMsg = $state<string | null>(null);

	let query = $state('');
	let docTypeFilter = $state('all');
	let warrantyOnly = $state(false);
	let searchTimer: ReturnType<typeof setTimeout> | null = null;

	// Upload modal
	let showUpload = $state(false);
	let uploadFile = $state<File | null>(null);
	let merchantName = $state('');
	let totalAmount = $state('');
	let currency = $state('GEL');
	let returnByDate = $state('');
	let warrantyDate = $state('');
	let notes = $state('');
	let uploading = $state(false);

	// Preview modal
	let previewDoc = $state<VaultDocument | null>(null);
	let previewUrl = $state<string | null>(null);
	let previewMime = $state('');
	let loadingPreview = $state(false);

	// Edit metadata modal
	let editingDoc = $state<VaultDocument | null>(null);
	let editMerchant = $state('');
	let editReturnBy = $state('');
	let editWarranty = $state('');
	let editNotes = $state('');
	let savingEdit = $state(false);

	async function loadVault() {
		loading = true;
		error = null;
		try {
			vault = await api.listVaultDocuments({
				q: query.trim() || undefined,
				docType: docTypeFilter,
				warrantyOnly
			});
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load Document Vault';
		} finally {
			loading = false;
		}
	}

	function scheduleSearch() {
		if (searchTimer) clearTimeout(searchTimer);
		searchTimer = setTimeout(() => {
			loadVault();
		}, 280);
	}

	async function openPreview(doc: VaultDocument) {
		previewDoc = doc;
		if (previewUrl) {
			URL.revokeObjectURL(previewUrl);
			previewUrl = null;
		}
		loadingPreview = true;
		try {
			const { blob, contentType } = await api.fetchVaultFileBlob(doc.id);
			previewMime = contentType;
			previewUrl = URL.createObjectURL(blob);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Could not load document preview';
		} finally {
			loadingPreview = false;
		}
	}

	function closePreview() {
		previewDoc = null;
		if (previewUrl) {
			URL.revokeObjectURL(previewUrl);
			previewUrl = null;
		}
	}

	function openEdit(doc: VaultDocument) {
		editingDoc = doc;
		editMerchant = doc.merchant_name || '';
		editReturnBy = doc.return_by_date || '';
		editWarranty = doc.warranty_expires_at || '';
		editNotes = doc.notes || '';
	}

	async function handleSaveEdit(e: SubmitEvent) {
		e.preventDefault();
		if (!editingDoc) return;
		savingEdit = true;
		try {
			await api.updateVaultDocument(editingDoc.id, {
				merchant_name: editMerchant.trim() || null,
				return_by_date: editReturnBy || null,
				warranty_expires_at: editWarranty || null,
				notes: editNotes.trim() || null
			});
			editingDoc = null;
			successMsg = 'Document warranty & return metadata updated.';
			await loadVault();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Failed to update metadata';
		} finally {
			savingEdit = false;
		}
	}

	async function handleUpload(e: SubmitEvent) {
		e.preventDefault();
		if (!uploadFile) return;
		uploading = true;
		error = null;
		try {
			const form = new FormData();
			form.append('file', uploadFile);
			if (merchantName.trim()) form.append('merchant_name', merchantName.trim());
			if (totalAmount) form.append('total_amount', totalAmount);
			if (currency) form.append('currency', currency);
			if (returnByDate) form.append('return_by_date', returnByDate);
			if (warrantyDate) form.append('warranty_expires_at', warrantyDate);
			if (notes.trim()) form.append('notes', notes.trim());

			await api.uploadVaultReceipt(form);
			showUpload = false;
			uploadFile = null;
			merchantName = '';
			totalAmount = '';
			returnByDate = '';
			warrantyDate = '';
			notes = '';
			successMsg = 'Saved to Vault & indexed for Luna semantic search!';
			await loadVault();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Upload failed';
		} finally {
			uploading = false;
		}
	}

	async function handleDelete(doc: VaultDocument) {
		try {
			await api.deleteVaultDocument(doc.id);
			successMsg = `Removed "${doc.filename}" from Vault & Upstash Vector.`;
			await loadVault();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Delete failed';
		}
	}

	function formatSize(bytes: number): string {
		if (bytes < 1024) return `${bytes} B`;
		if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
		return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
	}

	onMount(() => {
		loadVault();
	});
</script>

<div class="space-y-5">
	<!-- Header -->
	<div class="flex flex-wrap items-center justify-between gap-3">
		<div>
			<h2 class="text-base font-bold text-white flex items-center gap-2">
				<FolderLock class="w-4 h-4 text-cyan-400" />
				Receipts, Statements & Warranty Vault
			</h2>
			<p class="text-xs text-slate-400 mt-0.5">
				Semantic search across all uploaded receipts & PDFs with return-window and warranty expiration tracking
			</p>
		</div>

		<button
			type="button"
			onclick={() => (showUpload = true)}
			class="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold transition cursor-pointer"
		>
			<UploadCloud class="w-4 h-4" />
			Add Receipt / Warranty
		</button>
	</div>

	{#if successMsg}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between">
			<span class="inline-flex items-center gap-2">
				<CheckCircle2 class="w-4 h-4 text-emerald-400" />
				{successMsg}
			</span>
			<button type="button" onclick={() => (successMsg = null)} class="text-slate-400 hover:text-white cursor-pointer">
				<X class="w-3.5 h-3.5" />
			</button>
		</div>
	{/if}

	{#if error}
		<div class="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	<!-- Stats + Search Controls -->
	<div class="grid grid-cols-1 md:grid-cols-3 gap-3">
		<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-3.5">
			<div class="text-[11px] text-slate-400 uppercase tracking-wider">Vault Files</div>
			<div class="text-xl font-bold text-white font-mono-num mt-0.5">
				{vault?.total_vault_documents ?? 0}
			</div>
		</div>
		<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-3.5">
			<div class="text-[11px] text-slate-400 uppercase tracking-wider">Warranties / Returns Tracked</div>
			<div class="text-xl font-bold text-cyan-300 font-mono-num mt-0.5">
				{vault?.warranty_tracked_count ?? 0}
			</div>
		</div>
		<div class="rounded-2xl bg-slate-900/70 border border-slate-800/80 p-3.5">
			<div class="text-[11px] text-slate-400 uppercase tracking-wider">Expiring Soon</div>
			<div class="text-xl font-bold font-mono-num mt-0.5 {(vault?.expiring_soon_count ?? 0) > 0 ? 'text-amber-400' : 'text-emerald-400'}">
				{vault?.expiring_soon_count ?? 0}
			</div>
		</div>
	</div>

	<div class="flex flex-wrap items-center gap-2.5">
		<div class="relative flex-1 min-w-[220px]">
			<Search class="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
			<input
				bind:value={query}
				oninput={scheduleSearch}
				placeholder="Semantic search receipts & statements (e.g. Zoomer laptop warranty, BOG Oct)..."
				class="w-full pl-10 pr-4 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-white placeholder:text-slate-500 focus:border-cyan-500 outline-none"
			/>
		</div>

		<select
			bind:value={docTypeFilter}
			onchange={() => loadVault()}
			class="px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200 outline-none"
		>
			<option value="all">All Types</option>
			<option value="receipt">Receipts</option>
			<option value="bog_pdf">BOG Statements</option>
			<option value="pdf_statement">PDF Statements</option>
			<option value="csv">CSV / Excel</option>
		</select>

		<button
			type="button"
			onclick={() => {
				warrantyOnly = !warrantyOnly;
				loadVault();
			}}
			class="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border text-xs font-semibold transition cursor-pointer {warrantyOnly
				? 'bg-amber-500/15 border-amber-500/40 text-amber-300'
				: 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'}"
		>
			<ShieldAlert class="w-3.5 h-3.5" />
			Warranty / Return Only
		</button>
	</div>

	<!-- Vault Grid -->
	{#if loading}
		<div class="py-12 text-center text-xs text-slate-400">Searching Vault...</div>
	{:else if !vault || vault.items.length === 0}
		<div class="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center space-y-2">
			<FolderLock class="w-7 h-7 text-slate-500 mx-auto" />
			<div class="text-sm font-semibold text-slate-200">No matching documents in your Vault</div>
			<p class="text-xs text-slate-400 max-w-sm mx-auto">
				Upload a receipt photo, invoice, or warranty PDF to keep it searchable forever and track return deadlines.
			</p>
		</div>
	{:else}
		<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
			{#each vault.items as doc (doc.id)}
				<div class="rounded-2xl bg-slate-900/80 border border-slate-800/90 p-4 flex flex-col justify-between gap-3 hover:border-slate-700 transition">
					<div class="space-y-2.5">
						<div class="flex items-start justify-between gap-2">
							<div class="flex items-center gap-2.5 min-w-0">
								<div class="w-9 h-9 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-center shrink-0 text-cyan-400">
									{#if doc.mime_type.startsWith('image/')}
										<ImageIcon class="w-4 h-4" />
									{:else}
										<FileText class="w-4 h-4" />
									{/if}
								</div>
								<div class="min-w-0">
									<div class="text-xs font-bold text-white truncate" title={doc.filename}>
										{doc.merchant_name || doc.filename}
									</div>
									<div class="text-[11px] text-slate-400 truncate">
										{doc.filename} · {formatSize(doc.file_size)}
									</div>
								</div>
							</div>
							{#if doc.total_amount}
								<span class="text-xs font-bold font-mono-num text-emerald-300 shrink-0">
									{formatMoney(doc.total_amount, doc.currency || 'USD')}
								</span>
							{/if}
						</div>

						<!-- Badges -->
						<div class="flex flex-wrap gap-1.5 text-[10px]">
							<span class="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 uppercase font-semibold">
								{doc.doc_type.replace('_', ' ')}
							</span>
							{#if doc.linked_transactions_count > 0}
								<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 font-semibold">
									<Paperclip class="w-2.5 h-2.5" />
									{doc.linked_transactions_count} tx
								</span>
							{/if}
							{#if doc.semantic_score}
								<span class="px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 font-mono-num">
									{Math.round(doc.semantic_score * 100)}% match
								</span>
							{/if}
							{#if doc.return_by_date}
								<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-semibold {doc.return_status === 'expiring_soon'
									? 'bg-amber-500/20 text-amber-300'
									: doc.return_status === 'expired'
										? 'bg-slate-800 text-slate-500'
										: 'bg-emerald-500/15 text-emerald-300'}">
									<CalendarClock class="w-2.5 h-2.5" />
									Return: {doc.return_by_date}
								</span>
							{/if}
							{#if doc.warranty_expires_at}
								<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-semibold {doc.warranty_status === 'expiring_soon'
									? 'bg-amber-500/20 text-amber-300'
									: doc.warranty_status === 'expired'
										? 'bg-slate-800 text-slate-500'
										: 'bg-cyan-500/15 text-cyan-300'}">
									<ShieldAlert class="w-2.5 h-2.5" />
									Warranty: {doc.warranty_expires_at}
								</span>
							{/if}
						</div>

						{#if doc.notes}
							<p class="text-[11px] text-slate-300 line-clamp-2">{doc.notes}</p>
						{:else if doc.extracted_excerpt}
							<p class="text-[11px] text-slate-500 line-clamp-2">{doc.extracted_excerpt}</p>
						{/if}
					</div>

					<div class="pt-2.5 border-t border-slate-800/80 flex items-center justify-between gap-2">
						<span class="text-[10px] text-slate-500">
							{doc.document_date || doc.created_at.slice(0, 10)}
						</span>
						<div class="flex items-center gap-1">
							{#if doc.is_previewable}
								<button
									type="button"
									onclick={() => openPreview(doc)}
									class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] font-medium text-white cursor-pointer"
								>
									<Eye class="w-3 h-3" /> Preview
								</button>
							{/if}
							<button
								type="button"
								onclick={() => openEdit(doc)}
								class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
								title="Edit warranty & return dates"
							>
								<Pencil class="w-3.5 h-3.5" />
							</button>
							<button
								type="button"
								onclick={() => handleDelete(doc)}
								class="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer"
								title="Delete from Vault"
							>
								<Trash2 class="w-3.5 h-3.5" />
							</button>
						</div>
					</div>
				</div>
			{/each}
		</div>
	{/if}
</div>

<!-- Quick Upload Modal -->
{#if showUpload}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button
			type="button"
			onclick={() => (showUpload = false)}
			class="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
			aria-label="Close upload modal"
		></button>
		<form
			onsubmit={handleUpload}
			class="relative z-10 w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4 shadow-2xl"
		>
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">Save Receipt / Warranty to Vault</h3>
				<button type="button" onclick={() => (showUpload = false)} class="p-1.5 text-slate-400 hover:text-white cursor-pointer">
					<X class="w-4 h-4" />
				</button>
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Receipt Image or PDF</span>
				<input
					type="file"
					accept="image/*,.pdf"
					required
					onchange={(e) => {
						const inp = e.currentTarget as HTMLInputElement;
						uploadFile = inp.files?.[0] ?? null;
					}}
					class="w-full text-xs text-slate-300 file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border-0 file:bg-cyan-500/20 file:text-cyan-300 file:font-semibold"
				/>
			</label>

			<div class="grid grid-cols-2 gap-3">
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Merchant / Store</span>
					<input
						bind:value={merchantName}
						placeholder="Zoomer, Apple Store..."
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none focus:border-cyan-500"
					/>
				</label>
				<div class="grid grid-cols-2 gap-1.5">
					<label class="space-y-1 text-xs">
						<span class="text-slate-400 font-medium">Amount</span>
						<input
							bind:value={totalAmount}
							type="number"
							step="0.01"
							placeholder="0.00"
							class="w-full px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white font-mono-num outline-none"
						/>
					</label>
					<label class="space-y-1 text-xs">
						<span class="text-slate-400 font-medium">CCY</span>
						<select bind:value={currency} class="w-full px-2 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none">
							<option value="GEL">GEL</option>
							<option value="USD">USD</option>
							<option value="EUR">EUR</option>
						</select>
					</label>
				</div>
			</div>

			<div class="grid grid-cols-2 gap-3">
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Return Window Ends</span>
					<input
						bind:value={returnByDate}
						type="date"
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none"
					/>
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Warranty Expires</span>
					<input
						bind:value={warrantyDate}
						type="date"
						class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none"
					/>
				</label>
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Notes / Serial Number</span>
				<input
					bind:value={notes}
					placeholder="e.g. 2-year MacBook warranty, serial #..."
					class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none"
				/>
			</label>

			<div class="flex justify-end gap-2 pt-2">
				<button type="button" onclick={() => (showUpload = false)} class="px-4 py-2 rounded-xl bg-slate-800 text-xs font-semibold text-slate-300 cursor-pointer">
					Cancel
				</button>
				<button type="submit" disabled={uploading || !uploadFile} class="px-4 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold disabled:opacity-50 cursor-pointer">
					{uploading ? 'Uploading...' : 'Save to Vault'}
				</button>
			</div>
		</form>
	</div>
{/if}

<!-- Edit Warranty / Return Metadata Modal -->
{#if editingDoc}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (editingDoc = null)} class="fixed inset-0 bg-slate-950/75 backdrop-blur-xs" aria-label="Close edit"></button>
		<form onsubmit={handleSaveEdit} class="relative z-10 w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 p-6 space-y-4">
			<div class="flex items-center justify-between">
				<h3 class="text-base font-bold text-white">Edit Vault Metadata</h3>
				<button type="button" onclick={() => (editingDoc = null)} class="p-1.5 text-slate-400 hover:text-white cursor-pointer">
					<X class="w-4 h-4" />
				</button>
			</div>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Merchant / Label</span>
				<input bind:value={editMerchant} class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
			</label>
			<div class="grid grid-cols-2 gap-3">
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Return By</span>
					<input bind:value={editReturnBy} type="date" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
				</label>
				<label class="space-y-1 text-xs">
					<span class="text-slate-400 font-medium">Warranty Expires</span>
					<input bind:value={editWarranty} type="date" class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
				</label>
			</div>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400 font-medium">Notes</span>
				<input bind:value={editNotes} class="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-white outline-none" />
			</label>
			<div class="flex justify-end gap-2">
				<button type="button" onclick={() => (editingDoc = null)} class="px-4 py-2 rounded-xl bg-slate-800 text-xs font-semibold text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={savingEdit} class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer">
					{savingEdit ? 'Saving...' : 'Save'}
				</button>
			</div>
		</form>
	</div>
{/if}

<!-- Inline Preview Modal -->
{#if previewDoc}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={closePreview} class="fixed inset-0 bg-slate-950/85 backdrop-blur-xs" aria-label="Close preview"></button>
		<div class="relative z-10 w-full max-w-3xl max-h-[88vh] rounded-2xl bg-slate-900 border border-slate-800 flex flex-col overflow-hidden shadow-2xl">
			<div class="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between gap-3">
				<div class="min-w-0">
					<div class="text-sm font-bold text-white truncate">{previewDoc.merchant_name || previewDoc.filename}</div>
					<div class="text-[11px] text-slate-400 truncate">{previewDoc.filename}</div>
				</div>
				<button type="button" onclick={closePreview} class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer">
					<X class="w-4 h-4" />
				</button>
			</div>
			<div class="flex-1 overflow-auto bg-slate-950 flex items-center justify-center p-4 min-h-[340px]">
				{#if loadingPreview}
					<span class="text-xs text-slate-400">Loading secure document preview...</span>
				{:else if previewUrl && previewMime.startsWith('image/')}
					<img src={previewUrl} alt={previewDoc.filename} class="max-h-[70vh] rounded-xl object-contain" />
				{:else if previewUrl && previewMime === 'application/pdf'}
					<iframe src={previewUrl} title={previewDoc.filename} class="w-full h-[70vh] rounded-xl bg-white"></iframe>
				{:else}
					<span class="text-xs text-slate-400">Preview unavailable for this file type.</span>
				{/if}
			</div>
		</div>
	</div>
{/if}
