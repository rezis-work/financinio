import { api } from '$lib/api/client';
import type { UserNotificationItem } from '$lib/api/types';

class NotificationsStore {
	open = $state(false);
	loading = $state(false);
	evaluating = $state(false);
	unreadCount = $state(0);
	items = $state<UserNotificationItem[]>([]);
	statusMsg = $state<string | null>(null);
	private initialized = false;

	init() {
		if (this.initialized) return;
		this.initialized = true;
		this.loadFeed(true);
		api
			.evaluateNotifications(false)
			.then((res) => {
				if (res.created_count > 0 || res.unread_count !== this.unreadCount) {
					this.loadFeed(true);
				}
			})
			.catch(() => {});
	}

	async loadFeed(silent = true) {
		if (!silent) this.loading = true;
		try {
			const res = await api.listNotifications(false);
			this.unreadCount = res.unread_count;
			this.items = res.items;
		} catch {
			// keep UI clean on transient network hiccup
		} finally {
			this.loading = false;
		}
	}

	async openDrawer() {
		this.open = true;
		this.statusMsg = null;
		await this.loadFeed(false);
	}

	closeDrawer() {
		this.open = false;
	}

	async evaluateNow(sendEmail = false) {
		this.evaluating = true;
		this.statusMsg = null;
		try {
			const res = await api.evaluateNotifications(sendEmail);
			await this.loadFeed(true);
			if (res.created_count > 0) {
				this.statusMsg =
					res.emailed_count > 0
						? `Found ${res.created_count} new alert${res.created_count === 1 ? '' : 's'} & emailed ${res.emailed_count}.`
						: `Found ${res.created_count} new alert${res.created_count === 1 ? '' : 's'}.`;
			} else {
				this.statusMsg = 'All clear — no new triggers right now.';
			}
		} catch {
			this.statusMsg = 'Alert scan failed. Please try again.';
		} finally {
			this.evaluating = false;
		}
	}

	async markRead(n: UserNotificationItem) {
		if (!n.is_read) {
			this.items = this.items.map((it) => (it.id === n.id ? { ...it, is_read: true } : it));
			this.unreadCount = Math.max(0, this.unreadCount - 1);
			await api.markNotificationRead(n.id).catch(() => {});
		}
	}

	async markAllRead() {
		this.items = this.items.map((n) => ({ ...n, is_read: true }));
		this.unreadCount = 0;
		await api.markAllNotificationsRead().catch(() => {});
	}

	async dismiss(id: string) {
		const target = this.items.find((n) => n.id === id);
		this.items = this.items.filter((n) => n.id !== id);
		if (target && !target.is_read) {
			this.unreadCount = Math.max(0, this.unreadCount - 1);
		}
		await api.deleteNotification(id).catch(() => {});
	}
}

export const notificationsStore = new NotificationsStore();
