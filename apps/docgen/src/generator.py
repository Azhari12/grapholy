"""Grapholy — .docx renderer using docxtpl (Jinja2 for docx).

Templates: apps/docgen/templates/
- default.docx — generic template (auto-generated if absent)
- rsud.docx — template RSUD Arifin Achmad (STATIC FILE, edit langsung di Word;
  tidak auto-generate agar edit user tidak tertimpa. Build ulang dari
  nol via `python src/rsud_template.py`.)

Placeholders: {{ nama }}, {{ nip }}, {{ periode }}, {{ latarBelakang }}, dll.
"""
from __future__ import annotations

from pathlib import Path

from docx import Document  # type: ignore
from docxtpl import DocxTemplate  # type: ignore
from fastapi.responses import Response

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
TEMPLATE_PATH = TEMPLATES_DIR / "default.docx"
RSUD_TEMPLATE_PATH = TEMPLATES_DIR / "rsud.docx"


class GenerationError(Exception):
    """Raised when template rendering fails."""


def ensure_template_exists(template_name: str = "default") -> Path:
    """Return path to template. rsud.docx is STATIC (not auto-generated) — user
    may edit it directly in Word without fear of being overwritten. If missing,
    raise clear error. default.docx still auto-generates if absent."""
    if template_name == "rsud":
        if not RSUD_TEMPLATE_PATH.exists():
            raise GenerationError(
                f"Template rsud.docx not found at {RSUD_TEMPLATE_PATH}. "
                "This is a static file — restore it from git or rebuild via "
                "`python src/rsud_template.py`."
            )
        return RSUD_TEMPLATE_PATH
    # default
    if not TEMPLATE_PATH.exists():
        _build_default_template(TEMPLATE_PATH)
    return TEMPLATE_PATH


def _join_id(items: list[str]) -> str:
    """['A','B','C'] → 'A, B, dan C' (gaya daftar Bahasa Indonesia)."""
    items = [i for i in items if i]
    if len(items) <= 2:
        return " dan ".join(items)
    return ", ".join(items[:-1]) + ", dan " + items[-1]


def render_docx(context: dict, template_name: str = "default") -> Response:
    """Render the docx template with Jinja2 context → Response with bytes.

    Untuk template RSUD: context berisi JSON terstruktur dari AI:
    - latar_belakang: str (paragraf)
    - ruang_lingkup: list[str] (bullet per proyek)
    - ringkasan_per_project: list[{project, narasi, fitur, perbaikan}]
    - aktivitas: list[{project, aktivitas}]
    - ringkasan_penutup: list[str] (bullet per proyek)
    - penanda: {nama, nip, ...}

    Placeholder sederhana di-render DocxTemplate. Bagian list (ruang lingkup,
    ringkasan per project, tabel aktivitas, ringkasan penutup) diisi MANUAL
    setelah render karena loop docxtpl tidak reliable.
    """
    tpl_path = ensure_template_exists(template_name)
    if not tpl_path.exists():
        raise GenerationError(f"Template not found at {tpl_path}")

    # Flatten penanda ke top-level + siapkan ctx
    ctx = dict(context)
    penanda = ctx.get("penanda", {})
    if isinstance(penanda, dict):
        for k, v in penanda.items():
            ctx.setdefault(k, v)
    # RANGKUMAN BAB III: 1 paragraf narasi. Prioritaskan rangkuman_narasi dari AI
    # (AI generate paragraf utuh). Kalau kosong, fallback gabungan narasi per project.
    projects = ctx.get("ringkasan_per_project", [])
    if ctx.get("rangkuman_narasi"):
        ctx["rangkumanNarasi"] = ctx["rangkuman_narasi"]
    else:
        narrations = []
        for p in projects:
            if isinstance(p, dict):
                n = p.get("narasi") or p.get("ringkasan", "")
                if n:
                    narrations.append(n)
        ctx["rangkumanNarasi"] = " ".join(narrations)
    # ringkasanPenutupPembuka: paragraf pembuka BAB IV (sebelum bullet)
    periode = ctx.get("periode", "")
    project_names = [
        p.get("project", "") for p in projects if isinstance(p, dict) and p.get("project")
    ]
    ctx["ringkasanPenutupPembuka"] = (
        f"Selama periode {periode}, telah dilaksanakan kegiatan pengembangan "
        f"sistem informasi pada proyek {_join_id(project_names)}. "
        f"Berikut adalah ringkasan pekerjaan yang telah diselesaikan:"
    )
    # alias: latarBelakang dari latar_belakang
    if "latar_belakang" in ctx:
        ctx["latarBelakang"] = ctx["latar_belakang"]

    try:
        tpl = DocxTemplate(str(tpl_path))
        # autoescape: teks AI bisa mengandung & < > yang merusak XML docx
        tpl.render(ctx, autoescape=True)
        docx = tpl.docx

        # Isi bagian list MANUAL (cari marker paragraf, sisipkan setelahnya)
        if template_name == "rsud" or template_name == "default":
            _fill_ruang_lingkup(docx, ctx.get("ruang_lingkup", []))
            _fill_ringkasan_per_project(docx, ctx.get("ringkasan_per_project", []))
            _fill_ringkasan_penutup(docx, ctx.get("ringkasan_penutup", []))
            aktivitas = ctx.get("aktivitas") or ctx.get("aktivitas_table") or []
            _fill_tabel_statistik(docx, aktivitas)
            _fill_tabel_aktivitas(docx, aktivitas)

        import io
        out = io.BytesIO()
        docx.save(out)
        data = out.getvalue()
    except Exception as e:
        raise GenerationError(f"docxtpl render failed: {e}") from e

    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": 'attachment; filename="laporan.docx"'},
    )


