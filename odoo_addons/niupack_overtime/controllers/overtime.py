import base64
import csv
import io

import qrcode
from psycopg2.errors import UniqueViolation

from odoo import _, fields, http
from odoo.addons.portal.controllers.portal import pager as portal_pager
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..models.payment import month_bounds
from ..models.overtime import GROUP, duration_label, local_input, local_time


def portal_page(template, **values):
    response = request.render(f"niupack_overtime.{template}", values)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def error_page(error):
    response = portal_page("notice", message=str(error))
    response.status_code = 403 if isinstance(error, AccessError) else 400
    return response


def safe_cell(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value


class OvertimePortal(http.Controller):

    @http.route(["/my/overtime", "/my/overtime/page/<int:page>"], type="http", auth="user", website=True, multilang=False, methods=["GET"])
    def my_overtime(self, page=1, **kwargs):
        try:
            model = request.env["niupack.overtime.record"]
            domain = model._history_domain(request.env.user)
            selected_month = kwargs.get("month")
            if kwargs.get("year") and kwargs.get("month_number"):
                selected_month = kwargs["year"] + "-" + kwargs["month_number"]
            start, end = month_bounds(selected_month)
            key = start.strftime("%Y-%m")
            domain += [("work_date", ">=", start), ("work_date", "<", end)]
            records = model.sudo()
            summary = records.search(domain)._payment_summary()
            pager = portal_pager(url="/my/overtime", total=records.search_count(domain), page=page, step=10, url_args={"month": key})
            rows = records.search(domain, limit=10, offset=pager["offset"])
        except (AccessError, UserError) as error:
            return error_page(error)
        first = records.search(model._history_domain(request.env.user), order="work_date", limit=1)
        current_year = local_time(fields.Datetime.now()).year
        years = range(min(first.work_date.year if first else current_year, start.year), max(current_year, start.year) + 2)
        months = list(enumerate(("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
                                "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"), 1))
        return portal_page("history", rows=rows, pager=pager, month=key, summary=summary,
                           years=years, months=months, page_name="overtime")

    @http.route("/my/overtime/correction/<int:record_id>", type="http", auth="user", website=True, multilang=False, methods=["GET", "POST"])
    def correction(self, record_id, entry=None, exit_time=None, reason=None, **kwargs):
        user = request.env.user
        try:
            row = request.env["niupack.overtime.record"]._for_employee(user).filtered_domain([("id", "=", record_id)])
            if not row:
                raise AccessError(_("Registro no disponible."))
            if request.httprequest.method == "POST":
                with request.env.cr.savepoint():
                    request.env["niupack.overtime.correction"]._request(record_id, user, entry, exit_time, reason)
                return request.redirect("/my/overtime", code=303)
            return portal_page(
                "correction_form", row=row, page_name="overtime",
                current_entry=local_time(row.effective_in).strftime("%Y-%m-%dT%H:%M:%S"),
                current_exit=local_time(row.effective_out).strftime("%Y-%m-%dT%H:%M:%S") if row.effective_out else "",
            )
        except (AccessError, UserError) as error:
            return error_page(error)

    @http.route("/my/overtime/mark/<string:raw>", type="http", auth="user", website=True, multilang=False, methods=["GET", "POST"])
    def mark(self, raw, **kwargs):
        user = request.env.user
        try:
            token = request.env["niupack.overtime.token"]._lookup(raw, user)
            if request.httprequest.method == "POST":
                with request.env.cr.savepoint():
                    token._confirm(user)
                return request.redirect(f"/my/overtime/mark/{raw}", code=303)
            token._check_action(fields.Datetime.now(), user)
            return portal_page(
                "confirm_mark", page_name="overtime", token=token, raw=raw,
                stamp=local_time(token.used_at).strftime("%H:%M:%S") if token.used_at else False,
            )
        except (AccessError, UserError) as error:
            return error_page(error)
        except UniqueViolation as error:
            if error.diag.constraint_name != "niupack_overtime_one_open":
                raise
            return error_page(UserError(_("Ya tenés una entrada pendiente de salida.")))

    @http.route(["/niupack/overtime/tablet", "/niupack/overtime/tablet/<int:section_id>"],
                type="http", auth="user", website=True, multilang=False, methods=["GET"])
    def tablet(self, section_id=None, **kwargs):
        return self._tablet_panel(section_id)

    def _tablet_panel(self, section_id, **qr):
        try:
            sections = request.env["niupack.overtime.section"]._tablet_sections(request.env.user)
            if section_id is None and len(sections) == 1:
                return request.redirect(f"/niupack/overtime/tablet/{sections.id}")
            section = sections.filtered_domain([("id", "=", section_id)]) if section_id else sections.browse()
            if section_id and not section:
                raise AccessError(_("La sección no está asignada a esta tablet."))
            now = fields.Datetime.now()
            today = local_time(now).date()
            rows = request.env["niupack.overtime.record"].sudo().search([
                ("section_id", "=", section.id), ("cancelled", "=", False),
                ("employee_id.active", "=", True), ("employee_id.user_id.active", "=", True),
                "|", "|", ("work_date", "=", today), ("effective_out", ">=", local_input(f"{today}T00:00")),
                "&", ("effective_in", "!=", False), ("effective_out", "=", False),
            ]) if section else request.env["niupack.overtime.record"].sudo().browse()
            entries = [(row, row._next_action(now)) for row in rows.sorted(lambda row: row.employee_id.name.casefold())]
            return portal_page("tablet", sections=sections, section=section, entries=entries, page_name="overtime_tablet", **qr)
        except AccessError as error:
            return error_page(error)

    @http.route("/niupack/overtime/tablet/code", type="http", auth="user", website=True, multilang=False, methods=["POST"])
    def tablet_code(self, record_id=None, action=None, **kwargs):
        try:
            row = request.env["niupack.overtime.record"].sudo().browse(int(record_id or 0)).exists()
            if not row:
                raise AccessError(_("Autorización no disponible."))
            now = fields.Datetime.now()
            if action and row._next_action(now) != action:
                return self._tablet_panel(row.section_id.id)
            raw, token = request.env["niupack.overtime.token"]._issue(row, request.env.user, now)
            url = request.httprequest.url_root.rstrip("/") + f"/my/overtime/mark/{raw}"
            image = io.BytesIO()
            qrcode.make(url).save(image, format="PNG")
            return self._tablet_panel(
                row.section_id.id, row=row, action=token.action,
                png=base64.b64encode(image.getvalue()).decode(), token_id=token.id,
            )
        except (AccessError, UserError) as error:
            return error_page(error)
        except (TypeError, ValueError):
            return error_page(UserError(_("Autorización no disponible.")))

    @http.route("/niupack/overtime/tablet/status/<int:token_id>", type="http", auth="user", website=True, multilang=False, methods=["GET"])
    def tablet_status(self, token_id, **kwargs):
        user = request.env.user
        if not user.has_group(GROUP + "tablet"):
            return request.not_found()
        sections = request.env["niupack.overtime.section"]._tablet_sections(user)
        token = request.env["niupack.overtime.token"].sudo().search([
            ("id", "=", token_id), ("issued_by", "=", user.id), ("record_id.section_id", "in", sections.ids),
        ], limit=1)
        if not token:
            return request.not_found()
        message = False
        if token.used_at:
            stamp = local_time(token.used_at).strftime("%H:%M:%S")
            message = _("Entrada registrada, %s", stamp) if token.action == "in" else _("Salida registrada, %s", stamp)
        elif token.expires_at <= fields.Datetime.now():
            message = _("Código vencido")
        return request.make_json_response({"used": bool(token.used_at), "message": message}, headers=[("Cache-Control", "no-store")])

    @http.route("/niupack/overtime/export/<int:month_id>", type="http", auth="user", website=True, multilang=False, methods=["GET"])
    def export(self, month_id, **kwargs):
        user = request.env.user
        if not user.has_group(GROUP + "administration"):
            return request.not_found()
        month = request.env["niupack.overtime.month"].search([("id", "=", month_id)])
        if not month:
            return request.not_found()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["mes", "id_empleado", "empleado", "registrado", "aprobado", "segundos_registrados", "segundos_aprobados"])
        rows = request.env["niupack.overtime.record"].search([
            ("month_id", "=", month.id), ("approved_at", "!=", False),
        ])
        if not rows:
            return request.not_found()
        for employee, entries in rows.grouped("employee_id").items():
            seconds = sum(entries.mapped("recorded_seconds"))
            approved = sum(entries.mapped("approved_seconds"))
            writer.writerow([
                month.start_date.strftime("%Y-%m"), employee.id, safe_cell(employee.sudo().name),
                duration_label(seconds), duration_label(approved), seconds, approved,
            ])
        return request.make_response(output.getvalue().encode("utf-8-sig"), headers=[
            ("Content-Type", "text/csv; charset=utf-8"),
            ("Content-Disposition", f'attachment; filename="horas-extra-{month.start_date:%Y-%m}.csv"'),
            ("Cache-Control", "no-store"),
        ])

    @http.route("/niupack/overtime/payment.csv", type="http", auth="user", methods=["GET"])
    def payment_csv(self, month=None, employee="0", section="0", **kwargs):
        if not request.env.user.has_group(GROUP + "hr"):
            return request.not_found()
        if not str(employee).isdecimal() or not str(section).isdecimal():
            return request.not_found()
        if kwargs.get("start") and kwargs.get("end"):
            start, end = kwargs["start"], kwargs["end"]
            summary = request.env["niupack.overtime.record"].hr_period_summary(start, end, int(employee), int(section))
            key = start + "_" + end
        else:
            start, _end = month_bounds(month)
            key = start.strftime("%Y-%m")
            summary = request.env["niupack.overtime.record"].hr_payment_month(key, int(employee), int(section))
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Período", "Sección", "Funcionario", "Registradas", "Aprobadas", "Pendientes", "Importe de prueba (PYG)"])
        for person in summary["people"]:
            writer.writerow([key, safe_cell(person["section"]), safe_cell(person["name"]), person["recorded"], person["approved"],
                             person["pending"], person["pay"]])
        return request.make_response(output.getvalue().encode("utf-8-sig"), headers=[
            ("Content-Type", "text/csv; charset=utf-8"), ("Cache-Control", "no-store"),
            ("Content-Disposition", f'attachment; filename="pago-demo-{key}.csv"'),
        ])
