"""
eduvos_itsca2.impress — branded Mutuka Automotive panel deck as ODP.

Drop-in replacement for slides.Deck (same .slide()/.build() API) that produces
a native LibreOffice Impress file (.odp) and a PDF export via libreoffice
--headless. No HTML or Chrome required. Open the .odp in Impress, press F5
for full-screen, and connect the HDMI.

    from eduvos_itsca2.impress import Impress
    dk = Impress()
    dk.slide("eda", figure=fig, conclusion="Price is right-skewed.")
    dk.build("build/ITSCA2-Project2-Presentation.odp")  # -> .odp + .pdf

The ODP is a ZIP of hand-authored XML (same technique as report.py for ODT) so
there are no external presentation libraries.
"""
from __future__ import annotations
import io, os, re, zipfile, subprocess, tempfile
from . import brand as B
from .slides import SLIDES


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _flatten_png_opaque(png: bytes, bg=(255, 255, 255)) -> bytes:
    """Composite an RGBA matplotlib PNG onto a solid background and drop the
    alpha channel.

    Matplotlib saves figures as RGBA even when the background is fully opaque.
    When LibreOffice exports the deck to PDF it turns that alpha channel into a
    separate soft-mask (smask) image. Several mobile PDF viewers (Google Drive,
    iOS Quick Look, various Android readers) fail to composite a JPEG against
    its smask and render the graph blank, even though the mask is all-opaque.
    Flattening to RGB here removes the smask entirely with no visual change, so
    every figure renders on phones as well as desktops.
    """
    try:
        from PIL import Image
    except ImportError:
        return png  # PIL unavailable — leave the figure as-is
    im = Image.open(io.BytesIO(png))
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        flat = Image.new("RGB", im.size, bg)
        flat.paste(im, mask=im.split()[-1])
        im = flat
    else:
        im = im.convert("RGB")
    out = io.BytesIO()
    im.save(out, format="png")
    return out.getvalue()


MIME = "application/vnd.oasis.opendocument.presentation"

# Slide size — 16:9 widescreen, cm
W, H = 33.867, 19.05
LM   = 1.5           # left margin
RM   = 1.5           # right margin
AW   = W - LM - RM  # ~30.87 cm usable width

# Mutuka logo pixel ratio (1492 w × 1022 h → height/width = 0.6851)
_LOGO_R = 1022 / 1492

# Footer bar geometry
_FH = 0.5            # footer bar height, cm
_FY = H - _FH        # footer bar top edge

# ODF namespace block (no manifest — that goes only in META-INF/manifest.xml)
_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" '
    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
    'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:xlink="http://www.w3.org/1999/xlink" '
    'office:version="1.3"'
)

_FONTS = (
    f'<office:font-face-decls>'
    f'<style:font-face style:name="{B.SANS}" svg:font-family="{B.SANS}"'
    f' style:font-family-generic="swiss"/>'
    f'</office:font-face-decls>'
)

_META = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    f'<office:document-meta {_NS}>'
    '<office:meta/>'
    '</office:document-meta>'
)

# --------------------------------------------------------------------------- #
#  Low-level XML helpers
# --------------------------------------------------------------------------- #

def _c(v: float) -> str:
    """Float → ODF cm string."""
    return f"{v:.3f}cm"


def _tx(x, y, w, h, style, *paras, pclass=None):
    """draw:frame with a draw:text-box containing the given paragraph strings."""
    pc = f' presentation:class="{pclass}"' if pclass else ""
    return (
        f'<draw:frame draw:style-name="{style}" draw:layer="layout"{pc}'
        f' svg:x="{_c(x)}" svg:y="{_c(y)}" svg:width="{_c(w)}" svg:height="{_c(h)}">'
        f'<draw:text-box fo:min-height="{_c(h)}">'
        + "".join(paras) +
        '</draw:text-box></draw:frame>'
    )


def _img(x, y, w, h, href):
    """draw:frame with an embedded image."""
    return (
        f'<draw:frame draw:style-name="G-IMG" draw:layer="layout"'
        f' svg:x="{_c(x)}" svg:y="{_c(y)}" svg:width="{_c(w)}" svg:height="{_c(h)}">'
        f'<draw:image xlink:href="{href}" xlink:type="simple"'
        f' xlink:show="embed" xlink:actuate="onLoad"/>'
        f'</draw:frame>'
    )


