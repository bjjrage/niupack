from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError

from .overtime import GROUP, duration_label, local_time


def month_bounds(key):
    try:
        start = date.fromisoformat(key + "-01") if key else local_time(fields.Datetime.now()).date().replace(day=1)
        return start, start + relativedelta(months=1)
    except (ValueError, TypeError, OverflowError):
        raise ValidationError(_("Mes inválido.")) from None


def guaranies(amount):
    return "Gs. " + f"{amount:,}".replace(",", ".")


class PilotSalary(models.Model):
    _name = "niupack.overtime.pilot.salary"
    _description = "Salario ficticio del piloto"
    _order = "start_date desc"

    employee_id = fields.Many2one("hr.employee", required=True, ondelete="cascade")
    start_date = fields.Date(required=True)
    monthly_pyg = fields.Integer(required=True)
    _sql_constraints = [
        ("employee_date", "unique(employee_id, start_date)", "Vigencia duplicada."),
        ("positive_salary", "check(monthly_pyg > 0)", "El salario debe ser positivo."),
    ]


class OvertimePayment(models.Model):
    _inherit = "niupack.overtime.record"

    payment_label = fields.Char(string="Importe (prueba)", compute="_compute_payment_label")

    @api.depends("approved_at", "approved_seconds", "employee_id", "work_date")
    def _compute_payment_label(self):
        details = {line["id"]: line["pay"] for person in self._payment_summary()["people"]
                   for line in person["details"]}
        for row in self:
            row.payment_label = details.get(row.id, "Gs. 0")

    def _payment_summary(self):
        # The caller has already scoped these records to the employee or HR company.
        rates = defaultdict(list)
        for rate in self.env["niupack.overtime.pilot.salary"].sudo().search([
            ("employee_id", "in", self.employee_id.ids),
        ]):
            rates[rate.employee_id.id].append(rate)
        people = []
        total = 0
        partial = False
        for employee, records in self.grouped("employee_id").items():
            amount = Decimal(0)
            missing = False
            details = []
            for row in records:
                value = "Gs. 0"
                if row.approved_at:
                    rate = next((r for r in rates[employee.id] if r.start_date <= row.work_date), None)
                    if rate:
                        # Demo only: monthly PYG / 200 hours, times 1.5, exact elapsed seconds.
                        earned = Decimal(rate.monthly_pyg * row.approved_seconds) / 480000
                        amount += earned
                        value = guaranies(int(earned.quantize(Decimal(1), rounding=ROUND_HALF_UP)))
                    else:
                        missing = True
                        value = "Falta tarifa"
                details.append({"id": row.id, "date": row.work_date.strftime("%d/%m/%Y"),
                                "time": row.approved_label, "pay": value})
            rounded = int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))
            total += rounded
            partial |= missing
            people.append({
                "id": employee.id, "name": employee.sudo().name,
                "section": ", ".join(sorted(records.section_id.mapped("display_name"), key=str.casefold)),
                "recorded": duration_label(sum(records.mapped("recorded_seconds"))),
                "approved": duration_label(sum(records.mapped("approved_seconds"))),
                "pending": duration_label(sum(r.reviewed_seconds for r in records if not r.approved_at)),
                "open_count": len(records.filtered(lambda r: r.effective_in and not r.effective_out)),
                "pay": guaranies(rounded) + (" (parcial)" if missing else ""), "details": details,
            })
        return {"people": sorted(people, key=lambda p: p["name"].casefold()), "pay": guaranies(total),
                "partial": partial, "recorded": duration_label(sum(self.mapped("recorded_seconds"))),
                "approved": duration_label(sum(self.mapped("approved_seconds")))}

    @api.model
    def hr_period_summary(self, start, end, employee=0, section=0):
        if not self.env.user.has_group(GROUP + "hr"):
            raise AccessError(_("Solo RR. HH. puede consultar el resumen de pago."))
        start, end = fields.Date.to_date(start), fields.Date.to_date(end)
        if not start or not end or end <= start:
            raise ValidationError(_("Período inválido."))
        domain = [("company_id", "=", self.env.company.id), ("effective_in", "!=", False),
                  ("work_date", ">=", start), ("work_date", "<", end)]
        if employee:
            domain.append(("employee_id", "=", int(employee)))
        if section:
            domain.append(("section_id", "=", int(section)))
        return self.search(domain)._payment_summary()

    @api.model
    def hr_payment_month(self, key, employee=0, section=0):
        if not self.env.user.has_group(GROUP + "hr"):
            raise AccessError(_("Solo RR. HH. puede consultar el resumen de pago."))
        start, end = month_bounds(key)
        domain = [("company_id", "=", self.env.company.id), ("effective_in", "!=", False),
                  ("work_date", ">=", start), ("work_date", "<", end)]
        if employee:
            domain.append(("employee_id", "=", int(employee)))
        if section:
            domain.append(("section_id", "=", int(section)))
        return self.search(domain)._payment_summary()
