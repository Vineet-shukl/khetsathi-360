"""Canonical, fully static English/Hindi guide and sitemap regression."""

from html.parser import HTMLParser
from xml.etree import ElementTree

from fastapi.testclient import TestClient

from app.api import app
from app.public_guides import PUBLIC_GUIDE_PATHS, PUBLIC_ORIGIN, guide_path


class GuideMarkup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title_count = 0
        self.h1_count = 0
        self.canonical = []
        self.alternates = {}
        self.links = []
        self.scripts = []
        self.description = ""

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "html":
            self.lang = values.get("lang", "")
        elif tag == "title":
            self.title_count += 1
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "link":
            if values.get("rel") == "canonical":
                self.canonical.append(values["href"])
            elif values.get("rel") == "alternate":
                self.alternates[values["hreflang"]] = values["href"]
        elif tag == "a":
            self.links.append(values.get("href"))
        elif tag == "script":
            self.scripts.append(values.get("src"))
        elif tag == "meta" and values.get("name") == "description":
            self.description = values.get("content", "")


def test_public_guide_routes_are_static_localized_and_crawlable(monkeypatch):
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("KHETSATHI_ENABLE_LEGACY_FPO", "false")
    client = TestClient(app)
    home = GuideMarkup()
    home.feed(client.get("/").text)
    descriptions = set()

    for lang in ("en", "hi"):
        for slug in ("fertilizer-and-water", "mandi-price-estimates"):
            path = guide_path(lang, slug)
            response = client.get(path)
            assert response.status_code == 200
            assert client.head(path).status_code == 200
            assert response.headers["Content-Language"] == lang
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers.get("set-cookie") is None
            assert len(response.content) < 15000
            markup = GuideMarkup()
            markup.feed(response.text)
            assert markup.lang == lang
            assert markup.title_count == markup.h1_count == 1
            assert markup.canonical == [PUBLIC_ORIGIN + path]
            assert markup.alternates == {
                "en": PUBLIC_ORIGIN + guide_path("en", slug),
                "hi": PUBLIC_ORIGIN + guide_path("hi", slug),
                "x-default": PUBLIC_ORIGIN + guide_path("en", slug),
            }
            assert markup.description and markup.description not in descriptions
            descriptions.add(markup.description)
            assert not markup.scripts
            assert path in home.links
            assert guide_path("hi" if lang == "en" else "en", slug) in markup.links
            assert ("/?tab=fpo" if slug == "mandi-price-estimates" else "/") in markup.links
            assert any("gov.in" in link for link in markup.links if link)
            if lang == "hi":
                assert (
                    "गारंटी" in response.text and "क्विंटल" in response.text
                    if slug.startswith("mandi")
                    else "मिट्टी" in response.text
                )
    assert client.get("/guides/unsupported").status_code == 404
    assert client.get("/hi/guides/unsupported").status_code == 404
    assert client.get("/ta/guides/unsupported").status_code == 404
    css = client.get("/static/guides.css")
    assert css.status_code == 200
    assert len(css.content) < 4000


def test_sitemap_lists_only_public_canonical_urls():
    client = TestClient(app)
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    root = ElementTree.fromstring(response.text)
    locations = [element.text for element in root.findall("./s:url/s:loc", ns)]
    assert locations == [PUBLIC_ORIGIN + path for path in ("/", "/future", *PUBLIC_GUIDE_PATHS)]
    for url in locations:
        response = client.get(url.removeprefix(PUBLIC_ORIGIN))
        assert response.status_code == 200
        markup = GuideMarkup()
        markup.feed(response.text)
        assert markup.canonical == [url]
    robots = client.get("/robots.txt").text
    assert "Disallow: /api/" in robots
    assert f"Sitemap: {PUBLIC_ORIGIN}/sitemap.xml" in robots
    assert "Disallow: /guides" not in robots
