import re
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .overtime import GROUP, duration_label, local_input, local_label, local_time


class OvertimeMonth(models.Model):
    _name = "niupack.overtime.month"
    _description = "Cierre mensual de horas extra"
    _rec_name = "start_date"
    _order = "start_date desc"

    company_id = fields.Many2one("res.company", string="Empresa", required=True, ondelete="restrict")
    start_date = fields.Date(string="Mes", required=True)
    closed_at = fields.Datetime(string="Aprobado el", readonly=True)
    closed_at_label = fields.Char(string="Aprobado el (Asunción)", compute="_compute_closed_at_label")
    closed_by = fields.Many2one("res.users", string="Aprobó", readonly=True, ondelete="restrict")
    summary_ids = fields.One2many("niupack.overtime.summary", "month_id", string="Totales por empleado")
    revision = fields.Integer(default=0)

    _sql_constraints = [
        ("company_month_unique", "unique(company_id, start_date)", "Este mes ya existe."),
    ]

    @api.depends("closed_at")
    @api.depends_context("lang")
    def _compute_closed_at_label(self):
        for month in self:
            month.closed_at_label = local_label(month.env, month.closed_at)

    @api.model
    def _for_date(self, company, work_date):
        now = fields.Datetime.now()
        self.env.cr.execute("""
            INSERT INTO niupack_overtime_month
                (company_id, start_date, revision, create_uid, write_uid, create_date, write_date)
            VALUES (%s, %s, 0, %s, %s, %s, %s)
            ON CONFLICT (company_id, start_date)
            DO UPDATE SET revision = niupack_overtime_month.revision + 1
            RETURNING id
        """, (company.id, work_date.replace(day=1), self.env.uid, self.env.uid, now, now))
        return self.sudo().browse(self.env.cr.fetchone()[0])

    def _guard_open(self):
        """Serialize all writes to a company-month, including approval."""
        self.ensure_one()
        self.flush_recordset(["closed_at", "revision"])
        self.env.cr.execute("""
            UPDATE niupack_overtime_month SET revision = revision + 1
            WHERE id = %s AND closed_at IS NULL RETURNING id
        """, (self.id,))
        if not self.env.cr.fetchone():
            raise UserError(_("Este mes ya está aprobado."))
        self.invalidate_recordset(["revision", "closed_at"])

    def action_records(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        action = self.env["ir.actions.actions"]._for_xml_id("niupack_overtime.action_records")
        action.update(domain=[("month_id", "=", self.id)], context={"group_by": "employee_id"})
        return action

    def action_close(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        user = self.env.user
        if not user.has_group(GROUP + "hr"):
            raise AccessError(_("Solo RR. HH. puede aprobar el mes."))
        month = self.sudo()
        month._guard_open()
        today = local_time(fields.Datetime.now()).date()
        if month.start_date >= today.replace(day=1):
            raise UserError(_("El mes debe haber terminado."))
        rows = self.env["niupack.overtime.record"].sudo().search([
            ("month_id", "=", month.id), ("effective_in", "!=", False),
        ])
        if any(not row.effective_out or "requested" in row.correction_ids.mapped("state") for row in rows):
            raise UserError(_("Revisá las salidas pendientes y las solicitudes abiertas antes de aprobar."))
        if any(not row.approved_at for row in rows):
            raise UserError(_("Quedan marcaciones sin aprobación individual."))
        totals = {}
        for row in rows:
            recorded, approved = totals.get(row.employee_id.id, (0, 0))
            totals[row.employee_id.id] = recorded + row.recorded_seconds, approved + row.reviewed_seconds
        self.env["niupack.overtime.summary"].sudo().create([
            {"month_id": month.id, "employee_id": employee, "recorded_seconds": recorded, "approved_seconds": approved}
            for employee, (recorded, approved) in totals.items()
        ])
        month.write({"closed_at": fields.Datetime.now(), "closed_by": user.id})

    def action_export(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        return {"type": "ir.actions.act_url", "url": f"/niupack/overtime/export/{self.id}", "target": "download"}


class OvertimeSummary(models.Model):
    _name = "niupack.overtime.summary"
    _description = "Total de horas extra por empleado"
    _rec_name = "employee_id"

    month_id = fields.Many2one("niupack.overtime.month", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="month_id.company_id", store=True)
    employee_id = fields.Many2one("hr.employee", string="Empleado", required=True, ondelete="restrict")
    recorded_seconds = fields.Integer(string="Segundos registrados")
    approved_seconds = fields.Integer(string="Segundos aprobados")
    recorded_label = fields.Char(string="Registrado", compute="_compute_labels")
    approved_label = fields.Char(string="Aprobado", compute="_compute_labels")

    @api.depends("recorded_seconds", "approved_seconds")
    def _compute_labels(self):
        for row in self:
            row.recorded_label = duration_label(row.recorded_seconds)
            row.approved_label = duration_label(row.approved_seconds)


class OvertimeBatch(models.TransientModel):
    _name = "niupack.overtime.batch"
    _description = "Autorizar horas extra"

    def _default_section(self):
        sections = self.env["niupack.overtime.section"].search([
            ("production_ids", "in", [self.env.uid]), ("company_id", "in", self.env.companies.ids),
        ], limit=2)
        return sections if len(sections) == 1 else False

    section_id = fields.Many2one("niupack.overtime.section", string="Sección", required=True, default=_default_section)
    department_id = fields.Many2one(related="section_id.department_id")
    company_id = fields.Many2one(related="section_id.company_id")
    employee_ids = fields.Many2many("hr.employee", string="Empleados", required=True)
    work_date = fields.Date(string="Fecha", required=True, default=lambda self: local_time(fields.Datetime.now()).date())
    start_time = fields.Char(string="Desde (HH:MM)", required=True, default="17:00")
    end_time = fields.Char(string="Hasta (HH:MM)", required=True, default="20:00")

    @api.onchange("section_id")
    def _clear_employees(self):
        self.employee_ids = False

    def action_authorize(self):
        self.ensure_one()
        self.check_access_rule("read")
        user = self.env.user
        section = self.section_id.sudo()
        if not user.has_group(GROUP + "production") or user not in section.production_ids or section.company_id not in self.env.companies:
            raise AccessError(_("La sección no está asignada a tu cuenta."))
        if self.work_date < local_time(fields.Datetime.now()).date():
            raise UserError(_("La fecha de autorización debe ser hoy o posterior."))
        pattern = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
        if not all(re.fullmatch(pattern, value or "") for value in (self.start_time, self.end_time)):
            raise ValidationError(_("Ingresá el horario en formato HH:MM."))
        end_date = self.work_date + timedelta(days=self.end_time < self.start_time)
        start = local_input(f"{self.work_date}T{self.start_time}")
        end = local_input(f"{end_date}T{self.end_time}")
        if end <= start:
            raise ValidationError(_("La ventana prevista debe tener duración positiva."))
        employees = self.employee_ids.sudo().exists()
        if not employees or any(
            employee.company_id != section.company_id or employee.department_id != section.department_id
            or not employee.active or not employee.user_id.active or section.company_id not in employee.user_id.company_ids
            or employee.user_id.has_group(GROUP + "tablet")
            for employee in employees
        ):
            raise ValidationError(_("Cada empleado debe pertenecer a la sección y tener una cuenta activa en la empresa."))
        month = self.env["niupack.overtime.month"]._for_date(section.company_id, self.work_date)
        month._guard_open()
        model = self.env["niupack.overtime.record"].sudo()
        existing = model.search([
            ("employee_id", "in", employees.ids), ("section_id", "=", section.id), ("work_date", "=", self.work_date),
        ])
        for record in existing.filtered("cancelled"):
            record.write({"cancelled": False, "planned_in": start, "planned_out": end, "authorized_by": user.id})
        model.create([
            {"employee_id": employee.id, "section_id": section.id, "work_date": self.work_date,
             "planned_in": start, "planned_out": end, "authorized_by": user.id, "month_id": month.id}
            for employee in employees - existing.employee_id
        ])
        return self.env["ir.actions.actions"]._for_xml_id("niupack_overtime.action_records")


class OvertimeCorrection(models.Model):
    _name = "niupack.overtime.correction"
    _description = "Corrección de horas extra"
    _rec_name = "record_id"
    _order = "id desc"

    record_id = fields.Many2one("niupack.overtime.record", string="Registro", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="record_id.company_id", store=True)
    requested_by = fields.Many2one("res.users", string="Solicitó", required=True, ondelete="restrict")
    reason = fields.Text(string="Motivo", required=True)
    before_in = fields.Datetime(string="Entrada anterior", required=True)
    before_out = fields.Datetime(string="Salida anterior")
    proposed_in = fields.Datetime(string="Entrada solicitada", required=True)
    proposed_out = fields.Datetime(string="Salida solicitada", required=True)
    state = fields.Selection([
        ("requested", "Solicitada"), ("approved", "Aprobada"), ("rejected", "Rechazada"),
    ], string="Estado", default="requested", required=True)
    resolved_by = fields.Many2one("res.users", string="Resolvió", ondelete="restrict")
    resolved_at = fields.Datetime(string="Resolución")
    decision_note = fields.Text(string="Motivo de resolución")
    before_in_label = fields.Char(string="Entrada anterior", compute="_compute_labels")
    before_out_label = fields.Char(string="Salida anterior", compute="_compute_labels")
    proposed_in_label = fields.Char(string="Entrada solicitada", compute="_compute_labels")
    proposed_out_label = fields.Char(string="Salida solicitada", compute="_compute_labels")
    resolved_at_label = fields.Char(string="Resuelto el (Asunción)", compute="_compute_labels")

    @api.depends_context("lang")
    @api.depends("before_in", "before_out", "proposed_in", "proposed_out", "resolved_at")
    def _compute_labels(self):
        for row in self:
            row.before_in_label = local_label(row.env, row.before_in)
            row.before_out_label = local_label(row.env, row.before_out)
            row.proposed_in_label = local_label(row.env, row.proposed_in)
            row.proposed_out_label = local_label(row.env, row.proposed_out)
            row.resolved_at_label = local_label(row.env, row.resolved_at)

    @api.model
    def _request(self, record_id, user, entry, exit_time, reason):
        record = self.env["niupack.overtime.record"].sudo().browse(record_id).exists()
        if not record:
            raise AccessError(_("Registro no disponible."))
        record._authorize_identity(user)
        record.month_id._guard_open()
        if record.approved_at:
            raise UserError(_("La marcación ya fue aprobada."))
        if not record.effective_in:
            raise UserError(_("El registro todavía no tiene entrada."))
        if "requested" in record.correction_ids.mapped("state"):
            raise UserError(_("Ya hay una corrección pendiente."))
        reason = (reason or "").strip()
        proposed_in = local_input(entry)
        proposed_out = local_input(exit_time)
        if not reason or len(reason) > 1000:
            raise ValidationError(_("Ingresá un motivo de hasta 1000 caracteres."))
        if local_time(proposed_in).date() != record.work_date or not proposed_in <= proposed_out <= fields.Datetime.now():
            raise ValidationError(_("Verificá la fecha de entrada y la hora de salida."))
        if (proposed_in, proposed_out) == (record.effective_in, record.effective_out):
            raise ValidationError(_("Ingresá al menos un cambio."))
        self.sudo().create({
            "record_id": record.id, "requested_by": user.id, "reason": reason,
            "before_in": record.effective_in, "before_out": record.effective_out,
            "proposed_in": proposed_in, "proposed_out": proposed_out,
        })


class OvertimeDecision(models.TransientModel):
    _name = "niupack.overtime.decision"
    _description = "Resolver corrección de horas extra"

    correction_id = fields.Many2one("niupack.overtime.correction", string="Corrección", required=True)
    decision = fields.Selection([("approved", "Aprobar"), ("rejected", "Rechazar")], string="Decisión", required=True)
    note = fields.Text(string="Motivo", required=True)

    def action_resolve(self):
        self.ensure_one()
        self.check_access_rule("read")
        user = self.env.user
        correction = self.correction_id
        correction.check_access_rights("read")
        correction.check_access_rule("read")
        if not user.has_group(GROUP + "hr") or correction.company_id not in self.env.companies:
            raise AccessError(_("Solo RR. HH. puede resolver la corrección."))
        correction = correction.sudo()
        record = correction.record_id
        record.month_id._guard_open()
        if record.approved_at:
            raise UserError(_("La marcación ya fue aprobada."))
        note = (self.note or "").strip()
        if not note or correction.state != "requested":
            raise UserError(_("La corrección debe estar pendiente y requiere un motivo."))
        if self.decision == "approved":
            if (record.effective_in, record.effective_out) != (correction.before_in, correction.before_out):
                raise UserError(_("La marcación cambió. Rechazá esta solicitud y pedí una nueva."))
            record.write({"effective_in": correction.proposed_in, "effective_out": correction.proposed_out})
        correction.write({
            "state": self.decision, "decision_note": note, "resolved_by": user.id,
            "resolved_at": fields.Datetime.now(),
        })
        return {"type": "ir.actions.act_window_close"}
