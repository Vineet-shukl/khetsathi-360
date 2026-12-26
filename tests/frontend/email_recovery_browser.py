"""Browser-only synthetic email flow. Never reaches any external site or provider."""

import hashlib
import os
import secrets
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2] / "frontend"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(root), **kwargs)

    def translate_path(self, p):
        path = p.split("?", 1)[0]
        if path == "/":
            path = "/index.html"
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
        # This deliberately contains no provider implementation. All email
        # endpoints are routed in Chromium below using synthetic state.
        self.send_error(503)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
origin = "http://127.0.0.1:" + str(srv.server_port)
phone = "9" + str(secrets.randbelow(10**9)).zfill(9)
email = "synthetic-" + secrets.token_hex(4) + "@example.test"
otp = str(secrets.randbelow(10**8)).zfill(8)
pin = str(secrets.randbelow(10**6)).zfill(6)
state = {"enabled": False, "challenge": None, "registration": None, "reset": None, "enroll": None}


def mock_email(route):
    path = urlparse(route.request.url).path
    body = route.request.post_data_json if route.request.method == "POST" else {}
    if path.endswith("/status"):
        route.fulfill(json={"enabled": state["enabled"], "required": state["enabled"]})
    elif path.endswith("/account"):
        route.fulfill(json={"verified": False})
    elif path.endswith("/challenge"):
        state["challenge"] = secrets.token_urlsafe(32)
        route.fulfill(json={"challenge_id": state["challenge"], "message": "Synthetic fixture"})
    elif path.endswith("/register"):
        state["registration"] = body
        route.fulfill(status=400, json={"detail": "Synthetic rejection"})
    elif path.endswith("/reset"):
        state["reset"] = body
        route.fulfill(json={"reset": True})
    elif path.endswith("/enroll/confirm"):
        state["enroll"] = body
        route.fulfill(json={"verified": True})
    else:
        route.fulfill(status=404)


try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(service_workers="block")
        tailwind_bytes = Path(os.environ["KHETSATHI_TEST_TAILWIND_JS"]).read_bytes()
        assert hashlib.sha256(tailwind_bytes).hexdigest() == (
            "176e894661aa9cdc9a5cba6c720044cbbf7b8bd80d1c9a142a7c24b1b6c50d15"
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
        page.route("**/api/v1/auth/email/**", mock_email)
        page.goto(origin, wait_until="domcontentloaded")
        page.wait_for_function("() => !!window.KhetEmailRecovery")
        # Disabled feature: older login/registration flow remains untouched.
        if page.locator("#farmer-auth-modal").evaluate("(el) => el.classList.contains('hidden')"):
            page.locator("#btn-farmer-account").click()
        page.locator("#auth-tab-register").click()
        assert page.locator("#email-register-section").evaluate("(el) => el.hidden")
        assert page.locator("#auth-email").is_disabled()
        # Fully configured feature: show accessible localized fields.
        state["enabled"] = True
        page.locator("#auth-tab-login").click()
        page.locator("#auth-tab-register").click()
        page.wait_for_function("() => !document.getElementById('email-register-section').hidden")
        for lang in ("hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml", "en"):
            page.locator("#auth-lang-select").select_option(lang)
            note = page.locator("#email-register-section [data-email-copy=note]").inner_text()
            assert note.strip() and (lang == "en" or any(ord(c) > 127 for c in note))
        page.locator("#auth-name").fill("Synthetic Preview")
        page.locator("#auth-phone").fill(phone)
        page.locator("#auth-pin").fill(pin)
        page.locator("#auth-email").fill(email)
        page.locator("#btn-email-register-code").click()
        page.wait_for_function("() => !document.getElementById('email-register-message').hidden")
        page.locator("#auth-email-code").fill(otp)
        page.locator("#btn-submit-auth").click()
        page.wait_for_function(
            "() => document.getElementById('email-register-message').dataset.emailCurrentMessage === 'failed'"
        )
        assert state["registration"]["email"] == email
        assert state["registration"]["code"] == otp
        assert state["registration"]["challenge_id"] == state["challenge"]
        # Switching mode clears the registration proof; reset uses an independent challenge.
        page.locator("#auth-tab-login").click()
        assert page.locator("#auth-email-code").input_value() == ""
        page.wait_for_function("() => !document.getElementById('btn-email-forgot').hidden")
        page.locator("#btn-email-forgot").click()
        assert not page.locator("#email-reset-form").evaluate("(el) => el.hidden")
        page.locator("#reset-phone").fill(phone)
        page.locator("#reset-email").fill(email)
        page.locator("#btn-email-reset-code").click()
        page.wait_for_function(
            "() => document.getElementById('email-reset-message').dataset.emailCurrentMessage === 'pending'"
        )
        page.locator("#reset-code").fill(otp)
        page.locator("#reset-new-pin").fill(pin)
        page.locator("#btn-email-reset-submit").click()
        page.wait_for_function(
            "() => document.getElementById('email-reset-message').dataset.emailCurrentMessage === 'done'"
        )
        assert state["reset"]["challenge_id"] == state["challenge"]
        assert page.locator("#reset-code").input_value() == ""
        assert page.locator("#reset-new-pin").input_value() == ""
        # No sensitive values retained in browser storage.
        stored = page.evaluate("() => JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
        assert email not in stored and otp not in stored and state["challenge"] not in stored
        assert not [error for error in errors if "KhetEmailRecovery" in error or "email-recovery" in error], errors
        print("Synthetic Chromium email-disabled, language, signup, and PIN-reset UI smoke passed.")
        browser.close()
finally:
    srv.shutdown()
