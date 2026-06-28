"""
eduvos_itsca2.project — one notebook call, three targets.

`Project` fans an analysis output out to the report (named slot), the deck (named slide)
and Odoo (data/metrics) so you write each result once.

    proj = ev.Project(report=rpt, deck=deck, odoo=odoo)   # any subset may be None
    proj.dataset(df_clean)                                 # report table + odoo vehicles
    proj.figure("q1.3", fig, slide="eda", conclusion="Price is right-skewed.")
    proj.metrics({"MAE": 2800, "R2": 0.89})                # odoo KPIs + deck 'performance'
    proj.build(report_out="build/Final.odt", deck_out="build/Deck.html")
"""
from __future__ import annotations


class Project:
    def __init__(self, report=None, deck=None, odoo=None):
        self.report, self.deck, self.odoo = report, deck, odoo

    # data ------------------------------------------------------------------- #
    def dataset(self, df, table_slot="dataset.profile", describe=True, **table_kw):
        out = {}
        if self.report is not None:
            tbl = df.describe().round(1).reset_index().rename(columns={"index": "stat"}) if describe else df
            out["report"] = self.report.table(table_slot, tbl, **table_kw)
        if self.odoo is not None:
            out["odoo"] = self.odoo.load_vehicles(df)
        return out

    def segments(self, df):
        return self.odoo.push_segments(df) if self.odoo is not None else None

    def predictions(self, df):
        return self.odoo.push_predictions(df) if self.odoo is not None else None

    # outputs ---------------------------------------------------------------- #
    def figure(self, report_slot=None, fig=None, slide=None, caption=None,
               conclusion=None, bullets=None):
        out = {}
        if self.report is not None and report_slot:
            out["report"] = self.report.figure(report_slot, fig, caption=caption)
        if self.deck is not None and slide:
            out["deck"] = self.deck.slide(slide, figure=fig, conclusion=conclusion, bullets=bullets)
        return out

    def text(self, report_slot=None, value=None, slide=None, bullets=None, conclusion=None):
        out = {}
        if self.report is not None and report_slot and value is not None:
            out["report"] = self.report.text(report_slot, value)
        if self.deck is not None and slide:
            out["deck"] = self.deck.slide(slide, bullets=bullets, conclusion=conclusion)
        return out

    def code(self, report_slot, code, language="python"):
        return self.report.code(report_slot, code, language) if self.report is not None else None

    def metrics(self, metrics: dict, slide="performance"):
        out = {}
        if self.odoo is not None:
            out["odoo"] = self.odoo.push_metrics(metrics)
        if self.deck is not None and slide:
            bullets = [f"{k}: {v}" for k, v in metrics.items()]
            out["deck"] = self.deck.slide(slide, bullets=bullets)
        return out

    # build ------------------------------------------------------------------ #
    def build(self, report_out=None, deck_out=None):
        out = {}
        if self.report is not None and report_out:
            out["report"] = self.report.build(report_out)
        if self.deck is not None and deck_out:
            out["deck"] = self.deck.build(deck_out)
        return out
