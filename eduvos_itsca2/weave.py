"""
eduvos_itsca2.weave — compile *tagged Jupyter notebooks* into the report + deck.

Instead of hand-copying code and pasting pandas output, you mark cells in the
notebook with ``@@<slot>`` and the compiler captures the **real executed output**
(DataFrame -> branded table, figure -> image, markdown -> formatted text, code ->
code block) and pours it into the matching slot of the Writer template and/or the
panel deck.

Tag marker — ``@@<namespace>:<name>``
  * In a **markdown** cell: a line on its own, e.g. ``@@text:q1.3.interpret``
  * In a **code** cell: a comment, e.g. ``# @@code:q1.3`` (and ``# @@figure:q1.3``)
  A bare ``@@intro`` is shorthand for ``@@text:intro``. A cell may carry several
  tags (e.g. send its source to ``code:q1.3`` and its figure to ``figure:q1.3``).

Namespaces
  text:<slot>     markdown body (formatted) or code+outputs -> report text slot
  code:<slot>     cell source                                -> report code slot
  figure:<slot>   first image output                         -> report figure slot
  table:<slot>    first DataFrame output                     -> report table slot
  slide:<id>[.figure|.conclusion|.bullets]                   -> deck slide

Usage
    import eduvos_itsca2 as ev
    ev.weave(["ITSCA2-Project2-Q1.ipynb", "ITSCA2-Project2-Q2.ipynb"],
             template="Project 2 - Templates/ITSCA2-Project2-Report-Template.ott",
             out_odt="build/ITSCA2-Project2-Report.odt",
             deck_out="build/ITSCA2-Project2-Presentation.html")

The notebooks must be **executed** first (so the outputs exist):
    jupyter nbconvert --to notebook --execute --inplace ITSCA2-Project2-Q1.ipynb
"""
from __future__ import annotations
import base64, io, os, re
from collections import defaultdict
from html.parser import HTMLParser

import nbformat

from . import report as R
from . import brand as B
from . import slides as S
from .impress import Impress as _Impress, _flatten_png_opaque

MARK = re.compile(r"@@([A-Za-z0-9_.:\-]+)")

# text styles used by inline markdown (registered once on the Report) -------- #
SPAN_STYLES = [
    '<style:style style:name="WB" style:family="text"><style:text-properties fo:font-weight="bold"/></style:style>',
    '<style:style style:name="WI" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>',
    f'<style:style style:name="WC" style:family="text"><style:text-properties style:font-name="{B.MONO}" fo:font-size="8pt" fo:color="#1B2A41"/></style:style>',
    f'<style:style style:name="WL" style:family="text"><style:text-properties fo:color="{B.CYAN}" style:text-underline-style="solid" style:text-underline-width="auto" style:text-underline-color="font-color"/></style:style>',
]

# syntax-highlight colours for code blocks (GitHub-light-ish palette) --------- #
# Each Pygments token category maps to one of these text styles (see _tok_style).
CODE_STYLES = [
    '<style:style style:name="CC" style:family="text"><style:text-properties fo:color="#6A737D" fo:font-style="italic"/></style:style>',  # comment (italic, grey)
    '<style:style style:name="CK" style:family="text"><style:text-properties fo:color="#CF222E" fo:font-weight="bold"/></style:style>',    # keyword
    '<style:style style:name="CS" style:family="text"><style:text-properties fo:color="#0A3069"/></style:style>',                          # string
    '<style:style style:name="CN" style:family="text"><style:text-properties fo:color="#0550AE"/></style:style>',                          # number
    '<style:style style:name="CF" style:family="text"><style:text-properties fo:color="#8250DF"/></style:style>',                          # function / class / decorator name
    '<style:style style:name="CB" style:family="text"><style:text-properties fo:color="#953800"/></style:style>',                          # builtin
    '<style:style style:name="CV" style:family="text"><style:text-properties fo:color="#116329"/></style:style>',                          # variable / attribute name
]

