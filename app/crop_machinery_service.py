"""
app/crop_machinery_service.py — Core agronomic decision engine for Phase B:
1. Dynamic microclimate alternative crop suggestion engine.
2. Plot-size calibrated machinery and tool allocation (smallholder, medium, commercial).
3. Chronological 5-stage cultivation lifecycle timeline.
"""

from typing import Any

ALTERNATIVE_CROP_RULES: dict[str, dict[str, Any]] = {
    "wheat": {
        "condition": lambda rain, et0: rain < 25 or et0 > 4.0,
        "suggested_crop": "mustard",
        "water_saving_pct": 58,
        "profit_diff_inr_ha": 18500.0,
        "reason_hi": "इस क्षेत्र में शुष्क मौसम और कम पानी के पूर्वानुमान के अनुसार, गेहूं की जगह सरसों (Mustard) लगाना 58% पानी बचाएगा और ₹18,500/हेक्टेयर तक अतिरिक्त मुनाफा देगा।",
        "reason_en": "Given dry seasonal forecasts and water conservation targets, planting Mustard instead of Wheat saves 58% irrigation water and delivers up to +₹18,500/Ha extra net margin.",
    },
    "rice": {
        "condition": lambda rain, et0: rain < 40 or et0 > 4.5,
        "suggested_crop": "maize",
        "water_saving_pct": 65,
        "profit_diff_inr_ha": 14200.0,
        "reason_hi": "कम वर्षा या गिरते भूजल स्तर में धान की तुलना में मक्का (Maize) 65% कम पानी लेता है और खरीफ/रबी में बेहतर मूल्य स्थिरता प्रदान करता है।",
        "reason_en": "Under water-stress and low rainfall indicators, Maize requires 65% less water than Paddy Rice while providing strong market price stability.",
    },
    "sugarcane": {
        "condition": lambda rain, et0: rain < 35,
        "suggested_crop": "mustard",
        "water_saving_pct": 72,
        "profit_diff_inr_ha": 22000.0,
        "reason_hi": "गन्ने की 12 महीने की लंबी जल खपत के मुकाबले दलहन/तिलहन चक्र मिट्टी की उर्वरता लौटाता है और भूजल रीचार्ज में मदद करता है।",
        "reason_en": "Compared to high water-intensity 12-month Sugarcane, an oilseed/pulse rotation restores soil fertility and cuts irrigation burden by 72%.",
    },
}


def evaluate_alternative_crop(
    crop: str, area_ha: float, rain_prob_48h_pct: int = 15, et0_fao_mm_day: float = 4.0, language: str = "hi"
) -> dict[str, Any]:
    """
    Evaluates whether an alternative crop yields superior water efficiency
    or margin under prevailing microclimate conditions.
    """
    crop_lower = crop.lower()
    rule = ALTERNATIVE_CROP_RULES.get(crop_lower)

    if rule and rule["condition"](rain_prob_48h_pct, et0_fao_mm_day):
        is_hi = language == "hi"
        return {
            "has_alternative": True,
            "original_crop": crop_lower,
            "suggested_crop": rule["suggested_crop"],
            "water_saving_pct": rule["water_saving_pct"],
            "profit_difference_inr_ha": rule["profit_diff_inr_ha"],
            "total_extra_profit_inr": round(rule["profit_diff_inr_ha"] * area_ha, 2),
            "reason": rule["reason_hi"] if is_hi else rule["reason_en"],
        }

    is_hi = language == "hi"
    return {
        "has_alternative": False,
        "original_crop": crop_lower,
        "suggested_crop": crop_lower,
        "water_saving_pct": 0,
        "profit_difference_inr_ha": 0.0,
        "total_extra_profit_inr": 0.0,
        "reason": "चयनित फसल वर्तमान स्थानीय मौसम और मिट्टी के पूर्ण अनुकूल है।"
        if is_hi
        else "Selected crop is well-adapted to current local microclimate and soil.",
    }