def _rect(x, y, w, h, style):
    """Filled rectangle shape."""
    return (
        f'<draw:rect draw:style-name="{style}" draw:layer="layout"'
        f' svg:x="{_c(x)}" svg:y="{_c(y)}" svg:width="{_c(w)}" svg:height="{_c(h)}"/>'
    )


def _p(text, style):
    return f'<text:p text:style-name="{style}">{_esc(text)}</text:p>'


def _span(text, style):
    return f'<text:span text:style-name="{style}">{_esc(text)}</text:span>'


def _bullet(text):
    return (
        f'<text:p text:style-name="P-Bullet">'
        f'<text:span text:style-name="P-BulletMk">◆  </text:span>{_esc(text)}'
        f'</text:p>'
    )


def _fit(png: bytes, box_w: float, box_h: float):
    """Return (w, h) in cm that fills box_w×box_h while preserving aspect ratio."""
    try:
        from PIL import Image
        pw, ph = Image.open(io.BytesIO(png)).size
        scale = min(box_w / pw, box_h / ph)
        return round(pw * scale, 3), round(ph * scale, 3)
    except Exception:
        return box_w, box_h


def _footer(num: int, total: int, section: str = "") -> list:
    """Navy footer bar: slide counter left · brand tagline centre · section ref right."""
    py = _FY + 0.08
    ph = _FH - 0.08
    els = [_rect(0, _FY, W, _FH, "G-NAVY")]
    els.append(_tx(LM, py, 5.0, ph, "G-TX", _p(f"{num} / {total}", "P-FtrL")))
    els.append(_tx(LM + 5.0, py, AW - 10.0, ph, "G-TX",
                   _p(f"{B.CLIENT}  ·  {B.TAGLINE}", "P-FtrC")))
    if section:
        els.append(_tx(W - RM - 6.5, py, 6.5, ph, "G-TX", _p(section, "P-FtrR")))
    return els


def _notes(text: str) -> str:
    if not text:
        return ""
    return (
        f'<presentation:notes draw:style-name="dp1">'
        f'<draw:frame presentation:class="notes" draw:layer="layout"'
        f' svg:x="2.058cm" svg:y="13.81cm" svg:width="17.271cm" svg:height="8.992cm">'
        f'<draw:text-box>'
        f'<text:p text:style-name="P-Footnote">{_esc(text)}</text:p>'
        f'</draw:text-box></draw:frame>'
        f'</presentation:notes>'
    )


def _tbl(headers, rows, x, y, w, h, tbl_id):
    """draw:frame containing a branded ODP table.

    Returns (frame_xml, [extra_style_xml, ...]).
    The extra styles (table + column widths) are per-table and must be included
    in office:automatic-styles — they use tbl_id to avoid name collisions.
    """
    n   = max(len(headers), 1)
    cw  = round(w / n, 4)
    ts  = f"TT{tbl_id}"   # table style name
    cs  = f"TC{tbl_id}"   # column style name
    extra = [
        # Table-level style: explicit width so LO doesn't collapse columns.
        f'<style:style style:name="{ts}" style:family="table">'
        f'<style:table-properties style:width="{_c(w)}" table:align="left"/>'
        f'</style:style>',
        # Column style: equal widths.
        f'<style:style style:name="{cs}" style:family="table-column">'
        f'<style:table-column-properties style:column-width="{_c(cw)}"/>'
        f'</style:style>',
    ]
    # Auto-size the frame: header row + body rows, capped at the available height.
    # ODP distributes svg:height evenly across rows, so a too-tall frame = huge empty rows.
    natural_h = round(0.9 + len(rows) * 0.68, 3)
    actual_h  = min(h, natural_h)

    hdr_cells = "".join(
        f'<table:table-cell office:value-type="string" table:style-name="TC-Hdr">'
        f'<text:p text:style-name="P-TblH">{_esc(str(col))}</text:p>'
        f'</table:table-cell>'
        for col in headers
    )
    body_rows = []
    for ri, row in enumerate(rows):
        cell_sty = "TC-Even" if ri % 2 else "TC-Odd"
        cells = "".join(
            f'<table:table-cell office:value-type="string" table:style-name="{cell_sty}">'
            f'<text:p text:style-name="P-TblC">{_esc(str(v))}</text:p>'
            f'</table:table-cell>'
            for v in row
        )
        body_rows.append(f'<table:table-row>{cells}</table:table-row>')
    # Header is a plain row (not table:table-header-rows) — LO Impress ignores
    # the header-rows element in slide tables and drops those rows on PDF export.
    xml = (
        f'<draw:frame draw:style-name="G-TBL" draw:layer="layout"'
        f' svg:x="{_c(x)}" svg:y="{_c(y)}" svg:width="{_c(w)}" svg:height="{_c(actual_h)}">'
        f'<table:table table:style-name="{ts}">'
        f'<table:table-column table:style-name="{cs}" table:number-columns-repeated="{n}"/>'
        f'<table:table-row>{hdr_cells}</table:table-row>'
        + "".join(body_rows)
        + '</table:table>'
        f'</draw:frame>'
    )
    return xml, extra


