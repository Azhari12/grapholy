"""Helper styling python-docx tingkat-rendah (OXML) yang dipakai bersama oleh
builder template (rsud_template.py) dan pengisi konten (generator.py)."""
from __future__ import annotations

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

# Palet & tipografi — satu sumber agar template dan isi konsisten.
FONT = "Calibri"
NAVY = "1F3864"     # judul, header tabel
ACCENT = "2E5597"   # sub-judul, aksen garis
RULE = "B4C6E7"     # garis tipis
ZEBRA = "F2F5FA"    # latar baris selang-seling
MUTED = "595959"    # teks sekunder (header/footer, caption)
BODY_SIZE = 11
TABLE_SIZE = 10


def rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(hex_color)


def force_font(rpr_owner, name: str = FONT) -> None:
    """Set rFonts eksplisit (ascii/hAnsi/cs/eastAsia) & hapus atribut theme yang
    kalau dibiarkan akan menimpa nama font. rpr_owner: style.element / run._r."""
    rpr = rpr_owner.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("asciiTheme", "hAnsiTheme", "cstheme", "eastAsiaTheme"):
        rfonts.attrib.pop(qn(f"w:{attr}"), None)
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rfonts.set(qn(f"w:{attr}"), name)


def clear_theme_color(rpr_owner) -> None:
    rpr = rpr_owner.get_or_add_rPr()
    color = rpr.find(qn("w:color"))
    if color is not None:
        for attr in ("themeColor", "themeShade", "themeTint"):
            color.attrib.pop(qn(f"w:{attr}"), None)


def style_run(run, size=None, bold=None, italic=None, color=None, spacing_twips=None):
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = rgb(color)
    if spacing_twips is not None:  # letter-spacing (1/20 pt)
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:val"), str(spacing_twips))
        run._r.get_or_add_rPr().append(sp)
    return run


def para_format(p, align=None, before=None, after=None, line=None, keep_next=None):
    pf = p.paragraph_format
    if align is not None:
        pf.alignment = align
    if before is not None:
        pf.space_before = Pt(before)
    if after is not None:
        pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = line
    if keep_next is not None:
        pf.keep_with_next = keep_next
    return p


def paragraph_border(p, side: str, sz: int = 8, color: str = NAVY, space: int = 4) -> None:
    """Garis di sisi paragraf (top/bottom/left/right). sz dalam 1/8 pt."""
    ppr = p._p.get_or_add_pPr()
    pbdr = ppr.find(qn("w:pBdr"))
    if pbdr is None:
        pbdr = OxmlElement("w:pBdr")
        ppr.append(pbdr)
    el = OxmlElement(f"w:{side}")
    el.set(qn("w:val"), "single")
    el.set(qn("w:sz"), str(sz))
    el.set(qn("w:space"), str(space))
    el.set(qn("w:color"), color)
    pbdr.append(el)


def add_field(paragraph, instr: str, placeholder: str = "1"):
    """Sisipkan field Word sederhana (PAGE, NUMPAGES)."""
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), instr)
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = placeholder
    r.append(t)
    fld.append(r)
    paragraph._p.append(fld)
    return fld


# ---------------------------------------------------------------- tabel ----

def _tc_pr(cell):
    return cell._tc.get_or_add_tcPr()


def cell_shading(cell, fill: str) -> None:
    tcpr = _tc_pr(cell)
    for old in tcpr.findall(qn("w:shd")):
        tcpr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)


def cell_valign(cell, val: str = "center") -> None:
    tcpr = _tc_pr(cell)
    for old in tcpr.findall(qn("w:vAlign")):
        tcpr.remove(old)
    v = OxmlElement("w:vAlign")
    v.set(qn("w:val"), val)
    tcpr.append(v)


def _edges(parent, tag: str, edges: dict) -> None:
    container = parent.find(qn(tag))
    if container is None:
        container = OxmlElement(tag)
        parent.append(container)
    for side, spec in edges.items():
        for old in container.findall(qn(f"w:{side}")):
            container.remove(old)
        el = OxmlElement(f"w:{side}")
        if spec is None:
            el.set(qn("w:val"), "nil")
        else:
            val, sz, color = spec
            el.set(qn("w:val"), val)
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color)
        container.append(el)


def table_borders(table, **edges) -> None:
    """edges: top/left/bottom/right/insideH/insideV = (val, sz, color) atau None."""
    _edges(table._tbl.tblPr, "w:tblBorders", edges)


def cell_borders(cell, **edges) -> None:
    _edges(_tc_pr(cell), "w:tcBorders", edges)


def table_cell_margins(table, top=50, bottom=50, left=100, right=100) -> None:
    tblpr = table._tbl.tblPr
    mar = tblpr.find(qn("w:tblCellMar"))
    if mar is None:
        mar = OxmlElement("w:tblCellMar")
        tblpr.append(mar)
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        mar.append(el)


def table_widths(table, widths_cm: list[float]) -> None:
    """Layout fixed + lebar kolom (grid & tiap sel) supaya Word tidak auto-fit."""
    tblpr = table._tbl.tblPr
    layout = tblpr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tblpr.append(layout)
    layout.set(qn("w:type"), "fixed")
    table.autofit = False
    grid = table._tbl.tblGrid
    for i, gc in enumerate(grid.findall(qn("w:gridCol"))):
        if i < len(widths_cm):
            gc.set(qn("w:w"), str(int(Cm(widths_cm[i]).twips)))
    for row in table.rows:
        for i, cell in enumerate(row.cells):
            if i < len(widths_cm):
                cell.width = Cm(widths_cm[i])


def row_repeat_header(row) -> None:
    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trpr.append(el)


def row_cant_split(row) -> None:
    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    el.set(qn("w:val"), "true")
    trpr.append(el)


def set_cell_text(cell, text: str, *, bold=False, color=None, size=TABLE_SIZE,
                  align=WD_ALIGN_PARAGRAPH.LEFT, keep_next=False) -> None:
    """Ganti isi sel dengan 1 paragraf rapat (tanpa spasi after bawaan Normal)."""
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    for extra in cell.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    para_format(p, align=align, before=0, after=0, line=1.1, keep_next=keep_next)
    if text:
        style_run(p.add_run(text), size=size, bold=bold, color=color)
