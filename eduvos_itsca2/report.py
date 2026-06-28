"""
eduvos_itsca2.report — branded Eduvos ITSCA2 Writer report engine.

Two things live here:
  * build_template(path)  -> writes the human-editable .ott template (with
    visible insertion slots / tokens).
  * class Report          -> loads that template and lets the notebook push
    text / code / figures / tables into the named slots, then build()s an
    .odt (+ PDF) with the Table of Contents pre-filled.

The whole thing is hand-authored ODF inside a zip — no fragile dependencies.
"""
from __future__ import annotations
import io, os, re, zipfile, subprocess, tempfile
from . import brand as B

# --------------------------------------------------------------------------- #
#  low-level helpers
# --------------------------------------------------------------------------- #
def esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

FONTS = f'''<office:font-face-decls>
  <style:font-face style:name="{B.SANS}" svg:font-family="{B.SANS}" style:font-family-generic="swiss"/>
  <style:font-face style:name="{B.MONO}" svg:font-family="&apos;{B.MONO}&apos;" style:font-family-generic="modern" style:font-pitch="fixed"/>
 </office:font-face-decls>'''

MIME_TEMPLATE = "application/vnd.oasis.opendocument.text-template"
MIME_TEXT     = "application/vnd.oasis.opendocument.text"

DECL = ("I declare that this assessment is my own original work except for source material explicitly acknowledged. "
        "I also declare that this assessment or any other of my original work related to it has not been previously, "
        "or is not being simultaneously, submitted for this or any other course. I am aware of the AI policy and "
        "acknowledge that I have not used any AI technology to generate or manipulate data, other than as permitted "
        "by the assessment instructions. I also declare that I am aware of the Institution’s policy and regulations "
        "on honesty in academic work as set out in the Conditions of Enrolment, and of the disciplinary guidelines "
        "applicable to breaches of such policy and regulations.")
REG = ("Eduvos (Pty) Ltd. (formerly Pearson Institute of Higher Education) is registered with the Department of Higher "
       "Education and Training as a private higher education institution under the Higher Education Act, 101, of 1997. "
       "Registration Certificate number: 2001/HE07/008")

