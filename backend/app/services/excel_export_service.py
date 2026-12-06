import io
from typing import List, Dict, Any
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side


_THIN_BLACK = Side(border_style="thin", color="000000")
_MEDIUM_BLACK = Side(border_style="medium", color="000000")
_LIGHT_GRAY = Side(border_style="thin", color="D9D9D9")

TEMPLATE_HEADERS = [
    "S.No",
    "Team no",
    "Student Mentor",
    "RollNumber",
    "Names",
    "Phone No",
    "Base Paper Title",
    "Basepaper link",
    "Proposed Title",
]

COLUMN_WIDTHS = {
    1: 8,    # S.No
    2: 12,   # Team no
    3: 22,   # Student Mentor
    4: 16,   # RollNumber
    5: 36,   # Names
    6: 16,   # Phone No
    7: 36,   # Base Paper Title
    8: 36,   # Basepaper link
    9: 36,   # Proposed Title
}


def generate_team_student_excel_bytes(team_blocks: List[Dict[str, Any]]) -> bytes:
    """
    Generates an .xlsx workbook strictly matching the uploaded Team & Student Excel template:
    Columns:
      S.No | Team no | Student Mentor | RollNumber | Names | Phone No |
      Base Paper Title | Basepaper link | Proposed Title
    Each team block vertically merges S.No, Team no, Base Paper Title, Basepaper link,
    and Proposed Title across at least 3 rows (or more if the team has >3 members),
    while Student Mentor, RollNumber, Names, and Phone No remain per-student sub-rows.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Teams"
    ws.views.sheetView[0].showGridLines = True

    # Set column widths
    for col_idx, width in COLUMN_WIDTHS.items():
        col_letter = ws.cell(row=1, column=col_idx).column_letter
        ws.column_dimensions[col_letter].width = width

    # Header row
    header_font = Font(name="Calibri", size=11, bold=True, color="000000")
    header_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    header_border = Border(left=_THIN_BLACK, right=_THIN_BLACK, top=_THIN_BLACK, bottom=_MEDIUM_BLACK)
    ws.row_dimensions[1].height = 24
    for col_idx, title in enumerate(TEMPLATE_HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.font = header_font
        cell.alignment = header_align
        cell.border = header_border

    data_font = Font(name="Calibri", size=11, bold=False, color="000000")
    link_font = Font(name="Calibri", size=11, bold=False, color="0563C1", underline="single")
    center_bottom = Alignment(horizontal="center", vertical="bottom", wrap_text=True)
    left_center = Alignment(horizontal="left", vertical="center", wrap_text=False)
    left_center_wrap = Alignment(horizontal="left", vertical="center", wrap_text=True)

    merged_cols = {1, 2, 7, 8, 9}
    mentor_col = 3

    current_row = 2
    for block_idx, block in enumerate(team_blocks, start=1):
        members = block.get("members") or []
        is_mapped_team = bool(block.get("teamName"))
        slot_count = max(len(members), 3) if is_mapped_team else max(len(members), 1)
        start_row = current_row
        end_row = start_row + slot_count - 1

        serial_val = str(block.get("serialNumber") or "").strip() or (str(block_idx) if is_mapped_team else "")
        team_name = str(block.get("teamName") or "").strip()
        paper_title = str(block.get("paperTitle") or "").strip()
        pdf_url = str(block.get("pdfUrl") or "").strip()

        # Collect distinct non-empty Proposed Title values across included members
        proposed_list: List[str] = []
        for m in members:
            pt = str(m.get("proposedTitle") or "").strip()
            if pt and pt not in proposed_list:
                proposed_list.append(pt)

        proposed_text = "\n".join(proposed_list)

        # Write sub-rows
        for idx in range(slot_count):
            r = start_row + idx
            ws.row_dimensions[r].height = 20
            m = members[idx] if idx < len(members) else {}

            mentor_cell = ws.cell(row=r, column=3, value=str(m.get("studentMentor") or "").strip())
            mentor_cell.font = data_font
            mentor_cell.alignment = left_center_wrap

            roll_cell = ws.cell(row=r, column=4, value=str(m.get("rollNumber") or "").strip())
            roll_cell.font = data_font
            roll_cell.alignment = left_center
            roll_cell.number_format = "@"
            roll_cell.data_type = "s"

            name_cell = ws.cell(row=r, column=5, value=str(m.get("name") or "").strip())
            name_cell.font = data_font
            name_cell.alignment = left_center

            phone_cell = ws.cell(row=r, column=6, value=str(m.get("phoneNumber") or "").strip())
            phone_cell.font = data_font
            phone_cell.alignment = left_center
            phone_cell.number_format = "@"
            phone_cell.data_type = "s"

        # Write team-level merged cells at top-left cell of block
        c_sno = ws.cell(row=start_row, column=1, value=serial_val)
        c_sno.font = data_font
        c_sno.alignment = center_bottom

        c_team = ws.cell(row=start_row, column=2, value=team_name)
        c_team.font = data_font
        c_team.alignment = center_bottom

        c_bp_title = ws.cell(row=start_row, column=7, value=paper_title)
        c_bp_title.font = data_font
        c_bp_title.alignment = left_center_wrap

        c_bp_link = ws.cell(row=start_row, column=8, value=pdf_url)
        c_bp_link.alignment = left_center_wrap
        if pdf_url.lower().startswith(("http://", "https://")):
            c_bp_link.hyperlink = pdf_url
            c_bp_link.font = link_font
        else:
            c_bp_link.font = data_font

        c_prop = ws.cell(row=start_row, column=9, value=proposed_text)
        c_prop.font = data_font
        c_prop.alignment = left_center_wrap

        # Apply borders matching the template
        for r in range(start_row, end_row + 1):
            for c in range(1, len(TEMPLATE_HEADERS) + 1):
                cell = ws.cell(row=r, column=c)
                top_side = _THIN_BLACK if r == start_row else (_LIGHT_GRAY if c == mentor_col else (None if c in merged_cols else _THIN_BLACK))
                bottom_side = _THIN_BLACK if r == end_row else (_LIGHT_GRAY if c == mentor_col else (None if c in merged_cols else _THIN_BLACK))
                cell.border = Border(
                    left=_THIN_BLACK,
                    right=_THIN_BLACK,
                    top=top_side,
                    bottom=bottom_side,
                )

        if end_row > start_row:
            for c in merged_cols:
                ws.merge_cells(start_row=start_row, start_column=c, end_row=end_row, end_column=c)

        current_row = end_row + 1

    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
