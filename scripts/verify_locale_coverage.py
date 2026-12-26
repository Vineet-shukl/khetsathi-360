"""Audit shipped locale catalogs and report unmapped application-authored UI text.

This deliberately does not equate matching JSON keys with complete visible UI
coverage. Some remaining initial HTML text is a unit, example value, branded
term, proper noun or a placeholder replaced by the application at runtime.
"""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANGS = ("en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml")
ATTRS = ("aria-label", "placeholder", "title", "alt")


class InitialMarkup(HTMLParser):
    def __init__(self, mapped_ids: set[str]):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, str]] = []
        self.phrases: set[str] = set()
        self.mapped_ids = mapped_ids

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag not in {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }:
            self.stack.append((tag, a.get("id", "") or ""))
        if self._eligible():
            for attr in ATTRS:
                self._add(a.get(attr))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def _eligible(self):
        tags = {tag for tag, _ in self.stack}
        return "body" in tags and not (tags & {"script", "style", "noscript", "svg", "template", "option"})

    def _add(self, value):
        value = " ".join((value or "").split())
        if len(value) > 1 and any(c.isalpha() for c in value):
            self.phrases.add(value)

    def handle_data(self, data):
        if self._eligible() and not any(id_ in self.mapped_ids for _, id_ in self.stack):
            self._add(data)


def category(text):
    """Distinguish literal human-facing gaps from examples, units and runtime placeholders."""
    if re.fullmatch(
        r"(?:KhetSathi(?: 360)?|KhetMitra|Amrit Mati|अमृत माटी|Jaivik Bharat|PGS-India|ICAR · NCOF|Ghazipur|Zamania|Rameshwar Prasad|Ghazipur, UP.*|गाजीपुर, उत्तर प्रदेश.*)",
        text,
        re.I,
    ):
        return "brands_or_sample_names"
    if re.match(
        r"^(?:[-+₹=0-9.,% ]+)(?:kg|ha|g|q|t|mm|L|ppm|°[CNE]|bags?|bigha|acres?|Liters?|tonnes?|Mandis|बोरी|बीघा|किलो|लीटर|ग्राम|वर्ष|हे\.|क्विंटल)",
        text,
        re.I,
    ):
        return "numerical_example_or_unit"
    if re.match(r"^(?:\d+\.)?\s*(?:DAP|Urea|MOP|N-Credit|Remaining N).*?(?:=|\(\d+.*\))", text) or re.fullmatch(
        r"(?:MSP|Modal) ₹/q|(?:N|P|K) \(kg/ha\)|SHC \(N-P-K\)|NDVI —|Live NWP", text
    ):
        return "technical_notation"
    if re.match(
        r"^(?:Step \d+ / \d+|0 farmers|0 queued|Code \(e\.g\.|4-digit PIN|Invite Code \(new reg\)|[0-9.]+°N, [0-9.]+°E)",
        text,
    ):
        return "dynamic_or_legacy_placeholder"
    return "potential_human_label_or_prose"


def main():
    packs = {
        lang: json.loads((ROOT / "frontend" / "locales" / f"{lang}.json").read_text(encoding="utf-8")) for lang in LANGS
    }
    canonical = packs["en"]
    keys = set(canonical)
    allowed_same = {"cardDapTitle", "baseDap", "baseMop", "btnWhatsapp"}
    print("Locale coverage:")
    for lang, pack in packs.items():
        missing = keys - set(pack)
        extra = set(pack) - keys
        unchanged = {k for k in keys & set(pack) if pack[k] == canonical[k]} if lang != "en" else set()
        assert not missing and not extra, (lang, missing, extra)
        assert unchanged <= allowed_same, (lang, unchanged)
        print(f"  {lang}: {len(pack)}/{len(keys)} keys, {len(unchanged)} intentional identical tokens")

    known = {" ".join(v.split()) for v in canonical.values()} | {" ".join(v.split()) for v in packs["hi"].values()}
    known |= {" ".join(k[3:].split()) for k in keys if k.startswith("ui:")}
    index = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    fpo = (ROOT / "frontend" / "fpo-console.js").read_text(encoding="utf-8")
    future = (ROOT / "frontend" / "future.html").read_text(encoding="utf-8")
    index_map = index.split("const idMap = {", 1)[1].split("for (const [id, val]", 1)[0]
    fpo_map = fpo.split("const FPO_I18N = {", 1)[1].split("function normalizeLangCode", 1)[0]
    future_map = future.split("const textMap = {", 1)[1].split("for (const [id, val]", 1)[0]
    dict_keys = set(re.findall(r"\bdict\.(\w+)", index_map))
    assert dict_keys <= keys, f"Farmer map missing locale keys: {dict_keys - keys}"
    fpo_en = fpo_map.split("    hi:", 1)[0]
    fpo_sources = [json.loads(v) for v in re.findall(r'(?m)^\s*"[^"]+": ("(?:[^"\\]|\\.)*"),?$', fpo_en)]
    future_en = future.split("const I18N = {", 1)[1].split("      en: {", 1)[1].split("\n      }", 1)[0]
    future_sources = [json.loads(v) for v in re.findall(r'(?m)^\s*\w+: ("(?:[^"\\]|\\.)*"),?$', future_en)]
    for name, sources in [("FPO", fpo_sources), ("Organic hub", future_sources)]:
        unresolved = set(sources) - known
        assert not unresolved, (name, unresolved)
        print(f"  {name} mapped dictionary: {len(sources)}/{len(sources)} offline sources")
    print(f"  Farmer mapped dictionary: {len(dict_keys)}/{len(dict_keys)} offline keys")

    for name, text, source_map in [
        ("index", index, index_map),
        ("fpo", (ROOT / "frontend/fpo.html").read_text(encoding="utf-8"), fpo_map),
        ("future", future, future_map),
    ]:
        ids = {m[1] for m in re.findall(r"""(["'])([^"']+)\1\s*:""", source_map)}
        parser = InitialMarkup(ids)
        parser.feed(text)
        unresolved = parser.phrases - known
        counts = {}
        for phrase in unresolved:
            kind = category(phrase)
            counts[kind] = counts.get(kind, 0) + 1
        print(
            f"  {name}: {len(unresolved)}/{len(parser.phrases)} initial strings unmatched offline; categorized counts: {counts}"
        )
        print("    Reviewable human-facing or prose candidates:", counts.get("potential_human_label_or_prose", 0))
    print(
        "  Dynamic API-generated prose, provider responses, templates, user-entered records and audio recognition are not covered by dictionary key parity."
    )


if __name__ == "__main__":
    main()
