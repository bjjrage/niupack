/** @odoo-module **/

import { Component, onWillStart, useRef, useState, useSubEnv } from "@odoo/owl";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { listView } from "@web/views/list/list_view";
import { usePager } from "@web/search/pager_hook";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const { DateTime } = luxon;

class RecordFilters extends Component {
    static template = "niupack_overtime.RecordFilters";
    static components = { Dropdown, DropdownItem };
    static props = {};
    setup() {
        this.filter = useState(this.env.overtimeFilter);
    }
    get sectionLabel() {
        return this.filter.sections.find((item) => item.id === this.filter.section)?.display_name || "Todas";
    }
    get employeeLabel() {
        return this.filter.employees.find((item) => item[0] === this.filter.employee)?.[1] || "Todos";
    }
}

class DailyList extends listView.Controller {
    static template = "niupack_overtime.DailyList";
    static components = { ...listView.Controller.components, DateTimeInput, RecordFilters };
    setup() {
        super.setup();
        this.dayFilter = useRef("dayFilter");
        this.approvals = useState({ selected: {}, saving: false });
        useSubEnv({ approvals: this.approvals, revokeApproval: (record) => this.revokeApproval(record),
            overtimeFilter: useState(this.env.overtimeFilter) });
        this.monthPage = useState({ offset: 0, limit: 80 });
        if (this.env.overtimeFilter.mode === "month") {
            usePager(() => ({
                ...this.monthPage,
                total: this.env.overtimeFilter.summary?.people.length || 0,
                onUpdate: ({ offset, limit }) => Object.assign(this.monthPage, { offset, limit }),
            }));
        }
    }
    get monthlyPeople() {
        const { offset, limit } = this.monthPage;
        return (this.env.overtimeFilter.summary?.people || []).slice(offset, offset + limit);
    }
    get selectedIds() {
        return Object.keys(this.approvals.selected).map(Number);
    }
    discardApprovals() {
        this.approvals.selected = {};
    }
    async saveApprovals() {
        if (this.env.overtimeFilter.mode !== "day" || !this.selectedIds.length || this.approvals.saving) {
            return;
        }
        this.approvals.saving = true;
        try {
            const ids = this.selectedIds;
            await this.orm.call("niupack.overtime.record", "action_save_approvals",
                [ids, this.env.overtimeFilter.start, [], "", this.env.overtimeFilter.end]);
            this.approvals.selected = {};
            await this.model.load();
            await this.env.refreshTotals();
        } finally {
            this.approvals.saving = false;
        }
    }
    async revokeApproval(record) {
        if (this.env.overtimeFilter.mode !== "day" || this.approvals.saving || record.data.state !== "approved") {
            return;
        }
        this.approvals.saving = true;
        try {
            const id = record.resId;
            await this.orm.call("niupack.overtime.record", "action_save_approvals",
                [[id], this.env.overtimeFilter.start, [id], "", this.env.overtimeFilter.end]);
            delete this.approvals.selected[id];
            await this.model.load();
            await this.env.refreshTotals();
        } finally {
            this.approvals.saving = false;
        }
    }
    openCalendar() {
        const input = this.dayFilter.el.querySelector("input");
        input.focus();
        input.click();
    }
    get dayValue() {
        return DateTime.fromISO(this.env.overtimeFilter.day);
    }
}

class Records extends Component {
    static template = "niupack_overtime.Records";
    static components = { DailyList };
    static props = listView.Controller.props;
    setup() {
        const user = useService("user");
        this.orm = useService("orm");
        const today = DateTime.now().setZone("America/Asuncion").toISODate();
        this.filter = useState({ mode: "day", summary: null, day: today, start: today,
            end: DateTime.fromISO(today).plus({days: 1}).toISODate(),
            hr: false, employee: 0, employees: [], section: 0, sections: [] });
        useSubEnv({
            selectSection: (id) => this.selectSection(id),
            selectEmployee: (id) => this.selectEmployee(id),
            selectMode: (mode) => this.selectPeriod(mode, this.filter.day),
            selectOvertimeDay: (date) => date?.isValid && this.selectPeriod(this.filter.mode, date.toISODate()),
            refreshTotals: () => this.refreshTotals(),
            overtimeFilter: this.filter,
        });
        onWillStart(async () => {
            this.filter.hr = await user.hasGroup("niupack_overtime.group_hr");
            this.filter.sections = await this.orm.searchRead("niupack.overtime.section", [], ["display_name"]);
            await this.loadEmployees();
            await this.refreshTotals();
        });
    }

