"""Real Chromium fixture: indexable farmer guides work without page JavaScript."""

from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from app.api import app
from app.public_guides import PUBLIC_GUIDE_PATHS, PUBLIC_ORIGIN

ARTIFACTS = Path("guide-artifacts")


def main():
    ARTIFACTS.mkdir(exist_ok=True)
    client = TestClient(app)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        unexpected = []
        try:
            for width in (390, 1440):
                context = browser.new_context(viewport={"width": width, "height": 900}, java_script_enabled=False)
                unexpected.clear()

                def serve_public_fixture(route):
                    request = route.request
                    if not request.url.startswith(PUBLIC_ORIGIN + "/"):
                        unexpected.append(request.url)
                        route.abort()
                        return
                    path = request.url.removeprefix(PUBLIC_ORIGIN)
                    response = client.get(path)
                    route.fulfill(
                        status=response.status_code,
                        body=response.content,
                        content_type=response.headers.get("content-type", "application/octet-stream"),
                    )

                context.route("**/*", serve_public_fixture)
                page = context.new_page()
                for path in PUBLIC_GUIDE_PATHS:
                    page.goto(PUBLIC_ORIGIN + path, wait_until="networkidle")
                    assert page.get_by_role("heading", level=1).count() == 1
                    assert page.get_by_role("heading", level=1).is_visible()
                    assert page.locator("html").get_attribute("lang") == ("hi" if path.startswith("/hi/") else "en")
                    assert page.locator('link[rel="canonical"]').get_attribute("href") == PUBLIC_ORIGIN + path
                    cta = page.locator(".cta")
                    assert cta.is_visible()
                    assert cta.bounding_box()["height"] >= 44
                    assert page.locator(".sources a").count() >= 2
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, path)
                    assert not unexpected, unexpected
                    page.screenshot(path=ARTIFACTS / f"{width}-{path.strip('/').replace('/', '-')}.png", full_page=True)
                    # Confirm the visible language-switch link actually leads to its alternate.
                    other_lang = "en" if path.startswith("/hi/") else "hi"
                    other = path.removeprefix("/hi") if other_lang == "en" else "/hi" + path
                    page.locator(f'header a[hreflang="{other_lang}"]').click()
                    assert page.url == PUBLIC_ORIGIN + other
                context.close()
            print("Four guide pages verified with JavaScript disabled; no horizontal overflow or external requests.")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
