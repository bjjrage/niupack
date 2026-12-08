import hashlib
import re
import secrets
from datetime import datetime, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.misc import get_lang


ASUNCION = pytz.timezone("America/Asuncion")
TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}\Z")
GROUP = "niupack_overtime.group_"


def local_time(utc):
    return pytz.UTC.localize(utc).astimezone(ASUNCION)


def local_label(env, utc):
    date_format = get_lang(env).date_format
    return local_time(utc).strftime(f"{date_format} %H:%M:%S") if utc else "—"


def local_input(value):
    try:
        intended = datetime.fromisoformat(value)
        if intended.tzinfo:
            raise ValueError
        return ASUNCION.localize(intended, is_dst=None).astimezone(pytz.UTC).replace(tzinfo=None)
    except (TypeError, ValueError, pytz.InvalidTimeError):
        raise ValidationError(_("Ingresá una fecha y hora válidas de Asunción.")) from None


def duration_label(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}"


class OvertimeSection(models.Model):
    _name = "niupack.overtime.section"
    _description = "Sección de horas extra"
    _rec_name = "department_id"

    department_id = fields.Many2one("hr.department", string="Departamento", required=True, ondelete="restrict")
    company_id = fields.Many2one("res.company", string="Empresa", required=True, default=lambda self: self.env.company)
    production_ids = fields.Many2many(
        "res.users", "niupack_ot_section_production_rel", string="Responsables de Producción",
        domain="[('share', '=', False)]",
    )
    tablet_ids = fields.Many2many(
        "res.users", "niupack_ot_section_tablet_rel", string="Cuentas de tablet",
        domain="[('share', '=', True)]",
    )

    _sql_constraints = [
        ("department_company_unique", "unique(department_id, company_id)", "La sección ya existe en esta empresa."),
    ]

    @api.constrains("department_id", "company_id")
    def _check_department(self):
        for section in self:
            if section.department_id.company_id != section.company_id:
                raise ValidationError(_("El departamento debe pertenecer a la empresa de la sección."))

    def write(self, values):
        if {"department_id", "company_id"} & values.keys() and self.env["niupack.overtime.record"].sudo().search_count(
            [("section_id", "in", self.ids)], limit=1
        ):
            raise UserError(_("La sección ya tiene autorizaciones."))
        return super().write(values)

    @api.model
    def _tablet_sections(self, user):
        if not user.has_group(GROUP + "tablet"):
            raise AccessError(_("Cuenta de tablet requerida."))
        return self.sudo().search([
            ("tablet_ids", "in", user.ids), ("company_id", "in", user.company_ids.ids),
        ])


