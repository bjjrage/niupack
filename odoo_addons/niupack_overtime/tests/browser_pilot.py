"""Playwright acceptance checks against a fresh, disposable Odoo demo database."""
import argparse
import asyncio
import base64
import io
import os
import re
from datetime import datetime
from pathlib import Path

import zxingcpp
from PIL import Image
from playwright.async_api import async_playwright, expect

from demo_session import create_demo_session


MOBILE = {"width": 393, "height": 852}
TABLET = {"width": 1024, "height": 768}
DESKTOP = {"width": 1440, "height": 900}
TABLET_PATH = "/niupack/overtime/tablet"


async def login(page, base, role, destination=None):
    session = await asyncio.to_thread(create_demo_session, role, base)
    await page.context.add_cookies([{"name": "session_id", "value": session, "url": base, "httpOnly": True}])
    if destination:
        await page.goto(destination)
    else:
        await page.goto(base + ("/web" if role in {"produccion", "admin", "rrhh"} else "/my"))
    await expect(page.locator("input[name=login]")).to_have_count(0, timeout=60000)


async def menu(page, item):
    target = page.get_by_role("menuitem", name=item, exact=True)
    if await target.count() and await target.first.is_visible():
        await target.first.click()
    else:
        await page.get_by_text(item, exact=True).first.click()


async def open_overtime(page, submenu):
    await page.locator(".o_navbar_apps_menu button").click(timeout=90000)
    await menu(page, "Employees")
    await menu(page, "Horas extra")
    await menu(page, submenu)


async def save(page, folder, name):
    if folder:
        await page.screenshot(path=folder / f"{name}.png", animations="disabled")


async def read_qr(page):
    src = await page.get_by_alt_text("Código QR de marcación").get_attribute("src")
    image = Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1])))
    decoded = zxingcpp.read_barcode(image)
    assert decoded, "The displayed QR must be readable"
    return decoded.text


async def issue(tablet, base, employee, action):
    await tablet.goto(base + TABLET_PATH)
    await tablet.get_by_role("button", name=f"{employee} {action}").click()
    await expect(tablet.get_by_role("heading", name=f"QR de {action.lower()}")).to_be_visible()
    url = await read_qr(tablet)
    assert re.fullmatch(re.escape(base) + r"/my/overtime/mark/[\w-]{43}", url)
    return url


