"""Builder template laporan bulanan (rsud.docx).

rsud.docx tetap FILE STATIS (boleh diedit di Word). Script ini hanya dipakai
untuk membuat ulang dari nol:

    cd apps/docgen && .venv/Scripts/python.exe src/rsud_template.py

Isi dinamis:
- Placeholder docxtpl ({{ periode }}, {{ latarBelakang }}, ...) — selalu 1 run.
- Paragraf marker [[...]] diganti konten oleh generator.py setelah render:
  [[RUANG_LINGKUP]], [[RINGKASAN_PROJECT]], [[RINGKASAN_PENUTUP]].
- Tabel dikenali dari header: "Jumlah Aktivitas" (statistik) & "Aktivitas" (rincian).
"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.shared import Cm, Pt

from docx_style import (
    ACCENT, BODY_SIZE, MUTED, NAVY, RULE, add_field, cell_shading,
    cell_valign, clear_theme_color, force_font, para_format, paragraph_border, rgb,
    row_cant_split, row_repeat_header, set_cell_text, style_run, table_borders,
    table_cell_margins, table_widths,
)

J = WD_ALIGN_PARAGRAPH
# A4, margin kiri 3 cm (jilid), lainnya 2.5 cm → lebar isi 15.5 cm
PAGE_W, PAGE_H = 21.0, 29.7
M_LEFT, M_RIGHT, M_TOP, M_BOTTOM = 3.0, 2.5, 2.5, 2.5
CONTENT_W = PAGE_W - M_LEFT - M_RIGHT

# Lebar kolom tabel (total = CONTENT_W)
AKTIVITAS_COLS = [1.0, 3.5, 11.0]   # No | Proyek | Aktivitas
STATISTIK_COLS = [1.0, 10.5, 4.0]   # No | Proyek | Jumlah Aktivitas


def _setup_page(doc) -> None:
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(PAGE_W), Cm(PAGE_H)
    s.left_margin, s.right_margin = Cm(M_LEFT), Cm(M_RIGHT)
    s.top_margin, s.bottom_margin = Cm(M_TOP), Cm(M_BOTTOM)
    s.header_distance = s.footer_distance = Cm(1.25)
    s.different_first_page_header_footer = True  # cover tanpa header/nomor halaman


def _setup_styles(doc) -> None:
    st = doc.styles

    normal = st["Normal"]
    force_font(normal.element)
    normal.font.size = Pt(BODY_SIZE)
    para_format(normal, after=6, line=1.15)

    body = st["Body Text"]
    force_font(body.element)
    body.font.size = Pt(BODY_SIZE)
    para_format(body, align=J.JUSTIFY, before=0, after=6, line=1.15)

    bullet = st["List Bullet"]
    force_font(bullet.element)
    bullet.font.size = Pt(BODY_SIZE)
    para_format(bullet, align=J.JUSTIFY, before=0, after=3, line=1.15)

    for name, size, color, before, after in (
        ("Heading 1", 14, NAVY, 18, 8),
        ("Heading 2", 12, ACCENT, 12, 4),
        ("Heading 3", 11, NAVY, 8, 4),
    ):
        h = st[name]
        force_font(h.element)
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.italic = False
        h.font.color.rgb = rgb(color)
        clear_theme_color(h.element)
        para_format(h, before=before, after=after, line=1.0, keep_next=True)

    cap = st["Caption"]
    force_font(cap.element)
    cap.font.size = Pt(9.5)
    cap.font.bold = True
    cap.font.italic = False
    cap.font.color.rgb = rgb(MUTED)
    clear_theme_color(cap.element)
    para_format(cap, before=6, after=4, keep_next=True)


def _header_footer(doc) -> None:
    s = doc.sections[0]
    # Style Header/Footer bawaan punya tab tengah/kanan untuk kertas Letter —
    # ganti dengan 1 tab kanan di tepi isi, dan seragamkan font kecil abu-abu.
    for name in ("Header", "Footer"):
        st = doc.styles[name]
        force_font(st.element)
        st.font.size = Pt(9)
        st.font.color.rgb = rgb(MUTED)
        pf = st.paragraph_format
        pf.tab_stops.clear_all()
        pf.tab_stops.add_tab_stop(Cm(CONTENT_W), WD_TAB_ALIGNMENT.RIGHT)
        pf.space_after = Pt(0)

    # Header halaman isi: instansi ←→ judul laporan, garis bawah tipis
    hp = s.header.paragraphs[0]
    hp.add_run("{{ instansi }}")
    hp.add_run("	Laporan Bulanan · Periode {{ periode }}")
    paragraph_border(hp, "bottom", sz=4, color=RULE, space=4)

    # Footer halaman isi: "Halaman X dari Y"
    fp = s.footer.paragraphs[0]
    fp.alignment = J.CENTER
    fp.add_run("Halaman ")
    add_field(fp, "PAGE")
    fp.add_run(" dari ")
    add_field(fp, "NUMPAGES")

    # Footer cover: instansi ←→ tahun, garis atas
    cp = s.first_page_footer.paragraphs[0]
    paragraph_border(cp, "top", sz=8, color=NAVY, space=6)
    style_run(cp.add_run("{{ instansi }}"), size=10, bold=True, color=NAVY)
    style_run(cp.add_run("	{{ tahun }}"), size=10)


def _cover(doc) -> None:
    p = para_format(doc.add_paragraph(), before=110, after=10)
    style_run(p.add_run("LAPORAN BULANAN"), size=10, bold=True, color=ACCENT, spacing_twips=80)
    paragraph_border(p, "bottom", sz=12, color=NAVY, space=8)

    p = para_format(doc.add_paragraph(), before=28, after=6, line=1.0)
    r = style_run(p.add_run("Laporan Kegiatan"), size=34, bold=True, color=NAVY)
    r.add_break()
    style_run(p.add_run("Pengembangan Sistem"), size=34, bold=True, color=NAVY)

    p = para_format(doc.add_paragraph(), before=6, after=48)
    style_run(p.add_run("Periode {{ periode }}"), size=15, color=MUTED)

    # Blok identitas: tabel tanpa garis, aksen garis kiri
    rows = [
        ("Nama", "{{ nama }}"),
        ("NIP / NIK", "{{ nip }}"),
        ("Jabatan", "{{ jabatan }}"),
        ("Unit Kerja", "{{ unit_kerja }}"),
        ("Instansi", "{{ instansi }}"),
    ]
    t = doc.add_table(rows=len(rows), cols=3)
    table_borders(t, top=None, bottom=None, right=None, insideH=None, insideV=None,
                  left=("single", 18, ACCENT))
    table_cell_margins(t, top=30, bottom=30, left=220, right=60)
    table_widths(t, [3.0, 0.5, 9.0])
    for i, (label, value) in enumerate(rows):
        c = t.rows[i].cells
        set_cell_text(c[0], label, size=11, color=MUTED)
        set_cell_text(c[1], ":", size=11, color=MUTED)
        set_cell_text(c[2], value, size=11, bold=(i == 0))


def _bab(doc, title: str, page_break: bool = False):
    h = doc.add_heading(title, level=1)
    h.paragraph_format.page_break_before = page_break
    paragraph_border(h, "bottom", sz=6, color=RULE, space=4)
    return h


def _body(doc, text: str):
    return doc.add_paragraph(text, style="Body Text")


def _marker(doc, name: str):
    return doc.add_paragraph(f"[[{name}]]", style="Body Text")


def _data_table(doc, headers: list[str], widths: list[float]):
    """Tabel data: header navy teks putih, garis horizontal saja, header berulang."""
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    table_borders(t, top=("single", 8, NAVY), bottom=("single", 8, NAVY),
                  insideH=("single", 4, RULE), left=None, right=None, insideV=None)
    table_cell_margins(t, top=60, bottom=60, left=100, right=100)
    table_widths(t, widths)
    hdr = t.rows[0]
    row_repeat_header(hdr)
    row_cant_split(hdr)
    for i, text in enumerate(headers):
        c = hdr.cells[i]
        cell_shading(c, NAVY)
        cell_valign(c)
        align = J.LEFT if text in ("Proyek", "Aktivitas") else J.CENTER
        set_cell_text(c, text, bold=True, color="FFFFFF", align=align, keep_next=True)
    return t


def _ttd(doc) -> None:
    spacer = doc.add_paragraph()
    para_format(spacer, before=12, after=0, keep_next=True)
    half = CONTENT_W / 2
    rows = [
        ("", "Pekanbaru, {{ tanggal_ttd }}"),
        ("Mengetahui,", "Yang Melaporkan,"),
        ("Kepala Instalasi Electronic Data Processing", "{{ jabatan }}"),
        ("{{ instansi|upper }}", "{{ unit_kerja }}"),
        ("", ""),  # ruang tanda tangan
        ("{{ nama_kepala }}", "{{ nama }}"),
        ("NIP. {{ nip_kepala }}", "NIP. {{ nip }}"),
    ]
    t = doc.add_table(rows=len(rows), cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    table_borders(t, top=None, bottom=None, left=None, right=None, insideH=None, insideV=None)
    table_cell_margins(t, top=0, bottom=0, left=60, right=60)
    table_widths(t, [half, half])
    last = len(rows) - 1
    for i, (left, right) in enumerate(rows):
        row = t.rows[i]
        row_cant_split(row)
        if i == 4:
            row.height = Cm(2.2)
        for cell, text in zip(row.cells, (left, right)):
            set_cell_text(cell, text, size=11, align=J.CENTER, bold=(i in (3, 5)),
                          keep_next=(i != last))
            if i == 5 and text:
                cell.paragraphs[0].runs[0].underline = True


def build_rsud_template(path: Path) -> None:
    doc = Document()
    _setup_page(doc)
    _setup_styles(doc)
    _header_footer(doc)
    _cover(doc)

    # ---------------- BAB I ----------------
    _bab(doc, "BAB I  PENDAHULUAN", page_break=True)
    doc.add_heading("1.1  Latar Belakang", level=2)
    _body(doc, "{{ latarBelakang }}")
    doc.add_heading("1.2  Tujuan", level=2)
    for t in (
        "Melaporkan progres kegiatan pengembangan sistem secara berkala (per bulan).",
        "Mendokumentasikan setiap pekerjaan yang telah diselesaikan di setiap proyek.",
        "Memberikan gambaran ringkas yang mudah dipahami mengenai hasil pekerjaan setiap bulan.",
    ):
        doc.add_paragraph(t, style="List Bullet")
    doc.add_heading("1.3  Ruang Lingkup", level=2)
    _body(doc, "Laporan ini mencakup seluruh kegiatan pengembangan sistem yang "
               "dilaksanakan pada periode {{ periode }}, meliputi:")
    _marker(doc, "RUANG_LINGKUP")

    # ---------------- BAB II ----------------
    _bab(doc, "BAB II  RINGKASAN")
    _body(doc, "Berikut adalah ringkasan kegiatan yang telah dilaksanakan selama "
               "periode {{ periode }}. Jumlah aktivitas per proyek disajikan pada Tabel 2.1, "
               "diikuti uraian singkat untuk setiap proyek.")
    doc.add_paragraph("Tabel 2.1  Jumlah aktivitas per proyek", style="Caption")
    _data_table(doc, ["No", "Proyek", "Jumlah Aktivitas"], STATISTIK_COLS)
    _marker(doc, "RINGKASAN_PROJECT")

    # ---------------- BAB III ----------------
    _bab(doc, "BAB III  LAPORAN BULANAN")
    _body(doc, "Bab ini menyajikan rincian kegiatan yang dilaksanakan selama periode "
               "{{ periode }}. Setiap baris pada tabel berikut mewakili satu aktivitas "
               "pengembangan, dikelompokkan berdasarkan proyek.")
    doc.add_heading("3.1  Daftar Aktivitas", level=2)
    doc.add_paragraph("Tabel 3.1  Daftar aktivitas pengembangan periode {{ periode }}",
                      style="Caption")
    _data_table(doc, ["No", "Proyek", "Aktivitas"], AKTIVITAS_COLS)
    doc.add_heading("3.2  Rangkuman", level=2)
    _body(doc, "{{ rangkumanNarasi }}")

    # ---------------- BAB IV ----------------
    _bab(doc, "BAB IV  PENUTUP")
    doc.add_heading("4.1  Ringkasan", level=2)
    _body(doc, "{{ ringkasanPenutupPembuka }}")
    _marker(doc, "RINGKASAN_PENUTUP")
    doc.add_heading("4.2  Penutup", level=2)
    _body(doc, "Demikian laporan kegiatan pengembangan sistem periode {{ periode }} ini "
               "disusun sebagai bahan evaluasi dan dokumentasi pekerjaan. Atas perhatian "
               "dan arahan yang diberikan, diucapkan terima kasih.")
    _ttd(doc)

    doc.save(str(path))


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        Path(__file__).resolve().parent.parent / "templates" / "rsud.docx")
    build_rsud_template(out)
    print(f"Template ditulis ke {out}")
