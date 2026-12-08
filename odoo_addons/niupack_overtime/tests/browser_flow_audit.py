"""Exercise the real local demo and assert record isolation against PostgreSQL."""
import argparse
import asyncio
import base64
import io
import re
from pathlib import Path

import psycopg2
import zxingcpp
from PIL import Image
from playwright.async_api import async_playwright, expect

expect.set_options(timeout=60000)


def snapshot(database):
    with psycopg2.connect(host="127.0.0.1", port=55437, user="niupack", dbname=database) as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT e.name, r.id, r.state, r.original_in, r.original_out,
                       r.approved_at, r.approved_by, r.approval_history, r.approved_seconds
                FROM niupack_overtime_record r JOIN hr_employee e ON e.id=r.employee_id
                ORDER BY r.id
            """)
            return {row[0]: row[1:] for row in cursor.fetchall()}


async def audit(menu, database, evidence):
    async with async_playwright() as playwright:
        browser = await playwright.firefox.launch()
        errors = []

        async def profile(label):
            page = await browser.new_page(viewport={"width":1440,"height":900})
            page.set_default_timeout(60000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(menu)
            await page.get_by_role("link", name=label, exact=True).click()
            return page

        production = await profile("Producción")
        tablet = await profile("Tablet")
        await expect(tablet.get_by_text("Sin autorizaciones disponibles")).to_be_visible()
        for employee in ["José Demo", "Ana Demo"]:
            await production.get_by_role("checkbox", name=employee).check()
        assert not snapshot(database)
        await production.get_by_role("button", name="Guardar", exact=True).last.click()
        await expect(tablet.get_by_role("button", name="José Demo Entrada")).to_be_enabled()
        assert len(snapshot(database)) == 2
        print("PASS Producción: selección sin persistir, Guardar autoriza a ambos, tablet actualizada.", flush=True)

        async def qr(employee, action):
            await tablet.get_by_role("button", name=f"{employee} Demo {action}").click()
            image = tablet.get_by_alt_text("Código QR de marcación")
            await expect(image).to_be_visible()
            source = await image.get_attribute("src")
            result = zxingcpp.read_barcode(Image.open(io.BytesIO(base64.b64decode(source.split(",")[1]))))
            assert result and re.search(r"/my/overtime/mark/[\w-]{43}$", result.text)
            return result.text

        phones = {}
        for employee in ["José", "Ana"]:
            phones[employee] = await browser.new_page(viewport={"width":390,"height":844})
            phones[employee].set_default_timeout(60000)
            url = await qr(employee, "Entrada")
            if employee == "José":
                wrong = await browser.new_page()
                await wrong.goto(url)
                await wrong.get_by_role("button", name="Ana", exact=True).click()
                await expect(wrong.get_by_role("alert")).to_contain_text("otra cuenta")
                await wrong.close()
            phone = phones[employee]
            await phone.goto(url)
            await phone.get_by_role("button", name=employee, exact=True).click()
            await expect(phone.get_by_role("button", name="Confirmar entrada")).to_be_visible()
            assert snapshot(database)[employee + " Demo"][2] is None
            if employee == "José":
                await phone.context.set_offline(True)
                await phone.get_by_role("button", name="Confirmar entrada").click(no_wait_after=True)
                assert snapshot(database)["José Demo"][2] is None
                await expect(phone.get_by_text("Entrada registrada", exact=True)).to_have_count(0)
                await phone.context.set_offline(False)
                await phone.goto(url)
                csrf = await phone.locator("input[name=csrf_token]").input_value()
                responses = await asyncio.gather(*[
                    phone.context.request.post(url, form={"csrf_token": csrf}, max_redirects=0)
                    for _ in range(2)
                ])
                assert [response.status for response in responses] == [303, 303]
                await phone.goto(url)
            else:
                await phone.get_by_role("button", name="Confirmar entrada").click()
            await expect(phone.get_by_text("Entrada registrada", exact=True)).to_be_visible()
            await expect(tablet.get_by_role("button", name=f"{employee} Demo Entrada")).to_be_disabled()
            portal = await profile(employee)
            await expect(portal.get_by_text("Pendiente de salida", exact=True)).to_be_visible()
            await expect(portal.locator("details")).to_have_count(1)
            await portal.close()

        for employee in ["José", "Ana"]:
            url = await qr(employee, "Salida")
            await phones[employee].goto(url)
            await phones[employee].get_by_role("button", name="Confirmar salida").click()
            await expect(phones[employee].get_by_text("Salida registrada", exact=True)).to_be_visible()
            await expect(tablet.get_by_role("button", name=f"{employee} Demo Salida")).to_be_disabled()
        print("PASS QR de ambos: vista previa, cuenta ajena, sin conexión, doble confirmación, reapertura y salida.", flush=True)

        from browser_status_flow import verify
        hr = await profile("RR. HH.")
        await verify(hr, database, evidence)
        for employee, state in (("Ana", "Aprobada"), ("José", "Completa")):
            portal = await profile(employee)
            await expect(portal.get_by_text(state, exact=True)).to_be_visible()
            if employee == "José":
                await expect(portal.get_by_text("Gs. 0", exact=True)).to_be_visible()
            await portal.close()
        assert not errors, errors
        print("PASS employee portals agree with RRHH after checkbox workflow.", flush=True)
        await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--menu", default="http://127.0.0.1:8163/")
    parser.add_argument("--database", default="niupack_overtime_audit")
    parser.add_argument("--evidence", type=Path, default=Path(__file__).parents[1] / "evidence")
    options = parser.parse_args()
    if not options.database.startswith("niupack_overtime_"):
        parser.error("Use a dedicated local demo database")
    options.evidence.mkdir(exist_ok=True)
    asyncio.run(audit(options.menu, options.database, options.evidence))
