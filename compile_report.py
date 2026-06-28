#!/usr/bin/env python3
"""
compile_report.py — turn the tagged Question notebooks into the final documents.

This is the **document generator**. Point it at one or more `@@`-tagged notebooks; it
runs each in a fresh kernel (so every pandas table / Matplotlib figure is current),
captures the outputs, and fills the branded Writer **report** (ODT + PDF) and the panel
**deck** (HTML + PDF handout). Nothing is copied by hand.

USAGE
    python compile_report.py                       # ALL questions -> full report + deck
    python compile_report.py ITSCA2-Project2-Q1.ipynb   # just Q1 (quick iteration)
    python compile_report.py Q1.ipynb Q3.ipynb     # a subset
    python compile_report.py --no-exec ...         # skip execution (use saved outputs)
    python compile_report.py --out build/My.odt --deck build/My.html

PyCharm
    * Run ▸ "Compile Documentation"  (preconfigured: all questions)  — see .idea/runConfigurations
    * Or Settings ▸ Tools ▸ External Tools ▸ add:
        Program   : $PyInterpreterDirectory$/python
        Arguments : compile_report.py $FilePath$
        Working dir: $ProjectFileDir$
      then right-click a notebook ▸ External Tools ▸ Compile This Notebook.

Run it from the project root (where `eduvos_itsca2/` and `data/` live).
"""
from __future__ import annotations
import argparse
import os
import sys

# the four question notebooks, in order
DEFAULT_NOTEBOOKS = [f"ITSCA2-Project2-Q{n}.ipynb" for n in (1, 2, 3, 4)]
TEMPLATE = "Project 2 - Templates/ITSCA2-Project2-Report-Template.ott"
OUT_ODT  = "build/ITSCA2-Project2-Report.odt"
OUT_DECK = "build/ITSCA2-Project2-Presentation.odp"

# Source files listed in the report's code appendix, analysis layer first. The
# appendix re-reads these on every compile, so it always shows the current code.
# Code appendix, in two labelled segments: the analysis notebooks first (code cells only —
# their prose is already rendered in the body), then the analysis library modules in full.
APPENDIX_SECTIONS = [
    ("Analysis Notebooks (Q1–Q4)", [f"ITSCA2-Project2-Q{n}.ipynb" for n in (1, 2, 3, 4)]),
    ("Analysis Library (eduvos_itsca2)", [f"eduvos_itsca2/{m}.py" for m in ("dataprep", "mutuka", "plotting")]),
]