def get_plot_scaled_machinery_plan(area_ha: float, language: str = "hi") -> dict[str, Any]:
    """
    Allocates realistic farm machinery tailored to physical acreage:
    - Smallholder: < 0.5 Ha (< 2 Bigha)
    - Medium: 0.5 to 2.5 Ha (2 to 10 Bigha)
    - Commercial: > 2.5 Ha (> 10 Bigha)
    """
    is_hi = language == "hi"

    if area_ha < 0.5:
        tier = "smallholder"
        tier_title = "छोटे किसान (रकबा < 2 बीघा)" if is_hi else "Smallholder Plot (< 2 Bigha / < 0.5 Ha)"
        desc = (
            "किराए के भारी ट्रैक्टर के अनावश्यक खर्च से बचें; हस्तचालित व देशी औजारों से लागत न्यूनतम रखें।"
            if is_hi
            else "Avoid heavy tractor rental debt; maximize margins with manual and animal-drawn implements."
        )
        tools = [
            {
                "name": "देसी हल / बैल कल्टीवेटर" if is_hi else "Desi Plough / Bullock Cultivator",
                "role": "प्राथमिक जुताई व मिट्टी भुरभुरी करना" if is_hi else "Primary tillage and seedbed preparation",
                "hire_cost": "₹0 - ₹400/बीघा" if is_hi else "₹0 - ₹400/Bigha",
            },
            {
                "name": "हस्तचालित सिंगल-रो सीडर (Hand Seeder)" if is_hi else "Manual Single-Row Push Seeder",
                "role": "उचित दूरी व गहराई पर सटीक बीज बुवाई" if is_hi else "Uniform seed spacing and depth placement",
                "hire_cost": "₹150/दिन" if is_hi else "₹150/day",
            },
            {
                "name": "मैनुअल नैपसैक स्प्रेयर (16L)" if is_hi else "Manual Knapsack Sprayer (16 Litre)",
                "role": "कीट नियंत्रण व जीवामृत/नीमास्त्र छिड़काव" if is_hi else "Pest management and bio-input foliar spray",
                "hire_cost": "₹100/दिन" if is_hi else "₹100/day",
            },
            {
                "name": "हंसिया / दांती (Sickle Reaper)" if is_hi else "Serrated Hand Sickle / Hand Reaper",
                "role": "कटाई व बंडल बांधना" if is_hi else "Manual harvesting and field bundling",
                "hire_cost": "₹50/दिन" if is_hi else "₹50/day",
            },
        ]
    elif area_ha <= 2.5:
        tier = "medium"
        tier_title = "मध्यम किसान (रकबा 2 से 10 बीघा)" if is_hi else "Medium Farm Plot (2 to 10 Bigha / 0.5 to 2.5 Ha)"
        desc = (
            "पावर टिलर या 25 HP मिनी-ट्रैक्टर किराए पर लें; सीड-कम-फर्टिलाइजर ड्रिल से 25% खाद बचाएं।"
            if is_hi
            else "Rent 25 HP mini-tractor or power tiller; save 25% fertilizer using a Seed-cum-Fertilizer drill."
        )
        tools = [
            {
                "name": "पावर टिलर / 25 HP मिनी-ट्रैक्टर" if is_hi else "Power Tiller / 25 HP Mini-Tractor",
                "role": "तेज जुताई व पलेवा तैयारी" if is_hi else "Rapid secondary tillage and seedbed leveling",
                "hire_cost": "₹700 - ₹900/घंटा" if is_hi else "₹700 - ₹900/hr",
            },
            {
                "name": "सीड-कम-फर्टिलाइजर ड्रिल (9-टाइन)" if is_hi else "Seed-cum-Fertilizer Drill (9-Tyne)",
                "role": "बीज और डीएपी खाद को एक साथ सटीक गहराई पर डालना"
                if is_hi
                else "Simultaneous precision seed and basal fertilizer drilling",
                "hire_cost": "₹500/एकड़" if is_hi else "₹500/Acre",
            },
            {
                "name": "बैटरी-चालित बूम स्प्रेयर (Battery Sprayer)" if is_hi else "Battery-Operated Backpack Boom Sprayer",
                "role": "समान छिड़काव व कम शारीरिक श्रम" if is_hi else "Even foliar coverage with low physical fatigue",
                "hire_cost": "₹200/दिन" if is_hi else "₹200/day",
            },
            {
                "name": "ट्रैक्टर-चालित रीपर (Tractor Reaper Binder)" if is_hi else "Tractor-Drawn Reaper Binder",
                "role": "1 एकड़ की कटाई मात्र 1 घंटे में" if is_hi else "Cuts and bundles 1 Acre in under 1 hour",
                "hire_cost": "₹1,200/एकड़" if is_hi else "₹1,200/Acre",
            },
        ]
    else:
        tier = "commercial"
        tier_title = (
            "व्यावसायिक खेत (रकबा > 10 बीघा / > 2.5 हे.)" if is_hi else "Commercial Large Farm (> 10 Bigha / > 2.5 Ha)"
        )
        desc = (
            "45–55 HP ट्रैक्टर, लेजर लैंड लेवलर व कंबाइन हार्वेस्टर से समय व ईंधन की अधिकतम बचत।"
            if is_hi
            else "Deploy 45–55 HP Tractor with Laser Land Leveler and Combine Harvester with SMS for scale."
        )
        tools = [
            {
                "name": "लेजर लैंड लेवलर + 50 HP ट्रैक्टर" if is_hi else "Laser Land Leveler + 50 HP Tractor",
                "role": "खेत को शत-प्रतिशत समतल करना (30% सिंचाई पानी की बचत)"
                if is_hi
                else "Precision laser leveling (saves 30% irrigation water)",
                "hire_cost": "₹800/घंटा" if is_hi else "₹800/hr",
            },
            {
                "name": "रोटावेटर (Rotary Tiller / Rotavator)" if is_hi else "Tractor Rotavator (Rotary Tiller)",
                "role": "फसल अवशेषों को काटकर मिट्टी में मिलाना"
                if is_hi
                else "Single-pass residue pulverization into organic matter",
                "hire_cost": "₹1,000/घंटा" if is_hi else "₹1,000/hr",
            },
            {
                "name": "न्यूमेटिक प्रिसिजन प्लांटर / सुपर सीडर" if is_hi else "Pneumatic Precision Planter / Super Seeder",
                "role": "पराली जलाए बिना सीधी गेहूं/मक्का बुवाई"
                if is_hi
                else "Direct no-till drilling through standing crop residue",
                "hire_cost": "₹1,500/एकड़" if is_hi else "₹1,500/Acre",
            },
            {
                "name": "कंबाइन हार्वेस्टर संग एसएमएस (SMS Attach)"
                if is_hi
                else "Combine Harvester with Straw Management (SMS)",
                "role": "कटाई, गहाई व सफाई एक साथ"
                if is_hi
                else "Combined cutting, threshing, and uniform straw spreading",
                "hire_cost": "₹2,200/एकड़" if is_hi else "₹2,200/Acre",
            },
        ]

    return {"tier": tier, "title": tier_title, "description": desc, "tools": tools}


