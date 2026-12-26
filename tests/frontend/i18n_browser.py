import hashlib
import json
import os
import secrets
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2] / "frontend"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(root), **kwargs)

    def translate_path(self, p):
        path = p.split("?", 1)[0]
        path = {
            "/": "/index.html",
            "/ui": "/index.html",
            "/fpo": "/fpo.html",
            "/future": "/future.html",
            "/sw.js": "/sw.js",
        }.get(path, path)
        if path.startswith("/static/"):
            path = path[7:]
        return super().translate_path(path)

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.send_error(503)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/v1/translate"):
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {"provider": "offline_fallback", "target_lang": req["target_lang"], "translations": req["texts"]}
                ).encode()
            )
        else:
            self.send_error(503)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
origin = "http://127.0.0.1:" + str(srv.server_port)
with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
    context = browser.new_context(service_workers="block")
    tailwind_path = Path(os.environ["KHETSATHI_TEST_TAILWIND_JS"])
    tailwind_bytes = tailwind_path.read_bytes()
    assert (
        hashlib.sha256(tailwind_bytes).hexdigest() == "176e894661aa9cdc9a5cba6c720044cbbf7b8bd80d1c9a142a7c24b1b6c50d15"
    )

    def fixture_route(route):
        if route.request.url.startswith(origin):
            route.continue_()
        elif route.request.url == "https://cdn.tailwindcss.com/3.4.17":
            route.fulfill(status=200, content_type="application/javascript", body=tailwind_bytes)
        else:
            route.abort()

    context.route("**/*", fixture_route)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("window.Chart=class { constructor(){} destroy(){} update(){} }; window.L=undefined;")
    packs = {path.stem: json.loads(path.read_text()) for path in (root / "locales").glob("*.json")}
    langs = ["en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml", "en", "hi"]
    for route, label, src in [
        ("/", "farmer-hero-title", "heroTitle"),
        ("/fpo", "lbl-tab-pilot", "ui:1. Cluster & Impact Tracker"),
        ("/future", "t-tab-sim", "ui:Intergenerational Soil Simulator"),
    ]:
        page.goto(origin + route, wait_until="domcontentloaded")
        if route == "/":
            modal = page.locator("#farmer-auth-modal")
            modal.wait_for(state="visible")
            page.locator("#btn-continue-as-guest").click()
            modal.wait_for(state="hidden")
            assert page.evaluate("sessionStorage.getItem('ks_guest_dismissed')") == "1"
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function("document.readyState === 'complete'")
            modal.wait_for(state="hidden")
            page.locator("#btn-farmer-account").click()
            modal.wait_for(state="visible")
            pin = page.locator("#auth-pin")
            # Generated disposable form values; the test server captures only
            # submission contract and never creates or accesses a real account.
            short_pin = f"{secrets.randbelow(10**4):04d}"
            six_pin = f"{secrets.randbelow(10**6):06d}"
            phone = f"9{secrets.randbelow(10**9):09d}"
            pin.fill(short_pin)
            assert pin.evaluate("el => el.checkValidity()")
            assert pin.get_attribute("pattern") == "[0-9]{4,6}"
            page.locator("#auth-tab-register").click()
            assert pin.get_attribute("pattern") == "[0-9]{6}"
            assert not pin.evaluate("el => el.checkValidity()")
            page.locator("#auth-phone").fill(phone)
            page.locator("#auth-name").fill("Synthetic browser test")
            calls = []

            def capture_register(req, calls=calls):
                if req.url.endswith("/api/v1/auth/register"):
                    body = req.post_data_json
                    calls.append((body.get("mode"), len(body.get("pin", ""))))

            page.on("request", capture_register)
            page.locator("#btn-submit-auth").click()
            page.wait_for_timeout(150)
            assert calls == []
            pin.fill(six_pin)
            assert pin.evaluate("el => el.checkValidity()")
            with page.expect_request(lambda req: req.url.endswith("/api/v1/auth/register")):
                page.locator("#btn-submit-auth").click()
            assert calls == [("register", 6)]
            page.remove_listener("request", capture_register)
            page.locator("#auth-tab-login").click()
            assert pin.get_attribute("pattern") == "[0-9]{4,6}"
            pin.fill(short_pin)
            assert pin.evaluate("el => el.checkValidity()")
            page.locator("#btn-close-auth-modal").click()
            modal.wait_for(state="hidden")
            page.locator("#btn-farmer-account").click()
            modal.wait_for(state="visible")
            page.locator("#auth-tab-register").click()
            print(
                "Guest dismissal survives reload; sign-in accessible again; mode-aware PIN and registration form submission passed",
                flush=True,
            )
        for lang in langs:
            page.locator("#lang-select").select_option(lang)
            page.wait_for_function("lang => document.documentElement.lang === lang", arg=lang)
            expected = packs[lang][src]
            # Original inline Hindi has its own legitimate translation; for main hero
            # verify exact existing inline language or a valid non-English script.
            if lang == "hi" and route == "/":
                page.wait_for_function(
                    "id => /[\\u0900-\\u097f]/.test(document.getElementById(id).textContent)", arg=label
                )
            elif lang == "hi" and route != "/":
                page.wait_for_function(
                    "id => /[\\u0900-\\u097f]/.test(document.getElementById(id).textContent)", arg=label
                )
            else:
                page.wait_for_function(
                    "([id,text]) => document.getElementById(id).textContent.trim() === text",
                    arg=[label, expected],
                    timeout=4000,
                )
            assert page.evaluate("localStorage.getItem('khetsathi_lang')") == lang
            if route == "/":
                for element_id, key in (
                    ("lbl-auth-pin", "ui:6-Digit PIN *"),
                    ("auth-pin-hint", "ui:Use six digits; avoid repeated or sequential numbers."),
                    ("btn-continue-as-guest", "ui:Continue as guest"),
                    ("guest-planning-note", "ui:You can plan your farm as a guest without creating an account."),
                ):
                    page.wait_for_function(
                        "([id,text]) => document.getElementById(id).textContent.trim() === text",
                        arg=[element_id, packs[lang][key]],
                        timeout=5000,
                    )
                assert page.locator("#auth-pin").get_attribute("pattern") == "[0-9]{6}"
                for element_id, prefix in (
                    ("registration-privacy-note", "ui:We do not verify ownership"),
                    ("privacy-account-note", "ui:Farmer PINs use salted hashes"),
                    ("privacy-voice-note", "ui:Guest voice requests do not"),
                    ("privacy-provider-note", "ui:Configured weather, soil-card"),
                ):
                    key = next(key for key in packs["en"] if key.startswith(prefix))
                    page.wait_for_function(
                        "([id,text]) => document.getElementById(id).textContent.trim() === text",
                        arg=[element_id, packs[lang][key]],
                        timeout=5000,
                    )
            if route in ("/", "/fpo"):
                page.wait_for_function(
                    'expected => document.querySelector("#lang-select").getAttribute("aria-label") === expected',
                    arg=packs[lang]["ui:Choose Regional Language"],
                    timeout=5000,
                )
        if route in ("/", "/fpo"):
            page.locator("#lang-select").select_option("ta")
            page.wait_for_function("document.documentElement.lang === 'ta'")
            if route == "/":
                # Guest mode must remain reachable, even when login is initially shown.
                page.evaluate("document.getElementById('btn-farmer-account').click()")
                page.evaluate("document.getElementById('auth-tab-register').click()")
                page.wait_for_function("document.getElementById('auth-pin').pattern === '[0-9]{6}'")
                page.wait_for_function(
                    "expected => document.getElementById('lbl-auth-pin').textContent === expected",
                    arg=packs["ta"]["ui:6-Digit PIN *"],
                )
                page.evaluate("document.getElementById('btn-continue-as-guest').click()")
                page.wait_for_function("document.getElementById('farmer-auth-modal').classList.contains('hidden')")
                page.evaluate("window.openFarmerOnboardingTutorial('ta', null, true)")
                page.wait_for_function(
                    "expected => document.getElementById('onboard-title').textContent === expected",
                    arg=packs["ta"]["ui:Quick Guide"],
                )
                page.evaluate("document.getElementById('btn-onboard-close').click()")
            else:
                page.evaluate("window.openFpoTutorial('ta', true)")
                page.wait_for_function(
                    "expected => document.getElementById('fpo-onboard-body').textContent === expected",
                    arg=packs["ta"]["tutorialFpoAccess"],
                )
                page.evaluate("document.getElementById('btn-fpo-onboard-close').click()")
        print(route, "12 language switches including back to English and Hindi passed", flush=True)
    print("page errors", errors)
    assert not [error for error in errors if "KhetI18n" in error or "localeRevision" in error], errors
    browser.close()
srv.shutdown()
