"""Run with Odoo shell against the dedicated audit database only."""
from datetime import datetime, timedelta

assert env.cr.dbname == "niupack_overtime_audit", "Audit fixtures only"
Record = env["niupack.overtime.record"]
latest = Record.search([], order="work_date desc", limit=1)
assert latest, "Run the QR audit first"
anchor = latest.work_date
first = anchor.replace(day=1)
assert anchor.day > 3, "Choose fixture dates distinct from the current round"
section = env.ref("niupack_overtime.demo_section")
hr = env.ref("niupack_overtime.demo_hr")
production = env.ref("niupack_overtime.demo_production")
cases = [("jose", first, 3600, True), ("jose", first + timedelta(days=1), 7200, True),
         ("ana", first, 1800, False), ("ana", first + timedelta(days=2), None, False),
         ("jose", first - timedelta(days=1), 14400, True)]
for key, day, seconds, approved in cases:
    employee = env.ref("niupack_overtime.demo_" + key)
    if Record.search_count([("employee_id", "=", employee.id), ("work_date", "=", day)]):
        continue
    start = datetime.combine(day, datetime.min.time()).replace(hour=20)
    end = start + timedelta(seconds=seconds) if seconds else False
    month = env["niupack.overtime.month"]._for_date(section.company_id, day)
    row = Record.create({"employee_id": employee.id, "section_id": section.id,
        "month_id": month.id, "work_date": day, "authorized_by": production.id,
        "planned_in": start, "planned_out": start + timedelta(hours=5),
        "original_in": start, "effective_in": start, "original_out": end, "effective_out": end})
    if approved:
        row.with_user(hr).action_save_approvals(day.isoformat(), [])
department = env["hr.department"].search([("name", "=", "Empaque QA"), ("company_id", "=", section.company_id.id)], limit=1)
if not department:
    department = env["hr.department"].create({"name": "Empaque QA", "company_id": section.company_id.id})
packing = env["niupack.overtime.section"].search([("department_id", "=", department.id)], limit=1)
if not packing:
    packing = env["niupack.overtime.section"].create({"department_id": department.id, "company_id": section.company_id.id})
employee = env.ref("niupack_overtime.demo_ana")
day = first + timedelta(days=1)
if not Record.search_count([("employee_id", "=", employee.id), ("section_id", "=", packing.id), ("work_date", "=", day)]):
    start = datetime.combine(day, datetime.min.time()).replace(hour=20)
    end = start + timedelta(minutes=45)
    month = env["niupack.overtime.month"]._for_date(section.company_id, day)
    row = Record.create({"employee_id": employee.id, "section_id": packing.id,
        "month_id": month.id, "work_date": day, "authorized_by": production.id,
        "planned_in": start, "planned_out": end,
        "original_in": start, "effective_in": start, "original_out": end, "effective_out": end})
    row.with_user(hr).action_save_approvals(day.isoformat(), [])
env.cr.commit()
print("MONTH_FIXTURES_READY", first, "multiple dates, open session, previous month")
