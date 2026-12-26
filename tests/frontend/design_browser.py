"""Responsive, synthetic-only visual and interaction comparison against live-release source.

CI fetches pinned existing public CDN assets to local files; the browser is
isolated from all external hosts. No live DB, account, email, map tiles or
actual weather provider is used. Screenshots and measurements are CI artifacts.
"""

import hashlib
import json
import mimetypes
import os
import re
import subprocess
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from app.api import app
from app.mandi_service import get_benchmark_mandi_prices
from app.weather_service import _build_seasonal_offline_fallback

BASELINE = "10796427966152dd9e9ecc9e56a6a1953d26634f"
REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "frontend"
ASSET_SPECS = {
    "https://cdn.tailwindcss.com/3.4.17": (
        "tailwind.js",
        "176e894661aa9cdc9a5cba6c720044cbbf7b8bd80d1c9a142a7c24b1b6c50d15",
        "application/javascript",
    ),
    "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js": (
        "chart.js",
        "d2af8974e95271638772e9e9524db5b9a6f58d6ec2d5d781400447b4a31c681e",
        "application/javascript",
    ),
    "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js": (
        "leaflet.js",
        "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a",
        "application/javascript",
    ),
    "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css": (
        "leaflet.css",
        "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6",
        "text/css",
    ),
}
ROUTES = {"/": "index.html", "/ui": "index.html", "/future": "future.html", "/organic": "future.html"}
assert not os.getenv("DATABASE_URL"), "Never run against a live database."
os.environ["KHETSATHI_DEPLOYMENT_MODE"] = "production"
os.environ["KHETSATHI_EMAIL_VERIFICATION_ENABLED"] = "false"
client = TestClient(app)


def baseline_file(path):
    return subprocess.check_output(["git", "show", f"{BASELINE}:{path}"], cwd=REPO, stderr=subprocess.DEVNULL)


old_api = baseline_file("app/api.py").decode()
old_fpo = re.search(
    r'"""(<!doctype html>\s*<html lang="en">.*?FPO operations temporarily unavailable.*?</html>)"""', old_api, re.S
)
assert old_fpo, "Baseline restriction markup missing"
NEW_FPO = client.get("/fpo")
assert NEW_FPO.status_code == 200 and NEW_FPO.headers["cache-control"] == "no-store"
assert "FPO operations temporarily unavailable" in NEW_FPO.text
assert client.get("/api/v1/fpo/records").status_code == 503
assert "https://khetsathi.app/sitemap.xml" in client.get("/robots.txt").text
assert "https://khetsathi.app/" in client.get("/sitemap.xml").text


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, baseline=False, **kwargs):
        self.baseline = baseline
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, *args):
        pass

    def send_body(self, body, content_type="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def translate_path(self, path):
        path = path.split("?", 1)[0]
        if path in ROUTES:
            path = "/" + ROUTES[path]
        elif path.startswith("/static/"):
            path = path[7:]
        return super().translate_path(path)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        args = parse_qs(parsed.query)
        if path == "/fpo":
            html = old_fpo.group(1).encode() if self.baseline else NEW_FPO.content
            self.send_body(html, "text/html; charset=utf-8")
        elif path == "/api/v1/liveness":
            self.send_body({"status": "ok"})
        elif path == "/api/v1/auth/email/status":
            # Synthetic enabled-only visibility test. No registration/mail operation.
            self.send_body({"enabled": True, "required": True})
        elif path == "/api/v1/weather":
            lang = args.get("lang", ["en"])[0]
            model = _build_seasonal_offline_fallback(25.59, 83.58, lang, "Synthetic fixture")
            self.send_body(model.model_dump(mode="json"))
        elif path == "/api/v1/fpo/mandi-prices":
            model = get_benchmark_mandi_prices(args.get("crop", ["wheat"])[0], "Synthetic fixture")
            if args.get("crop", ["wheat"])[0] == "gram":
                # A synthetic future provider without a comparison reference.
                # All current six API crops have a positive MSP or FRP.
                model = model.model_copy(update={"cacp_msp_inr_per_q": 0})
            self.send_body(model.model_dump(mode="json"))
        elif path.startswith("/api/"):
            self.send_body({"detail": "Synthetic offline fixture"}, status=503)
        elif self.baseline and (path in ROUTES or path.startswith("/static/")):
            rel = "frontend/" + (ROUTES[path] if path in ROUTES else path[8:])
            try:
                body = baseline_file(rel)
            except subprocess.CalledProcessError:
                self.send_error(404)
                return
            typ = mimetypes.guess_type(rel)[0] or "application/octet-stream"
            self.send_body(body, typ)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/api/v1/feedback":
            # Entirely synthetic browser fixture, never the live endpoint.
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            assert req["name"] == "Kisan User" and req["contact"] == ""
            assert req["message"] == "Synthetic design fixture feedback."
            attempt = getattr(self.server, "feedback_attempts", 0) + 1
            self.server.feedback_attempts = attempt
            time.sleep(0.6)
            if attempt % 2:
                self.send_body({"detail": "Synthetic offline fixture"}, status=503)
            else:
                self.send_body({"status": "ok"})
        elif self.path.startswith("/api/v1/translate"):
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n))
            self.send_body(
                {"provider": "offline_fallback", "target_lang": req["target_lang"], "translations": req["texts"]}
            )
        else:
            self.send_body({"detail": "Synthetic offline fixture"}, status=503)


