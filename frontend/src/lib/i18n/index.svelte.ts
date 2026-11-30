import { translateToKa } from './ka';

export type Locale = 'en' | 'ka';

const STORAGE_KEY = 'financinio_locale';
const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'CODE', 'PRE', 'TEXTAREA', 'SVG', 'NOSCRIPT']);

// Lossless caches of original English values so toggling ka <-> en is 100% reversible
const originalTextMap = new WeakMap<Text, { en: string; kaApplied: string | null }>();
const originalAttrMap = new WeakMap<
	Element,
	{
		placeholder?: { en: string; kaApplied: string | null };
		title?: { en: string; kaApplied: string | null };
		ariaLabel?: { en: string; kaApplied: string | null };
	}
>();

function shouldSkipElement(el: Element | null): boolean {
	let cur: Element | null = el;
	while (cur) {
		if (SKIP_TAGS.has(cur.tagName)) return true;
		if (cur.hasAttribute('data-no-translate')) return true;
		cur = cur.parentElement;
	}
	return false;
}

class I18nStore {
	locale = $state<Locale>('en');
	private observer: MutationObserver | null = null;
	private applying = false;
	private scheduled = false;

	hydrate() {
		if (typeof window === 'undefined') return;
		const saved = localStorage.getItem(STORAGE_KEY);
		if (saved === 'ka' || saved === 'en') {
			this.locale = saved;
		}
		this.syncDocumentLang();
		this.startObserver();
		if (this.locale === 'ka') {
			this.applyToTree(document.body);
		}
	}

	setLocale(next: Locale) {
		this.locale = next;
		if (typeof window !== 'undefined') {
			localStorage.setItem(STORAGE_KEY, next);
			this.syncDocumentLang();
			this.applyToTree(document.body);
		}
	}

	toggle() {
		this.setLocale(this.locale === 'en' ? 'ka' : 'en');
	}

	t(text: string): string {
		if (this.locale !== 'ka') return text;
		return translateToKa(text) ?? text;
	}

	private syncDocumentLang() {
		if (typeof document === 'undefined') return;
		document.documentElement.lang = this.locale === 'ka' ? 'ka' : 'en';
	}

	private startObserver() {
		if (typeof window === 'undefined' || this.observer) return;
		this.observer = new MutationObserver(() => {
			if (this.applying || this.locale !== 'ka' || this.scheduled) return;
			this.scheduled = true;
			requestAnimationFrame(() => {
				this.scheduled = false;
				if (this.locale === 'ka' && document.body) {
					this.applyToTree(document.body);
				}
			});
		});
		this.observer.observe(document.body, {
			childList: true,
			subtree: true,
			characterData: true
		});
	}

	applyToTree(root: Node | null) {
		if (!root || typeof document === 'undefined') return;
		this.applying = true;
		try {
			const toKa = this.locale === 'ka';
			const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
			let node: Node | null = walker.nextNode();
			while (node) {
				if (node.nodeType === Node.TEXT_NODE) {
					const textNode = node as Text;
					if (!shouldSkipElement(textNode.parentElement)) {
						this.processTextNode(textNode, toKa);
					}
				} else if (node.nodeType === Node.ELEMENT_NODE) {
					const el = node as Element;
					if (!shouldSkipElement(el)) {
						this.processElementAttrs(el, toKa);
					}
				}
				node = walker.nextNode();
			}
		} finally {
			this.applying = false;
		}
	}

	private processTextNode(node: Text, toKa: boolean) {
		const cur = node.nodeValue ?? '';
		let rec = originalTextMap.get(node);

		if (toKa) {
			if (!rec) {
				const translated = translateToKa(cur);
				if (translated && translated !== cur) {
					originalTextMap.set(node, { en: cur, kaApplied: translated });
					node.nodeValue = translated;
				}
			} else if (cur !== rec.kaApplied) {
				// Svelte dynamically updated the English text node — refresh original & translate again
				const translated = translateToKa(cur);
				if (translated && translated !== cur) {
					rec.en = cur;
					rec.kaApplied = translated;
					node.nodeValue = translated;
				} else if (cur === rec.en && rec.kaApplied) {
					node.nodeValue = rec.kaApplied;
				}
			}
		} else if (rec && cur === rec.kaApplied) {
			node.nodeValue = rec.en;
		}
	}

	private processElementAttrs(el: Element, toKa: boolean) {
		const attrs: Array<['placeholder' | 'title' | 'aria-label', 'placeholder' | 'title' | 'ariaLabel']> = [
			['placeholder', 'placeholder'],
			['title', 'title'],
			['aria-label', 'ariaLabel']
		];
		for (const [attrName, key] of attrs) {
			const val = el.getAttribute(attrName);
			if (!val) continue;
			let recMap = originalAttrMap.get(el);
			const rec = recMap?.[key];
			if (toKa) {
				if (!rec) {
					const translated = translateToKa(val);
					if (translated && translated !== val) {
						if (!recMap) {
							recMap = {};
							originalAttrMap.set(el, recMap);
						}
						recMap[key] = { en: val, kaApplied: translated };
						el.setAttribute(attrName, translated);
					}
				} else if (val !== rec.kaApplied) {
					const translated = translateToKa(val);
					if (translated && translated !== val) {
						rec.en = val;
						rec.kaApplied = translated;
						el.setAttribute(attrName, translated);
					} else if (val === rec.en && rec.kaApplied) {
						el.setAttribute(attrName, rec.kaApplied);
					}
				}
			} else if (rec && val === rec.kaApplied) {
				el.setAttribute(attrName, rec.en);
			}
		}
	}
}

export const i18n = new I18nStore();

export function t(text: string): string {
	return i18n.t(text);
}