# --------------------------------------------------------------------------- #
#  markdown (subset) -> ODF
# --------------------------------------------------------------------------- #
def _inline(t: str) -> str:
    t = R.esc(t)
    # [label](target) -> ODF hyperlink (used e.g. to reference the Odoo spec document)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)",
               r'<text:a xlink:type="simple" xlink:href="\2"><text:span text:style-name="WL">\1</text:span></text:a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r'<text:span text:style-name="WB">\1</text:span>', t)
    t = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r'<text:span text:style-name="WI">\1</text:span>', t)
    t = re.sub(r"`(.+?)`", r'<text:span text:style-name="WC">\1</text:span>', t)
    return t

def md_to_odf(md: str) -> str:
    out, bullets = [], []
    def flush():
        for b in bullets:
            out.append(f'<text:p text:style-name="Text_20_body">• {b}</text:p>')
        bullets.clear()
    for raw in md.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush(); continue
        if line.startswith("### "):
            flush(); out.append(f'<text:p text:style-name="Heading_20_3">{_inline(line[4:])}</text:p>')
        elif line.startswith("## "):
            flush(); out.append(f'<text:p text:style-name="Heading_20_3">{_inline(line[3:])}</text:p>')
        elif line.startswith("# "):
            flush(); out.append(f'<text:p text:style-name="Heading_20_2">{_inline(line[2:])}</text:p>')
        elif line.lstrip().startswith(("- ", "* ")):
            bullets.append(_inline(line.lstrip()[2:]))
        else:
            flush(); out.append(f'<text:p text:style-name="Text_20_body">{_inline(line)}</text:p>')
    flush()
    return "".join(out) or '<text:p text:style-name="Text_20_body"></text:p>'

# --------------------------------------------------------------------------- #
#  code / figure / table / text fragments  (ODF strings, append-friendly)
# --------------------------------------------------------------------------- #
def _code_seg(text, style=None):
    """One line-segment of code -> ODF, preserving every space (runs and leading)."""
    if not text:
        return ""
    s = R.esc(text)
    s = re.sub(r" {2,}", lambda m: f'<text:s text:c="{len(m.group())}"/>', s)
    s = re.sub(r"^ ", '<text:s/>', s)
    return f'<text:span text:style-name="{style}">{s}</text:span>' if style else s

def _tok_style(tok):
    """Map a Pygments token type to an ODF code-span style (None = default ink).

    Comments are italic+grey, keywords red, strings navy, numbers blue, function/class
    names purple, builtins brown, and every other name (variables, attributes) green —
    so variables are coloured distinctly from the calls and keywords around them.
    """
    from pygments.token import Comment, Keyword, String, Number, Name
    if tok in Comment:  return "CC"
    if tok in Keyword:  return "CK"
    if tok in String:   return "CS"
    if tok in Number:   return "CN"
    if tok in Name.Function or tok in Name.Class or tok in Name.Decorator:
        return "CF"
    if tok in Name.Builtin:
        return "CV" if tok in Name.Builtin.Pseudo else "CB"   # self/cls read as variables
    if tok in Name:     return "CV"
    return None

def _highlight_inner(src):
    """Syntax-highlight Python -> ODF runs joined by line-breaks, via the Pygments lexer.

    Pygments does the lexing and token classification; we only translate each token into
    a coloured ODF span (preserving indentation). Single spaces between tokens are kept as
    real spaces so the renderer can wrap an over-long line instead of running it off the page.
    """
    from pygments import lex
    from pygments.lexers import PythonLexer
    lines = [[]]                              # one list of span-strings per output line
    for tok, value in lex(src, PythonLexer()):
        style = _tok_style(tok)
        for i, segment in enumerate(value.split("\n")):
            if i:
                lines.append([])              # the token spanned a newline
            if segment:
                lines[-1].append(_code_seg(segment, style))
    while len(lines) > 1 and not lines[-1]:   # drop the trailing newline Pygments adds
        lines.pop()
    return "<text:line-break/>".join("".join(line) for line in lines)

def _plain_inner(src):
    body = []
    for ln in src.split("\n"):
        s = ln.replace("\t", "    ")
        lead = len(s) - len(s.lstrip(" "))
        c = R.esc(s)
        if lead:
            c = f'<text:s text:c="{lead}"/>' + R.esc(s[lead:])
        body.append(c)
    return "<text:line-break/>".join(body)

