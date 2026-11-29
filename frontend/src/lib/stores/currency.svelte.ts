import { api } from '$lib/api/client';
import type { FxRatesTable } from '$lib/api/types';

const STORAGE_KEY = 'financinio_display_currency';

class CurrencyStore {
	displayCurrency = $state<string | null>(null);
	ratesTable = $state<FxRatesTable | null>(null);
	loading = $state(false);
	private loadedBase = '';

	init() {
		if (typeof window !== 'undefined') {
			const saved = localStorage.getItem(STORAGE_KEY);
			if (saved && saved.length === 3) {
				this.displayCurrency = saved.toUpperCase();
			}
		}
	}

	async loadRates(baseCurrency = 'GEL', forceRefresh = false) {
		const norm = (baseCurrency || 'GEL').toUpperCase();
		if (!forceRefresh && this.ratesTable && this.loadedBase === norm) return;
		this.loading = true;
		try {
			this.ratesTable = await api.fxRates(norm, forceRefresh);
			this.loadedBase = norm;
		} catch {
			// keep graceful fallback
		} finally {
			this.loading = false;
		}
	}

	setDisplayCurrency(ccy: string | null) {
		this.displayCurrency = ccy ? ccy.toUpperCase() : null;
		if (typeof window !== 'undefined') {
			if (this.displayCurrency) {
				localStorage.setItem(STORAGE_KEY, this.displayCurrency);
			} else {
				localStorage.removeItem(STORAGE_KEY);
			}
		}
	}

	activeCurrency(userBase: string): string {
		return (this.displayCurrency || userBase || 'USD').toUpperCase();
	}

	convert(amount: number | string, fromCcy: string, toCcy: string): number {
		const num = typeof amount === 'string' ? Number.parseFloat(amount) || 0 : amount;
		const src = (fromCcy || 'USD').toUpperCase();
		const dst = (toCcy || 'USD').toUpperCase();
		if (src === dst || !this.ratesTable) return num;
		const srcToBase = this.ratesTable.rates_to_base[src];
		const dstToBase = this.ratesTable.rates_to_base[dst];
		if (!srcToBase || !dstToBase) return num;
		return (num * srcToBase) / dstToBase;
	}
}

export const currencyStore = new CurrencyStore();
