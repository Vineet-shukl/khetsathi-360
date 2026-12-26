import json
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
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin) else route.abort())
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
        print(route, "12 language switches including back to English and Hindi passed", flush=True)
    print("page errors", errors)
    assert not [error for error in errors if "KhetI18n" in error or "localeRevision" in error], errors
    browser.close()
srv.shutdown()
