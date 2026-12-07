"""Safe Excel exporter preserving original columns plus enrichment outputs."""

from __future__ import annotations

from pathlib import Path

import openpyxl
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
import pandas as pd

OUTPUT_COLUMNS: tuple[str, ...] = (
    "web_encontrada",
    "email_encontrado",
    "mx_valido",
    "estado_final",
)

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_value(value: object) -> object:
    """Neutralize spreadsheet formula injection while preserving booleans and numbers."""
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return f"'{text}"
    return text


def export_to_excel(df: pd.DataFrame, output_path: Path) -> Path:
    """Write DataFrame safely to Excel (.xlsx) with atomic replacement and clean widths."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f".{output_path.stem}.tmp{output_path.suffix}")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Leads"

    headers = list(df.columns)
    ws.append([sanitize_excel_value(col) for col in headers])
    bold_font = Font(bold=True)
    for col_idx in range(1, len(headers) + 1):
        ws.cell(row=1, column=col_idx).font = bold_font

    for row in df.itertuples(index=False, name=None):
        ws.append([sanitize_excel_value(cell) for cell in row])

    for col_idx, col_name in enumerate(headers, start=1):
        max_len = len(str(col_name))
        for row_idx in range(2, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 3, 52)

    wb.save(tmp_path)
    wb.close()
    tmp_path.replace(output_path)
    return output_path