def server(baseline):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, baseline=baseline))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def browser_metrics(page):
    return page.evaluate(
        """() => {
          const width = document.documentElement.clientWidth;
          const resources = performance.getEntriesByType('resource');
          const first = performance.getEntriesByName('first-contentful-paint')[0];
          const hero = document.getElementById('farmer-hero-title');
          return {
            viewport: width, documentWidth: document.documentElement.scrollWidth,
            htmlBytes: performance.getEntriesByType('navigation')[0]?.decodedBodySize || 0,
            assetBytes: resources.reduce((sum,r) => sum + (r.decodedBodySize || 0),0),
            firstContentfulPaintMs: first?.startTime || null,
            heroFontPx: hero ? parseFloat(getComputedStyle(hero).fontSize) : null,
            heroTop: hero ? Math.round(hero.getBoundingClientRect().top) : null,
            layoutHeight: document.documentElement.scrollHeight
          };
        }"""
    )


def screenshot(page, target, name):
    page.screenshot(path=str(target / f"{name}.png"), animations="disabled", caret="hide")


LAYOUT_FAILURES = []


def check_overflow(page):
    metrics = browser_metrics(page)
    if metrics["documentWidth"] > metrics["viewport"] + 2:
        offenders = page.evaluate(
            """() => [...document.querySelectorAll("*")].map(e => ({tag:e.tagName,id:e.id,cls:typeof e.className==='string'?e.className.slice(0,100):'',right:Math.round(e.getBoundingClientRect().right),left:Math.round(e.getBoundingClientRect().left)})).filter(e => e.right > innerWidth + 2 && e.left >= 0).sort((a,b) => b.right-a.right).slice(0,12)"""
        )
        LAYOUT_FAILURES.append(
            {
                "path": urlparse(page.url).path,
                "lang": page.locator("html").get_attribute("lang"),
                "metrics": metrics,
                "offenders": offenders,
            }
        )
    return metrics


def page_for(browser, origin, viewport, fixtures):
    context = browser.new_context(viewport=viewport, service_workers="block", device_scale_factor=1)

    def route_request(route):
        url = route.request.url
        if url.startswith(origin):
            route.continue_()
        elif url in fixtures:
            body, typ = fixtures[url]
            route.fulfill(status=200, content_type=typ, body=body)
        else:
            route.abort()

    context.route("**/*", route_request)
    return context, context.new_page()


