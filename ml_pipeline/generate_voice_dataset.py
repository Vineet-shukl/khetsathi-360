"""
ml_pipeline/generate_voice_dataset.py — Stratified Multilingual Agri-Voice Utterance Dataset Generator.

Generates data/voice_intents_dataset.csv covering all 10 KhetSathi Vaani intents across:
- Hindi Devanagari, Hinglish (Latin), Marathi/Punjabi/Bengali-inflected Hinglish, and English
- Realistic rural ASR spellings (`yuria`, `gehu`, `dhan`, `beeghe`), filler words, and self-corrections
- Explicit `split` (`train` vs `test`) partitioned by mutually disjoint phrasing template families
  so offline evaluation measures true generalization to unseen farmer phrasings with ZERO leakage.
"""

from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CROP_FORMS: dict[str, list[str]] = {
    "wheat": ["gehu", "gehun", "wheat", "गेहूं", "गेंहू", "कनक"],
    "rice": ["dhan", "dhaan", "paddy", "rice", "धान", "चावल"],
    "maize": ["makka", "maize", "bhutta", "corn", "मक्का", "भुट्टा"],
    "mustard": ["sarson", "sarso", "mustard", "rai", "सरसों", "राई"],
    "gram": ["chana", "gram", "chickpea", "चना", "देसी चना"],
    "sugarcane": ["ganna", "sugarcane", "ikh", "गन्ना", "ईख"],
}

DISTRICTS = [
    "Varanasi",
    "Lucknow",
    "Ludhiana",
    "Karnal",
    "Indore",
    "Akola",
    "Patna",
    "Pune",
    "Jaipur",
    "Gorakhpur",
    "वाराणसी",
    "लखनऊ",
    "पटना",
    "पुणे",
    "इंदौर",
]

AREAS = [
    "1 acre",
    "2 acre",
    "3 bigha",
    "5 bigha",
    "1.5 hectare",
    "dhai bigha",
    "dedh acre",
    "दो एकड़",
    "तीन बीघा",
    "पांच बीघा",
    "एक हेक्टेयर",
    "2 beegha",
]

FILLERS = ["", "", "", "arre bhaiya ", "haan bhaiya ", "अरे भैया ", "देखो भाई "]