async def run(base, evidence, executable):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=executable)
        production = await browser.new_page(viewport=DESKTOP)
        await login(production, base, "produccion")
        await open_overtime(production, "Autorizar en lote")
        dialog = production.get_by_role("dialog")
        for name in ("José Demo", "Ana Demo"):
            await dialog.get_by_role("checkbox", name=name).check()
        await save(production, evidence, "escritorio-autorizacion")
        await dialog.get_by_role("button", name="Guardar", exact=True).click()
        await expect(dialog).to_have_count(0)
        print("OK Producción autorizó en lote desde el menú Empleados", flush=True)

        tablet = await browser.new_page(viewport=TABLET, has_touch=True)
        await login(tablet, base, "tablet")
        await tablet.goto(base + "/my")
        await tablet.get_by_role("link", name="Tablet de sección").click()
        await expect(tablet.get_by_role("button", name="José Demo Entrada")).to_be_visible()
        await expect(tablet.get_by_role("button", name="Ana Demo Entrada")).to_be_visible()
        await expect(tablet.get_by_role("button", name="José Demo Salida")).to_be_disabled()
        await save(tablet, evidence, "tablet-lista")
        entry_url = await issue(tablet, base, "José Demo", "Entrada")
        await save(tablet, evidence, "tablet-qr")
        first_tablet_qr = tablet
        await first_tablet_qr.goto(base + "/my")
        await first_tablet_qr.goto(entry_url)
        await expect(first_tablet_qr.get_by_role("alert")).to_contain_text("otra cuenta")

        wrong = await browser.new_page(viewport=MOBILE, is_mobile=True, has_touch=True)
        await login(wrong, base, "ana")
        await wrong.goto(entry_url)
        await expect(wrong.get_by_role("alert")).to_contain_text("otra cuenta")

        jose_context = await browser.new_context(viewport=MOBILE, is_mobile=True, has_touch=True)
        jose = await jose_context.new_page()
        await jose.goto(entry_url)
        await expect(jose.locator("input[name=login]")).to_be_visible()
        assert "/web/login" in jose.url and "redirect=" in jose.url
        await login(jose, base, "jose", destination=entry_url)
        await expect(jose.get_by_role("button", name="Confirmar entrada")).to_be_visible()
        await save(jose, evidence, "celular-confirmacion")
        history = await jose.context.new_page()
        await history.goto(base + "/my")
        await save(history, evidence, "celular-panel")
        await history.get_by_role("link", name="Mis horas extra").click()
        await expect(history.get_by_text("Sin marcaciones")).to_be_visible()
        print("OK QR opaco, tableta y cuenta ajena rechazadas, login con retorno y GET sin marcación", flush=True)

        await jose.context.set_offline(True)
        await jose.get_by_role("button", name="Confirmar entrada").click(no_wait_after=True)
        await expect(jose.get_by_text("Entrada registrada")).to_have_count(0)
        await jose.context.set_offline(False)
        await history.reload()
        await expect(history.get_by_text("Sin marcaciones")).to_be_visible()
        print("OK sin red no hubo comprobante ni persistencia", flush=True)

        await jose.goto(entry_url)
        csrf = await jose.locator('input[name="csrf_token"]').first.get_attribute("value")
        responses = await asyncio.gather(*[
            jose.context.request.post(entry_url, form={"csrf_token": csrf}, max_redirects=0)
            for _ in range(2)
        ])
        assert [response.status for response in responses] == [303, 303]
        await jose.reload()
        await expect(jose.get_by_role("status")).to_contain_text("Entrada registrada")
        await save(jose, evidence, "celular-comprobante")
        await history.close()
        history = await jose.context.new_page()
        await history.goto(base + "/my/overtime")
        await expect(history.get_by_text("Pendiente de salida")).to_be_visible()
        assert await history.locator("details").count() == 1
        await save(history, evidence, "celular-mis-horas")
        print("OK dos POST simultáneos, mismo comprobante y sesión recuperada al reabrir", flush=True)

        exit_url = await issue(tablet, base, "José Demo", "Salida")
        await jose.goto(exit_url)
        await jose.get_by_role("button", name="Confirmar salida").click()
        await expect(jose.get_by_role("status")).to_contain_text("Salida registrada")
        await expect(tablet.get_by_role("status")).to_contain_text("Salida registrada")
        await expect(tablet.get_by_role("button", name="José Demo Entrada")).to_be_disabled()
        await expect(tablet.get_by_role("button", name="José Demo Salida")).to_be_disabled()
        await expect(tablet.get_by_role("button", name="Ana Demo Entrada")).to_be_enabled()
        await save(tablet, evidence, "tablet-comprobante")

        ana_url = await issue(tablet, base, "Ana Demo", "Entrada")
        await wrong.goto(ana_url)
        await wrong.get_by_role("button", name="Confirmar entrada").click()
        await expect(wrong.get_by_role("status")).to_contain_text("Entrada registrada")
        await wrong.goto(base + "/my/overtime")
        await expect(wrong.get_by_text("Pendiente de salida")).to_be_visible()
        await expect(wrong.get_by_text("José Demo", exact=True)).to_have_count(0)
        await history.reload()
        await history.locator("summary").first.click()
        foreign_correction = await history.get_by_role("link", name="Solicitar corrección").get_attribute("href")
        await wrong.goto(base + foreign_correction)
        await expect(wrong.get_by_role("alert")).to_contain_text("Registro no disponible")
        await wrong.goto(base + "/my/overtime")
        await wrong.locator("summary").first.click()
        await wrong.get_by_role("link", name="Solicitar corrección").click()
        entry = await wrong.get_by_label("Entrada (Asunción)").input_value()
        await wrong.get_by_label("Salida (Asunción)").fill(datetime.fromisoformat(entry).isoformat(timespec="seconds"))
        await wrong.get_by_label("Motivo", exact=True).fill("Faltó marcar la salida en el piloto")
        await wrong.get_by_role("button", name="Enviar solicitud").click()
        await wrong.locator("summary").first.click()
        await expect(wrong.get_by_text("Solicitada", exact=True)).to_be_visible()
        print("OK salida completa de José, entrada de Ana y solicitud de corrección propia", flush=True)

        hr = await browser.new_page(viewport=DESKTOP)
        await login(hr, base, "rrhh")
        await open_overtime(hr, "Correcciones")
        await hr.locator(".o_data_row").filter(has_text="Ana Demo").click()
        await hr.get_by_role("button", name="Resolver").click()
        dialog = hr.get_by_role("dialog")
        await dialog.get_by_label("Decisión").select_option(label="Aprobar")
        await dialog.get_by_role("textbox", name="Motivo").fill("Validado por RR. HH. en el piloto")
        await dialog.get_by_role("button", name="Confirmar resolución").click()
        await expect(dialog).to_have_count(0)
        await wrong.reload()
        await wrong.locator("summary").first.click()
        await expect(wrong.get_by_text("Aprobada", exact=True).last).to_be_visible()
        await expect(wrong.get_by_text("Pendiente de salida")).to_have_count(0)

        admin = await browser.new_page(viewport=DESKTOP)
        await login(admin, base, "admin")
        await open_overtime(admin, "Registros")
        await expect(admin.locator(".o_data_row").filter(has_text="José Demo")).to_have_count(1)
        await expect(admin.locator(".o_data_row").filter(has_text="Ana Demo")).to_have_count(1)
        await save(admin, evidence, "escritorio-registros")
        await admin.locator(".o_data_row").filter(has_text="Ana Demo").click()
        await expect(admin.get_by_text("Marcación original", exact=True)).to_be_visible()
        await expect(admin.get_by_text("Faltó marcar la salida en el piloto", exact=True)).to_be_visible()
        await save(admin, evidence, "escritorio-formulario")
        print("OK corrección aprobada por RR. HH., datos compartidos con Administración e historial visible", flush=True)
        await browser.close()


