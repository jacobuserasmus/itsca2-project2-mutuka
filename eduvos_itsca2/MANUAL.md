# `eduvos_itsca2` — API Manual

Full per-method reference for the ITSCA2 Project 2 toolkit. For the 60-second quickstart see
[`README.md`](README.md).

There are **two ways to author** the report and deck — pick one (they can be mixed):

1. **Tagged notebooks + a generator (recommended).** Mark notebook cells with `@@<slot>` and run
   **`compile_report.py`**; it executes the notebooks and pours the *real* outputs (DataFrames,
   figures, formatted markdown) into the documents. No hand-copying. → **[Part A](#part-a)**.
2. **Imperative API.** Call `rpt.text(...)`, `rpt.figure(...)`, `deck.slide(...)` yourself for full
   control or for computed/one-off content. → **[Part B](#part-b)**.

Ready-to-fill tagged notebooks already exist: `ITSCA2-Project2-Q1.ipynb` … `-Q4.ipynb`.

---

<a name="part-a"></a>
# Part A — Tag-based authoring (recommended)

## A1. The idea

You never copy code or paste a pandas table. You **tag a cell** with `@@<slot>`; the generator runs
the notebook, captures that cell's executed output, and drops it into the matching slot:

| Cell content | Tag namespace | Becomes in the document |
|---|---|---|
| Markdown prose | `@@text:<slot>` | formatted report text (headings, **bold**, *italics*, `code`, bullets, links) |
| Cell **source** | `@@code:<slot>` | a **syntax-coloured** monospaced code block |
| Cell source — *pointer only* | `@@coderef:<slot>` | a short *"full code is in the accompanying notebook"* note instead of the code (for long cells) |
| A **figure** output | `@@figure:<slot>` | an embedded image (falls back to a table if the cell output is a DataFrame) |
| A **DataFrame** output | `@@table:<slot>` | a branded table — captured from the real output |
| A figure/conclusion/bullets | `@@slide:<id>[.figure\|.conclusion\|.bullets]` | content on a deck slide |

> **Long cells — reference the notebook instead of dumping the code.** Swap `@@code:q1.2` for
> `@@coderef:q1.2` and the report shows a one-line *"full code is in the accompanying notebook
> «file» — «first comment line»"* note instead of the whole listing. Keep `@@figure:`/`@@table:` on the
> same cell so the **outputs** still come through. Embedded code (`@@code:`) is syntax-coloured
> (keywords, strings, comments, numbers, builtins) in both the PDF and ODT.

`@@` was chosen because it is **inert in Markdown** and a **syntax error as bare Python** (so it only
ever lives in a comment) — no collision with the template's own `{{…}}` tokens.

## A2. Writing the tags

- **Markdown cell** — put the tag on its own line, then write below it:
  ```markdown
  @@text:q1.3.interpret

  Price is **right-skewed**, so we report `MAE` and weaker accuracy on the premium tail.
  ```
- **Code cell** — put the tag(s) in a comment. One cell can carry several tags, e.g. send its source
  to the code slot *and* its figure to the figure slot:
  ```python
  # @@code:q1.3
  # @@figure:q1.3
  # @@slide:eda.figure
  fig, ax = plt.subplots()
  ax.hist(df["price"], color=B.NAVY)
  ```
- A bare `@@intro` is shorthand for `@@text:intro`.

### Supported Markdown inside `@@text:` cells
`# / ## / ###` headings · `**bold**` · `*italic*` · `` `code` `` · `- ` / `* ` bullets · `[label](target)`
links. (Tables, images and code blocks come from *code-cell outputs*, not Markdown — that's the whole
point — so use the `@@table:` / `@@figure:` / `@@code:` tags for those.)

**Referencing the Odoo document.** Use a plain Markdown **link** — that is the element to reach for:

```markdown
@@text:q2.3.interpret

The live panel is detailed in the
[Odoo Dashboard Specification](../Project 2 - Templates/Odoo-Dashboard-Specification.md)
(and the [Feasibility Assessment](../Project 2 - Templates/Odoo-Feasibility-Assessment.md)).
```

It renders as a proper accent-coloured hyperlink in the Writer document. (Paths are relative to the
notebook; for a submission you may prefer to cite the document by name in the references instead.)

## A3. Generating the documents — `compile_report.py`

```bash
python compile_report.py                       # ALL four questions -> full report + deck
python compile_report.py ITSCA2-Project2-Q1.ipynb   # just Q1 (quick iteration)
python compile_report.py Q1.ipynb Q3.ipynb     # a subset
python compile_report.py --no-deck             # report only
python compile_report.py --no-exec Q1.ipynb    # use the notebook's already-saved outputs
python compile_report.py --out build/Draft.odt --deck build/Draft.html
```

It runs each notebook **in a fresh kernel first** (so captured tables/figures are always current),
then writes `build/ITSCA2-Project2-Report.odt` (+ PDF) and `…-Presentation.html` (+ PDF handout).

> **Why a generator and not a cell inside the notebook?** `jupyter nbconvert --execute` only writes a
> cell's outputs back to the `.ipynb` *after the whole run finishes*. A compile cell running mid-notebook
> would read a stale file and miss every table/figure. The generator side-steps this by executing the
> notebook itself.

### `ev.weave(...)` (the function `compile_report.py` calls)
```python
ev.weave(notebooks,                # str or list of .ipynb paths
         template="…/ITSCA2-Project2-Report-Template.ott",
         out_odt="build/ITSCA2-Project2-Report.odt",
         deck_out="build/ITSCA2-Project2-Presentation.html",  # or None
         execute=True)             # run the notebooks first (recommended)
# -> {"report": {...}, "deck": {...}, "filled": [...slots...], "deck_slides": [...]}
```

## A4. Running it from PyCharm

Two shared **run configurations** ship in `.idea/runConfigurations/` (they appear in the Run ▸ dropdown):

- **Compile Documentation** — runs `compile_report.py` with no arguments → the full report + deck.
- **Compile One Question** — same, with `Parameters = ITSCA2-Project2-Q1.ipynb`; edit the parameter to
  target a different question.

To compile **whatever notebook is open** with one click, add an *External Tool*
(Settings ▸ Tools ▸ External Tools ▸ +):

| Field | Value |
|---|---|
| Program | `$PyInterpreterDirectory$/python` |
| Arguments | `compile_report.py $FilePath$` |
| Working directory | `$ProjectFileDir$` |

Then right-click any `Q*.ipynb` ▸ *External Tools ▸ Compile This Notebook* (bind a shortcut if you like).

## A5. The shipped Q1–Q4 notebooks

Each `ITSCA2-Project2-Q‹n›.ipynb` is a tagged skeleton: the verbatim brief + marks per sub-question, a
small **runnable starter** (so it compiles to a real document immediately) and **TODO** markers where
*you* do the analysis and write the interpretation. The starters are pre-tagged, so as you replace them
your real tables/figures flow straight into the report and deck.

---

<a name="part-b"></a>
# Part B — Imperative API reference

---

## 1. Mental model

You never edit the `.odt` or the `.html` by hand. Instead:

- The **report** is a Writer template (`.ott`) full of named **slots** — tokens like
  `{{text:q1.3.interpret}}` or `{{figure:q1.3}}` shown in the document as dashed reminders. From the
  notebook you push content into a slot **by name**; on `build()` the toolkit replaces the token and
  renders ODT + PDF with the table of contents filled in.
- The **deck** is a self-contained offline HTML presentation with a fixed set of named **slides**
  (`eda`, `performance`, …). You push a figure / conclusion / bullets onto a slide **by id**.

So the whole workflow is: *analyse in pandas/Matplotlib → push the result into a named slot or slide
with one line → build*. Re-run as often as you like; it is idempotent.

```python
import eduvos_itsca2 as ev
B = ev.brand                       # brand colours & submission details
```

---

## 2. Setup

```bash
python3 -m venv ~/.venvs/itsca2
~/.venvs/itsca2/bin/pip install pandas numpy matplotlib scikit-learn Pillow jupyter nbformat
~/.venvs/itsca2/bin/jupyter notebook        # run from the Projects/ folder
```

- Run Jupyter **from the `Projects/` folder** so `import eduvos_itsca2`, `data/…` and
  `Project 2 - Templates/…` all resolve.
- Rendering to **PDF** uses your installed **LibreOffice** (report) and **Google Chrome / Chromium**
  (deck handout). Nothing else to install. Without them, pass `to_pdf=False` / `handout=False` to get
  the editable `.odt` / `.html` only.

---

## 3. `ev.Report` — fill the Writer report

```python
rpt = ev.Report("Project 2 - Templates/ITSCA2-Project2-Report-Template.ott")
```

`Report(template_path=None)` — loads the `.ott`. If the path is omitted or missing, it falls back to
the built-in template, so the class still works without the file.

Every push method returns `True` if the slot was found and filled, `False` if the slot name wasn't
found (the name is then recorded in `build()["missing"]` — see §3.6). All methods are safe to call in
any order; each slot can be filled **once** (a second push to the same slot is a no-op).

### 3.1 `rpt.text(key, value)`
Fills `{{text:<key>}}`. Blank lines (`\n\n`) in `value` become separate paragraphs.

```python
rpt.text("q1.3.interpret", "Price is right-skewed.\n\nEngine size is the strongest driver.")
```

### 3.2 `rpt.code(key, code, language="python")`
Fills `{{code:<key>}}` with a monospaced, indentation-preserving code block. `code` is a **string**
(not a function object). Handy source: paste a cell's source, or `In[7]` for the 7th executed cell.

```python
rpt.code("q1.2", "df['make'] = df['CarName'].str.split().str[0].str.lower()")
```

### 3.3 `rpt.figure(key, fig, caption=None, width_cm=None, dpi=150)`
Fills `{{figure:<key>}}` with a centred image + optional italic caption. `fig` may be a Matplotlib
**Figure or Axes**, raw PNG **bytes**, or a **path** to a PNG. Width defaults to the text width
(15 cm); height is derived to keep the aspect ratio.

```python
fig, ax = plt.subplots()
ax.hist(df["price"], color=B.NAVY)
rpt.figure("q1.3", fig, caption="Figure 2. Price distribution.")
```

> **One figure and one code block per sub-question.** The slots `figure:q1.3` and `code:q1.3` exist
> once each. If you have several charts for a question, combine them into one figure with
> `plt.subplots(2, 2, …)` for the report, and/or send extra charts to the deck.

### 3.4 `rpt.table(key, df, max_rows=12, index=False, caption=None)`
Fills `{{table:<key>}}` with a branded, zebra-striped table of the first `max_rows` rows. Set
`index=True` to include the DataFrame index as the first column.

```python
profile = df.describe().round(1).reset_index().rename(columns={"index": "stat"})
rpt.table("dataset.profile", profile, caption="Table 1. Numeric summary.")
```

### 3.5 `rpt.build(out_odt, to_pdf=True, fill_toc=True)`
Writes the `.odt`, renders the `.pdf`, and pre-fills the table of contents (one extra render pass).
Returns a dict:

```python
res = rpt.build("build/ITSCA2-Project2-Report.odt")
res["odt"]      # absolute path to the .odt
res["pdf"]      # absolute path to the .pdf  (None if to_pdf=False)
res["missing"]  # slot names you TRIED to fill but mistyped — see below
```

### 3.6 Progress checklist vs. typo check (important nuance)
`res["missing"]` only lists slots you **attempted to fill but whose name didn't match** — it's a typo
detector, *not* a list of unfinished slots. To see what's **still empty**, scan the leftover tokens:

```python
import re
remaining = sorted(set(re.findall(r"\{\{[^}]+\}\}", rpt.content)))
print(len(remaining), "slots still to fill")
```

Keep `res["missing"]` empty (every name you used was valid); shrink `remaining` to zero (or to the
slots you deliberately skip).

### 3.7 Report slot names

| Slot token | Filled with |
|---|---|
| `{{text:intro}}` | `rpt.text("intro", …)` — introduction / approach |
| `{{table:dataset.profile}}` | `rpt.table("dataset.profile", df)` |
| `{{text:q‹s›.approach}}` | approach & reasoning for sub-question *s* (Q1–Q3) |
| `{{code:q‹s›}}` | code for sub-question *s* (Q1–Q3) |
| `{{figure:q‹s›}}` | chart for sub-question *s* (Q1–Q3) |
| `{{text:q‹s›.interpret}}` | interpretation for sub-question *s* (Q1–Q3) |
| `{{text:q4.1}}` … `{{text:q4.5}}` | Q4 presentation answers (narrative only) |
| `{{text:conclusion}}` | concluding summary |
| `{{text:ai}}` | **AI assistance declaration** (end of document) |
| `{{text:references.extra}}` | extra Harvard references (e.g. the AI system you used) |

…where `‹s›` is `1.1, 1.2, 1.3, 2.1, … 3.4`. The verbatim brief and marks for each sub-question are
printed in the report automatically — you don't fill those.

> **AI policy.** The brief and the Eduvos AI policy require an **AI declaration** and that AI systems
> used be **cited as sources**. Fill `text:ai` with how you used AI, and add the citation to
> `text:references.extra`, e.g.
> `Anthropic, 2026. Claude (Opus 4.8) [Large language model]. Available at: https://claude.ai [Accessed 20 June 2026].`

---

## 4. `ev.Deck` — fill the panel presentation

```python
deck = ev.Deck(presenter=B.STUDENT_NAME, student_no=B.STUDENT_NO, date="22 June 2026")
```

### 4.1 `deck.slide(slide_id, figure=None, conclusion=None, bullets=None)`
Populates a named slide. `figure` (Figure/Axes/bytes/path) is shown beside the bullets; `conclusion`
becomes the highlighted **Takeaway** bar; `bullets` replaces the slide's default bullets. Unknown
`slide_id` raises `KeyError` listing the valid ids. Returns `self`, so calls chain.

```python
deck.slide("eda", figure=fig, conclusion="Price is right-skewed; power is the top driver.")
deck.slide("recommendation", bullets=["Partial automation", "Auto-value the reliable majority"])
```

### 4.2 `deck.build(out_html, handout=True)`
Writes the offline `.html` and (Chrome) a `…-Handout.pdf`. Returns `{"html": …, "handout": …}`
(`handout` is `None` if `handout=False` or no Chrome found).

### 4.3 Slide ids (fixed order)
`title · agenda · about · objective · data · eda · segments · categories · modelling · performance ·
trust · rules · recommendation · qa`

Each slide ships with default bullets and timed speaker notes, so an un-touched deck is already a
coherent 14-slide talk; you override only what you have results for.

### 4.4 Presenting (in a browser)
**← → / Space / PageUp-Down** navigate · **Home / End** jump · **S** speaker notes (with time budgets)
· **F** fullscreen · click right/left half to advance/go back.

---

## 5. `ev.Project` — push one result to several targets

Fans a single output out to the report slot, the deck slide and Odoo at once, so you write each result
only once. Any target may be `None`.

```python
proj = ev.Project(report=rpt, deck=deck, odoo=odoo)
proj.dataset(df_clean)                                  # report table + odoo vehicles
proj.figure("q1.3", fig, slide="eda", conclusion="Price is right-skewed.")
proj.code("q1.2", source_string)                        # report code slot
proj.metrics({"MAE": 2800, "R2": 0.89})                 # odoo KPIs + deck 'performance' bullets
proj.text("q1.1.approach", value="…", slide="objective", bullets=[…])
proj.build(report_out="build/Report.odt", deck_out="build/Deck.html")
```

| Method | Report | Deck | Odoo |
|---|---|---|---|
| `dataset(df, table_slot="dataset.profile", describe=True, **kw)` | `describe()` table | — | `load_vehicles` |
| `figure(report_slot, fig, slide=, caption=, conclusion=, bullets=)` | `figure` slot | slide figure | — |
| `text(report_slot, value=, slide=, bullets=, conclusion=)` | `text` slot | slide text | — |
| `code(report_slot, code)` | `code` slot | — | — |
| `metrics(metrics, slide="performance")` | — | bullet list | `push_metrics` |
| `segments(df)` / `predictions(df)` | — | — | `push_segments` / `push_predictions` |

---

## 6. `ev.Odoo` — optional live dashboard (dry-run by default)

Pushes outputs into an Odoo dashboard over XML-RPC (stdlib only). **`dry_run=True` by default**:
every call records the payload it *would* send into `odoo.log` and returns a summary, so the whole
pipeline works offline until a live instance exists. See
[`../Project 2 - Templates/Odoo-Dashboard-Specification.md`](../Project%202%20-%20Templates/Odoo-Dashboard-Specification.md).

```python
odoo = ev.Odoo(dry_run=True)                       # later: ev.Odoo(url, db, username, api_key, dry_run=False)
odoo.load_vehicles(df_clean)                       # L1: upsert vehicle rows (keyed by car_ID)
odoo.push_segments(df_seg)                          # L2: segment / price_band / decision_category
odoo.push_predictions(df_pred)                      # L3: predicted_price / errors / within_band
odoo.push_metrics({"MAE": 2800, "RMSE": 4100, "R2": 0.89})   # L3: one record per KPI
odoo.push_model_params({"intercept": …, "coef": {…}, "scale": {…}})  # L4: linear what-if
odoo.create_scenario(horsepower=120, enginesize=130)         # L4: live estimate + band + review flag
print(odoo.log[:2])                                 # inspect dry-run payloads
```

Going live requires a reachable Odoo plus `url, db, username, api_key` and `dry_run=False`.

---

## 7. `ev.brand` — single source of truth

Colours and submission details live in [`brand.py`](brand.py); change them in one place.

```python
B.NAVY, B.CYAN, B.INK, B.MUTE, B.TINT, B.LINE          # palette (hex strings)
B.STUDENT_NAME, B.STUDENT_NO, B.CAMPUS, B.GROUP, B.LECTURER
B.MODULE_CODE, B.MODULE_NAME, B.PROJECT, B.CLIENT, B.TAGLINE
```

Use the palette in your Matplotlib figures (`color=B.NAVY`) so charts match the report and deck.

---

## 8. Regenerating the blank templates

```python
ev.build_template("Project 2 - Templates/ITSCA2-Project2-Report-Template.ott")   # the .ott
ev.build_deck_template("Project 2 - Templates/ITSCA2-Project2-Presentation.html") # the deck starter
```

---

## 9. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `ModuleNotFoundError: eduvos_itsca2` | Start Jupyter from the `Projects/` folder (where the package lives). |
| A slot stays as `{{text:…}}` in the PDF | You never pushed to it, or the figure/code line is still commented out. |
| `res["missing"]` is non-empty | A slot **name** is wrong — compare against the table in §3.7. |
| `KeyError: unknown slide '…'` | Use a valid id from §4.3. |
| `res["pdf"]` is `None` | LibreOffice missing/headless render failed — the `.odt` is still written. |
| Deck `handout` is `None` | Chrome/Chromium not found — the `.html` is still written; print to PDF from a browser. |
| Two figures vanish from one question | Only one `figure:q‹s›` slot exists — combine into one subplot figure. |

> **Note — `Report.brief()`** exists in the source but is currently a no-op: the matching
> `{{text:q‹s›.brief}}` token is **not** in the template (the brief is printed automatically). Don't
> rely on it; use `text:q‹s›.approach` for your own wording.
