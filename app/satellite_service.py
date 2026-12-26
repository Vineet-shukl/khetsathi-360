"""
Modeled crop-stage vigor and regional soil-texture estimates.

No satellite imagery or SoilGrids raster is fetched. Values are illustrative
heuristics, not observations or an independent agronomic diagnosis.
"""

import math

from app.contracts import SatelliteVegetationIndex


def calculate_satellite_vegetation(
    lat: float,
    lon: float,
    crop: str = "wheat",
    days_after_sowing: int = 25,
    et0_mm_day: float = 2.8,
) -> SatelliteVegetationIndex:
    """
    Estimates NDVI/NDRE-like indicators and soil texture from geographic and crop-stage heuristics.
    """
    # 1. Phenological vegetation growth model normalized to crop cycle duration
    crop_cycle_days = {
        "wheat": 125.0,
        "rice": 130.0,
        "maize": 110.0,
        "mustard": 120.0,
        "gram": 115.0,
        "sugarcane": 330.0,
    }.get(crop.lower().strip(), 120.0)
    scale = 120.0 / crop_cycle_days
    tau = max(1.0, min(days_after_sowing * scale, 120.0))
    if tau <= 15:
        base_ndvi = 0.18 + (tau / 15.0) * 0.15
    elif tau <= 60:
        base_ndvi = 0.33 + ((tau - 15) / 45.0) * 0.42
    elif tau <= 90:
        base_ndvi = 0.75 - ((tau - 60) / 30.0) * 0.10
    else:
        base_ndvi = 0.65 - ((tau - 90) / 30.0) * 0.35

    # 2. Coordinate microclimate & evaporative demand (ET0) modulation
    et0_factor = max(0.92, min(1.04, 1.0 - max(0.0, et0_mm_day - 5.0) * 0.02))
    geo_factor = (1.0 + 0.05 * math.sin(lat * 0.1) * math.cos(lon * 0.1)) * et0_factor
    ndvi = round(max(0.12, min(0.88, base_ndvi * geo_factor)), 2)

    # NDRE (Normalized Difference Red Edge): highly correlated with chlorophyll & N-uptake
    ndre = round(max(0.08, min(0.65, ndvi * 0.68)), 2)

    # 3. Regional soil-texture heuristics (no SoilGrids lookup)
    # Sandy loam (Gangetic): clay 18-28%, CEC 14-22; Black clay (Deccan): clay 45-60%, CEC 35-55
    is_deccan = (lat < 22.0 and lon < 80.0) or (18.0 <= lat <= 22.0 and 73.0 <= lon <= 79.0)
    if is_deccan:
        clay_pct = round(48.5 + 4.0 * math.sin(lat), 1)
        bulk_density = 1.25
        cec = round(42.0 + 3.0 * math.cos(lon), 1)
    else:
        clay_pct = round(24.0 + 3.5 * math.sin(lat + lon), 1)
        bulk_density = 1.38
        cec = round(18.5 + 2.0 * math.cos(lat), 1)

    # 4. Actionable agronomic classification
    if ndvi >= 0.60:
        status_en = "Modeled high crop vigor"
        status_hi = "अनुमानित सघन फसल विकास"
        action_en = "The model suggests high vigor. Check the actual crop and follow the agronomist-reviewed plan; do not adjust nitrogen from this estimate alone."
        action_hi = "मॉडल में फसल का विकास अच्छा लगता है। असली फसल की जाँच करें; केवल इस अनुमान से यूरिया की मात्रा न बदलें।"
    elif ndvi >= 0.35:
        status_en = "Modeled moderate crop vigor"
        status_hi = "अनुमानित सामान्य विकास"
        action_en = "The model suggests moderate vigor. Check field moisture and crop condition before changing irrigation or fertilizer."
        action_hi = "मॉडल में सामान्य विकास का अनुमान है। सिंचाई या खाद बदलने से पहले खेत की नमी और फसल देखें।"
    else:
        status_en = "Modeled low crop vigor"
        status_hi = "अनुमानित कम फसल विकास"
        action_en = "The model suggests low vigor, not a detected deficiency. Inspect the field for weeds, waterlogging or other stress and consult an agronomist before adding inputs."
        action_hi = "मॉडल में कम हरियाली का अनुमान है, कमी की पुष्टि नहीं। खेत में खरपतवार, जलभराव या अन्य समस्या देखें और खाद से पहले विशेषज्ञ से पूछें।"

    return SatelliteVegetationIndex(
        ndvi=ndvi,
        ndre=ndre,
        crop_vigor_status=status_en,
        crop_vigor_status_hi=status_hi,
        satellite_name="Crop-stage and regional soil model (not satellite observations)",
        resolution_meters=10.0,
        soilgrids_clay_pct=clay_pct,
        soilgrids_bulk_density_g_cm3=bulk_density,
        soilgrids_cec_mmol_kg=cec,
        remote_sensing_action_en=action_en,
        remote_sensing_action_hi=action_hi,
    )
