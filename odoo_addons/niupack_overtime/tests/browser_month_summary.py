"""Compare the monthly browser table against independent PostgreSQL aggregates."""
import csv
import io
import json
import re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import psycopg2
import pytz
from playwright.sync_api import sync_playwright, expect

DB = "niupack_overtime_audit"
expect.set_options(timeout=90000)
evidence = Path(__file__).resolve().parents[1] / "evidence"

def read_rows():
    with psycopg2.connect(host="127.0.0.1", port=55437, user="niupack", dbname=DB) as c:
        with c.cursor() as q:
            q.execute("""SELECT r.id,e.name,r.work_date,r.recorded_seconds,r.approved_seconds,
                r.reviewed_seconds,r.approved_at,r.effective_out,r.approval_history,
                (SELECT s.monthly_pyg FROM niupack_overtime_pilot_salary s
                 WHERE s.employee_id=r.employee_id AND s.start_date<=r.work_date
                 ORDER BY s.start_date DESC LIMIT 1), r.effective_in, d.name->>'en_US'
                FROM niupack_overtime_record r JOIN hr_employee e ON e.id=r.employee_id
                JOIN niupack_overtime_section sec ON sec.id=r.section_id JOIN hr_department d ON d.id=sec.department_id
                WHERE r.effective_in IS NOT NULL ORDER BY r.id""")
            return q.fetchall()

def duration(value):
    return f"{value//3600}:{value//60%60:02}:{value%60:02}"

def expected(section=None):
    rows = read_rows()
    first = max(r[2] for r in rows).replace(day=1)
    people = {}
    for r in rows:
        if r[2].replace(day=1) != first or (section and r[11] != section):
            continue
        p = people.setdefault(r[1], [0,0,0,Decimal(0),0,set()])
        p[0] += r[3]
        p[1] += r[4]
        p[2] += r[5] if not r[6] else 0
        p[3] += Decimal(r[9] * r[4]) / Decimal(480000)
        p[4] += int(r[7] is None)
        p[5].add(r[11])
    return {name: [duration(p[0]),duration(p[1]),duration(p[2]),
            "Gs. " + f"{int(p[3].quantize(Decimal(1),rounding=ROUND_HALF_UP)):,}".replace(",","."),p[4],", ".join(sorted(p[5]))]
            for name,p in people.items()}