def dismiss_guest(page):
    page.wait_for_function("document.getElementById('farmer-auth-modal') !== null")
    modal = page.locator("#farmer-auth-modal")
    if modal.is_visible():
        page.locator("#btn-continue-as-guest").click()
        modal.wait_for(state="hidden")


def main():
    assets = Path(os.environ["KHETSATHI_DESIGN_FIXTURES"])
    target = Path(os.environ.get("KHETSATHI_DESIGN_ARTIFACTS", "design-artifacts"))
    target.mkdir(parents=True, exist_ok=True)
    fixtures = {}
    for url, (name, digest, content_type) in ASSET_SPECS.items():
        body = (assets / name).read_bytes()
        assert hashlib.sha256(body).hexdigest() == digest, f"Public fixture integrity mismatch: {name}"
        fixtures[url] = (body, content_type)
    old_srv, old_origin = server(True)
    new_srv, new_origin = server(False)
    all_metrics = {}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
            for variant, origin in (("before", old_origin), ("after", new_origin)):
                for width in (360, 390, 768, 1440):
                    viewport = {"width": width, "height": 850 if width < 768 else 1000}
                    context, page = page_for(browser, origin, viewport, fixtures)
                    js_errors = []
                    page.on("pageerror", lambda error, js_errors=js_errors: js_errors.append(str(error)))
                    page.goto(origin + "/", wait_until="domcontentloaded")
                    page.wait_for_function("getComputedStyle(document.body).display === 'flex'")
                    page.locator("#lang-select").select_option("en")
                    page.wait_for_function("document.documentElement.lang === 'en'")
                    dismiss_guest(page)
                    page.wait_for_function("document.getElementById('farmer-auth-modal').classList.contains('hidden')")
                    page.wait_for_timeout(500)
                    key = f"{variant}-farm-{width}"
                    all_metrics[key] = browser_metrics(page)
                    screenshot(page, target, key)
                    if variant == "after":
                        check_overflow(page)
                        primary = page.locator("#btn-hero-primary")
                        assert primary.is_visible()
                        assert page.locator("header #btn-scientific-mode").count() == 0
                        assert page.locator("#advanced-tools").count() == 1
                        assert page.locator("#btn-scientific-mode").is_hidden()
                        page.wait_for_function("document.querySelector('.ks-field-landscape-art').naturalWidth > 0")
                        assert page.locator("header .ks-brand-mark").is_visible()
                        assert page.locator(".ks-crop-art svg use").count() == 6
                        bounds = primary.bounding_box()
                        assert bounds and bounds["height"] >= 44 and bounds["width"] >= 44
                    if width in (390, 1440):
                        if variant == "after":
                            page.locator("#advanced-tools summary").click()
                            assert page.locator("#btn-scientific-mode").is_visible()
                            page.locator("#btn-scientific-mode").click()
                            assert page.locator("#scientific-console").is_visible()
                            assert page.locator("#btn-scientific-mode").get_attribute("aria-pressed") == "true"
                            screenshot(page, target, f"after-advanced-science-{width}")
                            page.locator("#btn-close-sci-console").click()
                            assert page.locator("#scientific-console").is_hidden()
                            assert page.locator("#btn-scientific-mode").get_attribute("aria-pressed") == "false"
                            page.locator("#advanced-tools summary").click()
                            assert page.locator("#btn-scientific-mode").is_hidden()
                            page.locator("#btn-feedback-result").click()
                            assert page.locator("#trust-feedback-panel").is_visible()
                            feedback_tab = page.locator("#trust-tab-feedback")
                            privacy_tab = page.locator("#trust-tab-privacy")
                            assert feedback_tab.get_attribute("aria-selected") == "true"
                            assert privacy_tab.get_attribute("aria-selected") == "false"
                            assert (
                                feedback_tab.evaluate("(el) => getComputedStyle(el).backgroundColor")
                                == "rgb(220, 242, 220)"
                            )
                            assert (
                                privacy_tab.evaluate("(el) => getComputedStyle(el).backgroundColor")
                                == "rgb(255, 254, 248)"
                            )
                            assert page.locator("#fb-name").get_attribute("required") is None
                            assert page.locator("#fb-contact").get_attribute("required") is None
                            screenshot(page, target, f"after-feedback-{width}")
                            page.locator("#fb-name").fill("   ")
                            page.locator("#fb-message").fill("Synthetic design fixture feedback.")
                            page.locator("#fb-submit").click()
                            page.wait_for_function("document.getElementById('fb-submit').disabled")
                            assert page.locator("#fb-status-box").get_attribute("data-state") == "pending"
                            page.wait_for_function("document.getElementById('fb-status-box').dataset.state === 'error'")
                            assert page.locator("#fb-message").input_value() == "Synthetic design fixture feedback."
                            assert page.locator("#fb-submit").is_enabled()
                            screenshot(page, target, f"after-feedback-retry-{width}")
                            page.locator("#fb-submit").click()
                            page.wait_for_function(
                                "document.getElementById('fb-status-box').dataset.state === 'success'"
                            )
                            assert page.locator("#fb-message").input_value() == ""
                            assert page.locator("#fb-submit").is_enabled()
                            page.locator("#btn-close-trust-modal").click()
                            assert page.locator("#launch-trust-modal").is_hidden()
                        page.locator("#step-1-container").scroll_into_view_if_needed()
                        screenshot(page, target, f"{variant}-field-{width}")
                        page.locator("#step-3-container").scroll_into_view_if_needed()
                        screenshot(page, target, f"{variant}-results-{width}")
                        # Exercise the actual public benchmark dashboard.
                        page.evaluate("document.getElementById('tab-module-2').click()")
                        page.wait_for_function(
                            "document.getElementById('mandi-best-crop-card').textContent.includes('₹')"
                        )
                        page.evaluate("window.scrollTo(0,0)")
                        page.wait_for_timeout(700)
                        screenshot(page, target, f"{variant}-mandi-{width}")
                        if variant == "after":
                            check_overflow(page)
                            assert page.locator("#fpoCompareChart").is_visible()
                            assert page.locator("#mandi-chart-frame").get_attribute("aria-busy") == "false"
                            assert "—" not in page.locator("#mandi-calc-modal-val").inner_text()
                        if variant == "after" and width == 390:
                            page.locator('[data-mandi-crop="gram"]').click()
                            page.wait_for_function(
                                "document.getElementById('mandi-best-crop-card').textContent.includes('₹')"
                            )
                            assert page.locator("#mandi-msp-gap-card").inner_text() == "—"
                            assert "₹" in page.locator("#mandi-calc-modal-val").inner_text()
                            assert page.locator("#mandi-calc-msp-val").inner_text() == "—"
                            assert page.locator("#fpoCompareChart").is_visible()
                            page.locator('[data-mandi-crop="wheat"]').click()
                            page.wait_for_function(
                                "document.getElementById('mandi-msp-gap-card').textContent.includes('₹')"
                            )
                        page.locator(
                            "#mandi-price-board"
                        ).scroll_into_view_if_needed() if variant == "after" else page.locator(
                            "#fpo-mandi-tbody"
                        ).scroll_into_view_if_needed()
                        screenshot(page, target, f"{variant}-mandi-table-{width}")
                    if width == 390:
                        page.evaluate("document.getElementById('tab-module-1').click()")
                        if variant == "after":
                            page.locator("#btn-hero-primary").click()
                        page.locator("#btn-toggle-map").click()
                        assert page.locator("#map-pointer-container").is_visible()
                        page.wait_for_selector("#farmland-map-canvas .leaflet-pane", state="attached")
                        screenshot(page, target, f"{variant}-map-390")
                        page.locator("#btn-map-close").click()
                        for lang in ("hi", "ta"):
                            page.locator("#lang-select").select_option(lang)
                            page.wait_for_function("lang => document.documentElement.lang === lang", arg=lang)
                            page.wait_for_timeout(350)
                            page.evaluate("window.scrollTo(0,0)")
                            if variant == "after":
                                check_overflow(page)
                            screenshot(page, target, f"{variant}-farm-390-{lang}")
                        if variant == "after":
                            page.evaluate("document.getElementById('tab-module-2').click()")
                            page.wait_for_function(
                                "document.getElementById('mandi-best-crop-card').textContent.includes('₹')"
                            )
                            page.wait_for_function(
                                "document.getElementById('fpo-price-source-badge').textContent.includes('குறிப்புக்கான')"
                            )
                            screenshot(page, target, "after-mandi-390-ta")
                            page.evaluate("document.getElementById('tab-module-1').click()")
                        page.locator("#btn-farmer-account").click()
                        assert page.locator("#farmer-auth-modal").is_visible()
                        page.locator("#auth-tab-register").click()
                        page.wait_for_selector("#email-register-section", state="visible")
                        assert page.locator("#auth-pin").get_attribute("pattern") == "[0-9]{6}"
                        if variant == "after":
                            check_overflow(page)
                            # Language-specific static/register notice is offline; no English fallback.
                            page.wait_for_function(
                                "document.getElementById('mascot-speech-pill').textContent !== 'Register new plot and soil records'"
                            )
                        screenshot(page, target, f"{variant}-register-390")
                        page.locator("#btn-continue-as-guest").click()
                        assert page.locator("#farmer-auth-modal").is_hidden()
                        page.locator("#btn-farmer-account").click()
                        page.locator("#auth-tab-login").click()
                        page.wait_for_selector("#btn-email-forgot", state="visible")
                        page.locator("#btn-email-forgot").click()
                        assert page.locator("#email-reset-form").is_visible()
                        if variant == "after":
                            check_overflow(page)
                        screenshot(page, target, f"{variant}-recovery-390")
                        page.locator("#btn-close-auth-modal").click()
                    assert not [
                        e for e in js_errors if "KhetI18n" in e or "localeRevision" in e or "ReferenceError" in e
                    ], js_errors
                    context.close()
                for width in (390, 1440):
                    viewport = {"width": width, "height": 900}
                    context, page = page_for(browser, origin, viewport, fixtures)
                    page.goto(origin + "/fpo", wait_until="domcontentloaded")
                    assert "FPO operations temporarily unavailable" in page.locator("main").inner_text()
                    if variant == "after":
                        check_overflow(page)
                        assert page.locator("main a[href='/']").is_visible()
                        assert page.locator("header .ks-brand-mark").is_visible()
                    screenshot(page, target, f"{variant}-restricted-fpo-{width}")
                    page.goto(origin + "/future", wait_until="domcontentloaded")
                    page.locator("#lang-select").select_option("en")
                    page.wait_for_function("document.documentElement.lang === 'en'")
                    page.wait_for_timeout(350)
                    if variant == "after":
                        check_overflow(page)
                        assert page.locator("header .ks-brand-mark").is_visible()
                    screenshot(page, target, f"{variant}-organic-{width}")
                    if variant == "after" and width == 390:
                        for name in ("recipes", "eco", "cert", "com", "sim"):
                            page.locator(f"#tab-{name}-btn").click()
                            check_overflow(page)
                            screenshot(page, target, f"after-organic-{name}-390")
                    context.close()
            browser.close()
    finally:
        old_srv.shutdown()
        new_srv.shutdown()
        (target / "metrics.json").write_text(json.dumps(all_metrics, indent=2))
        (target / "layout-failures.json").write_text(json.dumps(LAYOUT_FAILURES, indent=2))
    assert not LAYOUT_FAILURES, LAYOUT_FAILURES
    print(
        "Responsive design fixtures: 360/390/768/1440, Mandi, map, Hindi/Tamil, guest, registration/recovery, restricted FPO and organic tabs.",
        flush=True,
    )


if __name__ == "__main__":
    main()