# --------------------------------------------------------------------------- #
#  Slide templates
# --------------------------------------------------------------------------- #

def _title_slide(s: dict, num: int = 0, total: int = 0) -> str:
    """Title-style slide (id='title' or 'qa')."""
    els = []
    # Left cyan accent bar
    els.append(_rect(0, 0, 0.5, H, "G-CYAN"))
    # Large Mutuka logo (top-left)
    lw, lh = 9.5, round(9.5 * _LOGO_R, 3)
    els.append(_img(LM, 1.0, lw, lh, "Pictures/mutuka.png"))
    # Kicker
    els.append(_tx(LM, lh + 1.2, AW, 0.8, "G-TX", _p(s["kicker"], "P-Kicker")))
    # Title
    ty = lh + 2.15
    els.append(_tx(LM, ty, AW, 3.0, "G-TX", _p(s["title"], "P-BigTitle"), pclass="title"))
    ty += 3.05
    if s.get("subtitle"):
        els.append(_tx(LM, ty, AW, 1.4, "G-TX", _p(s["subtitle"], "P-Subtitle")))
        ty += 1.5
    if s["id"] == "title":
        els.append(_tx(LM, ty, AW, 1.2, "G-TX", _p(B.TAGLINE, "P-Tagline")))
        who_y = max(ty + 1.5, H - 3.0)
        els.append(_tx(LM, who_y, AW, 2.8, "G-TX",
            f'<text:p text:style-name="P-Who">'
            f'{_span("Prepared by:  ", "P-WhoB")}{_esc(B.STUDENT_NAME)} · {_esc(B.STUDENT_NO)}</text:p>',
            f'<text:p text:style-name="P-Who">'
            f'{_span("Module:  ", "P-WhoB")}{_esc(B.MODULE_CODE)} — {_esc(B.MODULE_NAME)}</text:p>',
            f'<text:p text:style-name="P-Who">'
            f'{_span("Lecturer:  ", "P-WhoB")}{_esc(B.LECTURER)}'
            f'    {_span("Campus:  ", "P-WhoB")}{_esc(B.CAMPUS)}</text:p>',
        ))
    els.extend(_footer(num, total))
    return (
        f'<draw:page draw:name="{_esc(s["id"])}" draw:style-name="dp1"'
        f' draw:master-page-name="MasterPage">\n  '
        + "\n  ".join(els) + "\n"
        + _notes(s.get("note", ""))
        + "\n</draw:page>"
    )


