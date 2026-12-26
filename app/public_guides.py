"""Small, accessible public farmer guides; no account, API, or storage dependency."""

from dataclasses import dataclass
from html import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

PUBLIC_ORIGIN = "https://khetsathi.app"
FARM_SLUG = "fertilizer-and-water"
MANDI_SLUG = "mandi-price-estimates"


@dataclass(frozen=True)
class Guide:
    title: str
    description: str
    heading: str
    intro: str
    sections: tuple[tuple[str, tuple[str, ...]], ...]
    cta: str
    app_path: str
    limitation: str
    sources: tuple[tuple[str, str], ...]


GUIDES = {
    ("en", FARM_SLUG): Guide(
        title="Fertilizer calculator & irrigation planning for farmers | KhetSathi 360",
        description=(
            "Plan fertilizer bags and irrigation for wheat and other crops using land size, "
            "soil health and weather. Learn how to check your estimates and try KhetSathi 360 free."
        ),
        heading="How to plan fertilizer and water for your field",
        intro=(
            "Before buying urea, DAP or potash, work out what your own crop and field need. "
            "KhetSathi 360 estimates fertilizer product quantities and irrigation schedules from "
            "crop, land area, soil information and weather so you can plan your purchases and work."
        ),
        sections=(
            (
                "1. Pick your crop and measure the field",
                (
                    "Open My Farm and enter your village or district, crop, field size and water source. "
                    "Check whether the land is measured in hectares, acres or local bigha. Bigha size varies by region; "
                    "confirm the app's approximate conversion against your local measurement.",
                    "The same approach can help plan wheat, rice, maize, mustard, gram or sugarcane. "
                    "Different crops and growth stages require different nutrients and watering times.",
                ),
            ),
            (
                "2. Use a soil report rather than guessing",
                (
                    "A Soil Health Card reports soil nutrient status and can include recommendations on fertilizer "
                    "and amendments. If you have a card, check that the values you enter or scan match the report. "
                    "If you don't, use the app's regional average only as an initial estimate and arrange a soil test.",
                    "A bag count is a conversion, not an application instruction. For illustration only, a verified "
                    "60 kg product recommendation and 50 kg bags means 1.2 bags: do not apply two full bags just "
                    "because they must be purchased. Nitrogen, phosphorus and potassium requirements are not the same "
                    "as the total product weight; check the fertilizer analysis and recommended split doses.",
                ),
            ),
            (
                "3. Check rain and field conditions before irrigating",
                (
                    "Review the weather forecast and irrigation plan, then check the crop's growth stage, actual soil "
                    "moisture, drainage and water availability. Forecasts can change, so postpone or adjust operations "
                    "when local conditions or official agrometeorological advice call for it.",
                    "Review the app's suggested quantities with your local Krishi Vigyan Kendra (KVK), agriculture "
                    "extension officer or qualified agronomist, especially before changing a fertilizer schedule.",
                ),
            ),
        ),
        cta="Open the free farm planner",
        app_path="/",
        limitation=(
            "Use the estimates as decision support, not a substitute for a soil test or local advice. "
            "No crop yield, fertilizer saving or irrigation outcome is guaranteed."
        ),
        sources=(
            ("Government of India: Soil Health Card FAQ", "https://soilhealth.dac.gov.in/files/FAQ_Final_English.pdf"),
            (
                "India Meteorological Department: district weather forecast",
                "https://mausam.imd.gov.in/responsive/agromet_adv_ser_district_level_wx_forecast.php",
            ),
        ),
    ),
    ("hi", FARM_SLUG): Guide(
        title="गेहूँ और दूसरी फसलों की खाद व सिंचाई योजना | KhetSathi 360 खेतसाथी",
        description=(
            "खेत के रकबे, फसल, मिट्टी की जाँच और मौसम के अनुसार खाद की बोरियों व सिंचाई का अनुमान लगाएँ। "
            "खेतसाथी का निःशुल्क खाद कैलकुलेटर आज़माएँ।"
        ),
        heading="अपने खेत के लिए खाद और सिंचाई की योजना कैसे बनाएँ?",
        intro=(
            "यूरिया, डीएपी या पोटाश खरीदने से पहले अपने खेत और फसल की ज़रूरत समझें। खेतसाथी 360 फसल, रकबे, "
            "मिट्टी और मौसम के आधार पर खाद की मात्रा और सिंचाई की योजना का अनुमान देता है।"
        ),
        sections=(
            (
                "1. फसल चुनें और खेत का सही रकबा भरें",
                (
                    "ऐप में मेरा खेत (My Farm) खोलें। अपना गाँव या जिला, फसल, रकबा और सिंचाई का साधन चुनें। "
                    "हेक्टेयर, एकड़ या बीघा में से सही इकाई चुनें। अलग-अलग इलाकों में बीघा का आकार बदलता है; "
                    "ऐप के अनुमानित रूपांतरण को स्थानीय माप से मिलाएँ।",
                    "गेहूँ, धान, मक्का, सरसों, चना और गन्ने के लिए योजना बनाई जा सकती है। हर फसल की वृद्धि की "
                    "अवस्था के हिसाब से पोषक तत्व और पानी की ज़रूरत अलग होती है।",
                ),
            ),
            (
                "2. अंदाज़े के बजाय मिट्टी की जाँच का उपयोग करें",
                (
                    "मृदा स्वास्थ्य कार्ड में मिट्टी के पोषक तत्वों की स्थिति और खाद व मिट्टी सुधार की सिफारिशें "
                    "मिल सकती हैं। कार्ड की फोटो स्कैन करें या जानकारी भरें तो मूल रिपोर्ट से आँकड़े मिलाएँ। "
                    "कार्ड नहीं है तो जिला या क्षेत्र के औसत को केवल शुरुआती अनुमान मानें और मिट्टी की जाँच कराएँ।",
                    "बोरियों की संख्या सिर्फ मात्रा का हिसाब है, खाद डालने की सिफारिश नहीं। केवल समझने के लिए: "
                    "यदि जाँच के आधार पर किसी खाद की 60 किलो मात्रा सुझाई गई है और बोरी 50 किलो की है, तो "
                    "60/50 = 1.2 बोरी बनती है। दो बोरी खरीदने का मतलब दोनों डालना नहीं है। खाद में नाइट्रोजन, "
                    "फॉस्फोरस और पोटाश की मात्रा तथा अलग-अलग खुराक की सलाह भी जाँचें।",
                ),
            ),
            (
                "3. सिंचाई से पहले बारिश और खेत की स्थिति देखें",
                (
                    "मौसम का पूर्वानुमान और सिंचाई योजना देखें, फिर फसल की अवस्था, मिट्टी की वास्तविक नमी, "
                    "जल निकासी और पानी की उपलब्धता जाँचें। पूर्वानुमान बदल सकता है; स्थानीय हालत और सरकारी "
                    "कृषि मौसम सलाह के अनुसार काम का समय बदलें।",
                    "खाद की खुराक बदलने से पहले अपने कृषि विज्ञान केंद्र (KVK), कृषि विस्तार अधिकारी या योग्य "
                    "कृषि विशेषज्ञ से मात्रा और समय की पुष्टि करें।",
                ),
            ),
        ),
        cta="निःशुल्क खेती योजना खोलें",
        app_path="/",
        limitation=(
            "ये आँकड़े खेती के फैसले लेने में मदद के लिए हैं। ये मिट्टी की जाँच या स्थानीय विशेषज्ञ की सलाह का "
            "विकल्प नहीं हैं। उपज, खाद की बचत या सिंचाई के परिणाम की गारंटी नहीं है।"
        ),
        sources=(
            (
                "भारत सरकार: मृदा स्वास्थ्य कार्ड के सवाल-जवाब (अंग्रेज़ी)",
                "https://soilhealth.dac.gov.in/files/FAQ_Final_English.pdf",
            ),
            (
                "भारत मौसम विज्ञान विभाग: जिलेवार मौसम पूर्वानुमान",
                "https://mausam.imd.gov.in/responsive/agromet_adv_ser_district_level_wx_forecast.php",
            ),
        ),
    ),
    ("en", MANDI_SLUG): Guide(
        title="Mandi price estimates, MSP & harvest revenue | KhetSathi 360",
        description=(
            "Learn how to compare estimated mandi rates, seasonal MSP and crop revenue per quintal. "
            "Check official e-NAM prices and costs before deciding where to sell."
        ),
        heading="How to compare mandi prices and estimate crop revenue",
        intro=(
            "The highest price on a screen is not necessarily the best sale. KhetSathi 360 lets "
            "you explore reference market estimates and compare likely gross harvest receipts across "
            "regional mandis and a support-price benchmark."
        ),
        sections=(
            (
                "Read the price and its source",
                (
                    "Open FPO Mandi from the home page and choose your crop. Check whether the market "
                    "source is connected; when it is not, the app displays reference estimates, not "
                    "confirmed live offers. The modal price is a commonly reported traded price, not a "
                    "promise that every lot can sell for that rate.",
                    "Before travelling, use the official e-NAM live price dashboard and confirm the "
                    "specific mandi, commodity variety, recent trade date and unit. Ask your local mandi or "
                    "buyer about today's quality, moisture and payment requirements.",
                ),
            ),
            (
                "Turn a price per quintal into an estimate",
                (
                    "One quintal is 100 kg. Multiply expected saleable quintals by a confirmed price "
                    "per quintal, then subtract transport, loading, mandi fees and other applicable selling "
                    "costs to estimate net receipts. These are not necessarily your farming profit; subtract "
                    "production costs as well to estimate profit.",
                    "For example only, 10 quintals at an assumed ₹2,300 per quintal gives ₹23,000 "
                    "gross. If selling costs are ₹900, estimated net receipts are ₹22,100 before production "
                    "costs. These figures are illustrative, not today's mandi prices.",
                ),
            ),
            (
                "Compare MSP or FRP for the correct season",
                (
                    "Minimum Support Price (MSP) is announced for eligible crops and marketing seasons; "
                    "sugarcane has a Fair and Remunerative Price (FRP). Verify the relevant official "
                    "announcement, local procurement availability, crop specification, registration and "
                    "quality rules before treating it as an attainable selling price.",
                    "Compare net receipts rather than price alone and confirm payment arrangements before "
                    "committing to a sale. The app does not arrange a guaranteed buyer or purchase.",
                ),
            ),
        ),
        cta="Open the regional mandi estimate tool",
        app_path="/?tab=fpo",
        limitation=(
            "Market reference estimates can be stale and may differ from actual mandi rates or MSP/FRP "
            "for your crop and season. Confirm with official sources before a financial decision."
        ),
        sources=(
            ("Government of India: official e-NAM price dashboard", "https://www.enam.gov.in/web/dashboard/live_price"),
            ("Government of India: MSP section", "https://desagri.gov.in/divisions-cell/msp-section/"),
            (
                "Government of India: MSP and sugarcane FRP responsibilities",
                "https://desagri.gov.in/about-us/role-functions-responsibilities-activities/",
            ),
        ),
    ),
    ("hi", MANDI_SLUG): Guide(
        title="मंडी भाव का अनुमान, MSP और फसल की कमाई का हिसाब | KhetSathi 360",
        description=(
            "प्रति क्विंटल मंडी भाव के अनुमान, न्यूनतम समर्थन मूल्य और फसल की संभावित बिक्री का हिसाब समझें। "
            "बेचने से पहले e-NAM की सरकारी जानकारी और खर्च जाँचें।"
        ),
        heading="मंडी भाव की तुलना और फसल की बिक्री का हिसाब कैसे करें?",
        intro=(
            "स्क्रीन पर सबसे ऊँचा भाव हमेशा सबसे अच्छा सौदा नहीं होता। खेतसाथी 360 में क्षेत्रीय मंडियों के "
            "सांकेतिक भाव और समर्थन मूल्य की तुलना करके फसल की संभावित सकल बिक्री का अनुमान लगाया जा सकता है।"
        ),
        sections=(
            (
                "भाव और उसके स्रोत की जाँच करें",
                (
                    "मुख्य पेज पर FPO मंडी खोलें और अपनी फसल चुनें। देखें कि बाजार का डेटा स्रोत जुड़ा है या नहीं। "
                    "स्रोत न जुड़ा हो तो ऐप संदर्भ के लिए भाव का अनुमान दिखाता है, पक्का लाइव भाव नहीं। मोडल भाव "
                    "(Modal Price) आम तौर पर दर्ज होने वाला व्यापार भाव है, हर लॉट के लिए पक्का रेट नहीं।",
                    "मंडी जाने से पहले सरकारी e-NAM भाव डैशबोर्ड पर मंडी, फसल की किस्म, कारोबार की हाल की "
                    "तारीख और कीमत की इकाई देखें। खरीदार या मंडी से आज की गुणवत्ता, नमी और भुगतान की शर्तें पूछें।",
                ),
            ),
            (
                "प्रति क्विंटल भाव से बिक्री का अनुमान लगाएँ",
                (
                    "एक क्विंटल 100 किलो होता है। बेचने योग्य क्विंटल को पुष्टि किए गए प्रति क्विंटल भाव से "
                    "गुणा करें। फिर ढुलाई, लदाई, मंडी शुल्क और अन्य बिक्री खर्च घटाकर मिलने वाली रकम का अनुमान "
                    "लगाएँ। मुनाफा जानने के लिए खेती की लागत भी घटानी होगी।",
                    "सिर्फ समझने के लिए मान लें कि 10 क्विंटल का भाव ₹2,300 प्रति क्विंटल है। सकल बिक्री "
                    "₹23,000 होगी। यदि बिक्री खर्च ₹900 है तो खेती की लागत घटाने से पहले ₹22,100 मिलेंगे। "
                    "यह केवल उदाहरण है, आज का मंडी भाव नहीं।",
                ),
            ),
            (
                "सही सीज़न का MSP या FRP देखें",
                (
                    "पात्र फसलों और विपणन सीज़न के लिए न्यूनतम समर्थन मूल्य (MSP) घोषित होता है; गन्ने के "
                    "लिए उचित और लाभकारी मूल्य (FRP) होता है। बिक्री से पहले संबंधित सरकारी घोषणा, स्थानीय "
                    "खरीद की उपलब्धता, फसल का मानक, पंजीकरण और गुणवत्ता के नियम जाँचें।",
                    "सिर्फ अधिक भाव नहीं, खर्च घटाकर मिलने वाली रकम और भुगतान की शर्तें भी देखें। ऐप "
                    "किसी खरीदार या पक्की खरीद की गारंटी नहीं देता।",
                ),
            ),
        ),
        cta="क्षेत्रीय मंडी भाव का अनुमान देखें",
        app_path="/?tab=fpo",
        limitation=(
            "ऐप के सांकेतिक अनुमान पुराने हो सकते हैं और वास्तविक मंडी भाव या आपके सीज़न के MSP/FRP से "
            "अलग हो सकते हैं। आर्थिक फैसला लेने से पहले सरकारी स्रोत से पुष्टि करें।"
        ),
        sources=(
            ("भारत सरकार: e-NAM मंडी भाव डैशबोर्ड", "https://www.enam.gov.in/web/dashboard/live_price"),
            ("भारत सरकार: न्यूनतम समर्थन मूल्य अनुभाग", "https://desagri.gov.in/HI/divisions-cell/msp-section/"),
            (
                "भारत सरकार: MSP और गन्ने के FRP की जानकारी (अंग्रेज़ी)",
                "https://desagri.gov.in/about-us/role-functions-responsibilities-activities/",
            ),
        ),
    ),
}