# --------------------------------------------------------------------------- #
#  styles.xml
# --------------------------------------------------------------------------- #
def styles_xml() -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" office:version="1.3">
 {FONTS}
 <office:styles>
  <style:default-style style:family="paragraph">
   <style:paragraph-properties fo:hyphenate="false" fo:orphans="2" fo:widows="2"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9.5pt" fo:color="{B.INK}" fo:language="en" fo:country="ZA"/>
  </style:default-style>
  <style:style style:name="Standard" style:family="paragraph" style:class="text">
   <style:paragraph-properties fo:line-height="114%" fo:margin-bottom="0.16cm" fo:text-align="justify"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9.5pt" fo:color="{B.INK}"/>
  </style:style>
  <style:style style:name="Text_20_body" style:display-name="Text Body" style:family="paragraph" style:parent-style-name="Standard" style:class="text"/>
  <style:style style:name="Title" style:family="paragraph" style:class="chapter">
   <style:paragraph-properties fo:text-align="center" fo:margin-top="0.4cm" fo:margin-bottom="0.15cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="34pt" fo:font-weight="bold" fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="Subtitle" style:family="paragraph" style:class="chapter">
   <style:paragraph-properties fo:text-align="center" fo:margin-bottom="0.1cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="14pt" fo:color="{B.CYAN}" fo:font-style="italic"/>
  </style:style>
  <style:style style:name="CoverRule" style:family="paragraph">
   <style:paragraph-properties fo:text-align="center" fo:margin-top="0.1cm" fo:margin-bottom="0.45cm" fo:border-bottom="0.06cm solid {B.CYAN}" style:width="3cm"/>
  </style:style>
  <style:style style:name="CoverKicker" style:family="paragraph">
   <style:paragraph-properties fo:text-align="center" fo:margin-bottom="0.0cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="12pt" fo:font-weight="bold" fo:color="{B.MUTE}" fo:letter-spacing="0.12cm" style:text-transform="uppercase"/>
  </style:style>
  <style:style style:name="CoverLine" style:family="paragraph">
   <style:paragraph-properties fo:text-align="center" fo:margin-bottom="0.05cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="11pt" fo:color="{B.INK}"/>
  </style:style>
  <style:style style:name="CoverLineKey" style:family="text"><style:text-properties fo:font-weight="bold" fo:color="{B.NAVY}"/></style:style>
  <style:style style:name="CoverTagline" style:family="paragraph"><style:paragraph-properties fo:text-align="center" fo:margin-top="0.3cm" fo:margin-bottom="0.1cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="15pt" fo:font-style="italic" fo:font-weight="bold" fo:color="{B.MUTUKA_BLUE}" fo:letter-spacing="0.03cm"/></style:style>
  <style:style style:name="CoverConfidential" style:family="paragraph"><style:paragraph-properties fo:text-align="center" fo:margin-top="0.3cm" fo:border-top="0.02cm solid {B.LINE}" fo:padding-top="0.2cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="8.5pt" fo:color="{B.MUTE}"/></style:style>

  <style:style style:name="Heading_20_1" style:display-name="Heading 1" style:family="paragraph" style:parent-style-name="Standard" style:next-style-name="Text_20_body" style:class="text">
   <style:paragraph-properties fo:margin-top="0.6cm" fo:margin-bottom="0.25cm" fo:text-align="start" fo:keep-with-next="always" fo:border-bottom="0.05cm solid {B.CYAN}" fo:padding-bottom="0.12cm"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="14pt" fo:font-weight="bold" fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="Heading_20_2" style:display-name="Heading 2" style:family="paragraph" style:parent-style-name="Standard" style:next-style-name="Text_20_body" style:class="text">
   <style:paragraph-properties fo:margin-top="0.4cm" fo:margin-bottom="0.12cm" fo:text-align="start" fo:keep-with-next="always"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="11.5pt" fo:font-weight="bold" fo:color="{B.NAVY}"/>
  </style:style>
  <style:style style:name="Heading_20_3" style:display-name="Heading 3" style:family="paragraph" style:parent-style-name="Standard" style:next-style-name="Text_20_body" style:class="text">
   <style:paragraph-properties fo:margin-top="0.3cm" fo:margin-bottom="0.1cm" fo:text-align="start" fo:keep-with-next="always"/>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="10.5pt" fo:font-weight="bold" fo:color="{B.CYAN}"/>
  </style:style>
  <style:style style:name="Heading_20_1_20_Start" style:display-name="Heading 1 Start" style:family="paragraph" style:parent-style-name="Heading_20_1" style:master-page-name="Standard" style:next-style-name="Text_20_body"><style:paragraph-properties fo:break-before="page"/></style:style>
  <style:style style:name="Heading_20_1_20_Break" style:display-name="Heading 1 New Page" style:family="paragraph" style:parent-style-name="Heading_20_1" style:next-style-name="Text_20_body"><style:paragraph-properties fo:break-before="page"/></style:style>
  <style:style style:name="Contents_20_Heading" style:display-name="Contents Heading" style:family="paragraph" style:parent-style-name="Heading_20_1" style:next-style-name="Text_20_body" style:master-page-name="Standard"><style:paragraph-properties fo:break-before="page"/></style:style>
  <style:style style:name="Contents_20_1" style:display-name="Contents 1" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-top="0.12cm" fo:text-align="start"><style:tab-stops><style:tab-stop style:position="16.6cm" style:type="right" style:leader-char="."/></style:tab-stops></style:paragraph-properties>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="11pt" fo:font-weight="bold" fo:color="{B.NAVY}"/></style:style>
  <style:style style:name="Contents_20_2" style:display-name="Contents 2" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-left="0.6cm" fo:text-align="start"><style:tab-stops><style:tab-stop style:position="16.6cm" style:type="right" style:leader-char="."/></style:tab-stops></style:paragraph-properties>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="11pt" fo:color="{B.INK}"/></style:style>
  <style:style style:name="Contents_20_3" style:display-name="Contents 3" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-left="1.2cm" fo:text-align="start"><style:tab-stops><style:tab-stop style:position="16.6cm" style:type="right" style:leader-char="."/></style:tab-stops></style:paragraph-properties>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="10.5pt" fo:color="{B.INK}"/></style:style>

  <style:style style:name="Placeholder" style:family="paragraph" style:parent-style-name="Text_20_body"><style:text-properties style:font-name="{B.SANS}" fo:font-size="11pt" fo:font-style="italic" fo:color="{B.MUTE}"/></style:style>
  <style:style style:name="PlaceholderT" style:family="text"><style:text-properties fo:font-style="italic" fo:color="{B.MUTE}"/></style:style>
  <!-- visible insertion slot in the template -->
  <style:style style:name="Anchor" style:family="paragraph" style:parent-style-name="Text_20_body">
   <style:paragraph-properties fo:text-align="center" fo:background-color="#F7FAFB" fo:border="0.02cm dashed {B.CYAN}" fo:padding="0.18cm" fo:margin-top="0.12cm" fo:margin-bottom="0.18cm"/>
   <style:text-properties style:font-name="{B.MONO}" fo:font-size="9pt" fo:font-style="italic" fo:color="{B.MUTE}"/></style:style>

  <style:style style:name="Q_20_Label" style:display-name="Q Label" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.1cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:font-weight="bold" fo:color="{B.NAVY}" fo:letter-spacing="0.08cm" style:text-transform="uppercase"/></style:style>
  <style:style style:name="Q_20_Text" style:display-name="Q Text" style:family="paragraph"><style:paragraph-properties fo:line-height="114%" fo:text-align="justify"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:color="{B.NAVY}"/></style:style>
  <style:style style:name="Q_20_Ref" style:display-name="Q Ref" style:family="paragraph"><style:paragraph-properties fo:margin-top="0.08cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="8.5pt" fo:font-style="italic" fo:color="{B.MUTE}"/></style:style>

  <style:style style:name="Code" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:background-color="#F4F6F8" fo:padding="0.18cm" fo:border="0.01cm solid {B.LINE}" fo:margin-top="0.15cm" fo:margin-bottom="0.2cm" fo:text-align="start" fo:line-height="115%"/>
   <style:text-properties style:font-name="{B.MONO}" fo:font-size="7pt" fo:color="#1B2A41"/></style:style>
  <style:style style:name="Caption" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:text-align="center" fo:margin-top="0.05cm" fo:margin-bottom="0.3cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:font-style="italic" fo:color="{B.MUTE}"/></style:style>
  <style:style style:name="FigurePara" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:text-align="center" fo:margin-top="0.15cm" fo:margin-bottom="0.05cm"/></style:style>

  <style:style style:name="Reference" style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties fo:margin-left="1cm" fo:text-indent="-1cm" fo:margin-bottom="0.2cm" fo:text-align="start" fo:line-height="114%"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="9.5pt" fo:color="{B.INK}"/></style:style>

  <style:style style:name="CS_20_Title" style:display-name="CS Title" style:family="paragraph"><style:paragraph-properties fo:margin-top="0.15cm" fo:margin-bottom="0.1cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="22pt" fo:font-weight="bold" fo:color="{B.NAVY}"/></style:style>
  <style:style style:name="CS_20_Intro" style:display-name="CS Intro" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.3cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:font-weight="bold" fo:color="{B.INK}"/></style:style>
  <style:style style:name="CS_20_Decl" style:display-name="CS Decl" style:family="paragraph"><style:paragraph-properties fo:line-height="120%" fo:text-align="justify" fo:margin-top="0.1cm" fo:margin-bottom="0.2cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="8.5pt" fo:color="{B.INK}"/></style:style>
  <style:style style:name="CS_20_Label" style:display-name="CS Label" style:family="paragraph"><style:paragraph-properties fo:margin-top="0.15cm" fo:margin-bottom="0.03cm"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="9.5pt" fo:font-weight="bold" fo:color="{B.INK}"/></style:style>
  <style:style style:name="CS_20_Reg" style:display-name="CS Reg" style:family="paragraph"><style:paragraph-properties fo:margin-top="0.3cm" fo:border-top="0.01cm solid {B.LINE}" fo:padding-top="0.1cm" fo:line-height="115%"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="7.5pt" fo:color="{B.MUTE}"/></style:style>

  <style:style style:name="Header" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm" fo:border-bottom="0.02cm solid {B.LINE}" fo:padding-bottom="0.08cm" text:number-lines="false"><style:tab-stops><style:tab-stop style:position="16.6cm" style:type="right"/></style:tab-stops></style:paragraph-properties>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:color="{B.MUTE}"/></style:style>
  <style:style style:name="Footer" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:text-align="center" fo:margin-top="0cm" fo:border-top="0.02cm solid {B.LINE}" fo:padding-top="0.08cm" text:number-lines="false"><style:tab-stops><style:tab-stop style:position="8.3cm" style:type="center"/><style:tab-stop style:position="16.6cm" style:type="right"/></style:tab-stops></style:paragraph-properties>
   <style:text-properties style:font-name="{B.SANS}" fo:font-size="9pt" fo:color="{B.MUTE}"/></style:style>
 </office:styles>

 <office:automatic-styles>
  <style:page-layout style:name="pl-cover"><style:page-layout-properties fo:page-width="21.0cm" fo:page-height="29.7cm" style:print-orientation="portrait" fo:margin-top="1.8cm" fo:margin-bottom="1.5cm" fo:margin-left="2.0cm" fo:margin-right="2.0cm"/></style:page-layout>
  <style:page-layout style:name="pl-standard"><style:page-layout-properties fo:page-width="21.0cm" fo:page-height="29.7cm" style:print-orientation="portrait" fo:margin-top="2.4cm" fo:margin-bottom="2.0cm" fo:margin-left="2.2cm" fo:margin-right="2.2cm"/>
   <style:header-style><style:header-footer-properties fo:min-height="0.8cm" fo:margin-bottom="0.35cm"/></style:header-style>
   <style:footer-style><style:header-footer-properties fo:min-height="0.6cm" fo:margin-top="0.35cm"/></style:footer-style></style:page-layout>
 </office:automatic-styles>

 <office:master-styles>
  <style:master-page style:name="Cover" style:page-layout-name="pl-cover"/>
  <style:master-page style:name="Standard" style:page-layout-name="pl-standard">
   <style:header><text:p text:style-name="Header">{B.MODULE_CODE.split('-')[0]} &#183; {esc(B.MODULE_NAME)}<text:tab/>{esc(B.PROJECT)}</text:p></style:header>
   <style:footer><text:p text:style-name="Footer">ITSCA2 &#183; {esc(B.PROJECT)}<text:tab/>Page <text:page-number text:select-page="current">1</text:page-number> of <text:page-count>1</text:page-count><text:tab/>Eduvos</text:p></style:footer>
  </style:master-page>
 </office:master-styles>