async def reference(base, evidence, executable):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=executable)
        desktop = await browser.new_page(viewport=DESKTOP)
        await login(desktop, base, "rrhh")
        await desktop.locator(".o_navbar_apps_menu button").click(timeout=90000)
        await menu(desktop, "Employees")
        await desktop.locator(".o_switch_view.o_list").click()
        await expect(desktop.locator(".o_list_view")).to_be_visible()
        await save(desktop, evidence, "referencia-escritorio-lista")
        await desktop.locator(".o_data_row").filter(has_text="José Demo").click()
        await expect(desktop.locator(".o_form_view")).to_be_visible()
        await save(desktop, evidence, "referencia-escritorio-formulario")

        employee = await browser.new_page(viewport=MOBILE, is_mobile=True, has_touch=True)
        await login(employee, base, "jose")
        await employee.goto(base + "/my/security")
        await expect(employee.locator(".o_portal_wrap")).to_be_visible()
        await save(employee, evidence, "referencia-celular-portal")

        tablet = await browser.new_page(viewport=TABLET, has_touch=True)
        await login(tablet, base, "tablet")
        await tablet.goto(base + "/my/security")
        await expect(tablet.locator(".o_portal_wrap")).to_be_visible()
        await save(tablet, evidence, "referencia-tablet-portal")
        await browser.close()