# Overview prose for the appendix (markdown subset: #/##/### headings, **bold**, `code`, - bullets).
LIBRARY_INTRO = """# The eduvos_itsca2 Library

All analysis, the branded report, and the panel deck in this project are produced by a small purpose-built Python package, **eduvos_itsca2** (imported as **ev**). It has two layers: a *scientific-computing layer* that does the data work for Questions 1 to 3, and a *document-generation layer* that turns the executed notebooks into this report and the slide deck. Separating them keeps the analysis readable and reproducible while the formatting is handled once, consistently.

The complete source code is published in a public repository: **https://github.com/jacobuserasmus/itsca2-project2-mutuka**. The code cells of the four analysis notebooks (Q1 to Q4) — the code that actually ran for each question — are listed first, followed by the three analysis modules (`dataprep`, `mutuka`, `plotting`) in full; all of it is also in the repository. The document-generation layer is described below for context, and its source is in the repository only (it is build tooling, not part of the analysis).

## Scientific-computing layer

- **dataprep** — the Question 1.2 data-quality pipeline. `clean_vehicles(raw)` is the single entry point: it canonicalises manufacturer spelling with fuzzy matching (`normalize_makes`), recovers missing specification cells from the most spec-similar complete vehicles (`infer_from_similar_specs`, built on a shared `spec_distance` and a robust `spec_scale`), drops rows that cannot be resolved to a make and model, fills any residual gaps hierarchically, and rolls the cleaned rows up into a make+model+variant catalogue. `nearest_recovery_error` validates that recovery with a leave-one-out price check.
- **mutuka** — `MutukaProject(raw)` is the shared data object: it runs the whole pipeline once and exposes the cleaned frame, the economic segments (StandardScaler + KMeans on price, power, engine, size and economy), the price bands, the interpretable use-case segments, and the Question 3 feature matrix. Because it is deterministic (fixed random_state) every notebook rebuilds an identical project, so Q2 and Q3 never recompute Q1.
- **plotting** — Matplotlib helpers: `money_ticks` (Rand axis labels), `rand` and `pretty` (report-ready tables), and `confidence_ellipse` (cluster-spread clouds).

## Document-generation layer

- **report** — a hand-authored OpenDocument (ODT) engine that builds the branded Writer report: the Eduvos coversheet, the verbatim brief callouts, the shared figure and table builders, and an auto-filled table of contents.
- **slides / impress** — the panel deck, as an offline HTML deck (`Deck`) and as a native LibreOffice Impress file (`Impress`).
- **weave** — the compiler. Notebook cells are marked with `@@<slot>` tags; `weave` executes each notebook in a fresh kernel and pours the real executed outputs (DataFrames into branded tables, figures into images, markdown into formatted text, source into highlighted code) into the matching report slot or slide, so the documents always reflect the latest analysis.
- **brand / project / odoo** — shared Eduvos and Mutuka brand constants, a one-call fan-out helper, and the optional Odoo dashboard bridge.
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate the ITSCA2 Project 2 report + deck from tagged notebooks.")
    ap.add_argument("notebooks", nargs="*", help="notebook(s) to compile (default: all four questions)")
    ap.add_argument("--template", default=TEMPLATE, help="Writer .ott template")
    ap.add_argument("--out", default=OUT_ODT, help="output report .odt (a .pdf is rendered beside it)")
    ap.add_argument("--deck", default=OUT_DECK, help="output deck .odp (a PDF is rendered beside it)")
    ap.add_argument("--no-deck", action="store_true", help="report only, skip the presentation")
    ap.add_argument("--no-exec", action="store_true", help="don't re-run the notebooks; use their saved outputs")
    ap.add_argument("--no-deploy", action="store_true", help="skip uploading the presentation PDF to Odoo after compile")
    args = ap.parse_args(argv)

    # run from the project root so imports and relative data paths resolve
    here = os.path.dirname(os.path.abspath(__file__))
    os.chdir(here)
    sys.path.insert(0, here)

    notebooks = args.notebooks or DEFAULT_NOTEBOOKS
    missing = [nb for nb in notebooks if not os.path.exists(nb)]
    if missing:
        ap.error("notebook(s) not found: " + ", ".join(missing))

    import eduvos_itsca2 as ev

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    partial = bool(args.notebooks) and len(args.notebooks) < len(DEFAULT_NOTEBOOKS)
    print(f"Compiling {len(notebooks)} notebook(s) -> {args.out}"
          + ("  (partial report)" if partial else "  (full report)"))

    res = ev.weave(
        notebooks,
        template=args.template,
        out_odt=args.out,
        deck_out=None if args.no_deck else args.deck,
        execute=not args.no_exec,
        verbose=True,
        appendix=[(title, [f for f in files if os.path.exists(f)]) for title, files in APPENDIX_SECTIONS],
        appendix_intro=LIBRARY_INTRO,
    )

    rep = res.get("report", {})
    print("\n--- done ---")
    print("report ODT :", rep.get("odt"))
    print("report PDF :", rep.get("pdf"))
    if res.get("deck"):
        print("deck ODP   :", res["deck"]["odp"])
        print("deck PDF   :", res["deck"]["pdf"])
    print(f"filled {len(res['filled'])} report slots"
          + (f", {len(res['deck_slides'])} deck slides" if res.get("deck_slides") else ""))

    # Auto-deploy: upload the fresh PDFs to Odoo after every successful compile so
    # the /research page and dashboard always serve the latest documents.
    # Skip with --no-deploy, or if the server is unreachable.
    if not args.no_deploy:
        deck_pdf = res.get("deck", {}).get("pdf") if res.get("deck") else None
        if deck_pdf and not args.no_deck:
            _deploy_pdf(deck_pdf, "presentation.pdf")
        report_pdf = rep.get("pdf")
        if report_pdf:
            _deploy_pdf(report_pdf, "report.pdf")

    return 0


SERVER   = "<user>@<deploy-host>"
DEST_DIR = "<deploy-path>"

def _deploy_pdf(local_pdf: str, dest_name: str) -> None:
    import subprocess
    dest = f"{DEST_DIR}/{dest_name}"
    print(f"\nDeploying {dest_name} to {SERVER} ...", end=" ", flush=True)
    r = subprocess.run(
        ["scp", "-o", "ConnectTimeout=8", local_pdf, f"{SERVER}:{dest}"],
        capture_output=True,
    )
    if r.returncode == 0:
        print("done.")
    else:
        print(f"skipped (server unreachable or scp failed).")
        if r.stderr:
            print(" ", r.stderr.decode().strip())


if __name__ == "__main__":
    raise SystemExit(main())