</office:document-styles>'''

# --------------------------------------------------------------------------- #
#  content fragments
# --------------------------------------------------------------------------- #
def _cs_field(label, prefill=""):
    return (f'<table:table-row><table:table-cell table:style-name="CSKeyCell" office:value-type="string"><text:p text:style-name="CSKey">{esc(label)}</text:p></table:table-cell>'
            f'<table:table-cell table:style-name="CSLineCell" office:value-type="string"><text:p text:style-name="CSValSet">{esc(prefill)}</text:p></table:table-cell></table:table-row>')

def coversheet():
    logo = (f'<text:p text:style-name="CoverAnchor"><draw:frame draw:style-name="LogoFr" draw:name="LogoCS" '
            f'text:anchor-type="paragraph" svg:width="5.2cm" svg:height="1.911cm" draw:z-index="0">'
            f'<draw:image xlink:href="Pictures/logo.png" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/></draw:frame></text:p>')
    return f'''{logo}
  <text:p text:style-name="CS_20_Title">Individual Assessment Coversheet</text:p>
  <text:p text:style-name="CS_20_Intro">To be attached to the front of the assessment.</text:p>
  <table:table table:name="CSFields" table:style-name="CSFieldsTbl"><table:table-column table:style-name="CSColL"/><table:table-column table:style-name="CSColR"/>
   {_cs_field("Campus:", B.CAMPUS)}{_cs_field("Faculty:", B.FACULTY)}{_cs_field("Module Code:", B.MODULE_CODE)}{_cs_field("Group:", B.GROUP)}{_cs_field("Lecturer’s Name:", B.LECTURER)}{_cs_field("Student Full Name:", B.STUDENT_NAME)}{_cs_field("Student Number:", B.STUDENT_NO)}
  </table:table>
  <table:table table:name="CSYN" table:style-name="CSYNTbl"><table:table-column table:style-name="CSYNc1"/><table:table-column table:style-name="CSYNc2"/><table:table-column table:style-name="CSYNc3"/>
   <table:table-row><table:table-cell table:style-name="CSYNHead"><text:p text:style-name="DHead">Indicate</text:p></table:table-cell><table:table-cell table:style-name="CSYNHead"><text:p text:style-name="DHead">Yes</text:p></table:table-cell><table:table-cell table:style-name="CSYNHead"><text:p text:style-name="DHead">No</text:p></table:table-cell></table:table-row>
   <table:table-row><table:table-cell table:style-name="CSYNCell"><text:p text:style-name="DBody">Plagiarism report attached</text:p></table:table-cell><table:table-cell table:style-name="CSYNCell"><text:p text:style-name="DBody"></text:p></table:table-cell><table:table-cell table:style-name="CSYNCell"><text:p text:style-name="DBody"></text:p></table:table-cell></table:table-row>
  </table:table>
  <text:p text:style-name="CS_20_Label">Declaration:</text:p>
  <text:p text:style-name="CS_20_Decl">{esc(DECL)}</text:p>
  <table:table table:name="CSSig1" table:style-name="CSBoxTbl"><table:table-column table:style-name="CSHalf"/><table:table-column table:style-name="CSHalf"/>
   <table:table-row table:style-name="CSSigRow"><table:table-cell table:style-name="CSBoxCell"><text:p text:style-name="CS_20_Decl">Signature</text:p></table:table-cell><table:table-cell table:style-name="CSBoxCell"><text:p text:style-name="CS_20_Decl">Date</text:p></table:table-cell></table:table-row></table:table>
  <text:p text:style-name="CS_20_Label">Lecturer’s Comments:</text:p>
  <table:table table:name="CSComments" table:style-name="CSFullTbl"><table:table-column table:style-name="CSFull"/>
   <table:table-row table:style-name="CSCommentRow"><table:table-cell table:style-name="CSBoxCell"><text:p text:style-name="CS_20_Decl"></text:p></table:table-cell></table:table-row></table:table>
  <table:table table:name="CSMarks" table:style-name="CSFullTbl"><table:table-column table:style-name="CSFull"/>
   <table:table-row table:style-name="CSMarksRow"><table:table-cell table:style-name="CSBoxCell"><text:p text:style-name="CS_20_Marks">Marks Awarded:<text:tab/><text:tab/>%</text:p></table:table-cell></table:table-row></table:table>
  <table:table table:name="CSSig2" table:style-name="CSBoxTbl"><table:table-column table:style-name="CSHalf"/><table:table-column table:style-name="CSHalf"/>
   <table:table-row table:style-name="CSSigRow"><table:table-cell table:style-name="CSBoxCell"><text:p text:style-name="CS_20_Decl">Signature</text:p></table:table-cell><table:table-cell table:style-name="CSBoxCell"><text:p text:style-name="CS_20_Decl">Date</text:p></table:table-cell></table:table-row></table:table>
  <text:p text:style-name="CS_20_Reg">{esc(REG)}</text:p>'''

def title_page():
    h = round(7.0 * 1022 / 1492, 3)
    mlogo = (f'<text:p text:style-name="CoverAnchor2"><draw:frame draw:style-name="LogoFrC" draw:name="MutukaLogo" '
             f'text:anchor-type="paragraph" svg:width="7.0cm" svg:height="{h}cm" draw:z-index="0">'
             f'<draw:image xlink:href="Pictures/mutuka.png" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/></draw:frame></text:p>')
    return f'''{mlogo}
  <text:p text:style-name="CoverTagline">{esc(B.TAGLINE)}</text:p>
  <text:p text:style-name="CoverSpacer"/>
  <text:p text:style-name="CoverKicker">Prepared for {esc(B.CLIENT)}</text:p>
  <text:p text:style-name="Title">{esc(B.PROJECT)}</text:p>
  <text:p text:style-name="CoverRule"/>
  <text:p text:style-name="Subtitle">A Vehicle Valuation &amp; Decision-Support System</text:p>
  <text:p text:style-name="CoverSpacer"/>
  <text:p text:style-name="CoverLine"><text:span text:style-name="CoverLineKey">Prepared by: </text:span>{esc(B.STUDENT_NAME)} ({esc(B.STUDENT_NO)})</text:p>
  <text:p text:style-name="CoverLine"><text:span text:style-name="CoverLineKey">Module: </text:span>{esc(B.MODULE_CODE)} — {esc(B.MODULE_NAME)}</text:p>
  <text:p text:style-name="CoverLine"><text:span text:style-name="CoverLineKey">Campus: </text:span>{esc(B.CAMPUS)}<text:span text:style-name="CoverLineKey">  ·  Group: </text:span>{esc(B.GROUP)}</text:p>
  <text:p text:style-name="CoverLine"><text:span text:style-name="CoverLineKey">Lecturer: </text:span>{esc(B.LECTURER)}</text:p>
  <text:p text:style-name="CoverLine"><text:span text:style-name="CoverLineKey">Date: </text:span><text:date style:data-style-name="N_DateLong" text:date-value="2026-06-20" text:fixed="false">20 June 2026</text:date><text:span text:style-name="CoverLineKey">  ·  Total marks: </text:span>100</text:p>
  <text:p text:style-name="CoverSpacer"/>
  <text:p text:style-name="CoverConfidential">Confidential business report prepared for {esc(B.CLIENT)} · Submitted for ITSCA2 {esc(B.PROJECT)} · Eduvos</text:p>'''

TOC = '''<text:table-of-content text:style-name="Sect-TOC" text:protected="true" text:name="TOC">
   <text:table-of-content-source text:outline-level="3">
    <text:index-title-template text:style-name="Contents_20_Heading">Table of Contents</text:index-title-template>
    <text:table-of-content-entry-template text:outline-level="1" text:style-name="Contents_20_1"><text:index-entry-text/><text:index-entry-tab-stop style:type="right" style:leader-char="."/><text:index-entry-page-number/></text:table-of-content-entry-template>
    <text:table-of-content-entry-template text:outline-level="2" text:style-name="Contents_20_2"><text:index-entry-text/><text:index-entry-tab-stop style:type="right" style:leader-char="."/><text:index-entry-page-number/></text:table-of-content-entry-template>
    <text:table-of-content-entry-template text:outline-level="3" text:style-name="Contents_20_3"><text:index-entry-text/><text:index-entry-tab-stop style:type="right" style:leader-char="."/><text:index-entry-page-number/></text:table-of-content-entry-template>
   </text:table-of-content-source>
   <text:index-body>
    <text:index-title text:name="TOC_Head"><text:p text:style-name="Contents_20_Heading">Table of Contents</text:p></text:index-title>{ENTRIES}
   </text:index-body>
  </text:table-of-content>'''

# Real Project 2 structure (Mutuka Automotive). Tuple:
#   (num, title, marks, analytical, [ (sub_id, sub_title, sub_marks, verbatim_brief), ... ])
# analytical=True -> code+figure slots; False (Q4) -> narrative text slot only.
QUESTIONS = [
    ("1", "Data Understanding, Quality and Exploratory Analysis", 25, True, [
        ("1.1", "Define the Study Objective", 5,
         "Clearly define the objective of the study. Your definition must explain the business problem, the analytical task, and what would count as a successful solution. You should identify measurable performance indicators and explain how these indicators relate to Mutuka Automotive’s need for reliable vehicle valuation and decision support."),
        ("1.2", "Assess Data Integrity and Quality", 8,
         "Assess the integrity of the dataset and address any data-quality issues identified. Your analysis should consider missing values, duplicate records, inconsistent categories, incorrect data types, unrealistic or extreme values, and any other issues that may affect modelling. Clearly justify each data-handling decision and explain how poor data quality could affect the final valuation system."),
        ("1.3", "Exploratory Data Analysis", 12,
         "Use appropriate visualisations and summary statistics to explore the relevant attributes. Your EDA should examine distributions, relationships between variables, potential predictors of price or valuation category, and any patterns that may influence model choice. You must interpret the results rather than simply displaying graphs."),
    ]),
    ("2", "Vehicle Segmentation and Decision Categories", 25, True, [
        ("2.1", "Identify Vehicle Segments", 10,
         "Use analytical reasoning and/or clustering to identify meaningful groups of vehicles in the dataset. The segmentation should be based on variables available in the dataset, such as make or company name derived from CarName, fuel type, aspiration, body style, drive wheel, engine location, curb weight, engine size, horsepower, fuel consumption, dimensions, price, or other relevant specification variables. You must justify the features used for segmentation and explain what the resulting groups mean in the vehicle resale context."),
        ("2.2", "Create Decision Categories and Price Bands", 9,
         "Create meaningful price bands or business decision categories that could be used by Mutuka Automotive. For example, vehicles may be grouped as budget, mid-range, high-value, and premium, or as automatic valuation, manual review, and high-risk review. You must justify how the categories were created and discuss whether the categories are balanced, useful, and realistic."),
        ("2.3", "Business Value of Segmentation", 6,
         "Explain how the identified vehicle segments and decision categories could help Mutuka Automotive. Your discussion should show how segmentation can support pricing strategy, negotiation, manual inspection, risk identification, or prioritisation of vehicles."),
    ]),
    ("3", "Modelling and Evaluation", 30, True, [
        ("3.1", "Frame the Problem and Prepare Features", 6,
         "Clearly state the nature of the machine learning problem. Depending on your design, this may involve regression, classification, or a combination of both. Identify the target variable or target categories, select relevant attributes, and perform suitable feature transformations such as extracting the company or make from CarName, encoding categorical variables, scaling numerical variables, handling skewed variables, or creating derived features."),
        ("3.2", "Train and Compare Models", 10,
         "Train and compare at least three modelling approaches: one simple baseline model, and one more flexible model capable of capturing non-linear relationships. Report your findings and recommendations. The final choice should be based on predictive performance, interpretability, generalisation, and suitability for Mutuka Automotive’s business context."),
        ("3.3", "Evaluate the Models", 7,
         "Evaluate the models using an appropriate validation strategy and relevant metrics. Regression models may be assessed using metrics such as MAE, RMSE, R-squared, or percentage error, while classification models may be assessed using accuracy, precision, recall, F1-score, confusion matrices, or other justified measures. You must report both training and generalisation performance where appropriate."),
        ("3.4", "Analyse Strengths and Weaknesses", 7,
         "Analyse where the final model performs well and where it performs poorly. Consider whether the model tends to overestimate or underestimate certain groups of vehicles, such as low-value vehicles, high-value vehicles, high-horsepower vehicles, large-engine vehicles, fuel-efficient vehicles, rare body styles, premium makes, or vehicles with unusual specification combinations. Explain what these errors imply for business use and identify cases where the model should not be trusted without manual review."),
    ]),
    ("4", "Professional Presentation", 20, False, [
        ("4.1", "Summarise the Key Findings", 4,
         "In your presentation, briefly summarise the main findings from Questions 1 to 3 and explain why they matter for Mutuka Automotive: the business objective, important data-quality decisions, key EDA insights, vehicle segmentation or valuation grouping, and the main findings from the model comparison. Marks are awarded for interpretation and synthesis, not for merely showing code, tables, or graphs."),
        ("4.2", "Define Acceptable Accuracy", 4,
         "Based on the model performance, decide whether the final model is accurate enough to be used as a first-level vehicle valuation tool. Define an acceptable prediction-error range for this dataset and business context, such as whether an error of R1 500, R3 000, or R5 000 would be acceptable, or whether a percentage-based error threshold would be more appropriate. The threshold must be justified in relation to vehicle price, negotiation risk, profit implications, and customer trust, using appropriate metrics, validation results, and visualisations."),
        ("4.3", "Practical Decision Rules", 4,
         "Present practical decision rules for how Mutuka Automotive should use the model. For example, vehicles with reliable predictions may receive an automated preliminary estimate; vehicles with unusual specification combinations, rare categories, high predicted error, or values outside the training data range may be referred for manual review; and high-value or high-risk vehicles may require additional inspection before a final offer is made. The decision rules must follow logically from the analysis and model results."),
        ("4.4", "Business Consequences of Errors", 4,
         "Explain the business consequences of the model’s errors. Consider the effect of overpricing, underpricing, misclassification of valuation bands, or incorrect automated approval. You must connect the error analysis from Question 3 to practical risks such as financial loss, unfair offers, customer dissatisfaction, reputational damage, or poor negotiation decisions. Clearly identify the types of vehicles or situations where the model should not be trusted without human review, especially because the dataset does not include mileage, age, condition, service history, or accident history."),
        ("4.5", "Final Recommendation", 4,
         "End the presentation with a clear recommendation to Mutuka Automotive. State whether the model should be used for full automation, partial automation, decision support only, or further development before deployment. The recommendation must be supported by evidence from the EDA, segmentation or valuation grouping, model comparison, evaluation results, error analysis, and risk-based decision framework."),
    ]),
]

def _anchor(token, hint):
    return f'<text:p text:style-name="Anchor">{token}  —  {esc(hint)}</text:p>'

def _qbox(sid, smarks, brief):
    nm = re.sub(r'[^A-Za-z0-9]', '_', sid)
    return (f'<table:table table:name="QB_{nm}" table:style-name="QBoxTable"><table:table-column table:style-name="QBoxCol"/>'
            f'<table:table-row><table:table-cell table:style-name="QBoxCell" office:value-type="string">'
            f'<text:p text:style-name="Q_20_Label">Question {sid} &#183; {smarks} Marks</text:p>'
            f'<text:p text:style-name="Q_20_Text">{esc(brief)}</text:p>'
            f'<text:p text:style-name="Q_20_Ref">Verbatim from the ITSCA2 Project 2 brief (Matanga, 2026).</text:p>'
            f'</table:table-cell></table:table-row></table:table>')

def body():
    out = []
    out.append('<text:h text:style-name="Heading_20_1_20_Start" text:outline-level="1">Introduction and Approach</text:h>')
    out.append(f'<text:p text:style-name="Text_20_body">{esc("This report develops a data-driven vehicle valuation and decision-support tool for " + B.CLIENT + ", a used-car reseller. Because the supplied dataset describes vehicle specifications and price but not mileage, age, condition, service or accident history, the tool is treated as a specification-based first-level valuation and decision-support system rather than a complete market valuation. The work follows a standard data-science workflow — data understanding and quality, exploratory analysis, segmentation, modelling and evaluation, and a risk-based decision framework — and is reported against the four questions of the brief.")}</text:p>')
    out.append(_anchor("{{text:intro}}", "Introduction / approach paragraph from the notebook"))
    out.append('<text:h text:style-name="Heading_20_2" text:outline-level="2">Dataset at a Glance</text:h>')
    out.append(_anchor("{{table:dataset.profile}}", "df.describe()/head() table from the notebook"))
    for num, title, qmarks, analytical, subs in QUESTIONS:
        out.append(f'<text:h text:style-name="Heading_20_1_20_Break" text:outline-level="1">Question {num} — {esc(title)} ({qmarks} Marks)</text:h>')
        if not analytical:
            out.append(f'<text:p text:style-name="Text_20_body">{esc("Question 4 is delivered as the professional panel presentation (see the accompanying slide deck). The synthesis below mirrors the talk and is written for both technical and non-technical stakeholders at " + B.CLIENT + ".")}</text:p>')
        for sid, sub, smarks, brief in subs:
            out.append(f'<text:h text:style-name="Heading_20_2" text:outline-level="2">{sid} {esc(sub)}</text:h>')
            out.append(_qbox(sid, smarks, brief))
            if analytical:
                out.append(_anchor("{{text:q%s.approach}}" % sid, "Approach & reasoning (cite sources as (Author, Year))"))
                out.append(_anchor("{{code:q%s}}" % sid, "Python code for this sub-question"))
                out.append(_anchor("{{figure:q%s}}" % sid, "Output chart / visualisation"))
                out.append(_anchor("{{table:q%s}}" % sid, "Output table(s) — one or more append here"))
                out.append(_anchor("{{text:q%s.interpret}}" % sid, "Interpretation of the result"))
            else:
                out.append(_anchor("{{text:q%s}}" % sid, "Your synthesised answer for the presentation"))
    out.append('<text:h text:style-name="Heading_20_1_20_Break" text:outline-level="1">Conclusion</text:h>')
    out.append(_anchor("{{text:conclusion}}", "Concluding summary"))
    out.append('<text:h text:style-name="Heading_20_1_20_Break" text:outline-level="1">AI Assistance Declaration</text:h>')
    out.append('<text:p text:style-name="Text_20_body">State clearly which AI tools (if any) were used, for what purpose, and how the output was verified, in line with the Eduvos assessment policy.</text:p>')
    out.append(_anchor("{{text:ai}}", "Your AI assistance declaration"))
    out.append('<text:h text:style-name="Heading_20_1_20_Break" text:outline-level="1">References</text:h>')
    out.append('<text:p text:style-name="Text_20_body">All sources are listed alphabetically in Harvard (Eduvos) style. Every in-text citation must have a matching entry here, and vice versa.</text:p>')
    for ref in [
        "Erasmus, J., 2026. <i>Mutuka Automotive Vehicle Valuation: project source code.</i> [online] GitHub. Available at: &lt;https://github.com/jacobuserasmus/itsca2-project2-mutuka&gt; [Accessed 28 June 2026].",
        "Kaggle, 2018. <i>Car Price Prediction Dataset.</i> [online] Available at: &lt;https://www.kaggle.com&gt; [Accessed 20 June 2026].",
        "McKinney, W., 2017. <i>Python for Data Analysis.</i> 2nd ed. Sebastopol: O’Reilly Media.",
        "VanderPlas, J., 2016. <i>Python Data Science Handbook.</i> Sebastopol: O’Reilly Media.",
    ]:
        ref = ref.replace("<i>", '<text:span text:style-name="PlaceholderT">').replace("</i>", "</text:span>")
        out.append(f'<text:p text:style-name="Reference">{ref}</text:p>')
    out.append(_anchor("{{text:references.extra}}", "Add the sources you actually cite"))
    # Appendix: the eduvos_itsca2 library overview + full source listing. The {{...}}
    # anchors are filled by the weave compiler (appendix_intro + appendix files); if
    # left unfilled they are stripped, so the heading only ships when there is content.
    out.append('<text:h text:style-name="Heading_20_1_20_Break" text:outline-level="1">Appendix — The eduvos_itsca2 Library and Source Code</text:h>')
    out.append(_anchor("{{text:appendix.intro}}", "Library overview prose (from the compiler)"))
    out.append(_anchor("{{code:appendix}}", "Full module source, one block per file"))
    return "\n  ".join(out)

# automatic styles needed by content.xml
def _content_auto_styles(extra=""):
    return f'''<number:date-style style:name="N_DateLong"><number:day number:style="long"/><number:text> </number:text><number:month number:style="long" number:textual="true"/><number:text> </number:text><number:year number:style="long"/></number:date-style>
  <style:style style:name="CoverAnchor" style:family="paragraph" style:master-page-name="Cover"><style:paragraph-properties fo:text-align="start" fo:margin-bottom="0cm"/></style:style>
  <style:style style:name="CoverAnchor2" style:family="paragraph" style:master-page-name="Cover"><style:paragraph-properties fo:break-before="page" fo:text-align="center" fo:margin-bottom="0cm"/></style:style>
  <style:style style:name="CoverSpacer" style:family="paragraph"><style:paragraph-properties fo:margin-top="2.2cm"/></style:style>
  <style:style style:name="Sect-TOC" style:family="section"/>
  <style:style style:name="LogoFr" style:family="graphic"><style:graphic-properties style:wrap="none" style:vertical-pos="top" style:horizontal-pos="left" fo:margin="0cm"/></style:style>
  <style:style style:name="LogoFrC" style:family="graphic"><style:graphic-properties style:wrap="none" style:vertical-pos="top" style:horizontal-pos="center" fo:margin="0cm"/></style:style>
  <style:style style:name="FigFrC" style:family="graphic"><style:graphic-properties style:vertical-pos="top" style:vertical-rel="baseline" style:wrap="none" fo:margin-top="0.1cm" fo:margin-bottom="0.1cm"/></style:style>
  <style:style style:name="QBoxTable" style:family="table"><style:table-properties style:width="16.6cm" table:align="margins" fo:margin-top="0.15cm" fo:margin-bottom="0.25cm" fo:keep-with-next="always"/></style:style>
  <style:style style:name="QBoxCol" style:family="table-column"><style:table-column-properties style:column-width="16.6cm"/></style:style>
  <style:style style:name="QBoxCell" style:family="table-cell"><style:table-cell-properties fo:background-color="{B.TINT}" fo:padding-top="0.2cm" fo:padding-bottom="0.2cm" fo:padding-left="0.3cm" fo:padding-right="0.25cm" fo:border-left="0.1cm solid {B.CYAN}" fo:border-top="0.01cm solid {B.LINE}" fo:border-bottom="0.01cm solid {B.LINE}" fo:border-right="0.01cm solid {B.LINE}"/></style:style>
  <style:style style:name="DHead" style:family="paragraph"><style:paragraph-properties fo:text-align="start"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="10pt" fo:font-weight="bold" fo:color="#FFFFFF"/></style:style>
  <style:style style:name="DBody" style:family="paragraph"><style:paragraph-properties fo:text-align="start"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="10pt" fo:color="{B.INK}"/></style:style>
  <style:style style:name="CSFieldsTbl" style:family="table"><style:table-properties style:width="17.0cm" table:align="left" fo:margin-top="0.1cm"/></style:style>
  <style:style style:name="CSColL" style:family="table-column"><style:table-column-properties style:column-width="4.6cm"/></style:style>
  <style:style style:name="CSColR" style:family="table-column"><style:table-column-properties style:column-width="12.4cm"/></style:style>
  <style:style style:name="CSKeyCell" style:family="table-cell"><style:table-cell-properties fo:padding-top="0.12cm" fo:padding-bottom="0.05cm" style:vertical-align="bottom"/></style:style>
  <style:style style:name="CSLineCell" style:family="table-cell"><style:table-cell-properties fo:padding-top="0.12cm" fo:padding-bottom="0.05cm" fo:padding-left="0.1cm" fo:border-bottom="0.02cm solid {B.FIELD}" style:vertical-align="bottom"/></style:style>
  <style:style style:name="CSKey" style:family="paragraph"><style:paragraph-properties fo:text-align="start"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="10.5pt" fo:font-weight="bold" fo:color="{B.NAVY}"/></style:style>
  <style:style style:name="CSValSet" style:family="paragraph"><style:paragraph-properties fo:text-align="start"/><style:text-properties style:font-name="{B.SANS}" fo:font-size="10.5pt" fo:color="{B.INK}"/></style:style>
  <style:style style:name="CSYNTbl" style:family="table"><style:table-properties style:width="13.5cm" table:align="left" fo:margin-top="0.1cm"/></style:style>
  <style:style style:name="CSYNc1" style:family="table-column"><style:table-column-properties style:column-width="8.5cm"/></style:style>
  <style:style style:name="CSYNc2" style:family="table-column"><style:table-column-properties style:column-width="2.5cm"/></style:style>
  <style:style style:name="CSYNc3" style:family="table-column"><style:table-column-properties style:column-width="2.5cm"/></style:style>
  <style:style style:name="CSYNHead" style:family="table-cell"><style:table-cell-properties fo:background-color="{B.NAVY}" fo:padding="0.1cm" fo:border="0.01cm solid {B.NAVY}"/></style:style>
  <style:style style:name="CSYNCell" style:family="table-cell"><style:table-cell-properties fo:padding="0.18cm" fo:border="0.01cm solid {B.FIELD}"/></style:style>
  <style:style style:name="CSBoxTbl" style:family="table"><style:table-properties style:width="16.6cm" table:align="left" fo:margin-top="0.15cm"/></style:style>
  <style:style style:name="CSFullTbl" style:family="table"><style:table-properties style:width="16.6cm" table:align="left" fo:margin-top="0.15cm"/></style:style>
  <style:style style:name="CSHalf" style:family="table-column"><style:table-column-properties style:column-width="8.3cm"/></style:style>
  <style:style style:name="CSFull" style:family="table-column"><style:table-column-properties style:column-width="16.6cm"/></style:style>
  <style:style style:name="CSBoxCell" style:family="table-cell"><style:table-cell-properties fo:padding="0.12cm" fo:border="0.01cm solid {B.FIELD}" style:vertical-align="top"/></style:style>
  <style:style style:name="CSSigRow" style:family="table-row"><style:table-row-properties style:min-row-height="1.1cm"/></style:style>
  <style:style style:name="CSCommentRow" style:family="table-row"><style:table-row-properties style:min-row-height="2.0cm"/></style:style>
  <style:style style:name="CSMarksRow" style:family="table-row"><style:table-row-properties style:min-row-height="0.9cm"/></style:style>
  <style:style style:name="CS_20_Marks" style:family="paragraph"><style:paragraph-properties fo:text-align="start"><style:tab-stops><style:tab-stop style:position="13cm"/><style:tab-stop style:position="16cm" style:type="right"/></style:tab-stops></style:paragraph-properties><style:text-properties style:font-name="{B.SANS}" fo:font-size="10pt" fo:font-weight="bold" fo:color="{B.NAVY}"/></style:style>{extra}'''

def content_xml(entries="", extra_auto=""):
    toc = TOC.replace("{ENTRIES}", entries)
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" office:version="1.3">
 {FONTS}
 <office:automatic-styles>
  {_content_auto_styles(extra_auto)}
 </office:automatic-styles>
 <office:body><office:text text:use-soft-page-breaks="true">
  {coversheet()}
  {title_page()}
  {toc}
  {body()}
  </office:text></office:body>
</office:document-content>'''

