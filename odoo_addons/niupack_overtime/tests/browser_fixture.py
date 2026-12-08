"""Load historical fixtures into the disposable database after the browser pilot.

Run with odoo-bin shell. The shell supplies env. Only the pilot identities are used.
"""
import json
import os
from datetime import timedelta
from pathlib import Path

from odoo import fields
from odoo.addons.niupack_overtime.models.overtime import local_input, local_time

section = env.ref("niupack_overtime.demo_section")
jose = env.ref("niupack_overtime.demo_jose")
ana = env.ref("niupack_overtime.demo_ana")
production = env.ref("niupack_overtime.demo_production")
tablet = env.ref("niupack_overtime.demo_tablet")
records = env["niupack.overtime.record"]
months = env["niupack.overtime.month"]
tokens = env["niupack.overtime.token"]
now = fields.Datetime.now()
today = local_time(now).date()
previous_month = today.replace(day=1) - timedelta(days=1)
entry = local_input(f"{previous_month}T23:58:30")
department = env["hr.department"].create({"name": "Sección sin asignar QA", "company_id": section.company_id.id})
foreign_section = env["niupack.overtime.section"].create({"department_id": department.id, "company_id": section.company_id.id})


def add_row(employee, scope, day, planned_in, **values):
    month = months._for_date(scope.company_id, day)
    return records.create({
        "employee_id": employee.id, "section_id": scope.id, "work_date": day,
        "planned_in": planned_in, "planned_out": planned_in + timedelta(hours=3),
        "authorized_by": production.id, "month_id": month.id, **values,
    })


historic = add_row(jose, section, previous_month, entry, original_in=entry, effective_in=entry)
foreign = add_row(ana, foreign_section, today, now)
expired, token = tokens._issue(historic, tablet, now - timedelta(seconds=95))
invalid, token = tokens._issue(historic, tablet, now)
token.record_id = foreign
env.cr.commit()
Path(os.environ["OVERTIME_BROWSER_FIXTURE"]).write_text(json.dumps({
    "expired": expired, "invalid_exit": invalid, "foreign_section": foreign_section.id,
    "foreign_record": foreign.id, "historical_month": historic.month_id.id,
    "work_date": previous_month.isoformat(),
}), encoding="utf-8")
