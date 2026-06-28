# Mutuka Automotive — Vehicle Valuation & Decision-Support System

**ITSCA2 — Scientific Computing with Python · Project 2.** A specification-based,
first-level vehicle valuation and decision-support tool built from
`car_pricing_datasets.csv` (205 vehicles × 26 specification features; target = `price`).
Because the data describes specifications and price but not mileage, age, condition,
service or accident history, the system is treated as a first-level valuation and
decision-support tool rather than a full market valuation.

## Repository layout

- **`eduvos_itsca2/`** — the project's own Python library:
  - *Analysis layer* — `dataprep` (data cleaning + spec-similarity imputation),
    `mutuka` (the `MutukaProject` shared pipeline: economic segmentation, price bands,
    use-case segments, model features), `plotting` (Matplotlib helpers).
  - *Document-generation layer* — `report`, `slides`, `impress`, `weave` build the
    branded report and panel deck straight from the executed notebooks.
- **`ITSCA2-Project2-Q1..Q4.ipynb`** — the analysis, one notebook per question, marked
  with `@@<slot>` tags the compiler reads.
- **`car_pricing_datasets.csv`** — the dataset.
- **`compile_report.py`** — builds the report (ODT/PDF) and deck (ODP/PDF) from the notebooks.
- **`build/`** — the generated deliverables (report, presentation, and the single
  submission PDF).
- **`mutuka_valuation/`** — optional Odoo dashboard addon and integration scripts.

## Building the documents

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python compile_report.py            # -> build/ITSCA2-Project2-*.pdf
```

PDF rendering uses headless LibreOffice, which must be installed.

## Method at a glance

- **Q1 — Data quality & EDA:** spelling-canonicalised, spec-similarity imputation
  (validated by a leave-one-out price check), then interpreted distributions/correlations.
- **Q2 — Segmentation:** StandardScaler + KMeans economic segments and interpretable
  use-case segments, turned into budget→premium price bands.
- **Q3 — Modelling:** Linear, Random Forest, Gradient Boosting and MLP compared;
  Random Forest is best (MAE ≈ R34k, R² ≈ 0.82), with an error/trust-boundary analysis.
- **Q4 — Panel presentation:** synthesis, acceptable-error range, risk-based decision
  rules, and a deployment recommendation.

Author: **Jacobus Erasmus** · Eduvos · 2026.