# Train templates vs unseen Test templates per intent -> guarantees strict phrasing holdout
TRAIN_TEMPLATES: dict[str, list[str]] = {
    "get_fertilizer_plan": [
        "{filler}{area} {crop} mein kitni khad dalni chahiye",
        "{filler}mere {area} {crop} khet ke liye urea aur dap ki matra batao",
        "{filler}how much fertilizer urea dap needed for {area} {crop}",
        "{filler}{district} mein {crop} ke liye {area} mein kitni yuria aur potash dalen",
        "{filler}{area} {crop} की बुवाई में यूरिया डीएपी पोटाश कितनी बोरी लगेगा",
        "{filler}{crop} फसल के लिए {area} की खाद योजना और डोज बताइए",
        "{filler}soil health card ke hisab se {crop} {area} npk dose calculate karo",
        "{filler}kitni bori urea dap ssp {area} {crop} ke liye chahiye",
        "{filler}फसल {crop} {area} खाद की सही गणना और एनपीके अनुपात बताएं",
    ],
    "check_weather_spray": [
        "{filler}kya aaj {district} mein dawa chhidak sakte hain",
        "{filler}aaj {crop} mein spray karna surakshit hai kya barish aayegi",
        "{filler}is it safe to spray pesticides in {district} today weather check",
        "{filler}{district} mein kal barish hogi kya spray window batao",
        "{filler}आज {district} में बारिश या तेज हवा का क्या मौसम है स्प्रे करें या नहीं",
        "{filler}{crop} पर आज छिड़काव करना ठीक रहेगा मौसम और हवा की गति बताइए",
        "{filler}check weather wind speed rain forecast for spraying in {district}",
    ],
    "check_irrigation": [
        "{filler}{crop} mein agla paani kab lagana hai",
        "{filler}{district} mein {crop} ki sinchai kab aur kitni karni chahiye",
        "{filler}when should I irrigate {crop} crop {area} next water schedule",
        "{filler}korwan sinchai {crop} mein kitne din par hoti hai kitna mm paani den",
        "{filler}{crop} में पहली सिंचाई कब करें मिट्टी में नमी कितनी चाहिए",
        "{filler}मेरे {area} {crop} में पानी कब देना होगा सिंचाई सलाह बताएं",
        "{filler}kya aaj ya kal {crop} khet mein paani chalana sahi rahega",
    ],
    "check_mandi_price": [
        "{filler}aaj {district} mandi mein {crop} ka bhav kya chal raha hai",
        "{filler}{crop} ka mandi rate aur msp price batao",
        "{filler}what is today mandi market price for {crop} in {district}",
        "{filler}{district} मंडी में आज {crop} का ताजा भाव और एमएसपी क्या है",
        "{filler}{crop} बेचने के लिए मंडी रेट दिखाइए",
        "{filler}e-nam par {crop} kitne rupaye quintal bik raha hai",
    ],
    "diagnose_symptom": [
        "{filler}mere {crop} ki nichli patti peeli pad rahi hai kya upay karun",
        "{filler}{crop} mein khaira rog aur bhure dhabbe dikh rahe hain",
        "{filler}{crop} par mahu chepa chipchipa kida lag gaya hai",
        "{filler}{crop} ki patti par peela ratua powder jaisa lag raha hai",
        "{filler}मेरी {crop} की फसल पीली पड़ रही है और सुंडी पत्तियां खा रही है",
        "{filler}{crop} पौधे सूख कर उकठा रोग से मुरझा रहे हैं क्या इलाज है",
        "{filler}upper new leaves turning white chlorosis spots in my {crop}",
    ],
    "plan_crop_profit": [
        "{filler}{area} {crop} lagane par kitna munafa aur kharch aayega",
        "{filler}abhi {district} ke liye kaun si fasal sabse zyada fayde ki rahegi",
        "{filler}estimate net profit cost income margin roi for {area} {crop} in {district}",
        "{filler}{area} में {crop} की खेती में कुल लागत और शुद्ध लाभ कितना होगा",
        "{filler}{crop} से इस सीजन में कितनी कमाई और अनुमानित मुनाफा होगी",
        "{filler}budget aur profit calculator dikhao {crop} {area} ke liye",
        "{filler}{district} {area} {crop} farming return aur pure kharch ka hisab batao",
    ],
    "log_field_event": [
        "{filler}aaj maine {area} {crop} mein khad dal diya diary mein log karo",
        "{filler}aaj {crop} ki buvai kar di hai kheti khata mein note kar lo",
        "{filler}record today irrigation or spray completed event for {crop} {area}",
        "{filler}आज {area} {crop} में सिंचाई हो गई है खेत डायरी में दर्ज करो",
        "{filler}मेरी {crop} फसल में छिड़काव आज तारीख पर डायरी में सेव करो",
        "{filler}update crop diary log aaj {crop} mein urea chhidkaav aur buvai complete hui",
        "{filler}save field activity entry in my diary {crop} {area} today done",
        "{filler}खाता डायरी में एंट्री लिख दो आज {crop} में दवा और पानी दे दिया",
    ],
    "organic_conversion": [
        "{filler}bina chemical jahar ke {crop} ki jaivik kheti kaise karen",
        "{filler}{area} {crop} ke liye jeevamrut aur vermicompost kitna lagega",
        "{filler}organic farming conversion pkvy profit and natural bio inputs for {crop}",
        "{filler}जैविक खेती के लिए {area} {crop} में वर्मीकम्पोस्ट और नीम खली बताएं",
        "{filler}प्राकृतिक खेती जीवामृत व बीजामृत बनाने और डालने की विधि बताओ",
        "{filler}fpo ke zariye organic {crop} bechne par kitna premium milega",
        "{filler}rasayanik khad chhodkar prakritik jaivik upay {crop} ke liye batao",
    ],
    "seed_variety_query": [
        "{filler}{district} ke liye {crop} ki sabse acchi pramanit beej kism kaun si hai",
        "{filler}best certified seed variety and seed rate per hectare for {crop}",
        "{filler}hd 2967 aur dbw 187 {crop} mein kaun sa beej zyada upaj deta hai",
        "{filler}{district} में {crop} की उन्नत किस्म और प्रति हेक्टेयर बीज दर बताइए",
        "{filler}ज्यादा पैदावार और रोग रोधी {crop} बीज किस्म सुझाएं",
        "{filler}{crop} की 115 दिन वाली कम पानी वाली किस्म कौन सी है",
    ],
    "general_help": [
        "{filler}namaste khetsathi vaani aap kya kya madad kar sakte ho",
        "{filler}hello assistant how do I use voice copilot on this website",
        "{filler}नमस्ते खेतसाथी वाणी मुझे इस ऐप के बारे में बताइए",
        "{filler}mujhe kheti ki jankari chahiye kya kya suvidha hai",
        "{filler}help me navigate tabs shc scanner and fpo portal",
        "{filler}namaskar main {district} se bol raha hoon app kaise chalayen",
        "{filler}voice assistant se main kya kya pooch sakta hoon {crop} ke baare mein",
        "{filler}khetsathi 360 mein fpo marketplace aur kheti khata kahan hai",
        "{filler}mujhe shuruat karni hai kheti salah kaise milegi samjhao",
        "{filler}क्या आप हिंदी मराठी और अंग्रेजी में बोलकर जवाब दे सकते हैं सहायता करें",
        "{filler}explain how soil health card upload voice guide and weather alert work",
    ],
}