def _find_paragraph_index(docx, predicate):
    """Cari index paragraf pertama yang match predicate(text). -1 kalau tidak ada."""
    for i, p in enumerate(docx.paragraphs):
        if predicate(p.text):
            return i
    return -1


def _find_anchor(docx, marker: str, fallback=None):
    """Paragraf marker "[[NAMA]]" (template baru) atau anchor lama via predicate.
    Return (paragraf, is_marker) atau (None, False)."""
    idx = _find_paragraph_index(docx, lambda t: t.strip() == f"[[{marker}]]")
    if idx >= 0:
        return docx.paragraphs[idx], True
    if fallback is not None:
        idx = _find_paragraph_index(docx, fallback)
        if idx >= 0:
            return docx.paragraphs[idx], False
    return None, False


def _remove_paragraph(paragraph) -> None:
    el = paragraph._p
    el.getparent().remove(el)


def _insert_paragraph_after(paragraph, text="", style=None):
    """Sisipkan paragraf baru setelah paragraf yang diberikan. Return paragraf baru."""
    from docx.oxml import OxmlElement
    from docx.text.paragraph import Paragraph
    # buat element <w:p> baru
    new_p = OxmlElement("w:p")
    paragraph._p.addnext(new_p)
    new_para = Paragraph(new_p, paragraph._parent)
    if style:
        try:
            new_para.style = style
        except Exception:
            pass
    if text:
        new_para.add_run(text)
    return new_para


def _split_label(text: str, seps=(": ", " — ", " – ", " - ")) -> tuple[str, str]:
    """Pisah 'Label: isi' → ('Label:', ' isi') agar label bisa ditebalkan.
    Hanya kalau label pendek (≤ 80 char); selain itu kembalikan ('', text)."""
    for sep in seps:
        i = text.find(sep)
        if 0 < i <= 80:
            keep = ":" if sep == ": " else ""
            return text[:i] + keep, text[i + len(keep):]
    return "", text


