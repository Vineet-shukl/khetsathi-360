"""Actual Chromium integration with only synthetic local route fixtures."""

import hashlib
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2] / "frontend"
assets = Path(os.environ["KHETSATHI_DESIGN_FIXTURES"])
specs = {
    "https://cdn.tailwindcss.com/3.4.17": (
        "tailwind.js",
        "176e894661aa9cdc9a5cba6c720044cbbf7b8bd80d1c9a142a7c24b1b6c50d15",
    ),
    "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js": (
        "chart.js",
        "d2af8974e95271638772e9e9524db5b9a6f58d6ec2d5d781400447b4a31c681e",
    ),
    "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js": (
        "leaflet.js",
        "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a",
    ),
    "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css": (
        "leaflet.css",
        "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6",
    ),
}
fixtures = {}
for url, (name, digest) in specs.items():
    data = (assets / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == digest
    fixtures[url] = (name, data)


def run(width):
    payloads = []
    errors = []

    def route_handler(route):
        url = route.request.url
        if url in fixtures:
            name, data = fixtures[url]
            return route.fulfill(status=200, body=data, content_type=mimetypes.guess_type(name)[0])
        parsed = urlparse(url)
        if parsed.hostname != "ks-area.test":
            return route.abort()
        path = parsed.path
        if path == "/api/v1/liveness":
            return route.fulfill(status=200, json={"status": "ok"})
        if path == "/api/v1/advisory":
            payloads.append(route.request.post_data_json)
            return route.fulfill(status=503, json={"detail": "Synthetic offline calculation"})
        if path.startswith("/api/"):
            return route.fulfill(status=503, json={"detail": "Synthetic fixture"})
        file = root / (
            "index.html"
            if path in {"/", "/ui"}
            else "future.html"
            if path == "/future"
            else path.removeprefix("/static/")
        )
        if file.is_file() and root in file.resolve().parents:
            return route.fulfill(status=200, body=file.read_bytes(), content_type=mimetypes.guess_type(file.name)[0])
        return route.fulfill(status=404, body="Not found")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=os.environ.get("CHROMIUM_BIN"), args=["--no-sandbox"]
        )
        context = browser.new_context(viewport={"width": width, "height": 850}, service_workers="block")
        context.route("**/*", route_handler)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://ks-area.test/", wait_until="domcontentloaded")
        page.wait_for_function("typeof runAdvisoryEngine === 'function' && window.KhetLandArea")
        if page.locator("#farmer-auth-modal").is_visible():
            page.locator("#btn-continue-as-guest").click()
        page.locator("#lang-select").select_option("en")
        page.wait_for_function("document.documentElement.lang === 'en'")
        page.wait_for_timeout(500)

        val = page.locator("#plot-area-val")
        unit = page.locator("#plot-area-unit")
        err = page.locator("#land-area-error")

        def invalid(value, selected="ha"):
            unit.select_option(selected)
            val.fill(value)
            page.wait_for_function("document.querySelector('#area-input').value === ''")
            assert err.is_visible(), (selected, value)
            assert page.locator("#conventional-dashboard-panel").is_hidden()
            before = len(payloads)
            page.evaluate("runAdvisoryEngine()")
            page.wait_for_timeout(120)
            assert len(payloads) == before
            ctx = page.evaluate("window.KhetSathiVaaniHost.getContext()")
            assert ctx["area_ha"] is None and ctx["area_confirmation_required"]

        for v in ("", "0", "-1", "0.062", "101"):
            invalid(v)
        val.fill("0.101")
        page.wait_for_function("document.querySelector('#area-input').value === '0.101'")
        page.wait_for_function(
            "!document.querySelector('#conventional-dashboard-panel').hasAttribute('data-area-blocked')"
        )
        assert not err.is_visible()
        assert any(p["area_ha"] == 0.101 for p in payloads)
        for u in ("bigha_kuccha", "bigha_pucca"):
            invalid("2", u)
            page.locator("#plot-area-local-ha").fill("0.32")
            page.wait_for_function("document.querySelector('#area-input').value === '0.32'")
            assert not err.is_visible()
            page.wait_for_timeout(150)
            assert any(p["area_ha"] == 0.32 for p in payloads)
            val.fill("3")
            page.wait_for_function("document.querySelector('#area-input').value === ''")
            assert page.locator("#plot-area-local-ha").input_value() == ""
        unit.select_option("acre")
        assert val.input_value() == ""
        val.fill("1.25")
        page.wait_for_function("document.querySelector('#area-input').value === '0.5058575'")
        assert page.evaluate("window.KhetSathiVaaniHost.getContext().area_ha") == 0.5058575
        page.evaluate("window.KhetSathiVaaniHost.applyActions([{action:'set_area',payload:{area_ha:0.101}}])")
        page.wait_for_function("document.querySelector('#area-input').value === '0.101'")
        assert unit.input_value() == "ha"
        page.locator("#lang-select").select_option("hi")
        page.wait_for_function("document.documentElement.lang === 'hi'")
        invalid("0")
        assert "हेक्टेयर" in err.inner_text()
        # Verify the separate organic recipe page uses the same policy.
        page.goto("http://ks-area.test/future", wait_until="domcontentloaded")
        page.wait_for_function("typeof recalculateRecipes === 'function' && window.KhetLandArea")
        page.evaluate("""() => {
            document.querySelector('#recipe-area-unit').value='bigha';
            document.querySelector('#recipe-area-input').value='2';
            recalculateRecipes();
        }""")
        assert page.locator("#recipe-area-error").evaluate("(e)=>!e.hidden")
        assert page.locator("#recipe-area-results").get_attribute("data-area-blocked") is not None
        page.evaluate("""() => {document.querySelector('#recipe-local-ha').value='0.32'; recalculateRecipes();}""")
        assert page.locator("#recipe-area-error").evaluate("(e)=>e.hidden")
        assert page.evaluate("window.KhetSathiVaaniHost.getContext().area_ha") == 0.32
        assert not errors, errors
        print(
            f"Chromium {width}px: invalid inputs, local confirmation, exact POST, voice update, Hindi issue text and organic calculator verified",
            flush=True,
        )
        browser.close()


if __name__ == "__main__":
    for width in (390, 1440):
        run(width)