def _content_slide(s: dict, fig_href: str | None, png: bytes | None,
                   take: str | None, bullets_ov: list | None,
                   footnote: str | None, pageref: str | None,
                   tbl=None, num: int = 0, total: int = 0,
                   tbl_idx: int = 0) -> tuple:
    """Standard content slide. Returns (page_xml, extra_styles_list)."""
    sid      = s["id"]
    bullets  = bullets_ov if bullets_ov is not None else s.get("bullets", [])
    has_fig  = fig_href is not None
    has_bul  = bool(bullets)
    has_tbl  = tbl is not None and len(tbl[0]) > 0
    has_take = take is not None
    has_fn   = footnote is not None
    pr_text  = pageref or s.get("section", "")
    extra    = []

    # Content area height shrinks when boxes follow below it
    if has_take and has_fn:
        content_h = 8.8
    elif has_take:
        content_h = 9.5
    elif has_fn:
        content_h = 10.5
    else:
        content_h = 13.2

    content_y      = 3.9
    content_bottom = content_y + content_h
    take_y         = content_bottom + 0.2
    take_h         = 2.0
    fn_y           = (take_y + take_h + 0.15) if has_take else (content_bottom + 0.2)
    fn_h           = 2.3

    els = []

    # Left accent bar
    els.append(_rect(0, 0, 0.5, H, "G-CYAN"))

    # Small logo (top-right)
    slw, slh = 3.8, round(3.8 * _LOGO_R, 3)
    els.append(_img(W - RM - slw, 0.35, slw, slh, "Pictures/mutuka.png"))

    # Kicker (leave space for logo)
    els.append(_tx(LM, 0.5, AW - slw - 0.4, 0.78, "G-TX", _p(s["kicker"], "P-Kicker")))

    # Title
    els.append(_tx(LM, 1.45, AW, 1.95, "G-TX", _p(s["title"], "P-Title"), pclass="title"))

    # Cyan decorative rule
    els.append(_rect(LM, 3.5, 5.0, 0.16, "G-CYAN"))

    # ── Content area ── #
    if has_tbl and has_bul:
        # Bullets left (~39%), table right (~61%)
        bw  = round(AW * 0.39, 3)
        gap = 0.7
        tw  = AW - bw - gap
        els.append(_tx(LM, content_y, bw, content_h, "G-TX",
                       *[_bullet(b) for b in bullets]))
        txml, tsty = _tbl(tbl[0], tbl[1], LM + bw + gap, content_y, tw, content_h,
                          f"n{tbl_idx}")
        els.append(txml); extra.extend(tsty)

    elif has_tbl and has_fig:
        # Figure left (~44%), table right (~56%)
        fw  = round(AW * 0.44, 3)
        gap = 0.6
        tw  = AW - fw - gap
        if png:
            fw2, fh2 = _fit(png, fw, content_h)
            els.append(_img(LM + (fw - fw2) / 2, content_y + (content_h - fh2) / 2,
                            fw2, fh2, fig_href))
        else:
            els.append(_img(LM, content_y, fw, content_h, fig_href))
        txml, tsty = _tbl(tbl[0], tbl[1], LM + fw + gap, content_y, tw, content_h,
                          f"n{tbl_idx}")
        els.append(txml); extra.extend(tsty)

    elif has_tbl:
        # Table fills the full content width
        txml, tsty = _tbl(tbl[0], tbl[1], LM, content_y, AW, content_h, f"n{tbl_idx}")
        els.append(txml); extra.extend(tsty)

    elif has_fig and has_bul:
        # Bullets left, figure right
        bw  = 13.5
        gap = 0.8
        fw  = AW - bw - gap
        fx  = LM + bw + gap
        els.append(_tx(LM, content_y, bw, content_h, "G-TX",
                       *[_bullet(b) for b in bullets]))
        if png:
            fw2, fh2 = _fit(png, fw, content_h)
            els.append(_img(fx + (fw - fw2) / 2, content_y + (content_h - fh2) / 2,
                            fw2, fh2, fig_href))
        else:
            els.append(_img(fx, content_y, fw, content_h, fig_href))

    elif has_fig:
        # Figure fills full width, centred
        if png:
            fw2, fh2 = _fit(png, AW, content_h)
            els.append(_img(LM + (AW - fw2) / 2, content_y + (content_h - fh2) / 2,
                            fw2, fh2, fig_href))
        else:
            els.append(_img(LM, content_y, AW, content_h, fig_href))

    elif has_bul:
        els.append(_tx(LM, content_y, AW, content_h, "G-TX",
                       *[_bullet(b) for b in bullets]))

    # ── Takeaway ── #
    if has_take:
        els.append(_rect(LM, take_y, 0.3, take_h, "G-CYAN"))
        els.append(_tx(LM + 0.45, take_y, AW - 0.45, take_h, "G-TINT",
                       f'<text:p text:style-name="P-Takeaway">'
                       f'{_span("Takeaway — ", "P-TakeLabel")}{_esc(take)}</text:p>'))

    # ── Footnote ── #
    if has_fn:
        els.append(_rect(LM, fn_y, AW, 0.04, "G-LINE"))
        els.append(_tx(LM, fn_y + 0.12, AW, fn_h, "G-TX", _p(footnote, "P-Footnote")))

    # ── Footer bar: slide counter · brand · section ref ── #
    els.extend(_footer(num, total, section=pr_text))

    page_xml = (
        f'<draw:page draw:name="{_esc(sid)}" draw:style-name="dp1"'
        f' draw:master-page-name="MasterPage">\n  '
        + "\n  ".join(els) + "\n"
        + _notes(s.get("note", ""))
        + "\n</draw:page>"
    )
    return page_xml, extra