class _Cursor:
    """Penyisip berurutan: tiap add() ditaruh SETELAH elemen terakhir yang disisipkan."""

    def __init__(self, anchor):
        self.last = anchor

    def add(self, text="", style=None, bold_label=False, justify=False):
        p = _insert_paragraph_after(self.last, "", style)
        label, rest = _split_label(text) if bold_label else ("", text)
        if label:
            p.add_run(label).bold = True
        if rest:
            p.add_run(rest)
        if justify:
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self.last = p
        return p


def _bullet_list(docx, marker: str, items: list, fallback=None) -> None:
    anchor, is_marker = _find_anchor(docx, marker, fallback)
    if anchor is None:
        return
    cur = _Cursor(anchor)
    for item in items:
        if str(item).strip():
            cur.add(str(item).strip(), style="List Bullet", bold_label=True)
    if is_marker:
        _remove_paragraph(anchor)


def _fill_ruang_lingkup(docx, items: list) -> None:
    """Bullet ruang lingkup (1 per proyek) setelah paragraf '... meliputi:'."""
    _bullet_list(docx, "RUANG_LINGKUP", items,
                 fallback=lambda t: t.rstrip().lower().endswith("meliputi:"))


def _fill_ringkasan_penutup(docx, items: list) -> None:
    """BAB IV 4.1: bullet per proyek setelah paragraf pembuka."""
    _bullet_list(docx, "RINGKASAN_PENUTUP", items,
                 fallback=lambda t: "berikut adalah ringkasan pekerjaan" in t.lower())


def _fill_ringkasan_per_project(docx, projects: list) -> None:
    """BAB II: per proyek → sub-judul bernomor (2.N), narasi (paragraf), lalu
    bullet 'Fitur yang diselesaikan' & 'Perbaikan teknis' dengan label tebal."""
    anchor, is_marker = _find_anchor(
        docx, "RINGKASAN_PROJECT",
        fallback=lambda t: "berikut adalah ringkasan kegiatan" in t.lower())
    if anchor is None:
        return
    cur = _Cursor(anchor)
    for n, p in enumerate(projects, start=1):
        name = (p.get("project") or "").strip()
        cur.add(f"2.{n}  {name}" if is_marker else name, style="Heading 2")
        narasi = (p.get("narasi") or p.get("ringkasan") or "").strip()
        if narasi:
            cur.add(narasi, style="Body Text", justify=True)
        for key in ("fitur", "perbaikan"):
            val = (p.get(key) or "").strip()
            if val:
                cur.add(val, style="List Bullet", bold_label=True)
    if is_marker:
        _remove_paragraph(anchor)


def _header_cols(table) -> list[str]:
    return [c.text.strip().lower() for c in table.rows[0].cells]


def _col(cols: list[str], *names: str):
    for i, c in enumerate(cols):
        if c in names:
            return i
    return None


def _find_table(docx, predicate):
    for table in docx.tables:
        if table.rows and predicate(_header_cols(table)):
            return table
    return None


def _group_by_project(aktivitas: list) -> list[tuple[str, list[str]]]:
    """Kelompokkan aktivitas per proyek, urutan proyek = kemunculan pertama."""
    groups: dict[str, list[str]] = {}
    for row in aktivitas:
        proj = str(row.get("project", "")).strip() or "-"
        groups.setdefault(proj, []).append(str(row.get("aktivitas", "")).strip())
    return list(groups.items())


def _clear_body_rows(table) -> None:
    while len(table.rows) > 1:
        table._tbl.remove(table.rows[1]._tr)