def _snippet(body: str) -> str:
    """Reduce a code cell to the concept-explaining essentials for the report.

    If a cell marks one or more regions with ``# snip`` ... ``# endsnip``, only
    those lines are shown in the report (non-adjacent regions joined by a ``# ...``
    elision marker). The notebook still runs the full cell — this only trims what
    is *printed*, so report code stays to short, illustrative snippets rather than
    full plotting dumps. No markers -> body returned unchanged.
    """
    regions, cur, inside, seen = [], [], False, False
    for ln in body.splitlines():
        s = ln.strip().lower()
        if s in ("# snip", "#snip"):
            inside, seen, cur = True, True, []
            continue
        if s in ("# endsnip", "#endsnip"):
            if cur:
                regions.append(cur)
            inside, cur = False, []
            continue
        if inside:
            cur.append(ln)
    if not seen:
        return body
    if cur:                       # unterminated final region
        regions.append(cur)
    return "\n# ...\n".join("\n".join(r) for r in regions)


def code_to_odf(src: str) -> str:
    src = src.rstrip("\n").replace("\t", "    ")
    try:
        inner = _highlight_inner(src)
    except Exception:                    # incomplete/invalid snippet -> plain, never fail
        inner = _plain_inner(src)
    return '<text:p text:style-name="Code">' + inner + "</text:p>"

def _notebook_code(nbp):
    """Concatenated source of a notebook's code cells (``@@`` marker lines stripped),
    so the appendix shows the real analysis code each question ran."""
    nb = nbformat.read(nbp, as_version=4)
    blocks = []
    for cell in nb.cells:
        if cell.cell_type != "code":
            continue
        _, body = _markers_and_body(cell)          # drop the @@slot tag lines
        body = body.strip("\n")
        if body:
            blocks.append(body)
    return "\n\n\n".join(blocks)

def coderef_to_odf(nbp, label=None):
    """A short 'see the notebook' note instead of the full source (for @@coderef)."""
    nb = os.path.basename(nbp)
    bits = f"Full code is in the accompanying notebook “{nb}”"
    if label:
        bits += f" — {label}"
    bits += ". Only the resulting output is reproduced here."
    return f'<text:p text:style-name="Placeholder">{R.esc(bits)}</text:p>'

def _first_comment(body):
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("#"):
            return s.lstrip("#").strip()
        if s:
            return ""
    return ""

def _uniq(rpt, base):
    """Return 0,1,2,... per ``base`` so several figures/tables appended to the SAME slot get
    distinct file names and style names (otherwise the second would overwrite the first)."""
    counts = getattr(rpt, "_wv_counts", None)
    if counts is None:
        counts = rpt._wv_counts = {}
    counts[base] = counts.get(base, 0) + 1
    return counts[base] - 1

def figure_to_odf(rpt, png: bytes, key: str, caption=None) -> str:
    from PIL import Image
    w_px, h_px = Image.open(io.BytesIO(png)).size
    w, h = R.fit_figure(w_px, h_px)
    nm = re.sub(r"[^A-Za-z0-9]", "_", key)
    sfx = (lambda i: "" if i == 0 else f"_{i}")(_uniq(rpt, "fig:" + nm))   # unique per appended figure
    nm = f"{nm}{sfx}"
    fname = f"Pictures/fig_{nm}.png"
    rpt.images[fname] = png
    return R.figure_frame(nm, w, h, fname, caption)

def table_to_odf(rpt, headers, rows, key: str, caption=None) -> str:
    n = len(headers)
    cw = round(B.CONTENT_W / n, 3) if n else B.CONTENT_W
    sty = re.sub(r"[^A-Za-z0-9]", "_", key)
    _u = _uniq(rpt, "tbl:" + sty)            # unique style names per table appended to the same slot
    if _u:
        sty = f"{sty}_{_u}"
    rpt._auto += R.table_styles(sty, cw)
    return R.table_frag(sty, n, headers, rows, caption)