def manifest_xml(images, mime):
    rows = [f'<manifest:file-entry manifest:full-path="/" manifest:version="1.3" manifest:media-type="{mime}"/>',
            '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>',
            '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>',
            '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>',
            '<manifest:file-entry manifest:full-path="Pictures/logo.png" manifest:media-type="image/png"/>',
            '<manifest:file-entry manifest:full-path="Pictures/mutuka.png" manifest:media-type="image/png"/>']
    for path in images:
        rows.append(f'<manifest:file-entry manifest:full-path="{path}" manifest:media-type="image/png"/>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">\n '
            + "\n ".join(rows) + "\n</manifest:manifest>")

META = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" xmlns:dc="http://purl.org/dc/elements/1.1/" office:version="1.3">'
        '<office:meta><dc:title>ITSCA2 Project 2 Report</dc:title><meta:generator>eduvos_itsca2</meta:generator></office:meta></office:document-meta>')

def _asset_bytes(name):
    with open(os.path.join(os.path.dirname(__file__), "assets", name), "rb") as f:
        return f.read()

def _write_zip(path, content, mime, images):
    if os.path.exists(path):
        os.remove(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        zi = zipfile.ZipInfo("mimetype"); zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, mime)
        z.writestr("META-INF/manifest.xml", manifest_xml(images, mime))
        z.writestr("content.xml", content)
        z.writestr("styles.xml", styles_xml())
        z.writestr("meta.xml", META)
        z.writestr("Pictures/logo.png", _asset_bytes("logo.png"))
        z.writestr("Pictures/mutuka.png", _asset_bytes("mutuka_logo.png"))
        for p, data in images.items():
            z.writestr(p, data)