def _fill_tabel_aktivitas(docx, aktivitas: list) -> None:
    """Tabel rincian (No | Proyek | Aktivitas, atau 2 kolom lama Project | Aktivitas).
    Baris dikelompokkan per proyek; sel proyek di-merge vertikal & latar
    selang-seling per kelompok agar mudah dibaca."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH as J
    from docx_style import ZEBRA, cell_shading, cell_valign, row_cant_split, set_cell_text

    table = _find_table(docx, lambda h: "aktivitas" in h)
    if table is None or not aktivitas:
        return
    cols = _header_cols(table)
    i_no = _col(cols, "no", "no.")
    i_proj = _col(cols, "project", "proyek")
    i_akt = _col(cols, "aktivitas")
    _clear_body_rows(table)

    no = 0
    for g, (project, items) in enumerate(_group_by_project(aktivitas)):
        first_row = len(table.rows)
        for k, text in enumerate(items):
            no += 1
            row = table.add_row()
            row_cant_split(row)
            if i_no is not None:
                set_cell_text(row.cells[i_no], str(no), align=J.CENTER)
            if i_proj is not None:
                set_cell_text(row.cells[i_proj], project if k == 0 else "", bold=True)
            set_cell_text(row.cells[i_akt], text)
            if g % 2 == 1:
                for c in row.cells:
                    cell_shading(c, ZEBRA)
        if i_proj is not None:
            last_row = len(table.rows) - 1
            merged = table.cell(first_row, i_proj)
            if last_row > first_row:
                merged = merged.merge(table.cell(last_row, i_proj))
            cell_valign(merged, "top")


def _fill_tabel_statistik(docx, aktivitas: list) -> None:
    """Tabel ringkas jumlah aktivitas per proyek + baris total."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH as J
    from docx_style import ZEBRA, cell_shading, row_cant_split, set_cell_text

    table = _find_table(docx, lambda h: "jumlah aktivitas" in h)
    if table is None:
        return
    cols = _header_cols(table)
    i_no = _col(cols, "no", "no.")
    i_proj = _col(cols, "project", "proyek")
    i_jml = _col(cols, "jumlah aktivitas")
    _clear_body_rows(table)
    groups = _group_by_project(aktivitas)
    for n, (project, items) in enumerate(groups, start=1):
        row = table.add_row()
        row_cant_split(row)
        if i_no is not None:
            set_cell_text(row.cells[i_no], str(n), align=J.CENTER)
        if i_proj is not None:
            set_cell_text(row.cells[i_proj], project)
        set_cell_text(row.cells[i_jml], str(len(items)), align=J.CENTER)
    row = table.add_row()
    row_cant_split(row)
    label_cell = row.cells[i_proj] if i_proj is not None else row.cells[0]
    set_cell_text(label_cell, "Total", bold=True)
    set_cell_text(row.cells[i_jml], str(sum(len(i) for _, i in groups)), bold=True, align=J.CENTER)
    for c in row.cells:
        cell_shading(c, ZEBRA)


def parse_reference_doc(path_str: str) -> dict:
    """Parse dokumen .docx referensi → struktur yang bisa dipakai AI sebagai few-shot.

    Return:
      - ringkasan_paragraf: list str (paragraf narasi per project dari BAB II)
      - tabel_aktivitas_contoh: list {project, aktivitas} (baris tabel contoh)
      - full_text: str (seluruh teks dokumen, untuk konteks penuh)
    """
    from docx import Document as DocxDocument  # type: ignore

    path = Path(path_str)
    if not path.exists():
        raise GenerationError(f"Reference doc not found: {path}")

    try:
        doc = DocxDocument(str(path))
    except Exception as e:
        raise GenerationError(f"Cannot open .docx: {e}") from e

    # ekstrak paragraf (ringkasan narasi)
    ringkasan = []
    capture = False
    for p in doc.paragraphs:
        t = p.text.strip()
        if t.startswith("BAB II") or t.startswith("2."):
            capture = True
        if t.startswith("BAB III"):
            capture = False
        if capture and t and not t.startswith("BAB") and not t.startswith("Berikut"):
            ringkasan.append(t)

    # ekstrak tabel aktivitas (tabel 2 kolom, ada header "Project"/"Aktivitas")
    # (2 kolom lama "Project | Aktivitas" atau 3 kolom baru "No | Proyek | Aktivitas";
    #  sel proyek yang di-merge vertikal → pakai nama proyek terakhir yang terisi)
    tabel_contoh = []
    table = _find_table(doc, lambda h: "aktivitas" in h)
    if table is not None:
        cols = _header_cols(table)
        i_proj = _col(cols, "project", "proyek")
        i_akt = _col(cols, "aktivitas")
        current = ""
        for row in table.rows[1:]:
            cells = [c.text.strip() for c in row.cells]
            if i_proj is not None and cells[i_proj]:
                current = cells[i_proj]
            if current and cells[i_akt]:
                tabel_contoh.append({"project": current, "aktivitas": cells[i_akt]})

    # full text untuk konteks penuh
    full_text = "\n".join(p.text.strip() for p in doc.paragraphs if p.text.strip())

    return {
        "ringkasan_paragraf": ringkasan[:10],  # batasi biar tidak terlalu panjang
        "tabel_aktivitas_contoh": tabel_contoh[:15],
        "full_text": full_text[:8000],  # batasi ~8K char
        "total_paragraf": len(ringkasan),
        "total_tabel_rows": len(tabel_contoh),
    }


