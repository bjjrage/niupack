"""Read-only portal checks: responsive layout, dropdown geometry, filters, details."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from browser_flow_audit import snapshot

expect.set_options(timeout=90000)
folder = Path(__file__).resolve().parents[1] / "evidence"
before = snapshot("niupack_overtime_guardar")
checks = []
with sync_playwright() as p:
    browser = p.firefox.launch()
    page = browser.new_page(viewport={"width":1440,"height":900})
    page.set_default_timeout(90000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://ana.r8140.localhost:8143/entrar", timeout=90000)
    root = page.locator(".o_niupack_overtime")
    expect(root).to_be_visible()
    expect(root.locator(".ot-metric")).to_have_count(3)
    initial_metrics = root.locator(".ot-metric-value").all_text_contents()
    initial_rows = root.locator("details").count()
    assert initial_rows > 0
    month_value = page.locator("input[name=month_number]").input_value()
    year_value = page.locator("input[name=year]").input_value()
    for width,height,label in [(1440,900,"escritorio"),(390,844,"movil"),(320,740,"movil-320")]:
        page.set_viewport_size({"width":width,"height":height})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), label
        page.screenshot(path=str(folder / f"portal-despues-{label}.png"))
        for title in ("Elegir mes","Elegir año"):
            button = page.get_by_role("button",name=title,exact=True)
            button.click()
            menu = root.locator(".dropdown-menu.show")
            expect(menu).to_be_visible()
            a,b = button.bounding_box(),menu.bounding_box()
            assert abs(a["width"]-b["width"]) <= 1, (label,title,a,b)
            assert abs(a["x"]-b["x"]) <= 1, (label,title,a,b)
            assert abs(a["y"]+a["height"]-b["y"]) <= 1, (label,title,a,b)
            styles = [element.evaluate("el => {const s=getComputedStyle(el); return {border:s.borderLeftColor, radius:s.borderTopLeftRadius, font:s.fontSize}}") for element in (button,menu)]
            assert styles[0]["border"] == styles[1]["border"]
            assert styles[0]["font"] == styles[1]["font"]
            assert b["x"]+b["width"] <= width
            if title == "Elegir mes":
                page.screenshot(path=str(folder / f"portal-selector-{label}.png"))
            page.keyboard.press("Escape")
            expect(menu).to_have_count(0)
            checks.append({"viewport":width,"control":title,"button":a,"menu":b})
        summary = root.locator("details summary").first
        summary.focus()
        summary.press("Enter")
        expect(root.locator("details[open]")).to_have_count(1)
        expect(root.locator("details[open] .ot-detail")).to_be_visible()
        summary.press("Enter")
        expect(root.locator("details[open]")).to_have_count(0)
        assert initial_metrics == root.locator(".ot-metric-value").all_text_contents()
    # Select via dropdown; changes are applied only by Ver.
    page.get_by_role("button",name="Elegir mes",exact=True).click()
    root.locator('[data-period-value="01"]').click()
    assert initial_metrics == root.locator(".ot-metric-value").all_text_contents()
    page.get_by_role("button",name="Ver",exact=True).click()
    expect(page.get_by_text("Sin marcaciones este mes",exact=True)).to_be_visible()
    expect(root.locator(".ot-metric-value")).to_have_text(["0:00:00","0:00:00","Gs. 0"])
    page.get_by_role("button",name="Elegir año",exact=True).click()
    root.locator(f'[data-period-value="{int(year_value)+1}"]').click()
    page.get_by_role("button",name="Ver",exact=True).click()
    assert "year=" + str(int(year_value)+1) in page.url
    page.get_by_role("button",name="Elegir año",exact=True).click()
    root.locator(f'[data-period-value="{year_value}"]').click()
    page.get_by_role("button",name="Elegir mes",exact=True).click()
    root.locator(f'[data-period-value="{month_value}"]').click()
    page.get_by_role("button",name="Ver",exact=True).click()
    expect(root.locator("details")).to_have_count(initial_rows)
    expect(root.locator(".ot-metric-value")).to_have_text(initial_metrics)
    correction = root.get_by_role("link",name="Solicitar corrección").first
    if correction.count():
        root.locator("details summary").first.click()
        correction.click()
        expect(page.get_by_role("heading",name="Solicitar corrección",exact=True)).to_be_visible()
    assert snapshot("niupack_overtime_guardar") == before
    assert not errors, errors
    (folder / "portal-ui-verificada.json").write_text(json.dumps(checks,indent=2),encoding="utf-8")
    print("PASS desktop/390/320, dropdown geometry, Escape, keyboard details, month/year, correction link, data unchanged",flush=True)
    browser.close()
