# Data, evidence and limitations

This is the current evidence inventory. A source mentioned in code is not proof of permission to redistribute it, independent provenance verification, actual provider connectivity or field validation.

## Committed inputs

| Asset | Current use | Limitation |
|---|---|---|
| `data/CropDataset-Enhanced.csv` and `artifacts/district_soil_bundle.json` | District coordinates and nutrient-category percentages used by spatial inverse-distance weighting (IDW). Bundle contains 695 records. | Regional aggregate estimates, not individual plot measurements. Exact upstream release, license and transformations require documentation. |
| `data/reference/`, `app/baseline_engine.py` | Fertilizer grade, crop-calendar and FAO-56 coefficient references; static crop/zone rules. | These are implemented reference heuristics, not an ICAR endorsement or certified prescriptions. |
| `artifacts/model_bundle.json`, `artifacts/metadata.json` | Bounded Ridge nitrogen residual. Metadata records 5,646 records, 3,750 train and 1,896 temporal holdout. | Raw district/crop/year and state/crop/year panels are not tracked; the target is calculated from rules, not independently observed optimal doses. |
| `artifacts/yield_model_bundle.json` | Historical district/crop estimates and model ranges for yield/ROI scenarios. | Not a calibrated field forecast; price, cost and yield vary by season and farm. |
| `data/voice_intents_dataset.csv`, `data/symptom_knowledge_base.json`, voice model artifacts | Generated text phrases, entity repair, intent classification and symptom triage. | Not recorded farmer speech or a validated crop-disease diagnosis dataset. |

The training code expects raw files beneath `data/raw/Replication data and code for How Much Does Soil I/`. See `ml_pipeline/train.py` for the exact filenames and preprocessing. These raw files are intentionally ignored by Git. Verify permission and obtain the correct source files before reproducing the full training or evaluation. Do not generate substitute rows and report them as real farm data.

## Evaluation interpretation

The previous project documentation reported the following benchmarks. These are not impact results and are not a fresh full rerun.

| Check | Earlier reported result | Correct interpretation |
|---|---|---|
| Nitrogen residual temporal holdout | MAE 1.245 kg N/ha vs zero-residual baseline 3.084; ~59.6% lower error | Match to a **constructed bounded residual reference**, not actual N applied, fertilizer savings, profit or yield improvements. Full rerun requires missing raw inputs. |
| Per-zone error | max MAE 3.822 kg N/ha | Same constructed target, sliced by zone. |
| District IDW | N-low MAE 19.30 vs 34.85 aggregate baseline | Aggregate district percentage-point prediction benchmark, not a soil-test accuracy claim for a field. |
| Yield interval check | 100% | Evaluator checks that predicted value is inside its own interval on selected crop/district combinations. This is an internal consistency check, not measured held-out ground-truth interval coverage. |
| Intent classifier | macro-F1 0.9736 | Generated held-out text phrases; no ASR accuracy, dialect coverage or field UX evidence. |
| Lexicon / symptom triage | 100% on small phrase checks | Fixed noisy-word / paraphrase examples; not general clinical or agronomic accuracy. |

Commands:

```bash
python scripts/quality_gate.py              # format, lint, regression tests
python -m ml_pipeline.evaluate              # full model checks; needs uncommitted raw panels
```

Review the implementation in `ml_pipeline/evaluate.py`; the software gate is not a field experiment. Document actual test run dates and metrics rather than replacing historical claims with unverified ones.

## Live vs modeled sources

| Component | Runtime data behavior |
|---|---|
| Weather | Optional WeatherAPI, Open-Meteo, MET Norway and NASA POWER fallback paths; seasonal climatology if providers fail. A forecast is not a field observation. |
| District soil | Local IDW/district baseline; entered SHC values may override estimates. |
| Vigor and texture | Deterministic crop-stage/coordinates/ET0 model and regional soil heuristics. No Sentinel-2 imagery or SoilGrids raster is queried by this service. The basemap tiles are a separate visualization. |
| SHC OCR | Configured Gemini Vision may extract uploaded values; a fallback supplies regional estimates. Missing OCR values can be imputed; verify against the original card before using them. |
| Mandi | Configured data.gov.in Agmarknet query, coordinator-entered spot quotes and static reference prices. A benchmark is not a confirmed selling price. |
| Seeds, machinery, organic | Embedded reference tables and directory/price/scenario estimates; not verified stock, availability, eligibility or guaranteed subsidy. |
| Voice | Configured ASR, LLM, translation and network speech providers; local text model/rule fallback. No claim of fully offline voice. |

See [API/integration guide](API-CATALOG.md) for component-level paths and [field research protocol](FIELD-RESEARCH-PROTOCOL.md) for proposed impact validation.

## Glossary

- **SHC:** Soil Health Card. **NPK:** nitrogen, phosphorus and potassium; fertilizer calculations use N, P₂O₅ and K₂O quantities.
- **DAP / Urea / MOP:** commercial fertilizers containing nitrogen/phosphate, nitrogen, and potash respectively. DAP contributes nitrogen as well as phosphate.
- **ET₀ / ETc / Kc:** reference evapotranspiration, crop evapotranspiration, and crop coefficient (ETc = Kc × ET₀).
- **NDVI / NDRE:** normalized difference vegetation/red-edge indices; here *modeled analogues*, not observed pixels.
- **IDW / MAE:** inverse-distance weighting and mean absolute error.
- **MSP / FRP / APMC:** minimum support price, fair and remunerative price, agricultural produce market committee. The displayed benchmarks are not live trade guarantees.
- **FPO / KVK:** Farmer Producer Organization / Krishi Vigyan Kendra.