def guide_path(lang: str, slug: str) -> str:
    return f"/{'hi/' if lang == 'hi' else ''}guides/{slug}"


PUBLIC_GUIDE_PATHS = tuple(guide_path(lang, slug) for lang, slug in GUIDES)


def render_guide(lang: str, slug: str) -> str:
    guide = GUIDES.get((lang, slug))
    if not guide:
        raise HTTPException(status_code=404, detail="Guide not found")
    hi = lang == "hi"
    related_slug = MANDI_SLUG if slug == FARM_SLUG else FARM_SLUG
    canon = PUBLIC_ORIGIN + guide_path(lang, slug)
    other_path = guide_path("en" if hi else "hi", slug)
    other_label = "English" if hi else "हिन्दी"
    source_title = "सरकारी स्रोत" if hi else "Official sources"
    guide_label = "किसान मार्गदर्शिका" if hi else "Farmer guide"
    feedback = (
        "ऐप में ऊपर अपनी भाषा चुनें। अपने सुझाव भेजने के लिए मुख्य पेज में सुझाव व सहायता खोलें।"
        if hi
        else "Select your language in the app. To send suggestions, use Feedback & Support on the home page."
    )
    sections = "".join(
        f"<section><h2>{escape(heading)}</h2>"
        + "".join(f"<p>{escape(paragraph)}</p>" for paragraph in paragraphs)
        + "</section>"
        for heading, paragraphs in guide.sections
    )
    sources = "".join(
        f'<li><a href="{escape(url, quote=True)}">{escape(label)}</a></li>' for label, url in guide.sources
    )
    related_heading = "और पढ़ें" if hi else "Read next"
    app_label = "मुख्य ऐप" if hi else "Farm app"
    skip_label = "मुख्य सामग्री पर जाएँ" if hi else "Skip to guide"
    guest_label = "बिना खाता बनाए अतिथि के रूप में आज़माएँ।" if hi else "Try as a guest without creating an account."
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(guide.title)}</title>
<meta name="description" content="{escape(guide.description, quote=True)}">
<meta name="robots" content="index, follow">
<meta name="theme-color" content="#173e2c">
<link rel="canonical" href="{canon}">
<link rel="alternate" hreflang="en" href="{PUBLIC_ORIGIN + guide_path("en", slug)}">
<link rel="alternate" hreflang="hi" href="{PUBLIC_ORIGIN + guide_path("hi", slug)}">
<link rel="alternate" hreflang="x-default" href="{PUBLIC_ORIGIN + guide_path("en", slug)}">
<meta property="og:type" content="article">
<meta property="og:title" content="{escape(guide.title, quote=True)}">
<meta property="og:description" content="{escape(guide.description, quote=True)}">
<meta property="og:url" content="{canon}">
<meta property="og:site_name" content="KhetSathi 360">
<meta property="og:locale" content="{"hi_IN" if hi else "en_IN"}">
<meta property="og:image" content="{PUBLIC_ORIGIN}/static/icon-512.png">
<meta name="twitter:card" content="summary">
<link rel="icon" type="image/svg+xml" href="/static/favicon.svg">
<link rel="stylesheet" href="/static/guides.css?v=1">
</head>
<body>
<a class="skip" href="#guide">{skip_label}</a>
<header><nav aria-label="{guide_label}">
<a class="brand" href="/"><img src="/static/favicon.svg" width="36" height="36" alt="">KhetSathi 360</a>
<div class="nav-actions"><a href="/">{app_label}</a><a href="{other_path}" lang="{"en" if hi else "hi"}" hreflang="{"en" if hi else "hi"}">{other_label}</a></div>
</nav></header>
<main id="guide">
<article>
<div class="hero"><p class="eyebrow">{guide_label}</p><h1>{escape(guide.heading)}</h1><p>{escape(guide.intro)}</p>
<a class="cta" href="{guide.app_path}">{escape(guide.cta)} <span aria-hidden="true">→</span></a><p class="guest">{guest_label}</p></div>
{sections}
<aside class="note"><p>{escape(guide.limitation)}</p></aside>
<section class="sources"><h2>{source_title}</h2><ul>{sources}</ul></section>
<section><h2>{related_heading}</h2><a href="{guide_path(lang, related_slug)}">{escape(GUIDES[(lang, related_slug)].heading)}</a></section>
</article>
</main>
<footer><p>KhetSathi 360</p><p>{escape(feedback)} <a href="/">{app_label}</a>.</p></footer>
</body></html>"""


router = APIRouter(include_in_schema=False)


def _guide_response(lang: str, slug: str) -> HTMLResponse:
    return HTMLResponse(
        render_guide(lang, slug),
        headers={"Content-Language": lang, "Cache-Control": "public, max-age=3600"},
    )


@router.api_route("/guides/{slug}", methods=["GET", "HEAD"])
def english_guide(slug: str):
    return _guide_response("en", slug)


@router.api_route("/hi/guides/{slug}", methods=["GET", "HEAD"])
def hindi_guide(slug: str):
    return _guide_response("hi", slug)