# --------------------------------------------------------------------------- #
#  capture executed outputs
# --------------------------------------------------------------------------- #
class _TableParser(HTMLParser):
    """Parse a pandas-rendered <table> into (headers, rows) using stdlib only."""
    def __init__(self):
        super().__init__()
        self.in_thead = self.in_tbody = self.in_cell = False
        self.headers, self.rows, self._row, self._buf = [], [], [], []
    def handle_starttag(self, tag, attrs):
        if tag == "thead": self.in_thead = True
        elif tag == "tbody": self.in_tbody = True
        elif tag == "tr": self._row = []
        elif tag in ("th", "td"): self.in_cell = True; self._buf = []
    def handle_data(self, data):
        if self.in_cell: self._buf.append(data)
    def handle_endtag(self, tag):
        if tag == "thead": self.in_thead = False
        elif tag == "tbody": self.in_tbody = False
        elif tag in ("th", "td"):
            self.in_cell = False; self._row.append("".join(self._buf).strip())
        elif tag == "tr":
            if self.in_thead or (not self.in_tbody and not self.headers):
                self.headers = list(self._row)
            else:
                self.rows.append(list(self._row))

def _html_table(html: str):
    p = _TableParser(); p.feed(html)
    headers, rows = p.headers, p.rows
    # drop the DataFrame index column (its header cell is blank)
    if headers and headers[0] == "":
        headers = headers[1:]
        rows = [r[1:] for r in rows]
    return headers, rows

def _outputs(cell):
    imgs, tables, texts = [], [], []
    for o in cell.get("outputs", []):
        ot = o.get("output_type")
        if ot == "stream":
            texts.append(o.get("text", ""))
        elif ot in ("execute_result", "display_data", "error"):
            d = o.get("data", {})
            if "image/png" in d:
                imgs.append(_flatten_png_opaque(base64.b64decode(d["image/png"])))
            elif "text/html" in d and "<table" in d["text/html"]:
                tables.append(_html_table(d["text/html"]))
            elif "text/plain" in d:
                texts.append(d["text/plain"])
    return imgs, tables, texts

# --------------------------------------------------------------------------- #
#  marker parsing
# --------------------------------------------------------------------------- #
def _markers_and_body(cell):
    keys, kept = [], []
    for line in cell.source.splitlines():
        st = line.strip()
        if (st.startswith("@@") or st.startswith("# @@") or st.startswith("#@@")) and MARK.search(line):
            keys.extend(MARK.findall(line))
        else:
            kept.append(line)
    return keys, "\n".join(kept)

def _norm(key: str) -> str:
    return key if ":" in key else "text:" + key

# --------------------------------------------------------------------------- #
#  the compiler
# --------------------------------------------------------------------------- #
def _execute(nb, nbp):
    """Run the notebook in a fresh kernel so its outputs are current."""
    import os
    from nbconvert.preprocessors import ExecutePreprocessor
    ep = ExecutePreprocessor(timeout=600)
    ep.preprocess(nb, {"metadata": {"path": os.path.dirname(os.path.abspath(nbp)) or "."}})
    return nb