with sync_playwright() as playwright:
    browser = playwright.firefox.launch()
    page = browser.new_page(viewport={"width":1440,"height":900})
    page.set_default_timeout(90000)
    errors = []
    calls = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: calls.append(r.post_data_json["params"]["args"])
            if r.url.endswith("/action_save_approvals") else None)
    page.goto("http://rrhh.r8160.localhost:8163/entrar")
    expect(page.locator(".o_data_row")).to_have_count(2)
    box = page.get_by_role("checkbox", name="Aprobar José Demo", exact=True)
    revoke = page.get_by_role("button", name="Revocar aprobación de José Demo", exact=True)
    save = page.get_by_role("button", name="Guardar", exact=True)
    month = page.get_by_role("button", name="Mes", exact=True)
    day = page.get_by_role("button", name="Día", exact=True)
    table = page.get_by_role("table", name="Resumen mensual por funcionario")

    def assert_month(names=None, section=None):
        data = expected(section)
        names = names or sorted(data)
        expect(table.locator("tbody .o_data_row")).to_have_count(len(names))
        expect(page.get_by_role("checkbox")).to_have_count(0)
        expect(save).to_have_count(0)
        expect(page.get_by_role("button", name=re.compile("Revocar"))).to_have_count(0)
        expect(table.get_by_role("columnheader")).to_have_count(6)
        for name in names:
            cells = table.locator("tbody .o_data_row").filter(has_text=name).locator("td")
            values = data[name]
            expect(cells.nth(0)).to_have_text(values[5])
            expect(cells.nth(2)).to_have_text(values[0])
            expect(cells.nth(3)).to_have_text(values[1])
            expect(cells.nth(4)).to_contain_text(values[2])
            expect(cells.nth(5)).to_have_text(values[3])
            if values[4]: expect(cells.nth(4)).to_contain_text(f"{values[4]} sin salida")
        return data

    # Viewing the month is read-only and aggregates several dates per person.
    if box.is_checked():
        revoke.click()
        expect(box).to_be_enabled()
        expect(page.get_by_label("Totales del período")).not_to_contain_text("Actualizando")
        calls.clear()
    baseline = read_rows()
    month.click()
    initial = assert_month()
    assert read_rows() == baseline and not calls
    assert len({r[2] for r in baseline}) >= 4
    page.screenshot(path=str(evidence / "rrhh-mes-acumulado.png"))
    with page.expect_download() as pending:
        page.get_by_role("link", name="Exportar CSV").click()
    csv_rows = list(csv.reader(io.StringIO(Path(pending.value.path()).read_text(encoding="utf-8-sig"))))
    assert len(csv_rows) == 3
    for row in csv_rows[1:]:
        assert row[3:7] == initial[row[2]][:4]
        assert row[1] == initial[row[2]][5]

    page.get_by_role("button", name=re.compile("^Todos")).click()
    page.get_by_role("menuitem", name="Ana Demo", exact=True).click()
    assert_month(["Ana Demo"])
    page.get_by_role("button", name=re.compile("^Ana Demo")).click()
    page.get_by_role("menuitem", name="Todos", exact=True).click()
    page.get_by_role("button", name=re.compile("^Todas")).click()
    page.get_by_role("menuitem", name="Troquelado Demo", exact=True).click()
    assert_month(section="Troquelado Demo")
    page.get_by_role("button", name=re.compile("^Troquelado Demo")).click()
    page.get_by_role("menuitem", name="Empaque QA", exact=True).click()
    assert_month(["Ana Demo"], section="Empaque QA")
    page.get_by_role("button", name=re.compile("^Empaque QA")).click()
    page.get_by_role("menuitem", name="Todas", exact=True).click()
    assert_month()
    assert read_rows() == baseline and not calls
    period = page.get_by_label("Mes", exact=True)
    original_period = period.input_value()
    period.fill("January 2099")
    period.press("Enter")
    expect(table.get_by_text("Sin horas extra en este período", exact=True)).to_be_visible()
    expect(table.locator("tbody .o_data_row")).to_have_count(0)
    expect(page.get_by_label("Totales del período")).to_contain_text("Gs. 0")
    period.fill(original_period)
    period.press("Enter")
    period.press("Escape")
    assert_month()
    print("PASS multiple dates, prior month excluded, unique employees, filters, CSV; no writes", flush=True)

    day.click()
    current_day = max(r[2] for r in baseline)
    date_input = page.get_by_label("Día", exact=True)
    date_input.fill(current_day.strftime("%d/%m/%Y"))
    date_input.press("Enter")
    date_input.press("Escape")
    expect(page.locator(".o_data_row")).to_have_count(2)
    current_jose = next(r for r in read_rows() if r[1] == "José Demo" and r[2] == current_day)
    clock = pytz.UTC.localize(current_jose[10]).astimezone(pytz.timezone("America/Asuncion")).strftime("%H:%M:%S")
    expect(page.locator(".o_data_row").filter(has_text="José Demo").locator("td[name=effective_in]")).to_have_text(clock)
    if box.is_checked():
        revoke.click()
        expect(box).to_be_enabled()
    before = read_rows()
    today = max(r[2] for r in before)
    jose_today = next(r for r in before if r[1] == "José Demo" and r[2] == today)
    box.check()
    expect(month).to_be_disabled()
    assert read_rows() == before
    save.click()
    expect(box).to_be_disabled()
    expect(save).to_be_disabled()
    month.click()
    after_approve = assert_month()
    assert after_approve["José Demo"][3] != initial["José Demo"][3]
    day.click()
    revoke.click()
    expect(box).to_be_enabled()
    expect(box).not_to_be_checked()
    after = read_rows()
    assert [r for r in after if r[0] != jose_today[0]] == [r for r in before if r[0] != jose_today[0]]
    assert calls[-1][0] == [jose_today[0]] and calls[-1][2] == [jose_today[0]]
    month.click()
    assert_month()
    print("PASS Day approves/revokes one record; monthly sum updates, historical approvals unchanged", flush=True)
    assert not errors, errors
    (evidence / "rrhh-mes-pruebas.json").write_text(json.dumps({"initial":initial,"after_approve":after_approve,"calls":calls},ensure_ascii=False,indent=2),encoding="utf-8")
    browser.close()