class OvertimeRecord(models.Model):
    _name = "niupack.overtime.record"
    _description = "Registro de horas extra"
    _order = "work_date desc, id desc"
    _rec_name = "employee_id"

    employee_id = fields.Many2one("hr.employee", string="Empleado", required=True, ondelete="restrict", index=True)
    section_id = fields.Many2one("niupack.overtime.section", string="Sección", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="section_id.company_id", store=True, index=True)
    month_id = fields.Many2one("niupack.overtime.month", string="Mes", required=True, ondelete="restrict", index=True)
    work_date = fields.Date(string="Fecha", required=True, index=True)
    planned_in = fields.Datetime(string="Desde", required=True)
    planned_out = fields.Datetime(string="Hasta", required=True)
    authorized_by = fields.Many2one("res.users", string="Autorizó", required=True, ondelete="restrict")
    cancelled = fields.Boolean(string="Revocada")
    authorization_version = fields.Integer(default=1, required=True)
    original_in = fields.Datetime(string="Entrada original", readonly=True)
    original_out = fields.Datetime(string="Salida original", readonly=True)
    effective_in = fields.Datetime(string="Entrada vigente", readonly=True)
    effective_out = fields.Datetime(string="Salida vigente", readonly=True)
    recorded_seconds = fields.Integer(string="Segundos registrados", compute="_compute_totals", store=True)
    reviewed_seconds = fields.Integer(string="Segundos revisados", compute="_compute_totals", store=True)
    approved_at = fields.Datetime(string="Fecha de aprobación", readonly=True, copy=False)
    approved_by = fields.Many2one("res.users", string="Aprobó", readonly=True, copy=False, ondelete="restrict")
    approval_history = fields.Json(readonly=True, copy=False)
    approval_history_label = fields.Text(string="Historial de aprobación", compute="_compute_approval_history")
    can_approve = fields.Boolean(compute="_compute_can_approve")
    approved_seconds = fields.Integer(string="Segundos aprobados", compute="_compute_totals", store=True)
    state = fields.Selection([
        ("authorized", "Autorizada"), ("pending", "Pendiente de salida"), ("closed", "Completa"),
        ("approved", "Aprobada"), ("cancelled", "Revocada"),
    ], string="Estado", compute="_compute_totals", store=True)
    correction_ids = fields.One2many("niupack.overtime.correction", "record_id", string="Historial de correcciones")
    planned_in_local = fields.Char(string="Desde (Asunción)", compute="_compute_labels")
    planned_out_local = fields.Char(string="Hasta (Asunción)", compute="_compute_labels")
    entry_label = fields.Char(string="Entrada (Asunción)", compute="_compute_labels")
    exit_label = fields.Char(string="Salida (Asunción)", compute="_compute_labels")
    original_in_label = fields.Char(string="Entrada original (Asunción)", compute="_compute_labels")
    original_out_label = fields.Char(string="Salida original (Asunción)", compute="_compute_labels")
    recorded_label = fields.Char(string="Registrado", compute="_compute_labels")
    reviewed_label = fields.Char(string="Revisado", compute="_compute_labels")
    approved_label = fields.Char(string="Aprobado", compute="_compute_labels")

    _sql_constraints = [
        ("employee_day_unique", "unique(employee_id, section_id, work_date)", "Ya existe una autorización para ese empleado, sección y fecha."),
        ("windows_order", "check(planned_out > planned_in)", "La ventana prevista debe tener duración positiva."),
        ("original_order", "check(original_out is null or (original_in is not null and original_out >= original_in))", "La salida requiere una entrada anterior."),
        ("effective_order", "check(effective_out is null or (effective_in is not null and effective_out >= effective_in))", "La salida requiere una entrada anterior."),
    ]

    def init(self):
        self.env.cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS niupack_overtime_one_open
            ON niupack_overtime_record (employee_id)
            WHERE effective_in IS NOT NULL AND effective_out IS NULL
        """)

    @api.depends("state", "correction_ids.state")
    def _compute_can_approve(self):
        for row in self:
            row.can_approve = row.state == "closed" and "requested" not in row.correction_ids.mapped("state")

    def action_export_approved(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        return self.month_id.action_export()

    def action_approve_day(self, day):
        self.check_access_rights("read")
        self.check_access_rule("read")
        for row in self.sorted("id"):
            row._approve_day(day)
        return True

    def _approve_day(self, day):
        user = self.env.user
        if not user.has_group(GROUP + "hr") or self.company_id not in self.env.companies:
            raise AccessError(_("Solo RR. HH. puede aprobar."))
        if fields.Date.to_string(self.work_date) != day:
            raise UserError(_("El registro no corresponde al día seleccionado."))
        if self.approved_at:
            return True
        self.month_id.sudo()._guard_open()
        if not self.can_approve:
            raise UserError(_("Revisá la salida y las correcciones pendientes."))
        self.sudo().write({"approved_at": fields.Datetime.now(), "approved_by": user.id})
        self._log_approval("Aprobada", user)

    def _log_approval(self, action, user, reason=""):
        self.sudo().write({"approval_history": (self.approval_history or []) + [{
            "action": action, "user": user.name, "user_id": user.id,
            "at": fields.Datetime.to_string(fields.Datetime.now()), "reason": reason,
        }]})

    @api.depends("approval_history")
    def _compute_approval_history(self):
        for row in self:
            row.approval_history_label = "\n".join(
                f"{local_label(row.env, fields.Datetime.to_datetime(item['at']))} · "
                f"{item['user']} · {item['action']}" + (f" · {item['reason']}" if item.get("reason") else "")
                for item in (row.approval_history or [])
            )

    def action_save_approvals(self, day, revoked_ids, reason="", period_end=None):
        self.check_access_rights("read")
        self.check_access_rule("read")
        if not self.env.user.has_group(GROUP + "hr"):
            raise AccessError(_("Solo RR. HH. puede aprobar o revocar."))
        if not set(revoked_ids).issubset(self.ids):
            raise ValidationError(_("Selección inválida."))
        reason = (reason or "").strip()
        start = fields.Date.to_date(day)
        end = fields.Date.to_date(period_end) if period_end else start + timedelta(days=1)
        if end <= start:
            raise ValidationError(_("Período inválido."))
        if len(reason) > 1000:
            raise ValidationError(_("El motivo admite hasta 1000 caracteres."))
        with self.env.cr.savepoint():
            for row in self.sorted(lambda row: (row.month_id.id, row.id)):
                if row.company_id not in self.env.companies or not start <= row.work_date < end:
                    raise AccessError(_("El registro no corresponde al período o la empresa seleccionada."))
                row.month_id.sudo()._guard_open()
                row.invalidate_recordset()
                if row.id not in revoked_ids:
                    row._approve_day(fields.Date.to_string(row.work_date))
                elif row.approved_at:
                    if not row.approval_history:
                        row.sudo().write({"approval_history": [{
                            "action": "Aprobada", "user": row.approved_by.name,
                            "user_id": row.approved_by.id,
                            "at": fields.Datetime.to_string(row.approved_at), "reason": "",
                        }]})
                    row._log_approval("Aprobación revocada", self.env.user, reason)
                    row.sudo().write({"approved_at": False, "approved_by": False})
        return True

    @api.depends("original_in", "original_out", "effective_in", "effective_out", "approved_at", "cancelled")
    def _compute_totals(self):
        for row in self:
            row.recorded_seconds = (
                int((row.original_out - row.original_in).total_seconds()) if row.original_out else 0
            )
            row.reviewed_seconds = (
                int((row.effective_out - row.effective_in).total_seconds()) if row.effective_out else 0
            )
            row.approved_seconds = row.reviewed_seconds if row.approved_at else 0
            if row.cancelled:
                row.state = "cancelled"
            elif row.effective_out:
                row.state = "approved" if row.approved_at else "closed"
            elif row.effective_in:
                row.state = "pending"
            else:
                row.state = "authorized"

    @api.depends("planned_in", "planned_out", "original_in", "original_out", "effective_in", "effective_out",
                 "recorded_seconds", "reviewed_seconds", "approved_seconds", "state")
    @api.depends_context("lang")
    def _compute_labels(self):
        for row in self:
            row.planned_in_local = local_label(row.env, row.planned_in)
            row.planned_out_local = local_label(row.env, row.planned_out)
            row.entry_label = local_label(row.env, row.effective_in)
            row.exit_label = local_label(row.env, row.effective_out)
            row.original_in_label = local_label(row.env, row.original_in)
            row.original_out_label = local_label(row.env, row.original_out)
            row.recorded_label = duration_label(row.recorded_seconds) if row.original_out else "—"
            row.reviewed_label = duration_label(row.reviewed_seconds) if row.effective_out else "—"
            row.approved_label = duration_label(row.approved_seconds) if row.state == "approved" else "—"

    @api.model
    def _employee_domain(self, user):
        return [("user_id", "=", user.id), ("company_id", "in", user.company_ids.ids)]

    @api.model
    def _has_employee(self, user):
        return not user.has_group(GROUP + "tablet") and bool(
            self.env["hr.employee"].sudo().search_count(self._employee_domain(user), limit=1)
        )

    @api.model
    def _history_domain(self, user):
        if user.has_group(GROUP + "tablet"):
            raise AccessError(_("Iniciá sesión con tu cuenta de empleado."))
        employees = self.env["hr.employee"].sudo().search(self._employee_domain(user))
        return [
            ("employee_id", "in", employees.ids), ("company_id", "in", user.company_ids.ids),
            ("effective_in", "!=", False),
        ]

    @api.model
    def _for_employee(self, user):
        return self.sudo().search(self._history_domain(user))

    def _authorize_identity(self, user):
        self.ensure_one()
        employee = self.employee_id
        if (
            user.has_group(GROUP + "tablet") or not employee.active or employee.user_id.id != user.id
            or employee.company_id != self.company_id or self.company_id.id not in user.company_ids.ids
        ):
            raise AccessError(_("Este código corresponde a otra cuenta."))

    def _next_action(self, now):
        self.ensure_one()
        if self.cancelled or self.month_id.closed_at or self.effective_out:
            return False
        if self.effective_in:
            return "out"
        if self.work_date == local_time(now).date() and self.employee_id.department_id == self.section_id.department_id:
            return "in"
        return False

    def action_revoke(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        user = self.env.user
        if not user.has_group(GROUP + "production") or user not in self.section_id.sudo().production_ids:
            raise AccessError(_("La sección no está asignada a tu cuenta."))
        row = self.sudo()
        row.month_id._guard_open()
        if row.effective_in:
            raise UserError(_("La autorización ya tiene una entrada."))
        row.write({"cancelled": True, "authorization_version": row.authorization_version + 1})


class OvertimeToken(models.Model):
    _name = "niupack.overtime.token"
    _description = "Código temporal de horas extra"

    digest = fields.Char(required=True, index=True)
    record_id = fields.Many2one("niupack.overtime.record", required=True, ondelete="cascade", index=True)
    action = fields.Selection([("in", "Entrada"), ("out", "Salida")], required=True)
    expires_at = fields.Datetime(required=True)
    authorization_version = fields.Integer(required=True)
    issued_by = fields.Many2one("res.users", required=True, ondelete="restrict")
    used_at = fields.Datetime()
    used_by = fields.Many2one("res.users", ondelete="restrict")

    _sql_constraints = [("digest_unique", "unique(digest)", "Código duplicado.")]

    @api.model
    def _issue(self, row, user, now):
        if row.section_id not in self.env["niupack.overtime.section"]._tablet_sections(user):
            raise AccessError(_("La sección no está asignada a esta tablet."))
        action = row._next_action(now)
        if not action or not row.employee_id.active or row.employee_id.company_id != row.company_id:
            raise UserError(_("La autorización ya no está disponible."))
        raw = secrets.token_urlsafe(32)
        token = self.sudo().create({
            "digest": hashlib.sha256(raw.encode()).hexdigest(),
            "record_id": row.id, "action": action, "expires_at": now + timedelta(seconds=90),
            "issued_by": user.id, "authorization_version": row.authorization_version,
        })
        return raw, token

    @api.model
    def _lookup(self, raw, user):
        if not TOKEN_FORMAT.fullmatch(raw):
            raise UserError(_("Código inválido."))
        token = self.sudo().search([("digest", "=", hashlib.sha256(raw.encode()).hexdigest())], limit=1)
        if not token:
            raise UserError(_("Código inválido."))
        token.record_id._authorize_identity(user)
        return token

    def _check_action(self, now, user):
        self.ensure_one()
        self.record_id._authorize_identity(user)
        if self.used_at:
            if self.used_by.id != user.id:
                raise AccessError(_("Este código corresponde a otra cuenta."))
            return
        if now >= self.expires_at:
            raise UserError(_("Código vencido. Pedí otro en la tablet."))
        if (self.record_id.authorization_version != self.authorization_version
                or self.record_id._next_action(now) != self.action):
            raise UserError(_("La acción ya no está disponible. Volvé a la tablet."))

    def _confirm(self, user):
        self.ensure_one()
        self.record_id._authorize_identity(user)
        if self.used_at:
            self._check_action(fields.Datetime.now(), user)
            return
        row = self.record_id
        row.month_id._guard_open()
        now = fields.Datetime.now()
        self._check_action(now, user)
        if self.action == "in":
            if row.search_count([
                ("employee_id", "=", row.employee_id.id),
                ("effective_in", "!=", False), ("effective_out", "=", False),
            ], limit=1):
                raise UserError(_("Ya tenés una entrada pendiente de salida."))
            values = {"original_in": now, "effective_in": now}
        else:
            values = {"original_out": now, "effective_out": now}
        row.write(values)
        self.write({"used_at": now, "used_by": user.id})

    @api.autovacuum
    def _purge_old_codes(self):
        self.sudo().search([("expires_at", "<", fields.Datetime.now() - timedelta(days=7))], limit=10000).unlink()