    async loadEmployees() {
        const section = this.filter.section;
        const domain = section ? [["section_id", "=", section]] : [];
        const groups = await this.orm.readGroup("niupack.overtime.record", domain, ["employee_id"], ["employee_id"]);
        if (section === this.filter.section) {
            this.filter.employees = groups.map((group) => group.employee_id).filter(Boolean)
                .sort((a, b) => a[1].localeCompare(b[1]));
        }
    }

    async selectSection(id) {
        this.filter.section = id;
        this.filter.employee = 0;
        await Promise.all([this.loadEmployees(), this.refreshTotals()]);
    }

    selectEmployee(id) {
        this.filter.employee = Number(id);
        return this.refreshTotals();
    }

    selectPeriod(mode, day) {
        const date = DateTime.fromISO(day);
        const start = mode === "month" ? date.startOf("month") : date;
        const end = mode === "month" ? start.plus({months: 1}) : start.plus({days: 1});
        Object.assign(this.filter, {mode, day, start: start.toISODate(), end: end.toISODate()});
        return this.refreshTotals();
    }

    async refreshTotals() {
        if (!this.filter.hr) {
            return;
        }
        const version = this.version = {};
        this.filter.summary = null;
        const {start, end, employee, section} = this.filter;
        const summary = await this.orm.call("niupack.overtime.record", "hr_period_summary",
            [start, end, employee, section]);
        if (version === this.version) {
            this.filter.summary = summary;
        }
    }
    get listProps() {
        // Monthly rows come exclusively from the server's employee aggregation.
        const domain = this.filter.mode === "month" ? [["id", "=", 0]] :
            [...this.props.domain, ["work_date", ">=", this.filter.start], ["work_date", "<", this.filter.end]];
        if (this.filter.section) {
            domain.push(["section_id", "=", this.filter.section]);
        }
        if (this.filter.employee) {
            domain.push(["employee_id", "=", this.filter.employee]);
        }
        if (this.filter.hr) {
            domain.push(["effective_in", "!=", false]);
        }
        // A totals refresh must not reload the list or clear its selection.
        const key = JSON.stringify([domain, this.filter.mode]);
        if (this.listPropsKey !== key) {
            this.listPropsKey = key;
            this.cachedListProps = { ...this.props, domain,
                context: {...this.props.context, overtime_month: this.filter.mode === "month"}, allowSelectors: !this.filter.hr };
        }
        return this.cachedListProps;
    }
}

class DailyApproval extends Component {
    static template = "niupack_overtime.DailyApproval";
    static props = standardFieldProps;
    setup() {
        this.approvals = useState(this.env.approvals);
    }
    select(event) {
        if (this.props.record.data.approved_at || this.approvals.saving) {
            return;
        }
        const selected = this.approvals.selected;
        if (event.target.checked) {
            selected[this.props.record.resId] = true;
        } else {
            delete selected[this.props.record.resId];
        }
    }
}

registry.category("views").add("niupack_overtime_records", { ...listView, Controller: Records });
registry.category("fields").add("niupack_daily_approval", { component: DailyApproval, supportedTypes: ["datetime"] });

class ApprovalStatus extends Component {
    static template = "niupack_overtime.ApprovalStatus";
    static props = standardFieldProps;
    setup() {
        this.approvals = useState(this.env.approvals);
    }
    get label() {
        return this.props.record.fields[this.props.name].selection
            .find(([value]) => value === this.props.record.data[this.props.name])?.[1] || "";
    }
}
registry.category("fields").add("niupack_approval_status", { component: ApprovalStatus, supportedTypes: ["selection"] });

class ClockTime extends Component {
    static template = "niupack_overtime.ClockTime";
    static props = standardFieldProps;
    get label() {
        const stamp = this.props.record.data[this.props.name];
        if (!stamp) {
            return "—";
        }
        const local = stamp.setZone("America/Asuncion");
        const workDate = this.props.record.data.work_date.toISODate();
        const days = local.startOf("day").diff(DateTime.fromISO(workDate, { zone: "America/Asuncion" }), "days").days;
        return local.toFormat("HH:mm:ss") + (days ? ` (${days > 0 ? "+" : ""}${days} d)` : "");
    }
}
registry.category("fields").add("niupack_clock", { component: ClockTime, supportedTypes: ["datetime"] });

class WorkDate extends Component {
    static template = "niupack_overtime.ClockTime";
    static props = standardFieldProps;
    get label() {
        return this.props.record.data[this.props.name]?.toFormat("dd/MM/yyyy") || "—";
    }
}
registry.category("fields").add("niupack_date", { component: WorkDate, supportedTypes: ["date"] });