def build_template(path):
    """Write the human-editable .ott template with visible insertion slots."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    _write_zip(path, content_xml(), MIME_TEMPLATE, {})
    return path

# --------------------------------------------------------------------------- #
#  rendering helpers
# --------------------------------------------------------------------------- #
def render_pdf(src, outdir):
    subprocess.run(["pkill", "-9", "soffice"], capture_output=True)
    prof = "file://" + tempfile.mkdtemp(prefix="lo_")
    subprocess.run(["libreoffice", "-env:UserInstallation=" + prof, "--headless",
                    "--convert-to", "pdf", "--outdir", outdir, src],
                   capture_output=True, timeout=180)
    return os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + ".pdf")

def _page_text(pdf, page):
    r = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout", pdf, "-"],
                       capture_output=True, text=True)
    return r.stdout

# --------------------------------------------------------------------------- #
#  shared figure / table builders (used by both Report and the weave compiler)
# --------------------------------------------------------------------------- #
def fit_figure(w_px, h_px, width_cm=None):
    """On-page (width, height) in cm for an image of pixel size w_px x h_px.

    Starts from the requested width (default: content width, capped at 15 cm) and
    clamps the height to one page's usable height so a tall figure never overflows.
    """
    w = width_cm or min(B.CONTENT_W, 15.0)
    h = round(w * h_px / w_px, 3)
    if h > 21.0:                       # keep tall figures within one page's usable height
        w = round(w * 21.0 / h, 3); h = 21.0
    return w, h

def figure_frame(nm, w, h, fname, caption=None):
    """ODF for a centred, inline (as-char) image frame, plus an optional caption line."""
    frag = (f'<text:p text:style-name="FigurePara"><draw:frame draw:style-name="FigFrC" draw:name="img_{nm}" '
            f'text:anchor-type="as-char" svg:width="{w}cm" svg:height="{h}cm">'
            f'<draw:image xlink:href="{fname}" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/></draw:frame></text:p>')
    if caption:
        frag += f'<text:p text:style-name="Caption">{esc(caption)}</text:p>'
    return frag

def table_styles(sty, cw):
    """The five per-table automatic styles: table, column, header cell, odd/even body cell."""
    return [
        f'<style:style style:name="T_{sty}" style:family="table"><style:table-properties style:width="{B.CONTENT_W}cm" table:align="left" fo:margin-top="0.15cm" fo:margin-bottom="0.1cm"/></style:style>',
        f'<style:style style:name="T_{sty}_c" style:family="table-column"><style:table-column-properties style:column-width="{cw}cm"/></style:style>',
        f'<style:style style:name="T_{sty}_h" style:family="table-cell"><style:table-cell-properties fo:background-color="{B.NAVY}" fo:padding="0.12cm" fo:border="0.01cm solid {B.NAVY}"/></style:style>',
        f'<style:style style:name="T_{sty}_o" style:family="table-cell"><style:table-cell-properties fo:background-color="#FFFFFF" fo:padding="0.1cm" fo:border="0.01cm solid {B.LINE}"/></style:style>',
        f'<style:style style:name="T_{sty}_e" style:family="table-cell"><style:table-cell-properties fo:background-color="{B.ALT}" fo:padding="0.1cm" fo:border="0.01cm solid {B.LINE}"/></style:style>',
    ]

def table_frag(sty, n, headers, rows, caption=None):
    """ODF for a branded table: navy header row + zebra-striped body. Cell values escaped here."""
    parts = [f'<table:table table:name="TB_{sty}" table:style-name="T_{sty}"><table:table-column table:style-name="T_{sty}_c" table:number-columns-repeated="{n}"/>']
    parts.append("<table:table-row>" + "".join(
        f'<table:table-cell table:style-name="T_{sty}_h"><text:p text:style-name="DHead">{esc(c)}</text:p></table:table-cell>' for c in headers) + "</table:table-row>")
    for ri, row in enumerate(rows):
        cell = f"T_{sty}_e" if ri % 2 else f"T_{sty}_o"
        parts.append("<table:table-row>" + "".join(
            f'<table:table-cell table:style-name="{cell}"><text:p text:style-name="DBody">{esc(v)}</text:p></table:table-cell>' for v in row) + "</table:table-row>")
    parts.append("</table:table>")
    frag = "".join(parts)
    if caption:
        frag += f'<text:p text:style-name="Caption">{esc(caption)}</text:p>'
    return frag

# --------------------------------------------------------------------------- #
#  Report — fill the template from the notebook
# --------------------------------------------------------------------------- #
class Report:
    """Load the template, push notebook content into named slots, build .odt/.pdf."""
    def __init__(self, template_path=None):
        if template_path and os.path.exists(template_path):
            with zipfile.ZipFile(template_path) as z:
                self.content = z.read("content.xml").decode("utf-8")
        else:
            self.content = content_xml()
        self.images = {}        # Pictures/xxx.png -> bytes
        self._auto = []         # extra automatic styles
        self._missing = []

    # -- internal: swap the whole <text:p> that holds a token ---------------- #
    def _swap(self, token, replacement):
        i = self.content.find(token)
        if i == -1:
            self._missing.append(token); return False
        start = self.content.rfind("<text:p", 0, i)
        end = self.content.find("</text:p>", i) + len("</text:p>")
        self.content = self.content[:start] + replacement + self.content[end:]
        return True

    # -- public API ---------------------------------------------------------- #
    def text(self, key, value):
        paras = "".join(f'<text:p text:style-name="Text_20_body">{esc(p.strip())}</text:p>'
                        for p in str(value).split("\n\n") if p.strip())
        return self._swap("{{text:%s}}" % key, paras or '<text:p text:style-name="Text_20_body"></text:p>')

    def code(self, key, code, language="python"):
        lines = str(code).rstrip("\n").split("\n")
        body = []
        for ln in lines:
            stripped = ln.replace("\t", "    ")
            lead = len(stripped) - len(stripped.lstrip(" "))
            content = esc(stripped.strip("\n"))
            if lead:
                content = f'<text:s text:c="{lead}"/>' + esc(stripped[lead:])
            body.append(content)
        joined = '<text:line-break/>'.join(body)
        return self._swap("{{code:%s}}" % key,
                          f'<text:p text:style-name="Code">{joined}</text:p>')

    def figure(self, key, fig, caption=None, width_cm=None, dpi=150):
        png = self._fig_to_png(fig, dpi)
        from PIL import Image
        w_px, h_px = Image.open(io.BytesIO(png)).size
        w, h = fit_figure(w_px, h_px, width_cm)
        nm = re.sub(r'[^A-Za-z0-9]', '_', key)
        fname = f"Pictures/fig_{nm}.png"
        self.images[fname] = png
        return self._swap("{{figure:%s}}" % key, figure_frame(nm, w, h, fname, caption))

    def table(self, key, df, max_rows=12, index=False, caption=None):
        cols = ([df.index.name or ""] if index else []) + [str(c) for c in df.columns]
        n = len(cols)
        sty = re.sub(r'[^A-Za-z0-9]', '_', key)
        self._auto.extend(table_styles(sty, round(B.CONTENT_W / n, 3)))
        # one row per DataFrame row (prepend the index value when index=True)
        rows = [([idx] if index else []) + list(row.values)
                for idx, row in df.head(max_rows).iterrows()]
        return self._swap("{{table:%s}}" % key, table_frag(sty, n, cols, rows, caption))

    @staticmethod
    def _fig_to_png(fig, dpi):
        buf = io.BytesIO()
        try:                       # matplotlib Figure or Axes
            f = getattr(fig, "figure", fig)
            f.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
        except AttributeError:
            if isinstance(fig, (bytes, bytearray)):
                return bytes(fig)
            with open(fig, "rb") as fh:        # a path
                return fh.read()
        # Flatten the RGBA alpha channel so the PDF carries no soft-mask, which
        # some mobile viewers fail to composite (see impress._flatten_png_opaque).
        from .impress import _flatten_png_opaque
        return _flatten_png_opaque(buf.getvalue())

    # -- build --------------------------------------------------------------- #
    def _finalise_content(self, entries=""):
        c = self.content
        # Drop any scaffold anchors that were never filled (e.g. the code/figure/
        # table slots of a purely conceptual sub-question). Without this they
        # would print as raw "{{code:q1.1}} — Python code..." placeholder text.
        c = re.sub(
            r'<text:p text:style-name="Anchor">[^<]*\{\{[^}]+\}\}.*?</text:p>',
            "", c)
        if self._auto:
            c = c.replace("</office:automatic-styles>", "\n  ".join(self._auto) + "\n </office:automatic-styles>", 1)
        if entries:
            c = c.replace("</text:index-title>", "</text:index-title>" + entries, 1)
        return c

    def _toc_entries(self, pdf):
        """Pre-fill the TOC from a first render so it isn't blank on open."""
        heads = [("1", "Introduction and Approach")]
        heads.append(("2", "Dataset at a Glance"))
        for num, title, qmarks, _a, subs in QUESTIONS:
            heads.append(("1", f"Question {num} — {title} ({qmarks} Marks)"))
            for sid, sub, smarks, brief in subs:
                heads.append(("2", f"{sid} {sub}"))
        for h in ["Conclusion", "AI Assistance Declaration", "References",
                  "Appendix — The eduvos_itsca2 Library and Source Code"]:
            heads.append(("1", h))
        npages = int(subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout.split("Pages:")[1].split()[0])
        page_text = {p: _page_text(pdf, p) for p in range(1, npages + 1)}
        entries = []
        used = 1
        for lvl, text in heads:
            page = ""
            probe = text.split("—")[-1].strip() if "—" in text else text
            for p in range(used, npages + 1):
                norm = " ".join(page_text[p].split())
                if " ".join(probe.split()) in norm:
                    page = str(p); used = p; break
            sty = "Contents_20_1" if lvl == "1" else "Contents_20_2"
            entries.append(f'<text:p text:style-name="{sty}">{esc(text)}<text:tab/>{page}</text:p>')
        return "\n   ".join(entries)

    def build(self, out_odt, to_pdf=True, fill_toc=True):
        out_odt = os.path.abspath(out_odt)
        os.makedirs(os.path.dirname(out_odt) or ".", exist_ok=True)
        # pass 1
        self.content = self._finalise_content()
        _write_zip(out_odt, self.content, MIME_TEXT, self.images)
        pdf = None
        if fill_toc or to_pdf:
            outdir = os.path.dirname(out_odt)
            pdf = render_pdf(out_odt, outdir)
            if fill_toc and os.path.exists(pdf):
                entries = self._toc_entries(pdf)
                _write_zip(out_odt, self._finalise_content(entries), MIME_TEXT, self.images)
                if to_pdf:
                    pdf = render_pdf(out_odt, outdir)
        return {"odt": out_odt, "pdf": pdf if to_pdf else None, "missing": self._missing}
