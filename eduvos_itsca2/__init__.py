"""
eduvos_itsca2 — branded Eduvos ITSCA2 Project 2 toolkit.

Generate the Writer report and the panel presentation straight from your
Jupyter notebook, pushing code / figures / tables / conclusions into named
slots with one-liners.

    import eduvos_itsca2 as ev

    # --- report -------------------------------------------------------------
    rpt = ev.Report("Project 2 - Templates/ITSCA2-Project2-Report-Template.ott")
    rpt.text("intro", "This project analyses vehicle pricing data ...")
    rpt.code("q1.1", In[5])              # the notebook cell source
    rpt.figure("q1.3", fig)             # a matplotlib figure
    rpt.table("dataset.profile", df.describe())
    rpt.build("ITSCA2-Project2-Final.odt")     # -> .odt + .pdf, TOC filled

    # --- slides -------------------------------------------------------------
    deck = ev.Deck()
    deck.slide("q1.3", figure=fig, conclusion="Most cars sit below R300k.")
    deck.build("ITSCA2-Project2-Presentation.html")   # -> web deck + PDF handout
"""
from . import brand
from . import dataprep
from . import plotting
from .report import Report, build_template
from .slides import Deck, build_deck_template
from .impress import Impress
from .odoo import Odoo
from .project import Project
from .weave import weave
from .dataprep import (spec_scale, infer_from_similar_specs, grouped_mode_fill,
                       normalize_makes, make_model_keys, build_make_model_db, nearest_recovery_error, assign_variant,
                       clean_vehicles)
from .plotting import money_ticks, rand, pretty, confidence_ellipse
from .mutuka import MutukaProject

__all__ = ["brand", "dataprep", "plotting", "Report", "build_template", "Deck", "build_deck_template",
           "Impress", "Odoo", "Project", "weave",
           "spec_scale", "infer_from_similar_specs", "grouped_mode_fill",
           "normalize_makes", "make_model_keys", "build_make_model_db",
           "nearest_recovery_error", "assign_variant", "clean_vehicles", "money_ticks",
           "rand", "pretty", "confidence_ellipse", "MutukaProject"]
__version__ = "0.2.0"