# --------------------------------------------------------------------------- #
#  Document assembly
# --------------------------------------------------------------------------- #

def _auto_styles() -> str:
    return f"""
  <style:style style:name="dp1" style:family="drawing-page">
   <style:drawing-page-properties draw:fill="solid" draw:fill-color="#FFFFFF"
    presentation:background-visible="true" presentation:background-objects-visible="true"
    presentation:display-footer="false" presentation:display-header="false"
    presentation:display-date-time="false" presentation:display-page-number="false"/>
  </style:style>

  <style:style style:name="G-TX" style:family="graphic">
   <style:graphic-properties draw:fill="none" draw:stroke="none" fo:overflow-y="visible"/>
  </style:style>
  <style:style style:name="G-IMG" style:family="graphic">
   <style:graphic-properties draw:fill="none" draw:stroke="none"/>
  </style:style>
  <style:style style:name="G-TBL" style:family="graphic">
   <style:graphic-properties draw:fill="none" draw:stroke="none"/>
  </style:style>
  <style:style style:name="G-CYAN" style:family="graphic">
   <style:graphic-properties draw:fill="solid" draw:fill-color="{B.CYAN}" draw:stroke="none"/>
  </style:style>
  <style:style style:name="G-TINT" style:family="graphic">
   <style:graphic-properties draw:fill="solid" draw:fill-color="{B.TINT}"
    draw:stroke="solid" svg:stroke-color="{B.LINE}" svg:stroke-width="0.02cm"
    fo:padding-left="0.4cm" fo:padding-right="0.4cm"
    fo:padding-top="0.2cm" fo:padding-bottom="0.2cm" fo:overflow-y="visible"/>
  </style:style>
  <style:style style:name="G-LINE" style:family="graphic">
   <style:graphic-properties draw:fill="solid" draw:fill-color="{B.LINE}" draw:stroke="none"/>
  </style:style>
  <style:style style:name="G-NAVY" style:family="graphic">
   <style:graphic-properties draw:fill="solid" draw:fill-color="{B.NAVY}" draw:stroke="none"/>
  </style:style>

  <style:style style:name="P-Kicker" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:font-weight="bold"
    fo:color="{B.CYAN}" fo:letter-spacing="0.12cm" style:text-transform="uppercase"/>
  </style:style>
  <style:style style:name="P-Title" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="26pt" fo:font-weight="bold"
    fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="P-BigTitle" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="40pt" fo:font-weight="bold"
    fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="P-Subtitle" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-top="0.2cm" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="16pt"
    fo:color="{B.CYAN}" fo:font-style="italic"/>
  </style:style>
  <style:style style:name="P-Tagline" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-top="0.3cm" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="15pt"
    fo:font-weight="bold" fo:font-style="italic" fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="P-Who" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-top="0.12cm" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="11.5pt" fo:color="{B.MUTE}"/>
  </style:style>
  <style:style style:name="P-WhoB" style:family="text">
   <style:text-properties fo:font-weight="bold" fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="P-Bullet" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-top="0.26cm" fo:margin-bottom="0cm"
    fo:margin-left="0.6cm" fo:text-indent="-0.6cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="15pt" fo:color="{B.INK}"/>
  </style:style>
  <style:style style:name="P-BulletMk" style:family="text">
   <style:text-properties fo:color="{B.CYAN}" fo:font-weight="bold" fo:font-size="11pt"/>
  </style:style>
  <style:style style:name="P-Takeaway" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="14pt"
    fo:font-weight="bold" fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="P-TakeLabel" style:family="text">
   <style:text-properties fo:color="{B.CYAN}"/>
  </style:style>
  <style:style style:name="P-Footnote" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="8.5pt" fo:color="{B.MUTE}"/>
  </style:style>
  <style:style style:name="P-Pageref" style:family="paragraph">
   <style:paragraph-properties fo:text-align="end" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="8pt" fo:color="{B.MUTE}"/>
  </style:style>
  <style:style style:name="P-FtrL" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="7pt" fo:color="#FFFFFF"/>
  </style:style>
  <style:style style:name="P-FtrC" style:family="paragraph">
   <style:paragraph-properties fo:text-align="center" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="7pt" fo:color="#FFFFFF" fo:font-style="italic"/>
  </style:style>
  <style:style style:name="P-FtrR" style:family="paragraph">
   <style:paragraph-properties fo:text-align="end" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="7pt" fo:color="#FFFFFF"/>
  </style:style>

  <!-- Table cell styles (shared across all slides; per-table width styles are injected as extra_styles) -->
  <style:style style:name="TC-Hdr" style:family="table-cell">
   <style:table-cell-properties fo:background-color="{B.NAVY}" fo:padding="0.12cm"
    fo:border="0.01cm solid {B.NAVY}" fo:border-bottom="0.025cm solid {B.CYAN}"/>
  </style:style>
  <style:style style:name="TC-Odd" style:family="table-cell">
   <style:table-cell-properties fo:background-color="#FFFFFF" fo:padding="0.1cm"
    fo:border="0.01cm solid {B.LINE}"/>
  </style:style>
  <style:style style:name="TC-Even" style:family="table-cell">
   <style:table-cell-properties fo:background-color="{B.ALT}" fo:padding="0.1cm"
    fo:border="0.01cm solid {B.LINE}"/>
  </style:style>
  <style:style style:name="P-TblH" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9.5pt"
    fo:font-weight="bold" fo:color="#FFFFFF"/>
  </style:style>
  <style:style style:name="P-TblC" style:family="paragraph">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:color="{B.INK}"/>
  </style:style>"""


