"""
eduvos_itsca2.slides — branded, self-contained Eduvos panel deck.

A single offline HTML file (custom slide engine, logo embedded as base64 — no
CDN, works from a USB stick) plus a PDF handout for the evaluator. Mirrors the
report API: push a figure + conclusion onto a *named* slide from the notebook.

    deck = ev.Deck(presenter="Your Name", student_no="EDUV0000000")
    deck.slide("eda", figure=fig, conclusion="Price is right-skewed; HP is the strongest driver.")
    deck.slide("performance", figure=metrics_fig, conclusion="Best model: MAE R2 800 on held-out data.")
    deck.build("ITSCA2-Project2-Presentation.html")     # -> .html + .pdf handout

Designed for a 15-minute panel: 10 min talk (~11 content slides) + 5 min Q&A.
Each slide carries speaker notes with a suggested time budget (press S).
"""
from __future__ import annotations
import os, io, base64, subprocess, html, tempfile
from . import brand as B

def _esc(s): return html.escape(str(s))

def _b64(name):
    with open(os.path.join(os.path.dirname(__file__), "assets", name), "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()
def _b64_logo():   return _b64("logo.png")          # Eduvos
def _b64_mutuka(): return _b64("mutuka_logo.png")   # Mutuka (client / deck brand)

# --------------------------------------------------------------------------- #
#  default slide deck — the "layout + number of slides" the brief (Q4) needs.
#  Each slide: id, kicker, title, default bullets, default speaker note (timing)
# --------------------------------------------------------------------------- #
SLIDES = [
    dict(id="title", kind="title", kicker="ITSCA2 · " + B.MODULE_NAME, title=B.PROJECT,
         subtitle=B.SUBTITLE, note="~15s. Greet the panel, state who you are and the client (Mutuka Automotive)."),
    dict(id="agenda", kicker="Overview", title="The Brief & Today's Talk",
         bullets=["Mutuka Automotive: used-car reseller moving from manual valuation to a data-driven tool",
                  "Goal: estimate value, group vehicles, and flag cases for human review",
                  "Journey: objective → data & EDA → segmentation → modelling → decision rules → recommendation"],
         note="~45s. Frame the story. Promise a recommendation backed by evidence."),
    dict(id="about", kind="about", kicker="About Mutuka", title=B.TAGLINE,
         bullets=[f"Mission — {B.MISSION}", f"Vision — {B.VISION}"] + B.PILLARS,
         note="~30s. Optional brand framing — who we're building this for and why it matters."),
    dict(id="objective", section="Report § 1.1", kicker="Q1 · Objective", title="Objective & What Success Looks Like",
         bullets=["Business problem: fast, consistent, defensible first-level valuations",
                  "Analytical task: predict price and categorise vehicles from specifications",
                  "Success = accurate within an agreed error band + clear manual-review rules",
                  "Measured by MAE / RMSE / R² and the share safely auto-valued"],
         note="~1 min. Tie every metric back to a business need."),
    dict(id="data", section="Report § 1.2", kicker="Q1 · Data & Quality", title="The Data — and Its Limits",
         bullets=["205 vehicles × 26 specification attributes; target = price",
                  "Quality work: missing values, duplicates, inconsistent categories, outliers",
                  "Key limitation: no mileage, age, condition, service or accident history",
                  "→ a specification-based first-level tool, not a full market valuation"],
         note="~1 min. Be honest about the limitation up front — it justifies the review rules later."),
    dict(id="eda", section="Report § 1.3", kicker="Q1 · EDA", title="What the Data Tells Us",
         bullets=["Price is strongly right-skewed — most vehicles are affordable, a few premium",
                  "Engine power, size and curb weight track price most closely",
                  "Body style, fuel type and drive wheel shift price systematically"],
         note="~1.5 min. Interpret, don't just show. This is your biggest evidence slide."),
    dict(id="eda_dist", section="Report § 1.3", kicker="Q1 · EDA", title="Price Distribution",
         bullets=[], note="Right-skewed: majority are affordable, a long premium tail."),
    dict(id="eda_corr", section="Report § 1.3", kicker="Q1 · EDA", title="Correlations With Price",
         bullets=[], note="Engine size and curb weight dominate; MPG is a strong negative signal."),
    dict(id="eda_engine", section="Report § 1.3", kicker="Q1 · EDA", title="Price vs Engine Size",
         bullets=[], note="r ≈ 0.86 — strongest single predictor."),
    dict(id="eda_weight", section="Report § 1.3", kicker="Q1 · EDA", title="Price vs Curb Weight",
         bullets=[], note="r ≈ 0.83 — heavier cars command a premium."),
    dict(id="eda_volume", section="Report § 1.3", kicker="Q1 · EDA", title="Price vs Vehicle Volume",
         bullets=[], note="Physical size acts as a proxy for market positioning."),
    dict(id="eda_mpg", section="Report § 1.3", kicker="Q1 · EDA", title="Price vs Fuel Economy",
         bullets=[], note="Negative r — performance cars sacrifice economy for price."),
    dict(id="segments", section="Report § 2.1 – 2.2", kicker="Q2 · Segments", title="Meaningful Vehicle Segments",
         bullets=["Clustering on specification features reveals natural vehicle groups",
                  "e.g. economy compacts, mainstream sedans, performance / premium",
                  "Segments justified by the features that separate them"],
         note="~1 min. Explain what each segment means in the resale context."),
    dict(id="seg_engine", section="Report § 2.1", kicker="Q2 · Segments", title="Segments vs Engine Size",
         bullets=[], note="Engine size rises monotonically from economy to premium — the clearest single separator."),
    dict(id="seg_curbweight", section="Report § 2.1", kicker="Q2 · Segments", title="Segments vs Curb Weight",
         bullets=[], note="Heavier vehicles command higher prices; the bands separate well on weight."),
    dict(id="seg_horsepower", section="Report § 2.1", kicker="Q2 · Segments", title="Segments vs Horsepower",
         bullets=[], note="Horsepower tracks price closely — performance is priced in."),
    dict(id="seg_highway", section="Report § 2.1", kicker="Q2 · Segments", title="Segments vs Highway MPG",
         bullets=[], note="Fuel economy falls as price rises — premium cars sacrifice economy for performance."),
    dict(id="seg_elbow", section="Report § 2.1", kicker="Q2 · Segments", title="Choosing the Number of Clusters",
         bullets=[], note="Elbow at k=4 — the natural number of economic tiers."),
    dict(id="seg_pca", section="Report § 2.1", kicker="Q2 · Segments", title="Segment Structure in Feature Space (PCA)",
         bullets=[], note="PC1 and PC2 capture most variance; segments separate clearly."),
    dict(id="uc_engine", section="Report § 2.2", kicker="Q2 · Use Cases", title="Use-Case Groups vs Engine Size",
         bullets=[], note="Performance vehicles cluster at the high-power end regardless of price tier."),
    dict(id="uc_curbweight", section="Report § 2.2", kicker="Q2 · Use Cases", title="Use-Case Groups vs Curb Weight",
         bullets=[], note="Family vehicles are heavier; commuters are compact and light."),
    dict(id="uc_horsepower", section="Report § 2.2", kicker="Q2 · Use Cases", title="Use-Case Groups vs Horsepower",
         bullets=[], note="Performance use case separates most clearly on horsepower."),
    dict(id="uc_highway", section="Report § 2.2", kicker="Q2 · Use Cases", title="Use-Case Groups vs Highway MPG",
         bullets=[], note="Commuters lead on fuel economy; performance cars sacrifice MPG for power."),
    dict(id="uc_bands", section="Report § 2.2", kicker="Q2 · Use Cases", title="Use Cases Span Economic Tiers",
         bullets=[], note="Performance vehicles appear across mid, upper and premium bands."),
    dict(id="uc_pca", section="Report § 2.2", kicker="Q2 · Use Cases", title="Use-Case Structure in Feature Space",
         bullets=[], note="Use-case groups are visible in PCA space but overlap more than economic segments."),
    dict(id="categories", section="Report § 2.3 – 2.4", kicker="Q2 · Decision Bands", title="Valuation & Decision Categories",
         bullets=["Price bands: budget · mid-range · high-value · premium",
                  "Decision bands: automatic valuation · manual review · high-risk review",
                  "Checked for balance, usefulness and realism — supports pricing & negotiation"],
         note="~1 min. Connect bands to how Mutuka actually makes offers."),
    dict(id="stock_risk", section="Report § 2.3", kicker="Q2 · Capital Risk", title="Capital Concentration by Band",
         bullets=[], note="Premium is a small share of units but a disproportionately large share of total fleet value."),
    dict(id="modelling", section="Report § 3.1 – 3.2", kicker="Q3 · Modelling", title="Modelling Approach",
         bullets=["Framed as a regression problem (with optional band classification)",
                  "Features: encoded categoricals, scaled numerics, make extracted from CarName",
                  "Compared ≥3 models: a simple baseline vs flexible non-linear models",
                  "Chosen on accuracy, interpretability, generalisation and business fit"],
         note="~1 min. Name the models (e.g. linear baseline vs random forest/gradient boosting)."),
    dict(id="model_mae", section="Report § 3.2", kicker="Q3 · Modelling", title="Model Comparison — Test MAE",
         bullets=[], note="Lower MAE = better. Random Forest clearly outperforms the baseline."),
    dict(id="model_scatter", section="Report § 3.2", kicker="Q3 · Modelling", title="Predicted vs Actual — Best Model",
         bullets=[], note="Points tight around the diagonal indicate accurate predictions; spread reveals limits."),
    dict(id="performance", section="Report § 3.3 – 3.4", kicker="Q3 · Evaluation", title="How Accurate Is It?",
         bullets=["Validated on held-out data — report training vs generalisation",
                  "Regression: MAE, RMSE, R²; bands: accuracy / precision / recall",
                  "Acceptable error band defined for the business (e.g. ≤ R3 000 or ≤ X%)"],
         note="~1.5 min. State the acceptable-error decision (Q4.2) here with the metric."),
    dict(id="perf_scatter", section="Report § 3.3", kicker="Q3 · Evaluation", title="Predicted vs Actual Prices",
         bullets=[], note="Economy and mid-range are accurate; premium predictions spread more widely."),
    dict(id="perf_confusion", section="Report § 3.3", kicker="Q3 · Evaluation", title="Decision-Band Assignment Accuracy",
         bullets=[], note="78% correct band assignment — the main misclassifications are between adjacent bands."),
    dict(id="trust", section="Report § 4.4", kicker="Q3·Q4 · Risk", title="Where It Works — and Where It Doesn't",
         bullets=["Reliable: mainstream vehicles well represented in the data",
                  "Weaker: premium, rare body styles, unusual specs, values beyond training range",
                  "Errors → financial loss, unfair offers, reputational and negotiation risk"],
         note="~1 min. This is the honesty slide the panel is waiting for."),
    dict(id="trust_bias", section="Report § 3.4", kicker="Q3 · Risk", title="Average Pricing Bias by Band",
         bullets=[], note="Negative values mean the model under-prices — premium is most under-valued on average."),
    dict(id="trust_residuals", section="Report § 3.4", kicker="Q3 · Risk", title="Residuals Across the Price Range",
         bullets=[], note="Residuals fan out at higher prices — the model is less confident in the premium range."),
    dict(id="brand_r2", section="Report § 3.4", kicker="Q3 · Brand Hypothesis", title="Brand Premium by Segment",
         bullets=[], note="R² of make-dummies explaining residuals — brand explains more at upper and premium."),
    dict(id="brand_makes", section="Report § 3.4", kicker="Q3 · Brand Hypothesis", title="Residuals by Make — Upper & Premium",
         bullets=[], note="Certain makes are systematically under- or over-priced by the specification model."),
    dict(id="brand_adj_factors", section="Report § 3.4", kicker="Q3 · Brand Adjustment", title="Per-Make Percentage Correction",
         bullets=[], note="Negative = model under-prices the brand; correction boosts the estimate up."),
    dict(id="brand_adj_result", section="Report § 3.4", kicker="Q3 · Brand Adjustment", title="Brand-Adjusted Model — Before vs After",
         bullets=[], note="Applying the per-make correction reduces MAE and closes the premium gap."),
    dict(id="rules_chart", section="Report § 4.3", kicker="Q4 · Decision Rules", title="Capital Concentration — The Risk Behind the Rules",
         bullets=[], note="Capital at risk per band: the gap between value-share and count-share justifies the tiered review rules."),
    dict(id="rules", section="Report § 4.3", kicker="Q4 · Decision Rules", title="How Mutuka Should Use the Model",
         bullets=["Reliable prediction → automated preliminary estimate",
                  "Unusual / rare / high predicted error / out-of-range → manual review",
                  "High-value or high-risk → physical inspection before a final offer"],
         note="~1 min. Make the rules follow logically from the error analysis."),
    dict(id="recommendation", section="Report § 4.5", kicker="Q4 · Recommendation", title="Recommendation",
         bullets=["Use as decision support with partial automation — not full automation yet",
                  "Auto-value the reliable majority; route the rest to human review",
                  "Next: add mileage, age, condition & history data, then re-evaluate"],
         note="~45s. One clear, evidence-backed recommendation. Land it confidently."),
    dict(id="qa", kind="title", kicker="Thank you", title="Questions?",
         subtitle="Mutuka Automotive · Vehicle Valuation & Decision Support",
         note="5 min Q&A. Anticipate: why not full automation? how chosen error band? biggest risk?"),
]

def _css():
    return f"""
:root{{--navy:{B.NAVY};--cyan:{B.CYAN};--ink:{B.INK};--mute:{B.MUTE};--tint:{B.TINT};--line:{B.LINE};--mk:url('{_b64_mutuka()}');}}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{height:100%;font-family:'Carlito','Segoe UI',system-ui,Arial,sans-serif;color:var(--ink);background:#0c1726}}
#deck{{position:fixed;inset:0;overflow:hidden}}
.slide{{position:absolute;inset:0;display:none;flex-direction:column;justify-content:center;
  padding:6vh 8vw;background:#fff;opacity:0;transition:opacity .35s ease}}
.slide.active{{display:flex;opacity:1}}
.kicker{{font-size:1.5vw;letter-spacing:.28em;text-transform:uppercase;color:var(--cyan);font-weight:700;margin-bottom:1.2vh}}
h1.t{{font-size:4.2vw;color:var(--navy);line-height:1.05;font-weight:700;border-bottom:.5vh solid var(--cyan);padding-bottom:1.6vh;display:inline-block}}
.slide h2{{font-size:3.4vw;color:var(--navy);line-height:1.08;font-weight:700}}
.rule{{width:7vw;height:.6vh;background:var(--cyan);margin:2.2vh 0}}
ul{{margin:2.6vh 0 0 0;list-style:none}}
li{{font-size:2.05vw;line-height:1.5;margin:1.5vh 0;padding-left:3.2vw;position:relative;color:#23303f}}
li::before{{content:"";position:absolute;left:.6vw;top:1.0vh;width:1.1vw;height:1.1vw;background:var(--cyan);border-radius:2px;transform:rotate(45deg)}}
.body{{display:flex;gap:4vw;align-items:center;margin-top:1vh}}
.body.haspic ul{{flex:1;margin-top:0}}
.fig{{flex:1.1;text-align:center}}
.fig img{{max-width:100%;max-height:52vh;border:1px solid var(--line);border-radius:6px;box-shadow:0 1vh 3vh rgba(21,48,91,.12)}}
.takeaway{{margin-top:2.4vh;background:var(--tint);border-left:.7vw solid var(--cyan);padding:1.8vh 2vw;
  font-size:1.9vw;color:var(--navy);font-weight:600;border-radius:0 6px 6px 0}}
.takeaway b{{color:var(--cyan)}}
.footnote{{margin-top:auto;padding-top:1.2vh;border-top:.3vh solid var(--line);
  font-size:1.25vw;color:var(--mute);line-height:1.5}}
.pageref{{position:absolute;bottom:2.8vh;right:6vw;font-size:1.1vw;color:var(--mute);
  background:var(--tint);border:1px solid var(--line);border-radius:4px;
  padding:.3vh .8vw;letter-spacing:.02em}}
/* title slides */
.slide.title{{justify-content:center;align-items:flex-start;background:linear-gradient(135deg,#fff 0%,#fff 60%,var(--tint) 100%)}}
.slide.title .logo{{height:17vh;width:34vw;margin-bottom:4vh;background:var(--mk) left center/contain no-repeat}}
.slide.title h1.t{{font-size:6vw;border:0;padding:0}}
.slide.title .sub{{font-size:2.2vw;color:var(--cyan);font-style:italic;margin-top:2vh}}
.slide.title .tagline{{margin-top:2.4vh;font-size:1.7vw;font-weight:700;font-style:italic;color:var(--navy);letter-spacing:.04em}}
.slide.title .who{{margin-top:5vh;font-size:1.5vw;color:var(--mute);line-height:1.8}}
.slide.title .who b{{color:var(--navy)}}
.slide.title .who .acad{{font-size:1.2vw;color:var(--cyan);font-weight:700;letter-spacing:.06em}}
.logo-sm{{position:absolute;top:4vh;right:6vw;height:7vh;width:16vw;opacity:.95;background:var(--mk) right center/contain no-repeat}}
/* chrome */
#bar{{position:fixed;left:0;bottom:0;height:.7vh;background:var(--cyan);width:0;transition:width .35s;z-index:10}}
#pg{{position:fixed;right:2.5vw;bottom:2.5vh;font-size:1.3vw;color:var(--mute);z-index:10}}
#pg b{{color:var(--navy)}}
.notes{{display:none}}
#notes{{position:fixed;left:0;right:0;bottom:0;max-height:34vh;overflow:auto;background:#0c1726;color:#dfe8f2;
  padding:2.4vh 6vw;font-size:1.5vw;line-height:1.5;border-top:.4vh solid var(--cyan);z-index:20}}
#notes.show{{display:block}}#notes:not(.show){{display:none}}
#notes .h{{color:var(--cyan);font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:1.2vw}}
#help{{position:fixed;top:2.5vh;left:2.5vw;font-size:1.2vw;color:var(--mute);z-index:10}}
@media print{{
  @page{{size:landscape;margin:0}}
  html,body{{background:#fff;height:auto}}
  #deck{{position:static!important;overflow:visible!important;inset:auto!important;height:auto!important}}
  #bar,#help,#notes,#pg{{display:none!important}}
  .slide{{display:flex!important;opacity:1!important;position:relative!important;inset:auto!important;
    width:100%;height:100vh;page-break-after:always;break-after:page;overflow:hidden}}
  .slide:last-child{{page-break-after:auto}}
}}
"""

def _js():
    return """
const slides=[...document.querySelectorAll('.slide')];let i=0;
const bar=document.getElementById('bar'),pg=document.getElementById('pg'),notes=document.getElementById('notes');
function show(n){i=Math.max(0,Math.min(slides.length-1,n));
 slides.forEach((s,k)=>s.classList.toggle('active',k===i));
 bar.style.width=((i+1)/slides.length*100)+'%';
 pg.innerHTML='<b>'+(i+1)+'</b> / '+slides.length;
 const nt=slides[i].querySelector('.notes');
 notes.innerHTML='<span class=h>Speaker notes — slide '+(i+1)+'</span><br>'+(nt?nt.innerHTML:'');
}
document.addEventListener('keydown',e=>{
 if(['ArrowRight','PageDown',' '].includes(e.key)){show(i+1);e.preventDefault();}
 else if(['ArrowLeft','PageUp'].includes(e.key))show(i-1);
 else if(e.key==='Home')show(0);else if(e.key==='End')show(slides.length-1);
 else if(e.key.toLowerCase()==='s')notes.classList.toggle('show');
 else if(e.key==='f'){if(!document.fullscreenElement)document.documentElement.requestFullscreen();else document.exitFullscreen();}
});
document.getElementById('deck').addEventListener('click',e=>{if(e.clientX>window.innerWidth*0.35)show(i+1);else show(i-1);});
show(0);
"""

# --------------------------------------------------------------------------- #
#  Deck
# --------------------------------------------------------------------------- #
class Deck:
    def __init__(self, presenter=B.STUDENT_NAME, student_no=B.STUDENT_NO, date="‹ DD Month 2026 ›"):
        self.presenter, self.student_no, self.date = presenter, student_no, date
        self._fig = {}          # slide id -> data uri
        self._take = {}         # slide id -> conclusion html
        self._bullets = {}      # slide id -> [bullets]
        self._footnote = {}     # slide id -> footnote text
        self._pageref  = {}     # slide id -> report page/section ref override

    def slide(self, slide_id, figure=None, conclusion=None, bullets=None, footnote=None, pageref=None):
        ids = [s["id"] for s in SLIDES]
        if slide_id not in ids:
            raise KeyError(f"unknown slide '{slide_id}'. Valid: {', '.join(ids)}")
        if figure is not None:
            self._fig[slide_id] = self._fig_uri(figure)
        if conclusion is not None:
            self._take[slide_id] = _esc(conclusion)
        if bullets is not None:
            self._bullets[slide_id] = list(bullets)
        if footnote is not None:
            self._footnote[slide_id] = _esc(str(footnote).strip())
        if pageref is not None:
            self._pageref[slide_id] = _esc(str(pageref).strip())
        return self

    @staticmethod
    def _fig_uri(fig, dpi=150):
        if isinstance(fig, (bytes, bytearray)):
            data = bytes(fig)
        elif isinstance(fig, str) and os.path.exists(fig):
            data = open(fig, "rb").read()
        else:
            buf = io.BytesIO(); getattr(fig, "figure", fig).savefig(buf, format="png", dpi=dpi, bbox_inches="tight"); data = buf.getvalue()
        return "data:image/png;base64," + base64.b64encode(data).decode()

    def _render_slide(self, s):
        sid = s["id"]
        note = f'<aside class="notes">{s.get("note","")}</aside>'
        if s.get("kind") == "title":
            return (f'<section class="slide title" data-id="{sid}">'
                    f'<div class="logo" role="img" aria-label="Mutuka Automotive"></div>'
                    f'<div class="kicker">{_esc(s["kicker"])}</div>'
                    f'<h1 class="t">{_esc(s["title"])}</h1>'
                    f'<div class="sub">{_esc(s.get("subtitle",""))}</div>'
                    f'<div class="tagline">{_esc(B.TAGLINE)}</div>'
                    + (f'<div class="who"><b>Prepared by:</b> {_esc(self.presenter)} &nbsp;·&nbsp; <b>Student no:</b> {_esc(self.student_no)}<br>'
                       f'<b>Module:</b> {B.MODULE_CODE} — {B.MODULE_NAME} &nbsp;·&nbsp; <b>Lecturer:</b> {_esc(B.LECTURER)}<br>'
                       f'<span class="acad">Submitted for ITSCA2 {B.PROJECT} · Eduvos · {_esc(B.CAMPUS)}</span></div>' if sid=="title" else "")
                    + note + '</section>')
        bullets = self._bullets.get(sid, s.get("bullets", []))
        lis = "".join(f"<li>{_esc(b)}</li>" for b in bullets)
        fig = self._fig.get(sid)
        if fig:
            inner = f'<div class="body haspic"><ul>{lis}</ul><div class="fig"><img src="{fig}" alt="{_esc(s["title"])}"></div></div>'
        else:
            inner = f'<div class="body"><ul>{lis}</ul></div>'
        take = self._take.get(sid)
        takeaway = f'<div class="takeaway"><b>Takeaway — </b>{take}</div>' if take else ""
        fn = self._footnote.get(sid)
        footnote_html = f'<div class="footnote">{fn}</div>' if fn else ""
        pr = self._pageref.get(sid) or (_esc(s["section"]) if s.get("section") else "")
        pageref_html = f'<div class="pageref">{pr}</div>' if pr else ""
        return (f'<section class="slide" data-id="{sid}">'
                f'<div class="logo-sm" role="img" aria-label="Mutuka Automotive"></div>'
                f'<div class="kicker">{_esc(s["kicker"])}</div>'
                f'<h2>{_esc(s["title"])}</h2><div class="rule"></div>'
                f'{inner}{takeaway}{footnote_html}{pageref_html}{note}</section>')

    def html(self):
        body = "\n".join(self._render_slide(s) for s in SLIDES)
        return (f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{B.PROJECT} — {B.CLIENT} | Eduvos ITSCA2</title>
<style>{_css()}</style></head><body>
<div id="deck">{body}</div>
<div id="bar"></div><div id="pg"></div>
<div id="help">← → navigate · S speaker notes · F fullscreen</div>
<div id="notes"></div>
<script>{_js()}</script></body></html>""")

    def build(self, out_html, handout=True):
        out_html = os.path.abspath(out_html)
        os.makedirs(os.path.dirname(out_html) or ".", exist_ok=True)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(self.html())
        pdf = None
        if handout:
            pdf = os.path.splitext(out_html)[0] + "-Handout.pdf"
            pdf = _print_pdf(out_html, pdf)
        return {"html": out_html, "handout": pdf}

def _print_pdf(html_path, pdf_path):
    prof = tempfile.mkdtemp(prefix="chrome_")
    for chrome in ("google-chrome", "chromium", "chromium-browser"):
        try:
            subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox",
                            f"--user-data-dir={prof}", "--no-pdf-header-footer",
                            "--virtual-time-budget=5000",
                            f"--print-to-pdf={pdf_path}", "file://" + html_path],
                           capture_output=True, timeout=120)
            if os.path.exists(pdf_path):
                return pdf_path
        except FileNotFoundError:
            continue
    return None

def build_deck_template(path):
    """Write the deck with default placeholder content (the layout/starter)."""
    return Deck().build(path, handout=True)
