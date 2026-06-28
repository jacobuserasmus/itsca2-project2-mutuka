# eduvos_itsca2 — ITSCA2 Project 2 report & presentation toolkit

Branded **Eduvos / Mutuka Automotive** toolkit that builds the Project 2 **Writer report**
(ODT + PDF) and **panel presentation** (offline HTML + PDF handout) straight from your Jupyter
notebook. You push code, Matplotlib figures, pandas DataFrames and conclusions into **named slots**
with one-liners — no copy-pasting screenshots.

## Why it looks the way it does
- **Eduvos coversheet** (page 1) = the academic submission requirement (pre-filled with your details).
- **Mutuka Automotive cover + body** = the corporate consultant report (logo, *"Drive Value, Drive
  Trust."*, electric-blue accent `#0057A8`, navy `#15305B`).
- **Question callouts** quote the brief verbatim (`QUESTION 1.1 · 5 MARKS`) so the questions are
  unmistakable and separate from your analysis.
- **Harvard referencing** throughout (in-text `(Author, Year)` + hanging-indent list).

## Setup (project-local venv, kept off Google Drive sync)
```bash
python3 -m venv ~/.venvs/itsca2
~/.venvs/itsca2/bin/pip install matplotlib pandas Pillow jupyter
# run Jupyter with this kernel, from the Projects folder so `import eduvos_itsca2` resolves:
~/.venvs/itsca2/bin/jupyter notebook
```
Rendering ODT→PDF and the slide handout uses your installed **LibreOffice** and **Google Chrome**
(both already present) — nothing else to install.

## Report — fill the template from the notebook
```python
import eduvos_itsca2 as ev

rpt = ev.Report("Project 2 - Templates/ITSCA2-Project2-Report-Template.ott")
rpt.text("intro", "This report develops a first-level valuation tool for Mutuka Automotive ...")
rpt.text("q1.1.approach", "We define success as predictions within R3 000 of the sale price ...")
rpt.code("q1.1", In[7])                       # paste a notebook cell's source
rpt.figure("q1.3", fig, caption="Figure 1. Price distribution.")   # a matplotlib figure/axes
rpt.table("dataset.profile", df.describe().round(1).reset_index())  # a pandas DataFrame
rpt.text("q1.3.interpret", "Price is right-skewed; engine power tracks price most closely.")
out = rpt.build("ITSCA2-Project2-Final.odt")  # -> .odt + .pdf, TOC auto-filled
print("left to fill:", out["missing"])        # any slots you haven't touched
```

### Slot names (anchors)
Per analytical sub-question `q1.1 … q3.4`: `text:qX.Y.approach`, `code:qX.Y`, `figure:qX.Y`,
`text:qX.Y.interpret`. Document-level: `text:intro`, `table:dataset.profile`, `text:conclusion`,
`text:ai`, `text:references.extra`. Q4 (the presentation) sub-answers: `text:q4.1 … text:q4.5`.
Unfilled slots stay visible in the doc as dashed reminders.

## Presentation — push a figure + conclusion onto a named slide
```python
deck = ev.Deck(date="22 June 2026")           # presenter/student default to your details
deck.slide("eda", figure=eda_fig, conclusion="Price is right-skewed; HP is the strongest driver.")
deck.slide("performance", figure=metrics_fig, conclusion="Best model: MAE R2 800 on held-out data.")
deck.slide("recommendation", bullets=["Decision support with partial automation", "Auto-value the reliable majority"])
deck.build("ITSCA2-Project2-Presentation.html")   # -> offline .html + PDF handout
```
Slide ids: `title, agenda, about, objective, data, eda, segments, categories, modelling,
performance, trust, rules, recommendation, qa`. Open the HTML in any browser (or host it):
**← →** navigate, **S** speaker notes (with time budgets), **F** fullscreen.

## Odoo dashboard (live panel demo) + one-call fan-out
The same outputs can feed an **Odoo** dashboard. The connector runs in `dry_run` (prints payloads)
until your instance is live — see `../Project 2 - Templates/Odoo-Dashboard-Specification.md`.
```python
odoo = ev.Odoo(dry_run=True)                 # later: ev.Odoo(url, db, user, api_key, dry_run=False)
odoo.load_vehicles(df_clean)                 # L1 data
odoo.push_metrics({"MAE": 2800, "R2": 0.89}) # L3 KPIs
odoo.create_scenario(horsepower=120, engine_size=130)   # L4 live what-if

# fan one analysis output out to report + deck + odoo at once:
proj = ev.Project(report=rpt, deck=deck, odoo=odoo)
proj.dataset(df_clean)                                  # report table + odoo vehicles
proj.figure("q1.3", fig, slide="eda", conclusion="Price is right-skewed.")
proj.metrics({"MAE": 2800, "R2": 0.89})                 # odoo KPIs + deck performance slide
```

## Regenerate the blank templates
```python
ev.build_template("Project 2 - Templates/ITSCA2-Project2-Report-Template.ott")
ev.build_deck_template("Project 2 - Templates/ITSCA2-Project2-Presentation.html")
```

## Notes
- Prefer the **course-book / module-guide** stack for the analysis: pandas, NumPy, Matplotlib, and
  scikit-learn for Q3 modelling.
- Editable docs use the **Carlito** font (Calibri-metric, installed). Brand colours/details live in
  `eduvos_itsca2/brand.py` — change them in one place.
- For the live panel, see `../Project 2 - Templates/Odoo-Feasibility-Assessment.md` (Odoo dashboard
  option).