TEST_TEMPLATES: dict[str, list[str]] = {
    "get_fertilizer_plan": [
        "{filler}kitni bori khad urea dap dalna hoga {area} {crop} mein",
        "{filler}calculate exact npk dose for {crop} on {area} farm",
        "{filler}मेरे {area} {crop} खेत की खाद गणना और यूरिया डोज बता दो",
    ],
    "check_weather_spray": [
        "{filler}hawa ki gati aur barish dekh kar batao {district} mein spray karen",
        "{filler}should I postpone pesticide spraying today in {district}",
        "{filler}{district} में आज दवाई का छिड़काव करें या बारिश आएगी",
    ],
    "check_irrigation": [
        "{filler}kya kal {crop} mein sinchai karna sahi rahega",
        "{filler}next irrigation timing and mm water need for {crop}",
        "{filler}{crop} को अगली सिंचाई कब चाहिए मौसम के अनुसार बताएं",
    ],
    "check_mandi_price": [
        "{filler}{crop} ki aaj ki kimat {district} mandi mein kya hai",
        "{filler}live mandi bhav check karo {crop} {district}",
        "{filler}{district} की मंडी में {crop} का रेट और सरकारी एमएसपी दिखाओ",
    ],
    "diagnose_symptom": [
        "{filler}meri {crop} ke paudhe sukha aur pili patti dikha rahe hain",
        "{filler}{crop} leaves curling with brown rust patches diagnose please",
        "{filler}{crop} में माहू कीड़ा और पत्तियों पर हल्दी जैसा पीला चूर्ण लगा है",
    ],
    "plan_crop_profit": [
        "{filler}{area} mein {crop} lagane se kitna labh ya return milega",
        "{filler}compare net income margin for {crop} on {area}",
        "{filler}{district} में {area} {crop} से अनुमानित मुनाफा निकालें",
    ],
    "log_field_event": [
        "{filler}diary mein likh lo aaj {crop} {area} mein katai aur buvai hui",
        "{filler}log fertilizer spray completed on {area} {crop} today",
        "{filler}खेत डायरी में आज {crop} की खाद डालने की एंट्री कर दें",
    ],
    "organic_conversion": [
        "{filler}chemical chhodkar {crop} mein jaivik khad aur jeevamrut apnana hai",
        "{filler}zero budget natural farming bio-input schedule for {area} {crop}",
        "{filler}बिना रासायनिक उर्वरक के {area} {crop} का जैविक प्लान बताइए",
    ],
    "seed_variety_query": [
        "{filler}kaun sa sarkaari pramanit beej {district} mein {crop} ke liye best hai",
        "{filler}recommend drought tolerant certified seed variety for {crop}",
        "{filler}{district} क्षेत्र हेतु {crop} की शीर्ष बीज किस्म और कीमत बताएं",
    ],
    "general_help": [
        "{filler}khetsathi kya kar sakta hai mujhe samjhao {district}",
        "{filler}what features and modules are available in khetsathi",
        "{filler}सहायता चाहिए कृपया मुख्य टूल्स व आवाज कमांड बताएं {district}",
        "{filler}namaste voice guide kaise kaam karta hai batao",
        "{filler}guide me through khetsathi 360 modules and voice commands",
    ],
}


def generate_rows(rng: random.Random) -> list[dict[str, str]]:
    """Build stratified deduplicated train/test rows across all 10 intents."""
    rows: list[dict[str, str]] = []
    seen_texts: set[str] = set()

    def _populate(templates_map: dict[str, list[str]], split_name: str, per_intent_target: int) -> None:
        crops_list = list(CROP_FORMS.keys())
        for intent, templates in templates_map.items():
            count = 0
            attempts = 0
            while count < per_intent_target and attempts < per_intent_target * 12:
                attempts += 1
                tpl = rng.choice(templates)
                crop_id = rng.choice(crops_list)
                crop_surface = rng.choice(CROP_FORMS[crop_id])
                district = rng.choice(DISTRICTS)
                area = rng.choice(AREAS)
                filler = rng.choice(FILLERS)
                text = tpl.format(
                    filler=filler,
                    crop=crop_surface,
                    district=district,
                    area=area,
                ).strip()
                norm_key = text.lower()
                if norm_key in seen_texts:
                    continue
                seen_texts.add(norm_key)
                rows.append(
                    {
                        "text": text,
                        "intent": intent,
                        "crop": crop_id if "{crop}" in tpl else "",
                        "split": split_name,
                    }
                )
                count += 1

    _populate(TRAIN_TEMPLATES, "train", per_intent_target=190)
    _populate(TEST_TEMPLATES, "test", per_intent_target=50)
    rng.shuffle(rows)
    return rows


def main() -> None:
    rng = random.Random(42)
    rows = generate_rows(rng)
    out_path = ROOT / "data" / "voice_intents_dataset.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["text", "intent", "crop", "split"])
        writer.writeheader()
        writer.writerows(rows)
    train_n = sum(1 for r in rows if r["split"] == "train")
    test_n = sum(1 for r in rows if r["split"] == "test")
    print(f"Generated {out_path} -> total={len(rows)} (train={train_n}, test={test_n})")


if __name__ == "__main__":
    main()