def weave(notebooks, template=None, out_odt=None, deck=None, deck_out=None,
          build=True, verbose=True, execute=False, appendix=None, appendix_intro=None):
    """Compile one or more tagged notebooks into the report (+ deck).

    execute=True runs each notebook in a fresh kernel first, so the captured tables /
    figures are always current (no need to re-run the notebook by hand). With
    execute=False the notebook must already have been executed and saved.

    appendix_intro (markdown) fills the report's {{text:appendix.intro}} slot, and
    appendix is a list of (section_title, [paths]) groups that fills {{code:appendix}}:
    each group gets a heading, then one syntax-highlighted block per file (a .py file is
    shown whole; a .ipynb contributes only its code cells) — a self-updating code appendix.
    """
    if isinstance(notebooks, str):
        notebooks = [notebooks]
    rpt = R.Report(template)
    rpt._auto.extend(SPAN_STYLES)
    rpt._auto.extend(CODE_STYLES)
    dk = deck if deck is not None else _Impress()
    frags = defaultdict(list)          # token -> [odf fragment, ...] (document order)
    filled, used_deck = [], []

    for nbp in notebooks:
        nb = nbformat.read(nbp, as_version=4)
        if execute:
            if verbose:
                print("executing", nbp, "...")
            _execute(nb, nbp)
        for cell in nb.cells:
            keys, body = _markers_and_body(cell)
            if not keys:
                continue
            imgs, tables, texts = _outputs(cell) if cell.cell_type == "code" else ([], [], [])
            for raw_key in keys:
                key = _norm(raw_key)
                ns = key.split(":")[0]
                name = key.split(":", 1)[1]
                if ns == "slide":
                    _do_slide(dk, name, cell, body, imgs, tables, texts, used_deck)
                    continue
                if ns == "coderef":      # reference the notebook instead of embedding code
                    frags["{{code:%s}}" % name].append(coderef_to_odf(nbp, _first_comment(body)))
                    filled.append("code:%s (ref)" % name)
                    continue
                token = "{{%s}}" % key
                if ns == "text":
                    if cell.cell_type == "markdown":
                        frags[token].append(md_to_odf(body))
                    else:
                        frag = code_to_odf(body) if body.strip() else ""
                        for h, r in tables:
                            frag += table_to_odf(rpt, h, r, name)
                        for png in imgs:
                            frag += figure_to_odf(rpt, png, name)
                        if texts:
                            frag += code_to_odf("".join(texts).rstrip())
                        frags[token].append(frag)
                elif ns == "code":
                    frags[token].append(code_to_odf(_snippet(body)))
                elif ns == "figure":      # the cell's visual output: image, else a table
                    if imgs:
                        frags[token].append(figure_to_odf(rpt, imgs[0], name)); filled.append(key)
                    elif tables:
                        h, r = tables[0]
                        frags[token].append(table_to_odf(rpt, h, r, name)); filled.append(key)
                    continue
                elif ns == "table":
                    if tables:
                        h, r = tables[0]
                        frags[token].append(table_to_odf(rpt, h, r, name)); filled.append(key)
                    continue
                filled.append(key)

    # appendix: library overview prose + one highlighted code block per source file
    if appendix_intro:
        frags["{{text:appendix.intro}}"].append(md_to_odf(appendix_intro))
    for section_title, paths in (appendix or []):
        frags["{{code:appendix}}"].append(
            f'<text:p text:style-name="Heading_20_2">{R.esc(section_title)}</text:p>')
        for path in paths:
            # a .py file is listed whole; a notebook contributes only its code cells
            # (its prose is already rendered in the report body), each under its filename.
            source = _notebook_code(path) if path.endswith(".ipynb") else open(path, encoding="utf-8").read()
            label = f'<text:p text:style-name="Heading_20_3">{R.esc(os.path.basename(path))}</text:p>'
            frags["{{code:appendix}}"].append(label + code_to_odf(source))

    for token, parts in frags.items():
        rpt._swap(token, "".join(parts))

    res = {"filled": sorted(set(filled)), "deck_slides": sorted(set(used_deck))}
    if build and out_odt:
        res["report"] = rpt.build(out_odt)
    else:
        res["report_obj"] = rpt
    if deck_out:
        res["deck"] = dk.build(deck_out)
    if verbose:
        print("filled report slots:", len(res["filled"]))
        for k in res["filled"]:
            print("   @@" + k)
        if used_deck:
            print("deck slides:", ", ".join(res["deck_slides"]))
    return res

def _do_slide(dk, name, cell, body, imgs, tables, texts, used_deck):
    sid, _, part = name.partition(".")
    kw = {}
    if part in ("", "figure") and imgs:
        kw["figure"] = imgs[0]
    if part == "conclusion":
        kw["conclusion"] = (body.strip() or "".join(texts).strip())
    if part == "bullets":
        kw["bullets"] = [b.lstrip("-* ").strip() for b in body.splitlines()
                         if b.strip() and b.lstrip().startswith(("-", "*"))] or \
                        [b.strip() for b in body.splitlines() if b.strip()]
    if part == "footnote":
        kw["footnote"] = (body.strip() or "".join(texts).strip())
    if part == "pageref":
        kw["pageref"] = (body.strip() or "".join(texts).strip())
    if part == "table" and tables:
        kw["table"] = tables[0]   # (headers, rows) from the cell's DataFrame output
    if not part and cell.cell_type == "markdown" and body.strip():
        kw["conclusion"] = body.strip()
    if kw:
        dk.slide(sid, **kw)
        used_deck.append(sid)