def styles_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles {_NS}>
 {_FONTS}
 <office:styles/>
 <office:automatic-styles>
  <style:page-layout style:name="PL">
   <style:page-layout-properties fo:page-width="{_c(W)}" fo:page-height="{_c(H)}"
    style:print-orientation="landscape"
    fo:margin-top="0cm" fo:margin-bottom="0cm"
    fo:margin-left="0cm" fo:margin-right="0cm"/>
  </style:page-layout>
  <style:style style:name="dp-master" style:family="drawing-page">
   <style:drawing-page-properties draw:fill="solid" draw:fill-color="#FFFFFF"/>
  </style:style>
 </office:automatic-styles>
 <office:master-styles>
  <style:master-page style:name="MasterPage"
   style:page-layout-name="PL" draw:style-name="dp-master"/>
 </office:master-styles>
</office:document-styles>"""


def content_xml(pages: str, extra_styles: list | None = None) -> str:
    extra = "\n".join(extra_styles or [])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document-content {_NS}>
 {_FONTS}
 <office:automatic-styles>
{_auto_styles()}
{extra}
 </office:automatic-styles>
 <office:body>
  <office:presentation>
{pages}
  </office:presentation>
 </office:body>
</office:document-content>"""


def manifest_xml(img_paths) -> str:
    _MNS = ('xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"'
            ' manifest:version="1.3"')
    rows = [
        f'<manifest:file-entry manifest:full-path="/"'
        f' manifest:version="1.3" manifest:media-type="{MIME}"/>',
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>',
        '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>',
        '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>',
        '<manifest:file-entry manifest:full-path="Pictures/mutuka.png"'
        ' manifest:media-type="image/png"/>',
    ]
    for p in img_paths:
        rows.append(f'<manifest:file-entry manifest:full-path="{p}"'
                    f' manifest:media-type="image/png"/>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<manifest:manifest {_MNS}>\n '
            + "\n ".join(rows) + '\n</manifest:manifest>')


def _asset(name: str) -> bytes:
    with open(os.path.join(os.path.dirname(__file__), "assets", name), "rb") as f:
        return f.read()


def _write_zip(path: str, pages_xml: str, images: dict, extra_styles: list | None = None):
    if os.path.exists(path):
        os.remove(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, MIME)
        z.writestr("META-INF/manifest.xml", manifest_xml(list(images.keys())))
        z.writestr("content.xml", content_xml(pages_xml, extra_styles=extra_styles))
        z.writestr("styles.xml", styles_xml())
        z.writestr("meta.xml", _META)
        z.writestr("Pictures/mutuka.png", _asset("mutuka_logo.png"))
        for p, data in images.items():
            z.writestr(p, data)


