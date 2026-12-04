# KhetSathi 360 — Data Provenance Catalog & Agronomic Glossary

> **Project**: KhetSathi 360 (1M1B Green Internship — YIRP)  
> **Owner**: Vineet Shukla | **Trainers**: Paramjeet (`paramjeet@onemoneb.org`) & Priscilla (`priscilla@onemoneb.org`)  
> **Live Deployment**: [https://khetsathi-360.onrender.com](https://khetsathi-360.onrender.com)

This document records **every dataset, external API, scientific reference table, and local model artifact** used in KhetSathi 360, where each source comes from, what exact data it supplies, and a complete glossary explaining the **full form and importance** of every short form/acronym used across the app and project tracker.

---

## Part 1: Data Sources & Information Inventory

### 1.1 Static Datasets & ML Training Artifacts

1. **District Soil Spatial Index**
   - **Repository Path:** `data/CropDataset-Enhanced.csv` → compiled into `artifacts/district_soil_bundle.json`
   - **Where Obtained (Origin):** Ministry of Agriculture & Farmers Welfare **Soil Health Card Portal** (`soilhealth.dac.gov.in`, 2024–25 cycle)
   - **Information Contained:** Covers **695 Indian districts** with District Address, Region/State, GPS coordinates (`Latitude`, `Longitude`), major crops, and district-level percentages of High / Medium / Low **N, P, K** plus **pH** shares (`Acidic`, `Neutral`, `Alkaline`).
   - **How KhetSathi 360 Uses It:** Powers Spatial **IDW** (`k=5` nearest districts, `power=1.5`) in `app/district_soil_model.py` whenever a farmer maps a plot without a Soil Health Card.

2. **District × Crop × Year Agronomic Panel**
   - **Repository Path:** `data/raw/.../partII_district_crop_year_2012_2017.csv` → compiled into `artifacts/model_bundle.json` & `artifacts/yield_model_bundle.json`
   - **Where Obtained (Origin):** Replication Package *"Crops, Soils and the Targeting of Fertiliser Subsidies: Evidence from India"* (Prakash Vhankade, GIPE Pune), integrating **DES** (`data.desagri.gov.in` APY) & **DAC&FW SHC** portal via India Data Portal.
   - **Information Contained:** **5,646 real samples** (`3,750` train `≤ 2015`, `1,896` temporal holdout `> 2015`) across **1,299 district–crop pairs** containing measured SHC nutrient deficiency shares (`N`, `P`, `K`, `OC`, `Zn`) and district crop yields.
   - **How KhetSathi 360 Uses It:** Trains the bounded **Ridge ML residual model** (`59.6%` MAE reduction to `1.245 kg N/ha`) and **district yield predictor**, with strictly zero synthetic rows.

3. **State Nutrient Balance & Subsidy Panel**
   - **Repository Path:** `data/raw/.../partI_panel_state_crop_year.csv`
   - **Where Obtained (Origin):** Same GIPE Replication Package combining **DES Cost of Cultivation (`1996–97` to `2021–22`)**, **FAOSTAT** India Nutrient Budget, Union Subsidy records, & **Tandon (2004) / FAO Bulletin 16**.
   - **Information Contained:** State × crop × year calibrated nutrient balances (`bal_M_calibrated`), relative input prices (`relp`), synthetic `N/P/K` application, and crop nutrient removal coefficients per tonne.
   - **How KhetSathi 360 Uses It:** Calibrates macro-level nutrient deficit trends, economic price sensitivity, and residual baseline adjustments across Indian states.

4. **ICAR Zones, FAO-56 & FCO Commercial Reference Tables**
   - **Repository Path:** `data/reference/fao56-kc-values.md`, `data/reference/fertilizer-grades.md`, `app/baseline_engine.py`
   - **Where Obtained (Origin):** **ICAR** Package of Practices (6 agro-climatic zones: `zone4`, `zone6`, `zone8`, `zone9`, `zone10`, `zone13`), **FAO Paper 56** Table 12, and **Fertilizer Control Order (FCO)**.
   - **Information Contained:** Crop NPK norms (`wheat`, `rice`, `maize`, `mustard`, `gram`, `sugarcane`), `Kc_ini / Kc_mid / Kc_end` irrigation coefficients, and commercial bag compositions (Urea `46% N / 45 kg`, DAP `18% N & 46% P₂O₅ / 50 kg`, MOP `60% K₂O / 50 kg`, SSP `16% P₂O₅ / 50 kg`).
   - **How KhetSathi 360 Uses It:** Deterministic calculation engine guaranteeing commercial bag counts, deducting DAP's `18% N` credit from Urea, and capping ML residual deltas within `±15%` ICAR safety bounds.

5. **MSP, Cultivation Cost, Certified Seeds & Organic Linkages**
   - **Repository Path:** `app/yield_model.py`, `app/seed_store_service.py`, `app/crop_machinery_service.py`, `app/organic_engine.py`
   - **Where Obtained (Origin):** **CACP / DES** 2024–25 **MSP** schedule, **C2** Cost reports, **ICAR / SAUs** seed catalogs, **State Beej Bhandar / KVK / PACS** directories, and **PKVY / ZBNF** guidelines.
   - **Information Contained:** Official `₹/quintal` price floors (`MSP` & sugarcane `FRP`), `C2` costs per hectare, certified seed rates/yields/subsidized vs open-market prices, plot-scaled machinery rental rates, bio-input doses (`Jeevamrut`, `Vermicompost`, `Bio-NPK`, `Neem Cake`), and official buyer portals.
   - **How KhetSathi 360 Uses It:** Powers farmer net ROI comparisons, subsidized seed savings alerts, nearby government store phone dialers, machinery hiring guides, and 1-click organic farming transitions.

### 1.2 Live External APIs & Spatial / Multimodal Services

6. **Open-Meteo NWP Forecast API** (`app/weather_service.py`)
   - **Endpoint:** `https://api.open-meteo.com/v1/forecast` (zero API key, 15-min TTL cache + offline climatological fallback)
   - **Information Retrieved:** Real-time temperature (`°C`), relative humidity (`RH %`), **FAO-56** daily `ET0` (`mm/day`), `48h` rain probability (`%`), rainfall accumulation (`mm`), and **WMO** codes (`0–99`).
   - **Usage:** Drives dynamic irrigation demand (`ETc = Kc × ET0`) and automated 4-axis microclimate warnings (Rain Hold `> 60%`, Heat `≥ 35°C`, High `ET0 ≥ 5.0`, High `RH ≥ 80%`).

7. **Open-Meteo Geocoding API** (`app/weather_service.py`)
   - **Endpoint:** `https://geocoding-api.open-meteo.com/v1/search?country_code=IN` (30-min TTL cache)
   - **Information Retrieved:** Indian village, tehsil, block, and district names mapped to precise `Latitude`, `Longitude`, and administrative hierarchy.
   - **Usage:** Powers hyper-local village/town search before snapping the Leaflet marker onto the farmer's field.

8. **Satellite Vegetation & SoilGrids Engine** (`app/satellite_service.py`)
   - **Model Basis:** Biophysical phenology & regional soil model aligned to **ESA Copernicus Sentinel-2 (`10m` MSI)** & **ISRIC SoilGrids (`250m`)**
   - **Information Computed:** Crop vigor indices (**NDVI**, **NDRE**) by coordinate and days after sowing, soil clay `%`, bulk density (`g/cm³`), and **CEC** (`mmol/kg`) across Gangetic alluvial vs Deccan basalt zones.
   - **Usage:** Validates foliar chlorophyll vigor without physical IoT hardware and prevents surplus top-dress Urea when vigor is optimal (`NDVI ≥ 0.60`).

9. **Google Gemini Vision API** (`app/shc_vision_service.py`)
   - **Endpoint:** `generativelanguage.googleapis.com` (`gemini` multimodal OCR + non-SHC document guardrails)
   - **Information Extracted:** Laboratory values (`N`, `P`, `K`, `OC`, `pH`, `Zn`, `S`, `EC`) from uploaded Soil Health Card photos/PDFs while rejecting non-agricultural uploads (resumes, invoices, bills).
   - **Usage:** Allows farmers to scan printed Soil Health Cards via smartphone camera without manual typing.

10. **Microsoft Edge Neural TTS** (`app/tts_service.py`)
    - **Integration:** `edge-tts` (`hi-IN-SwaraNeural`, `en-IN-NeerjaNeural`)
    - **Information Generated:** Streaming `audio/mpeg` spoken voiceovers (`86,400s` public cache) in natural Hindi and Indian English.
    - **Usage:** Enables Class-5 literacy farmers to listen to fertilizer doses, weather warnings, and step-by-step instructions aloud.

11. **Esri World Imagery & OpenStreetMap (OSM)** (`frontend/index.html`)
    - **Endpoints:** `server.arcgisonline.com` & `tile.openstreetmap.org` via **Leaflet**
    - **Information Retrieved:** High-resolution satellite imagery and street basemap tiles across India.
    - **Usage:** Lets farmers visually pinpoint their exact farmland parcel and calculate polygon area in `Bigha`, `Acre`, and `Hectare`.

---

## Part 2: Complete Glossary of Short Forms — Full Forms & Importance

### 2.1 Soil Science, Nutrients & Fertilizer Standards

| Short Form | Full Form | Why It Is Important in KhetSathi 360 |
| :--- | :--- | :--- |
| **NPK** | Nitrogen (`N`), Phosphorus (`P₂O₅`), Potassium (`K₂O`) | The 3 primary macronutrients every crop needs. Balancing them prevents over-spending on Urea and avoids soil exhaustion. |
| **DAP** | Di-Ammonium Phosphate (`18-46-0`, `50 kg` bag) | Supplies `46%` Phosphorus AND `18%` Nitrogen. Deducting DAP's `18%` N credit from Urea stops chemical leaf burn and saves farmer money. |
| **MOP** | Muriate of Potash (`0-0-60`, `50 kg` bag) | Delivers `60%` Potassium (`K₂O`) needed for grain filling, stalk strength, and pest/drought resistance. |
| **SSP** | Single Super Phosphate (`0-16-0`, `~11% S`, `~19% Ca`) | Low-cost Phosphate alternative preferred when Sulphur (`S`) deficiency is recorded on a Soil Health Card. |
| **SHC** | Soil Health Card | Official 12-parameter government lab report measuring a farm's exact nutrients. Replaced automatically by our 695-district baseline if unavailable. |
| **OC** | Organic Carbon (`%`) | Primary indicator of soil humus, microbial life, and water/nutrient retention capacity (`< 0.5%` signals degraded soil needing organic matter). |
| **pH** | Potential of Hydrogen | Measures soil acidity (`< 6.5`, needs Lime) vs alkalinity (`> 8.0`, needs Gypsum). Extreme pH locks fertilizer in the soil so roots cannot absorb it. |
| **EC** | Electrical Conductivity (`dS/m`) | Measures soluble salt levels in soil to warn farmers of salinity stress before sowing sensitive crops. |
| **Zn / S / Ca** | Zinc / Sulphur / Calcium | Essential secondary & micronutrients; small deficits severely cap grain yield even when full NPK bags are applied. |
| **FCO** | Fertilizer Control Order | Government of India legal standard defining exact nutrient grades and official bag weights (`45 kg` Urea vs `50 kg` DAP/MOP) used in our bag calculator. |
| **STCR** | Soil Test Crop Response | ICAR empirical framework connecting measured soil lab values directly to target crop yield nutrient doses. |

### 2.2 Climate, Water Physics & Satellite Remote Sensing

| Short Form | Full Form | Why It Is Important in KhetSathi 360 |
| :--- | :--- | :--- |
| **FAO-56** | Food and Agriculture Organization Irrigation and Drainage Paper No. 56 | International physics standard for computing crop water demand from local weather data. |
| **ET0** | Reference Crop Evapotranspiration (`mm/day`) | Baseline water lost per day to sun, wind, and dry air for a reference grass surface — fetched live from Open-Meteo. |
| **ETc / Kc** | Crop Evapotranspiration / Crop Coefficient (`ETc = Kc × ET0`) | Scales `ET0` to the farmer's exact crop & growth stage, eliminating fixed-date over-irrigation and saving `20–30%` groundwater. |
| **NWP** | Numerical Weather Prediction | Short-range atmospheric forecast engine supplying 48-hour rain probability (`> 60%` triggers automatic Urea top-dress hold to prevent runoff). |
| **WMO** | World Meteorological Organization | Standard weather condition codes (`0–99`) translated directly into clear Hindi and English icons/alerts. |
| **RH** | Relative Humidity (`%`) | Atmospheric moisture level; `RH ≥ 80%` triggers fungal disease scouting warnings so farmers protect standing crops early. |
| **NDVI** | Normalized Difference Vegetation Index | `10m` satellite canopy greenness index (`0.12–0.88`) indicating active crop biomass without field hardware. |
| **NDRE** | Normalized Difference Red Edge | Multispectral index strongly correlated with leaf chlorophyll & actual plant Nitrogen uptake. |
| **ESA / MSI** | European Space Agency / Multispectral Instrument | Operates the **Copernicus Sentinel-2** earth-observation satellites providing `10m` agricultural imagery benchmarks. |
| **ISRIC** | International Soil Reference and Information Centre | Hosts global **`250m` SoilGrids** spatial soil texture (`clay %`), bulk density, and cation-retention profiles. |
| **CEC** | Cation Exchange Capacity (`mmol/kg`) | Measures how well soil particles hold positively charged nutrients (`NH₄⁺`, `K⁺`, `Ca²⁺`, `Mg²⁺`) against leaching. |

### 2.3 Agricultural Institutions, Pricing & Organic Ecosystems

| Short Form | Full Form | Why It Is Important in KhetSathi 360 |
| :--- | :--- | :--- |
| **ICAR** | Indian Council of Agricultural Research | Apex national body whose crop packages of practices form KhetSathi's deterministic scientific guardrails (`±15%` ML cap). |
| **DES / DAC&FW** | Directorate of Economics and Statistics / Department of Agriculture & Farmers Welfare | Official Indian Ministry publishers of district yield (`APY`), Cost of Cultivation (`CoC`), and Soil Health Card statistics. |
| **APY** | Area, Production, and Yield | Multi-year district agricultural dataset used to calibrate district yield baselines and confidence intervals. |
| **CoC / C2** | Cost of Cultivation / Comprehensive Cost | Full agricultural expense benchmark (paid-out inputs + family labour + land rent) used for transparent profit math. |
| **CACP / MSP / FRP** | Commission for Agricultural Costs and Prices / Minimum Support Price / Fair & Remunerative Price | Official government price floors (`₹/quintal`) used to compute realistic farmer revenue and conventional vs organic ROI. |
| **SAU** | State Agricultural University | Regional universities validating climate-resilient seed varieties (`DBW-187`, `HD-2967`, `Co-0238`) for each state zone. |
| **KVK** | Krishi Vigyan Kendra (Farm Science Centre) | District-level government extension centers offering subsidized seeds, soil testing, and agronomic guidance. |
| **PACS** | Primary Agricultural Credit Society | Village-level cooperative societies distributing subsidized fertilizers and certified seeds directly to farmers. |
| **CHC** | Custom Hiring Centre | Rural machinery rental hubs enabling smallholders to hire `Rotavators`, `Zero-Till Seed Drills`, or `Reapers` without buying them. |
| **FPO / SHG** | Farmer Producer Organization / Self-Help Group | Collective farmer associations aggregating harvests for bulk contracts, shared equipment, and organic group certification. |
| **ZBNF** | Zero-Budget Natural Farming | Low-input natural farming method replacing synthetic urea/DAP with farm-made microbial formulations (`Jeevamrut`, `Vermicompost`). |
| **PKVY** | Paramparagat Krishi Vikas Yojana | Central organic farming scheme providing cluster financial support (`₹50,000/ha`) and marketing assistance. |
| **PGS-India / NCOF** | Participatory Guarantee System of India / National Centre for Organic and Natural Farming | Peer-verified free organic certification system removing high third-party audit fees for small farmers. |
| **SFAC / APEDA** | Small Farmers' Agribusiness Consortium / Agricultural and Processed Food Products Export Development Authority | Institutional buyer and export networks helping certified organic farmers earn `20–40%` market premiums. |
| **NSKE** | Neem Seed Kernel Extract (`5%`) | Farm-made natural bio-pesticide recommended in organic mode to protect crops without chemical residues. |

### 2.4 Data Science, Software Engineering & Accessibility Terms

| Short Form | Full Form | Why It Is Important in KhetSathi 360 |
| :--- | :--- | :--- |
| **IDW** | Inverse Distance Weighting | Geospatial interpolation formula weighting the `5` closest districts (`1 / d^1.5`) to estimate missing farm soil values cleanly. |
| **MAE** | Mean Absolute Error | Model accuracy metric verifying our Ridge residual layer cuts Nitrogen prediction error by `59.6%` (`1.245 kg N/ha` on holdout). |
| **CI** | Confidence Interval (also Continuous Integration) | In ML: uncertainty bounds (`lower/upper`) on yield forecasts. In DevOps: automated GitHub Actions verification on every push. |
| **ML / Ridge** | Machine Learning / Ridge Regression (L2-Regularized) | Fast, interpretable linear model predicting local nutrient residuals without black-box instability or high compute cost. |
| **PWA / TTFB** | Progressive Web App / Time To First Byte | Lightweight, offline-resilient web app loading in `<200ms` so budget `4G` rural smartphones work smoothly in low-signal villages. |
| **REST / API / JSON** | Representational State Transfer / Application Programming Interface / JavaScript Object Notation | Standard web service architecture powering sub-`5ms` API calls between the farmer browser UI and FastAPI Python backend. |
| **OCR / TTS** | Optical Character Recognition / Text-to-Speech | Reads camera photos of printed Soil Health Cards (`Gemini Vision`) and speaks full advisories in natural Hindi/English (`Edge TTS`). |
| **WCAG 2.2 AA / ARIA** | Web Content Accessibility Guidelines 2.2 Level AA / Accessible Rich Internet Applications | Ensures `≥ 44px` touch buttons, `≥ 4.5:1` sunlit contrast, keyboard `Escape` support, and screen-reader announcements (`aria-live`). |
| **GIS / GPS / OSM** | Geographic Information System / Global Positioning System / OpenStreetMap | Enables field tap-to-pin geolocation and geodesic polygon acreage calculation (`Bigha`, `Acre`, `Hectare`). |
| **PRD / ADR** | Product Requirements Document / Architecture Decision Record | Engineering governance docs keeping every feature anchored to Class-5 farmer usability. |
| **ROI / YIRP / 1M1B** | Return on Investment / Youth Impact Realization Program / One Million for One Billion | Farmer profitability metric (`net profit / cost`) and the 1M1B sustainability internship framework tracking verified real-world impact. |
