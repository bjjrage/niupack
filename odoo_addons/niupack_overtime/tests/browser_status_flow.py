"""Real browser: approve, locked checkbox, revoke through status, reapprove."""
import argparse
import asyncio
import json
import re
from pathlib import Path
from playwright.async_api import async_playwright, expect
from browser_flow_audit import snapshot

expect.set_options(timeout=90000)

async def verify(page, database, evidence):
    rows = page.locator(".o_data_row")
    await expect(rows).to_have_count(2)
    await expect(page.locator(".o_list_record_selector")).to_have_count(0)
    await expect(page.get_by_role("button", name=re.compile("seleccionados"))).to_have_count(0)
    calls = []
    page.on("request", lambda r: calls.append(r.post_data_json["params"]["args"])
            if r.url.endswith("/action_save_approvals") else None)
    box = lambda name: page.get_by_role("checkbox", name="Aprobar " + name + " Demo", exact=True)
    status = lambda name: page.get_by_role("button", name="Revocar aprobación de " + name + " Demo", exact=True)
    save = page.get_by_role("button", name="Guardar", exact=True)
    totals = page.get_by_label("Totales del período")

    async def persist():
        async with page.expect_response(lambda r: r.url.endswith("/action_save_approvals")) as response:
            await save.click()
        assert not (await (await response.value).json()).get("error")
        await expect(save).to_be_disabled()
        await expect(page.get_by_text("Por aprobar", exact=True)).to_have_count(0)
        await expect(totals).not_to_contain_text("Actualizando")

    async def revoke(name):
        before = snapshot(database)
        other = "José Demo" if name == "Ana" else "Ana Demo"
        await expect(box(name)).to_be_checked()
        await expect(box(name)).to_be_disabled()
        async with page.expect_response(lambda r: r.url.endswith("/action_save_approvals")) as response:
            await status(name).click()
        assert not (await (await response.value).json()).get("error")
        await expect(status(name)).to_have_count(0)
        await expect(box(name)).not_to_be_checked()
        await expect(box(name)).to_be_enabled()
        await expect(totals).not_to_contain_text("Actualizando")
        after = snapshot(database)
        assert after[other] == before[other], "Another employee changed"
        assert after[name + " Demo"][4] is None and after[name + " Demo"][7] == 0
        assert calls[-1][0] == [before[name + " Demo"][0]] and calls[-1][2] == calls[-1][0]
        assert after[name + " Demo"][6][-1]["action"] == "Aprobación revocada"

    for name in ("José", "Ana"):
        if await box(name).is_checked():
            await revoke(name)
    for mode in ("Día",):
        await page.get_by_role("button", name=mode, exact=True).click()
        await expect(rows).to_have_count(2)
        before = snapshot(database)
        await box("Ana").check()
        await expect(page.get_by_text("Por aprobar", exact=True)).to_have_count(1)
        assert snapshot(database) == before
        await expect(totals).to_contain_text("Gs. 0")
        await page.get_by_role("button", name="Descartar (1)").click()
        await expect(box("Ana")).not_to_be_checked()
        assert snapshot(database) == before
        await box("Ana").check()
        await persist()
        await expect(box("Ana")).to_be_disabled()
        assert snapshot(database)["José Demo"] == before["José Demo"]
        # Revoking Ana cannot save or discard José's pending approval.
        await box("José").check()
        await revoke("Ana")
        await expect(box("José")).to_be_checked()
        await expect(page.get_by_role("button", name="Descartar (1)")).to_be_visible()
        assert snapshot(database)["José Demo"][4] is None
        await persist()
        await expect(box("José")).to_be_disabled()
        await box("Ana").check()
        await persist()
        await expect(box("Ana")).to_be_disabled()
        await revoke("José")
        await revoke("Ana")
        await expect(totals).to_contain_text("Gs. 0")
        print("PASS", mode, "approve/lock/status revoke/reapprove; isolation; history", flush=True)
    await page.get_by_role("button", name=re.compile("^Todos")).click()
    await page.get_by_role("menuitem", name="Ana Demo", exact=True).click()
    await expect(rows).to_have_count(1)
    await box("Ana").check()
    await persist()
    await revoke("Ana")
    await box("Ana").check()
    await persist()
    await page.reload()
    await expect(box("Ana")).to_be_checked()
    await expect(box("Ana")).to_be_disabled()
    await expect(status("Ana")).to_be_enabled()
    before = snapshot(database)
    await page.context.set_offline(True)
    async with page.expect_event("requestfailed", predicate=lambda r: r.url.endswith("/action_save_approvals")):
        await status("Ana").click()
    await expect(box("Ana")).to_be_checked()
    await expect(box("Ana")).to_be_disabled()
    assert snapshot(database) == before
    await page.context.set_offline(False)
    await page.reload()
    await expect(status("Ana")).to_be_enabled()
    await expect(box("Ana")).to_be_disabled()
    await page.screenshot(path=str(evidence / "rrhh-revocar-desde-estado.png"))
    print("PASS filter, reload, failed connection retains approval", flush=True)
    (evidence / "rrhh-estado-regresion.json").write_text(json.dumps(calls, ensure_ascii=False, indent=2), encoding="utf-8")

async def main(args):
    async with async_playwright() as p:
        browser = await p.firefox.launch()
        page = await browser.new_page(viewport={"width":1440,"height":900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(args.host + "/entrar", timeout=90000)
        await verify(page, args.database, Path(__file__).resolve().parents[1] / "evidence")
        for employee, state in (("ana", "Aprobada"), ("jose", "Completa")):
            portal = await browser.new_page()
            await portal.goto(args.host.replace("rrhh.", employee + ".") + "/entrar", timeout=90000)
            await expect(portal.get_by_text(state, exact=True)).to_be_visible()
            if employee == "jose":
                await expect(portal.get_by_text("Gs. 0", exact=True)).to_be_visible()
            await portal.close()
        print("PASS employee portals reflect approval and revoked amount", flush=True)
        assert not errors, errors
        await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://rrhh.r8160.localhost:8163")
    parser.add_argument("--database", default="niupack_overtime_audit")
    asyncio.run(main(parser.parse_args()))
