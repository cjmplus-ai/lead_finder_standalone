"""Standalone lead website, email, and DNS MX validator CLI."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from core.exporter import OUTPUT_COLUMNS, export_to_excel
from core.loader import (
    load_tabular_file,
    resolve_company_column,
    resolve_location_column,
)
from core.mx_validator import MxOutcome, validate_email_mx
from core.scraper import scrape_emails
from core.searcher import find_company_website


def _configure_console_utf8() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _resolve_path(raw_path: str) -> Path:
    path = Path(raw_path)
    if path.is_absolute() or path.exists():
        return path
    candidate = BASE_DIR / path
    return candidate if candidate.exists() else BASE_DIR / path


def process_row(
    company: str,
    location: str = "",
    delay_seconds: float = 0.8,
    http_timeout: int = 10,
    mx_cache: dict[str, MxOutcome] | None = None,
) -> dict[str, object]:
    """Run web search, directory check, HTML email scraping, and MX lookup for one row."""
    clean_company = str(company or "").strip()
    if not clean_company:
        return {
            "web_encontrada": "",
            "email_encontrado": "",
            "mx_valido": "",
            "estado_final": "sin_web",
        }

    search = find_company_website(
        clean_company, location=str(location or "").strip(), delay_seconds=delay_seconds
    )

    if search.kind == "sin_web":
        return {
            "web_encontrada": "",
            "email_encontrado": "",
            "mx_valido": "",
            "estado_final": "sin_web",
        }

    if search.kind == "directory":
        return {
            "web_encontrada": search.url,
            "email_encontrado": "",
            "mx_valido": "",
            "estado_final": "directorio",
        }

    candidates = (
        list(search.corporate_candidates)
        if search.corporate_candidates
        else [search.url]
    )
    first_reachable_without_email = ""
    for candidate_url in candidates[:3]:
        scrape = scrape_emails(candidate_url, timeout=http_timeout)
        if not scrape.reachable:
            continue
        if scrape.emails:
            first_email = scrape.emails[0]
            mx = validate_email_mx(first_email, cache=mx_cache)
            estado = "éxito" if mx.valid else "mx_fallido"
            return {
                "web_encontrada": candidate_url,
                "email_encontrado": first_email,
                "mx_valido": mx.valid,
                "estado_final": estado,
            }
        if not first_reachable_without_email:
            first_reachable_without_email = candidate_url

    if first_reachable_without_email:
        return {
            "web_encontrada": first_reachable_without_email,
            "email_encontrado": "",
            "mx_valido": "",
            "estado_final": "sin_email",
        }

    if search.directory_candidates:
        return {
            "web_encontrada": search.directory_candidates[0],
            "email_encontrado": "",
            "mx_valido": "",
            "estado_final": "directorio",
        }

    return {
        "web_encontrada": "",
        "email_encontrado": "",
        "mx_valido": "",
        "estado_final": "sin_web",
    }


def run_pipeline(
    input_path: Path,
    output_path: Path,
    explicit_column: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    delay_seconds: float = 0.8,
    http_timeout: int = 10,
    save_every: int = 10,
) -> Path:
    """Load input CSV/Excel, enrich rows, and export results to Excel."""
    df = load_tabular_file(input_path)
    columns = list(df.columns)
    company_col = resolve_company_column(columns, explicit_column=explicit_column)
    location_col = resolve_location_column(columns)

    start = max(0, offset)
    end = start + limit if limit is not None and limit > 0 else len(df)
    work_df = df.iloc[start:end].copy().reset_index(drop=True)

    for col in OUTPUT_COLUMNS:
        if col not in work_df.columns:
            work_df[col] = pd.Series([""] * len(work_df), dtype="object")
        else:
            work_df[col] = work_df[col].astype("object")

    total = len(work_df)
    print(f"Archivo: {input_path}")
    print(f"Columna empresa detectada: '{company_col}'")
    print(
        f"Columna ubicación detectada: '{location_col}'"
        if location_col
        else "Columna ubicación detectada: (ninguna)"
    )
    print(f"Filas a procesar: {total} (offset={start})\n")

    mx_cache: dict[str, MxOutcome] = {}
    counts: dict[str, int] = {
        "éxito": 0,
        "sin_web": 0,
        "directorio": 0,
        "sin_email": 0,
        "mx_fallido": 0,
    }

    for idx in range(total):
        company = str(work_df.at[idx, company_col]).strip()
        location = str(work_df.at[idx, location_col]).strip() if location_col else ""

        result = process_row(
            company=company,
            location=location,
            delay_seconds=delay_seconds,
            http_timeout=http_timeout,
            mx_cache=mx_cache,
        )

        for col in OUTPUT_COLUMNS:
            work_df.at[idx, col] = result[col]

        estado = str(result["estado_final"])
        counts[estado] = counts.get(estado, 0) + 1

        print(
            f"[{idx + 1}/{total}] {company} -> "
            f"estado={estado} | web={result['web_encontrada'] or '-'} | "
            f"email={result['email_encontrado'] or '-'} | "
            f"mx={result['mx_valido'] if result['mx_valido'] != '' else '-'}"
        )

        if save_every > 0 and (idx + 1) % save_every == 0:
            export_to_excel(work_df, output_path)

    saved = export_to_excel(work_df, output_path)
    print("\nResumen:")
    for key, val in counts.items():
        print(f"  {key}: {val}")
    print(f"Archivo generado: {saved}")
    return saved


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extractor y validador standalone de leads desde CSV o Excel."
    )
    parser.add_argument(
        "--input",
        default="data/input.csv",
        help="Ruta del archivo CSV o Excel de entrada (default: data/input.csv)",
    )
    parser.add_argument(
        "--output",
        default="data/output.xlsx",
        help="Ruta del archivo Excel de salida (default: data/output.xlsx)",
    )
    parser.add_argument(
        "--column",
        default=None,
        help="Nombre exacto de la columna de empresa (opcional; autodetecta si se omite)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Cantidad máxima de filas a procesar (default: todas)",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Índice de fila inicial (default: 0)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Pausa en segundos entre búsquedas web (default: 0.8)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=10,
        help="Timeout HTTP en segundos al hacer scraping (default: 10)",
    )
    parser.add_argument(
        "--save-every",
        type=int,
        default=10,
        help="Guardar respaldo incremental cada N filas (default: 10)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    _configure_console_utf8()
    args = parse_args(argv)
    input_path = _resolve_path(args.input)
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = BASE_DIR / output_path

    run_pipeline(
        input_path=input_path,
        output_path=output_path,
        explicit_column=args.column,
        limit=args.limit,
        offset=args.offset,
        delay_seconds=args.delay,
        http_timeout=args.timeout,
        save_every=args.save_every,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
