/** @odoo-module **/

import publicWidget from "@web/legacy/js/public/public_widget";

publicWidget.registry.NiupackOvertimePeriod = publicWidget.Widget.extend({
    selector: "[data-overtime-period]",
    events: { "click [data-period-value]": "_selectPeriod" },
    _selectPeriod(event) {
        const option = event.currentTarget;
        const dropdown = option.closest(".dropdown");
        dropdown.querySelector("input").value = option.dataset.periodValue;
        dropdown.querySelector("[data-period-label]").textContent = option.textContent;
        for (const item of dropdown.querySelectorAll("[data-period-value]")) {
            item.setAttribute("aria-current", String(item === option));
        }
    },
});

publicWidget.registry.NiupackOvertimeTabletStatus = publicWidget.Widget.extend({
    selector: "[data-overtime-status-url]",

    start() {
        this.receipt = this.el.querySelector("[data-overtime-receipt]");
        this.timer = window.setTimeout(() => this.poll(), 1500);
        return this._super(...arguments);
    },

    destroy() {
        this.finished = true;
        window.clearTimeout(this.timer);
        return this._super(...arguments);
    },

    async poll() {
        try {
            const response = await window.fetch(this.el.dataset.overtimeStatusUrl, {
                cache: "no-store",
                redirect: "error",
            });
            if (response.ok) {
                const data = await response.json();
                if (data.message && !this.finished) {
                    this.receipt.textContent = data.message;
                    this.receipt.classList.remove("d-none");
                    this.receipt.classList.add(data.used ? "alert-success" : "alert-warning");
                    this.el.querySelector("img").classList.add("d-none");
                    if (data.used) {
                        this.el.querySelector("form").classList.add("d-none");
                        this.el.dispatchEvent(new Event("overtime-receipt", { bubbles: true }));
                    }
                    this.finished = true;
                }
            }
        } catch {
            // Wait for the server before displaying a receipt.
        }
        if (!this.finished) {
            this.timer = window.setTimeout(() => this.poll(), 1500);
        }
    },
});

publicWidget.registry.NiupackOvertimeBoard = publicWidget.Widget.extend({
    selector: "[data-overtime-board]",

    start() {
        this.url = this.el.dataset.overtimeBoard;
        if (window.location.pathname.endsWith("/tablet/code")) {
            window.history.replaceState(null, "", this.url);
        }
        this.onReceipt = () => this.refresh();
        this.el.addEventListener("overtime-receipt", this.onReceipt);
        this.timer = window.setInterval(() => this.refresh(), 5000);
        return this._super(...arguments);
    },

    destroy() {
        this.stopped = true;
        window.clearInterval(this.timer);
        this.el.removeEventListener("overtime-receipt", this.onReceipt);
        return this._super(...arguments);
    },

    async refresh() {
        if (this.loading || this.stopped) {
            return;
        }
        this.loading = true;
        try {
            const response = await fetch(this.url, { cache: "no-store", redirect: "error" });
            if (!response.ok) {
                return;
            }
            const doc = new DOMParser().parseFromString(await response.text(), "text/html");
            const selector = "[data-overtime-roster]";
            const fresh = doc.querySelector(selector);
            const current = this.el.querySelector(selector);
            if (fresh && current && !this.stopped) {
                // CSRF tokens can change between renders. Compare only visible state and row identity.
                const signature = (roster) => JSON.stringify([...roster.querySelectorAll("form")].map(
                    (form) => [form.elements.record_id.value, form.querySelector("strong").textContent,
                        ...[...form.querySelectorAll("button")].map((button) => button.disabled)]
                ));
                if (signature(fresh) !== signature(current)) {
                    current.replaceWith(fresh);
                }
            }
        } catch {
            // Keep the last confirmed state when the connection is interrupted.
        } finally {
            this.loading = false;
        }
    },
});