def get_cultivation_lifecycle_stages(crop: str, area_ha: float, language: str = "hi") -> list[dict[str, Any]]:
    """
    Provides a 5-stage chronological cultivation plan calibrated to each crop's phenology.
    """
    is_hi = language == "hi"
    c = crop.lower().strip()

    phenology: dict[str, dict[str, tuple[str, str, str, str]]] = {
        "rice": {
            "s2": (
                "नर्सरी / रोपाई (Transplanting)",
                "Nursery & Puddled Transplanting",
                "दिन 1 से 21 (नर्सरी व रोपाई)" if is_hi else "Days 1 to 21 (Nursery -> Transplant)",
                "20-25 दिन की स्वस्थ पौध 20×15 सेमी दूरी पर रोपें।"
                if is_hi
                else "Transplant 20-25 day seedlings at 20×15 cm spacing.",
            ),
            "s3": (
                "कल्ले फूटने व यूरिया टॉप-ड्रेसिंग",
                "Active Tillering & Split Urea",
                "दिन 25 से 45" if is_hi else "Days 25 to 45",
                "2-3 सेमी छिछला पानी रखें; साफ मौसम में यूरिया की पहली किस्त दें।"
                if is_hi
                else "Maintain 2-3 cm shallow water; apply first 50% split Urea under clear forecast.",
            ),
            "s4": (
                "गभोट व बाली निकलना (Panicle Initiation)",
                "Panicle Initiation & Flowering",
                "दिन 65 से 85" if is_hi else "Days 65 to 85",
                "नमी की कमी न होने दें; जिंक सल्फेट 0.5% पर्णीय छिड़काव करें।"
                if is_hi
                else "Prevent moisture stress at panicle initiation; spray 0.5% Zinc Sulphate.",
            ),
            "s5": (
                "पकने व कटाई-गहाई",
                "Grain Ripening & Harvest",
                "दिन 115 से 135" if is_hi else "Days 115 to 135",
                "कटाई से 10 दिन पूर्व पानी निकालें; 14% नमी पर कटाई व सुखाई करें।"
                if is_hi
                else "Drain field 10 days pre-harvest; harvest at 14% moisture and dry to <12%.",
            ),
        },
        "sugarcane": {
            "s2": (
                "गन्ना टुकड़े उपचार व नाली बुवाई",
                "Sett Treatment & Trench Planting",
                "दिन 1 से 7" if is_hi else "Days 1 to 7",
                "2-3 आंख वाले टुकड़ों को ट्राइकोडर्मा से उपचारित कर 90 सेमी नाली में लगाएं।"
                if is_hi
                else "Treat 2-3 budded setts with Trichoderma and plant in 90 cm trenches.",
            ),
            "s3": (
                "अंकुरण, कल्ले व मिट्टी चढ़ाना",
                "Tillering, Split Urea & Earthing-Up",
                "दिन 45 से 110" if is_hi else "Days 45 to 110",
                "यूरिया को 2 किस्तों में दें और मानसून पूर्व जड़ों पर मिट्टी चढ़ाएं।"
                if is_hi
                else "Apply split Urea in 2 doses and perform earthing-up before monsoon winds.",
            ),
            "s4": (
                "बढ़वार अवस्था व बंधाई (Grand Growth)",
                "Grand Growth & Cane Propping",
                "दिन 120 से 240" if is_hi else "Days 120 to 240",
                "नियमित सिंचाई रखें और गिरने से बचाने हेतु सूखी पत्तियों से बंधाई करें।"
                if is_hi
                else "Maintain regular irrigation and tie/prop canes to prevent lodging.",
            ),
            "s5": (
                "चीनी परिपक्वता व कटाई",
                "Sucrose Ripening & Mill Harvest",
                "दिन 300 से 340" if is_hi else "Days 300 to 340",
                "कटाई से 3 सप्ताह पहले सिंचाई रोकें; जड़ के पास समतल कटाई कर 24 घंटे में मिल भेजें।"
                if is_hi
                else "Stop irrigation 3 weeks pre-harvest; cut flush at ground and crush within 24h.",
            ),
        },
        "mustard": {
            "s2": (
                "बीज उपचार व कतार बुवाई",
                "Seed Treatment & Row Sowing",
                "दिन 1 से 3" if is_hi else "Days 1 to 3",
                "45×15 सेमी दूरी पर 2-3 सेमी उथली बुवाई करें; 15 दिन पर विरलीकरण (Thinning) करें।"
                if is_hi
                else "Sow 2-3 cm shallow at 45×15 cm spacing; thin excess seedlings at day 15.",
            ),
            "s3": (
                "शाखा निकलना व प्रथम सिंचाई",
                "Branching, First Irrigation & Sulphur/Urea",
                "दिन 28 से 35" if is_hi else "Days 28 to 35",
                "पहली हल्की सिंचाई दें व शेष यूरिया + गंधक (Sulphur) की पूर्ति करें।"
                if is_hi
                else "Give first light irrigation and apply remaining Urea with Sulphur support.",
            ),
            "s4": (
                "फूल व फली बनना (माहू निगरानी)",
                "Flowering, Pod Filling & Aphid Watch",
                "दिन 55 से 80" if is_hi else "Days 55 to 80",
                "फली बनते समय नमी बनाए रखें; माहू कीट दिखने पर नीम तेल 5 मि.ली./लीटर छिड़कें।"
                if is_hi
                else "Maintain pod-fill moisture; spray Neem oil (5 ml/L) if aphids appear.",
            ),
            "s5": (
                "फली पीली पड़ना व कटाई",
                "Siliqua Maturity & Harvest",
                "दिन 110 से 125" if is_hi else "Days 110 to 125",
                "75% फलियां सुनहरी होने पर सुबह कटाई करें ताकि दाने झड़ें नहीं।"
                if is_hi
                else "Harvest in morning hours when 75% pods turn golden-yellow to prevent shattering.",
            ),
        },
        "gram": {
            "s2": (
                "राइजोबियम बीज उपचार व गहरी बुवाई",
                "Rhizobium Seed Treatment & Deep Sowing",
                "दिन 1 से 3" if is_hi else "Days 1 to 3",
                "ट्राइकोडर्मा व राइजोबियम कल्चर से उपचार कर 8 सेमी गहराई पर बोएं।"
                if is_hi
                else "Inoculate seed with Trichoderma + Rhizobium and drill at 8 cm moisture depth.",
            ),
            "s3": (
                "शाखा वृद्धि व खूंटाई (Nipping)",
                "Vegetative Branching & Nipping",
                "दिन 30 से 40" if is_hi else "Days 30 to 40",
                "अधिक शाखाओं हेतु ऊपरी कोंपल तोड़ें; फूल आने से पहले सिंचाई न करें।"
                if is_hi
                else "Nip apical buds for lateral branching; avoid excess irrigation before flowering.",
            ),
            "s4": (
                "फली बनना व फली छेदक निगरानी",
                "Pod Formation & Pod-Borer Scouting",
                "दिन 65 से 85" if is_hi else "Days 65 to 85",
                "फली बनते समय 1 हल्की सिंचाई दें व टी-पर्च / फेरोमोन ट्रैप लगाएं।"
                if is_hi
                else "Apply 1 light pod-fill irrigation and install T-perches / pheromone traps.",
            ),
            "s5": (
                "पकने व कटाई-सुखाई",
                "Pod Maturity & Safe Storage",
                "दिन 105 से 120" if is_hi else "Days 105 to 120",
                "पत्तियां झड़ने व फलियां सूखने पर कटाई करें; <10% नमी पर भंडारित करें।"
                if is_hi
                else "Harvest when leaves shed and pods turn brown; dry grain below 10% moisture.",
            ),
        },
    }

    p = phenology.get(c)
    s2_title = (
        (p["s2"][0] if is_hi else p["s2"][1])
        if p
        else ("बीज उपचार व बुवाई" if is_hi else "Seed Treatment & Precision Sowing")
    )
    s2_time = p["s2"][2] if p else ("दिन 1 से 3" if is_hi else "Days 1 to 3")
    s2_act = (
        p["s2"][3]
        if p
        else (
            "बीजामृत या ट्राइकोडर्मा (5g/kg) से बीज उपचार करें। 4-5 सेमी गहराई पर लाइन में बुवाई करें।"
            if is_hi
            else "Treat certified seed with Beejamrit/Trichoderma (5g/kg). Sow at 4-5 cm depth in rows."
        )
    )

    s3_title = (
        (p["s3"][0] if is_hi else p["s3"][1])
        if p
        else ("प्रथम सिंचाई व यूरिया टॉप-ड्रेसिंग" if is_hi else "First Irrigation & Urea Top-Dress (CRI)")
    )
    s3_time = p["s3"][2] if p else ("दिन 21 से 25" if is_hi else "Days 21 to 25")
    s3_act = (
        p["s3"][3]
        if p
        else (
            "क्राउन रूट (CRI)/घुटने की ऊंचाई अवस्था पर पहली हल्की सिंचाई दें। मौसम साफ होने पर यूरिया की पहली 50% किस्त डालें।"
            if is_hi
            else "Deliver first light irrigation at CRI / knee-high stage. Apply 50% Urea top-dress only under clear rain forecast."
        )
    )

    s4_title = (
        (p["s4"][0] if is_hi else p["s4"][1])
        if p
        else ("फूल व दाना भराव अवस्था" if is_hi else "Flowering & Grain Filling Stage")
    )
    s4_time = p["s4"][2] if p else ("दिन 60 से 75" if is_hi else "Days 60 to 75")
    s4_act = (
        p["s4"][3]
        if p
        else (
            "खेत में नमी बनाए रखें। 0.5% जिंक सल्फेट या 19:19:19 घुलनशील पर्णीय छिड़काव करें।"
            if is_hi
            else "Maintain critical root moisture. Spray 0.5% Zinc Sulphate or 19:19:19 foliar spray."
        )
    )

    s5_title = (
        (p["s5"][0] if is_hi else p["s5"][1])
        if p
        else ("परिपक्वता व कटाई-गहाई" if is_hi else "Crop Maturity & Mechanical Harvest")
    )
    s5_time = p["s5"][2] if p else ("दिन 105 से 130" if is_hi else "Days 105 to 130")
    s5_act = (
        p["s5"][3]
        if p
        else (
            "जब दाने में नमी 14-16% रह जाए तब कटाई करें। गहाई के बाद अनाज को धूप में सुखाकर <12% नमी पर सुरक्षित भंडार करें।"
            if is_hi
            else "Harvest when grain moisture drops to 14-16%. Sun-dry to <12% moisture before hermetic storage."
        )
    )

    return [
        {
            "stage_num": 1,
            "title": "खेत तैयारी व बेसल खाद बुवाई" if is_hi else "Field Preparation & Basal Fertilization",
            "timeline": "दिन 0 (Day 0)" if is_hi else "Day 0",
            "activity": "2-3 गहरी जुताई करें। अनुशंसित डीएपी व पोटाश की 100% मात्रा बीज बुवाई से ठीक पहले डालें।"
            if is_hi
            else "Execute 2-3 deep tilling passes. Apply 100% recommended DAP & MOP right before sowing.",
            "tools": "देसी हल / रोटावेटर / सीड ड्रिल" if is_hi else "Plough / Rotavator / Seed Drill",
        },
        {
            "stage_num": 2,
            "title": s2_title,
            "timeline": s2_time,
            "activity": s2_act,
            "tools": "हस्तचालित सीडर / सीड-कम-फर्टिलाइजर ड्रिल" if is_hi else "Hand Seeder / Seed Drill",
        },
        {
            "stage_num": 3,
            "title": s3_title,
            "timeline": s3_time,
            "activity": s3_act,
            "tools": "ट्यूबवेल / स्प्रिंकलर / यूरिया ब्रॉडकास्टर" if is_hi else "Tubewell / Sprinkler / Broadcaster",
        },
        {
            "stage_num": 4,
            "title": s4_title,
            "timeline": s4_time,
            "activity": s4_act,
            "tools": "नैपसैक स्प्रेयर / बूम स्प्रेयर" if is_hi else "Knapsack / Boom Sprayer",
        },
        {
            "stage_num": 5,
            "title": s5_title,
            "timeline": s5_time,
            "activity": s5_act,
            "tools": "हंसिया / रीपर बाइंडर / कंबाइन हार्वेस्टर" if is_hi else "Sickle / Reaper Binder / Combine Harvester",
        },
    ]
