<script lang="ts">
	import { onMount } from 'svelte';
	import { api, ApiError } from '$lib/api/client';
	import type { Account, ClientInvoiceItem, ClientInvoicesOverview } from '$lib/api/types';
	import { formatMoney } from '$lib/utils/format';
	import {
		FileText,
		Plus,
		Send,
		CheckCircle2,
		Printer,
		Trash2,
		X,
		AlertTriangle,
		Clock
	} from 'lucide-svelte';

	let {
		onPaid
	}: {
		onPaid?: () => void;
	} = $props();

	let overview = $state<ClientInvoicesOverview | null>(null);
	let accounts = $state<Account[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let toast = $state<string | null>(null);
	let busyId = $state<string | null>(null);

	// New Invoice Modal
	let showCreate = $state(false);
	let language = $state<'bilingual' | 'en' | 'ka'>('bilingual');
	let clientName = $state('');
	let clientEmail = $state('');
	let clientTin = $state('');
	let clientAddress = $state('');
	let isGeorgianClient = $state(false);
	let issueDate = $state(new Date().toISOString().slice(0, 10));
	let dueDate = $state(new Date(Date.now() + 14 * 86400_000).toISOString().slice(0, 10));
	let currency = $state('USD');
	let vatRatePct = $state('0');
	let notes = $state('');
	let lineItems = $state<Array<{ description: string; quantity: number; unit: string; unit_price: string }>>([
		{ description: 'Software Engineering Services', quantity: 1, unit: 'month', unit_price: '' }
	]);
	let creating = $state(false);

	// Mark Paid modal
	let payInvoiceTarget = $state<ClientInvoiceItem | null>(null);
	let payDate = $state(new Date().toISOString().slice(0, 10));
	let payAccountId = $state('');

	async function loadData() {
		loading = true;
		error = null;
		try {
			const [invRes, accRes] = await Promise.all([
				api.listClientInvoices(),
				api.listAccounts().catch(() => [])
			]);
			overview = invRes;
			accounts = accRes.filter((a) => !a.is_archived);
		} catch (e) {
			error = e instanceof ApiError ? e.message : 'Failed to load client invoices';
		} finally {
			loading = false;
		}
	}

	function addLine() {
		lineItems = [...lineItems, { description: '', quantity: 1, unit: 'service', unit_price: '' }];
	}

	function removeLine(idx: number) {
		if (lineItems.length <= 1) return;
		lineItems = lineItems.filter((_, i) => i !== idx);
	}

	async function handleCreate(e: SubmitEvent) {
		e.preventDefault();
		const validLines = lineItems.filter((l) => l.description.trim() && Number.parseFloat(l.unit_price) > 0);
		if (!clientName.trim() || validLines.length === 0) return;
		creating = true;
		error = null;
		try {
			await api.createClientInvoice({
				language,
				client_name: clientName.trim(),
				client_email: clientEmail.trim() || null,
				client_tin: clientTin.trim() || null,
				client_address: clientAddress.trim() || null,
				is_georgian_client: isGeorgianClient,
				issue_date: issueDate,
				due_date: dueDate,
				currency,
				vat_rate_pct: vatRatePct || '0',
				items: validLines,
				notes: notes.trim() || null
			});
			showCreate = false;
			clientName = '';
			clientEmail = '';
			clientTin = '';
			clientAddress = '';
			notes = '';
			lineItems = [{ description: 'Software Engineering Services', quantity: 1, unit: 'month', unit_price: '' }];
			toast = 'Bilingual client invoice created!';
			await loadData();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not create invoice';
		} finally {
			creating = false;
		}
	}

	async function handlePrint(inv: ClientInvoiceItem) {
		busyId = inv.id;
		try {
			const html = await api.fetchInvoicePrintHtml(inv.id);
			const w = window.open('', '_blank', 'width=920,height=900');
			if (w) {
				w.document.open();
				w.document.write(html);
				w.document.close();
			}
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not open printable invoice';
		} finally {
			busyId = null;
		}
	}

	async function handleSendEmail(inv: ClientInvoiceItem) {
		busyId = inv.id;
		error = null;
		try {
			const res = await api.sendClientInvoice(inv.id);
			toast = res.sent
				? `Invoice ${inv.invoice_number} emailed to ${inv.client_email}!`
				: `Marked ${inv.invoice_number} as Sent (${res.detail}).`;
			await loadData();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Send failed';
		} finally {
			busyId = null;
		}
	}

	async function handleConfirmPaid(e: SubmitEvent) {
		e.preventDefault();
		if (!payInvoiceTarget) return;
		busyId = payInvoiceTarget.id;
		error = null;
		try {
			await api.markClientInvoicePaid(payInvoiceTarget.id, {
				paid_date: payDate,
				account_id: payAccountId || null
			});
			toast = `Marked ${payInvoiceTarget.invoice_number} Paid & auto-logged to 1% IE Tax with official payment-date NBG rate!`;
			payInvoiceTarget = null;
			await loadData();
			onPaid?.();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not mark invoice paid';
		} finally {
			busyId = null;
		}
	}

	async function handleDelete(inv: ClientInvoiceItem) {
		if (!confirm(`Delete invoice ${inv.invoice_number}?`)) return;
		try {
			await api.deleteClientInvoice(inv.id);
			await loadData();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Delete failed';
		}
	}

	onMount(() => {
		loadData();
	});
</script>

<div class="space-y-5">
	{#if toast}
		<div class="px-4 py-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between">
			<span>{toast}</span>
			<button type="button" onclick={() => (toast = null)} class="text-slate-400 hover:text-white cursor-pointer">✕</button>
		</div>
	{/if}
	{#if error}
		<div class="px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">{error}</div>
	{/if}

	<!-- KPI Row + Create CTA -->
	<div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
		<div class="grid grid-cols-3 gap-3 flex-1">
			<div class="card-surface rounded-2xl p-4">
				<div class="text-[10px] text-slate-400 uppercase tracking-wider">Outstanding AR</div>
				<div class="text-lg font-bold font-mono-num text-cyan-300 mt-1">
					{formatMoney(overview?.outstanding_gel || '0', 'GEL')}
				</div>
				<div class="text-[10px] text-slate-500">Sent &amp; awaiting payment</div>
			</div>
			<div class="card-surface rounded-2xl p-4 {(overview?.overdue_count || 0) > 0 ? 'border-rose-500/40' : ''}">
				<div class="text-[10px] text-slate-400 uppercase tracking-wider">Overdue</div>
				<div class="text-lg font-bold font-mono-num {(overview?.overdue_count || 0) > 0 ? 'text-rose-400' : 'text-white'} mt-1">
					{formatMoney(overview?.overdue_gel || '0', 'GEL')}
				</div>
				<div class="text-[10px] text-slate-500">{overview?.overdue_count || 0} past due</div>
			</div>
			<div class="card-surface rounded-2xl p-4 border-emerald-500/20">
				<div class="text-[10px] text-slate-400 uppercase tracking-wider">Paid YTD</div>
				<div class="text-lg font-bold font-mono-num text-emerald-400 mt-1">
					{formatMoney(overview?.paid_ytd_gel || '0', 'GEL')}
				</div>
				<div class="text-[10px] text-slate-500">Auto-synced to 1% IE</div>
			</div>
		</div>

		<button
			type="button"
			onclick={() => (showCreate = true)}
			class="inline-flex items-center justify-center gap-2 px-4 py-3 rounded-2xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer shrink-0"
		>
			<Plus class="w-4 h-4" /> New Bilingual EN/KA Invoice
		</button>
	</div>

	<!-- Invoices Table -->
	<div class="card-surface rounded-2xl overflow-hidden">
		<div class="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
			<h3 class="text-sm font-bold text-white flex items-center gap-2">
				<FileText class="w-4 h-4 text-emerald-400" /> Client Invoices &amp; Accounts Receivable ({overview?.count || 0})
			</h3>
			<span class="text-[11px] text-slate-400">Configure IBAN/SWIFT in Tax Settings ⚙ for invoice headers</span>
		</div>

		{#if loading && !overview}
			<div class="py-12 text-center text-xs text-slate-400">Loading client invoices...</div>
		{:else if !overview || overview.items.length === 0}
			<div class="p-10 text-center space-y-2">
				<FileText class="w-8 h-8 text-slate-600 mx-auto" />
				<p class="text-xs font-semibold text-white">No client invoices yet</p>
				<p class="text-[11px] text-slate-500">
					Create print-ready English / Georgian (EN/KA) PDF invoices, email clients directly, and auto-log paid invoices into your 1% IE Tax ledger with NBG rates.
				</p>
			</div>
		{:else}
			<div class="overflow-x-auto">
				<table class="w-full text-xs">
					<thead class="bg-slate-900/80 text-slate-400 text-[10px] uppercase">
						<tr>
							<th class="text-left px-4 py-2.5">Invoice #</th>
							<th class="text-left px-3 py-2.5">Client</th>
							<th class="text-left px-3 py-2.5">Issued / Due</th>
							<th class="text-right px-3 py-2.5">Total</th>
							<th class="text-left px-3 py-2.5">Status</th>
							<th class="text-right px-4 py-2.5">Actions</th>
						</tr>
					</thead>
					<tbody class="divide-y divide-slate-800/60">
						{#each overview.items as inv}
							<tr class="hover:bg-slate-900/40">
								<td class="px-4 py-3 font-mono-num font-bold text-white">
									{inv.invoice_number}
									<div class="text-[9px] font-sans font-normal uppercase text-slate-500">
										{inv.language} {inv.is_georgian_client ? '· GE Domestic' : '· Export'}
									</div>
								</td>
								<td class="px-3 py-3">
									<div class="font-semibold text-white">{inv.client_name}</div>
									<div class="text-[10px] text-slate-400">{inv.client_email || inv.client_tin || '—'}</div>
								</td>
								<td class="px-3 py-3 font-mono-num text-slate-400">
									<div>{inv.issue_date}</div>
									<div class="text-[10px] {inv.status === 'overdue' ? 'text-rose-400 font-semibold' : 'text-slate-500'}">
										Due {inv.due_date}
									</div>
								</td>
								<td class="px-3 py-3 text-right font-mono-num font-bold text-white">
									{formatMoney(inv.total_amount, inv.currency)}
								</td>
								<td class="px-3 py-3">
									{#if inv.status === 'paid'}
										<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 text-[10px] font-bold">
											<CheckCircle2 class="w-3 h-3" /> Paid {inv.paid_at ? `(${inv.paid_at})` : ''}
										</span>
									{:else if inv.status === 'overdue'}
										<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-300 text-[10px] font-bold">
											<AlertTriangle class="w-3 h-3" /> {inv.days_overdue}d Overdue
										</span>
									{:else if inv.status === 'sent'}
										<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 text-[10px] font-bold">
											<Clock class="w-3 h-3" /> Sent
										</span>
									{:else}
										<span class="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[10px] font-bold uppercase">
											{inv.status}
										</span>
									{/if}
								</td>
								<td class="px-4 py-3 text-right">
									<div class="inline-flex items-center gap-1.5">
										<button
											type="button"
											disabled={busyId === inv.id}
											onclick={() => handlePrint(inv)}
											class="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200 cursor-pointer"
											title="Print / Save Bilingual PDF"
										>
											<Printer class="w-3 h-3 text-cyan-400" /> PDF
										</button>
										{#if inv.status !== 'paid' && inv.client_email}
											<button
												type="button"
												disabled={busyId === inv.id}
												onclick={() => handleSendEmail(inv)}
												class="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-[11px] font-semibold text-cyan-200 cursor-pointer"
											>
												<Send class="w-3 h-3" /> Send
											</button>
										{/if}
										{#if inv.status !== 'paid'}
											<button
												type="button"
												disabled={busyId === inv.id}
												onclick={() => {
													payInvoiceTarget = inv;
													payDate = new Date().toISOString().slice(0, 10);
													payAccountId = accounts.find((a) => a.currency === inv.currency)?.id || '';
												}}
												class="px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/35 text-[11px] font-bold text-emerald-300 cursor-pointer"
											>
												Mark Paid
											</button>
										{/if}
										<button
											type="button"
											onclick={() => handleDelete(inv)}
											class="p-1 text-slate-500 hover:text-rose-400 cursor-pointer"
											title="Delete"
										>
											<Trash2 class="w-3.5 h-3.5" />
										</button>
									</div>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</div>
</div>

<!-- Create Bilingual Invoice Modal -->
{#if showCreate}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (showCreate = false)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<form
			onsubmit={handleCreate}
			class="relative z-10 w-full max-w-xl rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-3.5 shadow-2xl max-h-[88vh] overflow-y-auto"
		>
			<div class="flex items-center justify-between">
				<h3 class="text-sm font-bold text-white">New Client Invoice (EN / KA PDF)</h3>
				<button type="button" onclick={() => (showCreate = false)} class="text-slate-400 hover:text-white cursor-pointer">
					<X class="w-4 h-4" />
				</button>
			</div>

			<div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
				<label class="space-y-1">
					<span class="text-slate-400">Client Name</span>
					<input bind:value={clientName} required placeholder="Acme Global Inc." class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">Client Email (optional, for Resend)</span>
					<input bind:value={clientEmail} type="email" placeholder="ap@client.com" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">Client TIN / Reg # (optional)</span>
					<input bind:value={clientTin} placeholder="204554815" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">Invoice Language</span>
					<select bind:value={language} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white">
						<option value="bilingual">Bilingual (EN / ქართული)</option>
						<option value="en">English Only</option>
						<option value="ka">Georgian Only (ქართული)</option>
					</select>
				</label>
			</div>

			<label class="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
				<input type="checkbox" bind:checked={isGeorgianClient} class="rounded" />
				<span>Georgian Domestic Client (counts toward 100,000 ₾ rolling 12m VAT threshold)</span>
			</label>

			<div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
				<label class="space-y-1">
					<span class="text-slate-400">Issue Date</span>
					<input bind:value={issueDate} type="date" required class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">Due Date</span>
					<input bind:value={dueDate} type="date" required class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">Currency</span>
					<select bind:value={currency} class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white">
						<option value="USD">USD</option>
						<option value="EUR">EUR</option>
						<option value="GEL">GEL</option>
						<option value="GBP">GBP</option>
					</select>
				</label>
				<label class="space-y-1">
					<span class="text-slate-400">VAT %</span>
					<input bind:value={vatRatePct} type="number" step="1" min="0" max="30" class="w-full px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white font-mono-num" />
				</label>
			</div>

			<!-- Line Items -->
			<div class="space-y-2">
				<div class="flex items-center justify-between text-xs">
					<span class="font-semibold text-slate-300">Line Items</span>
					<button type="button" onclick={addLine} class="text-[11px] font-semibold text-emerald-300 hover:text-emerald-200 cursor-pointer">+ Add Row</button>
				</div>
				{#each lineItems as item, idx}
					<div class="grid grid-cols-12 gap-2 items-center text-xs">
						<input bind:value={item.description} required placeholder="Service description" class="col-span-6 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-white" />
						<input bind:value={item.quantity} type="number" step="0.5" min="0.1" class="col-span-2 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono-num" />
						<input bind:value={item.unit_price} type="number" step="0.01" min="0.01" required placeholder="Price" class="col-span-3 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono-num" />
						<button type="button" onclick={() => removeLine(idx)} class="col-span-1 text-slate-500 hover:text-rose-400 cursor-pointer">✕</button>
					</div>
				{/each}
			</div>

			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Notes (optional)</span>
				<input bind:value={notes} placeholder="Wire instructions / PO number" class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
			</label>

			<div class="flex justify-end gap-2 pt-2">
				<button type="button" onclick={() => (showCreate = false)} class="px-3.5 py-2 rounded-xl bg-slate-900 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={creating} class="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold cursor-pointer">
					{creating ? 'Creating...' : 'Create Invoice'}
				</button>
			</div>
		</form>
	</div>
{/if}

<!-- Mark Paid Modal -->
{#if payInvoiceTarget}
	<div class="fixed inset-0 z-50 flex items-center justify-center p-4">
		<button type="button" onclick={() => (payInvoiceTarget = null)} class="fixed inset-0 bg-black/75 backdrop-blur-xs cursor-pointer" aria-label="Close"></button>
		<form onsubmit={handleConfirmPaid} class="relative z-10 w-full max-w-sm rounded-2xl bg-slate-950 border border-slate-800 p-5 space-y-4 shadow-2xl">
			<h3 class="text-sm font-bold text-white">Mark {payInvoiceTarget.invoice_number} Paid</h3>
			<p class="text-xs text-slate-400">
				Automatically logs <strong class="text-white">{formatMoney(payInvoiceTarget.total_amount, payInvoiceTarget.currency)}</strong> into your 1% IE Tax ledger using the official payment-date NBG GEL rate.
			</p>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Payment Received Date</span>
				<input bind:value={payDate} type="date" required class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white" />
			</label>
			<label class="block space-y-1 text-xs">
				<span class="text-slate-400">Also Record Bank Inflow Into Account (optional)</span>
				<select bind:value={payAccountId} class="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white">
					<option value="">Don't create ledger transaction</option>
					{#each accounts as acc}
						<option value={acc.id}>{acc.name} ({acc.currency})</option>
					{/each}
				</select>
			</label>
			<div class="flex justify-end gap-2">
				<button type="button" onclick={() => (payInvoiceTarget = null)} class="px-3.5 py-2 rounded-xl bg-slate-900 text-xs text-slate-300 cursor-pointer">Cancel</button>
				<button type="submit" disabled={busyId !== null} class="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 text-xs font-bold cursor-pointer">
					Confirm Paid &amp; Log Tax
				</button>
			</div>
		</form>
	</div>
{/if}
