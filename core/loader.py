"""Generic CSV/Excel loader with automatic company & location column detection."""

from __future__ import annotations

import csv
import sys
import unicodedata
from pathlib import Path

import pandas as pd

COMPANY_KEYWORDS: tuple[str, ...] = (
    "nombre_empresa",
    "razon_social",
    "company_name",
    "business_name",
    "empresa",
    "nombre",
    "company",
    "business",
    "entidad",
    "organizacion",
    "cliente",
    "lead",
)

LOCATION_KEYWORDS: tuple[str, ...] = (
    "ciudad",
    "municipio",
    "city",
    "town",
    "ubicacion",
    "localidad",
    "departamento",
    "pais",
    "country",
    "location",
    "sede",
)


def normalize_header(header: str) -> str:
    """Normalize a column header to ASCII lowercase with underscores."""
    text = unicodedata.normalize("NFKD", str(header))
    ascii_text = "".join(ch for ch in text if not unicodedata.combining(ch))
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in ascii_text.lower())
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned.strip("_")


def _detect_csv_separator(path: Path, encoding: str) -> str:
    sample = path.read_text(encoding=encoding, errors="replace")[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        return ","


def load_tabular_file(file_path: Path) -> pd.DataFrame:
    """Load CSV or Excel file preserving all columns as clean strings."""
    if not file_path.exists():
        raise FileNotFoundError(f"Archivo de entrada no encontrado: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(file_path, dtype=str, keep_default_na=False)
    elif suffix == ".csv":
        df = _read_csv_resilient(file_path)
    else:
        raise ValueError(
            f"Formato no soportado '{suffix}'. Usa archivos .csv, .xlsx o .xls."
        )

    df.columns = [str(col).strip() for col in df.columns]
    return df


def _read_csv_resilient(file_path: Path) -> pd.DataFrame:
    last_error: Exception | None = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            sep = _detect_csv_separator(file_path, encoding)
            return pd.read_csv(
                file_path,
                sep=sep,
                encoding=encoding,
                dtype=str,
                keep_default_na=False,
            )
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"No se pudo leer el CSV {file_path}: {last_error}") from last_error


def detect_column(columns: list[str], keywords: tuple[str, ...]) -> str | None:
    """Pick the best matching column using exact match first, then token containment."""
    normalized_map = [(col, normalize_header(col)) for col in columns]

    for keyword in keywords:
        for original, norm in normalized_map:
            if norm == keyword:
                return original

    for keyword in keywords:
        for original, norm in normalized_map:
            if keyword in norm.split("_") or keyword in norm:
                return original

    return None


def resolve_company_column(
    columns: list[str], explicit_column: str | None = None
) -> str:
    """Resolve the company name column via CLI override, auto-detection, or console prompt."""
    if not columns:
        raise ValueError("El archivo de entrada no contiene columnas.")

    if explicit_column:
        if explicit_column in columns:
            return explicit_column
        target_norm = normalize_header(explicit_column)
        for col in columns:
            if normalize_header(col) == target_norm:
                return col
        raise ValueError(
            f"Columna '{explicit_column}' no encontrada. Disponibles: {columns}"
        )

    detected = detect_column(columns, COMPANY_KEYWORDS)
    if detected:
        return detected

    if not sys.stdin.isatty():
        raise ValueError(
            "No se detectó automáticamente la columna de empresa y stdin no es interactivo. "
            f"Usa --column. Columnas disponibles: {columns}"
        )

    return _prompt_column_choice(columns)


def _prompt_column_choice(columns: list[str]) -> str:
    print("\nNo se detectó automáticamente la columna con el nombre de la empresa.")
    print("Columnas disponibles:")
    for idx, col in enumerate(columns, start=1):
        print(f"  {idx}. {col}")

    while True:
        choice = input("Ingresa el número o nombre exacto de la columna: ").strip()
        if choice.isdigit():
            pos = int(choice)
            if 1 <= pos <= len(columns):
                return columns[pos - 1]
        if choice in columns:
            return choice
        print("Selección inválida. Intenta de nuevo.")


def resolve_location_column(columns: list[str]) -> str | None:
    """Auto-detect an optional city/location column."""
    return detect_column(columns, LOCATION_KEYWORDS)
