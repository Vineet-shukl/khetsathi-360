# Localization coverage and validation

The application supports English (en), Hindi (hi), Marathi (mr), Punjabi (pa), Bengali (bn), Gujarati (gu), Kannada (kn), Tamil (ta), Telugu (te) and Malayalam (ml).

The locale catalogs are now keyed identically, with authored translations for the previously missing farmer-facing dictionary, mapped FPO and organic-hub titles/navigation, common accessibility and authentication labels, and selected runtime weather/soil-card/voice messages. Shared names, acronyms, chemical identifiers and units are intentionally preserved where appropriate. This is **not** a claim of native-speaker certification, complete dynamically generated prose or speech recognition coverage.

Run the coverage report and deterministic switch/race/ARIA checks:

```sh
python scripts/verify_locale_coverage.py
node tests/frontend/i18n.test.cjs
```

The report checks catalog parity, all mapped fixed dictionary keys, and additionally counts initial markup and accessible-attribute strings not matched by the offline catalogs. Those numbers deliberately include units, brands, example values and placeholders, some of which are replaced by the application dynamically; they must not be represented as a count of actual untranslated screen text.

The shared client records only application-authored initial labels and explicitly supplied fixed runtime literals. It does not inspect typed input or arbitrary rendered farmer/coordinator records. Existing English/Hindi inline dictionaries remain fallback. With the existing translation service available, missing static text can be translated in bounded sequential batches; a revision guard prevents late responses overriding a more recent language choice. Failed or absent translations retain source text and expose a localized partial-translation notice. The service worker caches all ten locale packs independently of external CDN fetch success. Users retain their selected language across pages.

The isolated browser regression (`python tests/frontend/i18n_browser.py`, install Playwright and its Chromium first) serves the actual three HTML entrypoints from a local synthetic fixture server; it does not use production services or user records. The dedicated GitHub Actions job exercises each supported language and switches back to English/Hindi. The cloud shell used to prepare this change lacked a usable Chromium binary and its normal installation was blocked, so local browser verification could not be completed; the deterministic Node checks and Python gate are independent.

The follow-up ships 1,012 matching authored keys per locale; it covers the 238 farmer-map keys, 35 FPO dictionary values, 30 organic-hub dictionary values and categorizes the remaining unmatched initial markup as sample data, technical notation, brands or runtime placeholders rather than meaningful fixed human prose. Audited regional packs contain no stray Indic letters or combining marks from other Indic scripts. The follow-up also covers repeated labels, select options, fixed fertilizer-bag and irrigation schedules, weather conditions, recipe quantities, and mode-specific registration/login PIN prompts. Guest navigation is explicit and requires no account. Fixed farmer and FPO tutorials also use catalog-backed guidance including chips, labels and the current coordinator-access warning, without provider calls. Remaining limits: genuinely free-form field alerts, backend advisory prose, and voice recognition/response content may still rely on the configured provider or original English/Hindi. These limits are exposed in the UI; user-entered content is not sent for static translation. A complete native-speaker and live backend review is necessary before claiming every visible string or all spoken language behavior is fully localized. No production deployment or database configuration was changed.

## Accuracy copy

The organic simulator and price/profit examples are labeled as hypothetical/illustrative rather than observed results. Fixed claims of guaranteed profit, organic-carbon or moisture improvement, certain subsidy or certification eligibility, complete pest protection, and immediate blanket fertilizer reduction have been replaced by qualified copy. Existing calculation formulas and field-input controls are unchanged. Verify agronomic suitability and current official program requirements separately.