def render_pdf(src: str, outdir: str) -> str:
    subprocess.run(["pkill", "-9", "soffice"], capture_output=True)
    prof = "file://" + tempfile.mkdtemp(prefix="lo_odp_")
    subprocess.run(
        ["libreoffice", f"-env:UserInstallation={prof}", "--headless",
         "--convert-to", "pdf", "--outdir", outdir, src],
        capture_output=True, timeout=180,
    )
    return os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + ".pdf")


# --------------------------------------------------------------------------- #
#  Public class
# --------------------------------------------------------------------------- #

class Impress:
    """Build the panel deck as a native LibreOffice Impress ODP.

    Drop-in for slides.Deck — same ``.slide()`` / ``.build()`` API::

        dk = Impress()
        dk.slide("eda", figure=fig, conclusion="Price is right-skewed.")
        dk.build("build/ITSCA2-Project2-Presentation.odp")  # -> .odp + .pdf
    """

    def __init__(self):
        self._fig      = {}   # slide id → PNG bytes
        self._take     = {}   # slide id → takeaway text
        self._bullets  = {}   # slide id → [str, ...]
        self._footnote = {}   # slide id → footnote text
        self._pageref  = {}   # slide id → pageref override
        self._table    = {}   # slide id → (headers, rows)

    def slide(self, slide_id: str, figure=None, conclusion=None,
              bullets=None, footnote=None, pageref=None, table=None) -> "Impress":
        if slide_id not in {s["id"] for s in SLIDES}:
            raise KeyError(f"unknown slide id '{slide_id}'")
        if figure    is not None: self._fig[slide_id]      = self._to_png(figure)
        if conclusion is not None: self._take[slide_id]    = str(conclusion).strip()
        if bullets   is not None: self._bullets[slide_id]  = list(bullets)
        if footnote  is not None: self._footnote[slide_id] = str(footnote).strip()
        if pageref   is not None: self._pageref[slide_id]  = str(pageref).strip()
        if table     is not None: self._table[slide_id]    = self._to_table(table)
        return self

    @staticmethod
    def _to_table(data):
        """Normalise to (list[str], list[list[str]])."""
        if isinstance(data, tuple) and len(data) == 2:
            h, r = data
            return ([str(x) for x in h],
                    [[str(v) for v in row] for row in r])
        try:
            import pandas as pd
            if isinstance(data, pd.DataFrame):
                return (list(data.columns.astype(str)),
                        [[str(v) for v in row] for row in data.values])
        except (ImportError, AttributeError):
            pass
        raise TypeError(f"table must be (headers, rows) tuple or DataFrame, got {type(data).__name__}")

    @staticmethod
    def _to_png(fig, dpi: int = 150) -> bytes:
        if isinstance(fig, (bytes, bytearray)):
            return bytes(fig)
        if isinstance(fig, str) and os.path.exists(fig):
            return open(fig, "rb").read()
        buf = io.BytesIO()
        getattr(fig, "figure", fig).savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
        return _flatten_png_opaque(buf.getvalue())

    def _build_pages(self):
        images, pages, extra_styles = {}, [], []
        total = len(SLIDES)
        for num, s in enumerate(SLIDES, start=1):
            sid  = s["id"]
            png  = self._fig.get(sid)
            href = None
            if png:
                key       = re.sub(r"[^A-Za-z0-9]", "_", sid)
                href      = f"Pictures/fig_{key}.png"
                images[href] = png
            if s.get("kind") == "title":
                pages.append(_title_slide(s, num=num, total=total))
            else:
                page_xml, extra = _content_slide(
                    s, href, png,
                    take       = self._take.get(sid),
                    bullets_ov = self._bullets.get(sid),
                    footnote   = self._footnote.get(sid),
                    pageref    = self._pageref.get(sid),
                    tbl        = self._table.get(sid),
                    num=num, total=total,
                    tbl_idx=num,
                )
                pages.append(page_xml)
                extra_styles.extend(extra)
        return "\n".join(pages), images, extra_styles

    def build(self, out_odp: str, to_pdf: bool = True) -> dict:
        out_odp = os.path.abspath(out_odp)
        os.makedirs(os.path.dirname(out_odp) or ".", exist_ok=True)
        pages_xml, images, extra_styles = self._build_pages()
        _write_zip(out_odp, pages_xml, images, extra_styles=extra_styles)
        pdf = None
        if to_pdf:
            pdf = render_pdf(out_odp, os.path.dirname(out_odp))
        return {"odp": out_odp, "pdf": pdf}