async def exceptions(base, evidence, executable, fixture):
    import json

    data = json.loads(fixture.read_text(encoding="utf-8"))
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=executable)
        tablet = await browser.new_page(viewport=TABLET)
        await login(tablet, base, "tablet")
        denied = await tablet.goto(f"{base}{TABLET_PATH}/{data['foreign_section']}")
        assert denied.status == 403
        production = await browser.new_page(viewport=DESKTOP)
        await login(production, base, "produccion")
        await open_overtime(production, "Registros")
        await expect(production.locator(".o_data_row").filter(has_text="Sección sin asignar QA")).to_have_count(0)

        ana = await browser.new_page(viewport=MOBILE)
        await login(ana, base, "ana")
        refused = await ana.goto(f"{base}/my/overtime/mark/{data['invalid_exit']}")
        assert refused.status == 400
        await expect(ana.get_by_role("alert")).to_contain_text("La acción ya no está disponible")

        jose = await browser.new_page(viewport=MOBILE)
        await login(jose, base, "jose")
        expired = await jose.goto(f"{base}/my/overtime/mark/{data['expired']}")
        assert expired.status == 400
        await expect(jose.get_by_role("alert")).to_contain_text("Código vencido")
        exit_url = await issue(tablet, base, "José Demo", "Salida")
        await jose.goto(exit_url)
        await jose.get_by_role("button", name="Confirmar salida").click()
        await expect(jose.get_by_role("status")).to_contain_text("Salida registrada")
        await jose.goto(base + "/my/overtime")
        historical = jose.locator("details").filter(has_text="23:58:30")
        await historical.locator("summary").click()
        await expect(historical).to_contain_text("23:58:30")
        await expect(historical).to_contain_text("Completa")
        print("OK navegador: sección ajena, QR vencido, salida sin entrada y salida tras medianoche", flush=True)

        hr = await browser.new_page(viewport=DESKTOP, accept_downloads=True)
        await login(hr, base, "rrhh")
        await open_overtime(hr, "Registros")
        day = hr.get_by_label("Día", exact=True)
        await day.fill(datetime.fromisoformat(data["work_date"]).strftime("%d/%m/%Y"))
        await day.press("Enter")
        check = hr.get_by_role("checkbox", name="Aprobar José Demo")
        await check.click()
        await expect(check).to_be_checked()
        await expect(check).to_be_enabled()
        await hr.get_by_role("button", name="Guardar", exact=True).click()
        await expect(hr.locator(".o_data_row").filter(has=check)).to_contain_text("Aprobada")
        await save(hr, evidence, "escritorio-cierre")
        await hr.get_by_text("José Demo", exact=True).click()
        async with hr.expect_download() as pending:
            await hr.get_by_role("button", name="CSV de aprobados del mes").click()
        download = await pending.value
        assert download.suggested_filename == f"horas-extra-{data['work_date'][:7]}.csv"
        csv_data = (await download.path()).read_text(encoding="utf-8-sig")
        assert "segundos_aprobados" in csv_data and "José Demo" in csv_data and "Ana Demo" not in csv_data
        await jose.reload()
        await expect(historical).to_contain_text("Aprobada")
        print("OK navegador: RR. HH. aprobó el registro del día, exportó CSV y el empleado vio la aprobación", flush=True)
        await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8077")
    parser.add_argument("--browser", default=os.environ.get("OVERTIME_CHROMIUM"))
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--reference", action="store_true")
    arguments = parser.parse_args()
    if arguments.evidence:
        arguments.evidence.mkdir(parents=True, exist_ok=True)
    base = arguments.url.rstrip("/")
    if arguments.reference:
        asyncio.run(reference(base, arguments.evidence, arguments.browser))
    elif arguments.fixtures:
        asyncio.run(exceptions(base, arguments.evidence, arguments.browser, arguments.fixtures))
    else:
        asyncio.run(run(base, arguments.evidence, arguments.browser))