def _build_default_template(path: Path) -> None:
    """Create default.docx with Jinja2 placeholders + a table for aktivitas.

    The table uses docxtpl row-cloning syntax: {%tr for row in aktivitas_table %}.
    """
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    doc = Document()

    # --- Title ---
    title = doc.add_heading("LAPORAN KEGIATAN PENGEMBANGAN SISTEM", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run("Periode: {{ periode }}")
    run.bold = True
    run.font.size = Pt(12)

    # --- Penanda block ---
    doc.add_paragraph()
    doc.add_paragraph(
        "Yang bertanda tangan di bawah ini:"
    )
    p = doc.add_paragraph()
    p.add_run("Nama          : ").bold = True
    p.add_run("{{ nama }}")
    p = doc.add_paragraph()
    p.add_run("NIP           : ").bold = True
    p.add_run("{{ nip }}")
    p = doc.add_paragraph()
    p.add_run("Jabatan       : ").bold = True
    p.add_run("{{ jabatan }}")
    p = doc.add_paragraph()
    p.add_run("Unit Kerja    : ").bold = True
    p.add_run("{{ unit_kerja }}")
    p = doc.add_paragraph()
    p.add_run("Instansi      : ").bold = True
    p.add_run("{{ instansi }}")

    # --- Ringkasan per project ---
    doc.add_paragraph()
    doc.add_heading("A. Ringkasan Kegiatan", level=1)
    doc.add_paragraph("{%p for p in ringkasan_per_project %}")
    doc.add_paragraph("{{ p.project }}: {{ p.ringkasan }}")
    doc.add_paragraph("{%p endfor %}")

    # --- Tabel aktivitas ---
    doc.add_paragraph()
    doc.add_heading("B. Rincian Aktivitas", level=1)

    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    hdr = table.rows[0].cells
    hdr[0].text = "No"
    hdr[1].text = "Project"
    hdr[2].text = "Aktivitas"
    hdr[3].text = "Status"

    # docxtpl row-cloning: repeat this row for each entry in aktivitas_table
    row_tpl = table.add_row()
    cells = row_tpl.cells
    cells[0].text = "{%tr for row in aktivitas_table %}"
    cells[1].text = "{{ row.no }}"
    cells[2].text = "{{ row.aktivitas }}"
    cells[3].text = "{{ row.status }}"
    # close the row loop in the last cell
    table.add_row().cells[0].text = "{%tr endfor %}"

    # --- Tanda tangan ---
    doc.add_paragraph()
    doc.add_paragraph()
    ttd = doc.add_paragraph()
    ttd.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ttd.add_run("{{ instansi }}, {{ tanggal_ttd }}")
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.add_run("Mengetahui,")
    p = doc.add_paragraph()
    p.add_run("Kepala {{ unit_kerja }}")
    for _ in range(3):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.add_run("{{ nama_kepala }}").bold = True
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p.add_run("NIP. {{ nip_kepala }}")

    doc.save(str(path))
