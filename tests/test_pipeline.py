"""Unit tests for lead_finder_standalone modular pipeline."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import openpyxl
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exporter import export_to_excel, sanitize_excel_value
from core.loader import (
    load_tabular_file,
    resolve_company_column,
    resolve_location_column,
)
from core.mx_validator import MxOutcome, validate_email_mx
from core.scraper import extract_emails_from_html, is_safe_public_url
from core.searcher import SearchOutcome, build_search_query, classify_url, is_relevant_result
import main as cli_main


def test_column_autodetection_heterogeneous_headers() -> None:
    cols = ["fecha_hora", "sector", "municipio", "nit", "Razon Social", "extra"]
    assert resolve_company_column(cols) == "Razon Social"
    assert resolve_location_column(cols) == "municipio"


def test_column_detection_prompts_on_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    cols = ["col_a", "col_b"]
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "2")
    assert resolve_company_column(cols) == "col_b"


def test_column_detection_raises_when_non_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    cols = ["col_a", "col_b"]
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(ValueError, match="Usa --column"):
        resolve_company_column(cols)


def test_load_tabular_csv_and_excel(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        "nit;Nombre Comercial;Ciudad\n900123;Acme Empaques;Bogotá\n",
        encoding="utf-8",
    )
    df_csv = load_tabular_file(csv_path)
    assert list(df_csv.columns) == ["nit", "Nombre Comercial", "Ciudad"]
    assert df_csv.iloc[0]["nit"] == "900123"

    xlsx_path = tmp_path / "sample.xlsx"
    df_csv.to_excel(xlsx_path, index=False)
    df_xlsx = load_tabular_file(xlsx_path)
    assert list(df_xlsx.columns) == ["nit", "Nombre Comercial", "Ciudad"]
    assert df_xlsx.iloc[0]["Nombre Comercial"] == "Acme Empaques"


def test_url_classification_directory_vs_social_vs_corporate() -> None:
    assert classify_url("https://www.paginasamarillas.com.co/empresa") == "directory"
    assert classify_url("https://www.yelp.com/biz/demo") == "directory"
    assert classify_url("https://www.tripadvisor.co/Restaurant") == "directory"
    assert classify_url("https://www.elempaque.com/es/empresa") == "directory"
    assert classify_url("https://www.informacolombia.com/directorio-empresas/x") == "directory"
    assert classify_url("https://www.findinindustry.com/colombia/x") == "directory"
    assert classify_url("https://www.findglocal.com/CO/Bogota/x") == "directory"
    assert classify_url("https://co.todosnegocios.com/empresa") == "directory"
    assert classify_url("https://www.laestamperia.com.co/estampado/x") == "directory"
    assert classify_url("https://edirectorio.net/empresa/x") == "directory"
    assert classify_url("https://colfirma.com/empresa/x") == "directory"
    assert classify_url("https://www.facebook.com/acobarras") == "ignored"
    assert classify_url("https://www.instagram.com/acobarras") == "ignored"
    assert classify_url("https://maps.google.com/?q=test") == "ignored"
    assert classify_url("https://yandex.com/maps/org/ejemplo/123/") == "ignored"
    assert classify_url("https://www.acobarras.com.co/") == "corporate"
    assert classify_url("ftp://example.com") == "invalid"


def test_build_search_query_cleans_emojis_and_includes_location() -> None:
    q = build_search_query("Tarjetas 🧿 EXPRESS", "Colombia")
    assert q == "Tarjetas EXPRESS Colombia sitio web oficial"


def test_relevance_filter_rejects_false_positive_brand() -> None:
    assert (
        is_relevant_result(
            "ABC DE LOS TARROS", "https://abccolombia.org/", "ABC Colombia"
        )
        is False
    )
    assert (
        is_relevant_result(
            "ABC DE LOS TARROS", "https://www.tarros.it/", "Home - Tarros"
        )
        is False
    )
    assert (
        is_relevant_result(
            "360 ACABADOS ESPECIALES",
            "https://www.acabadosespeciales.com/",
            "Acabados Especiales",
        )
        is True
    )
    assert (
        is_relevant_result(
            "Aceites Grasas y Vegetales ACEGRALES",
            "https://acegrales.com/",
            "Acegrales",
        )
        is True
    )


def test_ssrf_blocks_private_and_localhost() -> None:
    assert is_safe_public_url("http://localhost:8080") is False
    assert is_safe_public_url("http://127.0.0.1/admin") is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data") is False
    assert is_safe_public_url("file:///etc/passwd") is False
    assert is_safe_public_url("http://user:pass@example.com") is False


def test_email_extraction_filters_assets_and_prefers_corporate() -> None:
    html_doc = """
    <html><body>
      <img src="logo@2x.png" />
      <p>Ejemplo: ejemplo@misitio.com, nombre@empresa.com, nombre.apellido@mail.com</p>
      <p>Soporte externo: alguien@gmail.com</p>
      <a href="mailto:Ventas@Acme.com.co?subject=Hola">Email</a>
      <p>Error sentry@sentry.io</p>
    </body></html>
    """
    emails = extract_emails_from_html(html_doc, site_host="www.acme.com.co")
    assert emails == ["ventas@acme.com.co", "alguien@gmail.com"]


def test_mx_validator_handles_valid_and_nxdomain() -> None:
    fake_rdata = MagicMock()
    fake_rdata.exchange = "aspmx.l.google.com."
    with patch("core.mx_validator.dns.resolver.Resolver") as mock_resolver_cls:
        mock_resolver = mock_resolver_cls.return_value
        mock_resolver.resolve.return_value = [fake_rdata]
        res = validate_email_mx("contacto@acme.com.co")
        assert res.valid is True
        assert res.records == ["aspmx.l.google.com"]


def test_excel_export_sanitizes_formula_injection_and_preserves_columns(
    tmp_path: Path,
) -> None:
    assert sanitize_excel_value("=CMD()") == "'=CMD()"
    df = pd.DataFrame(
        [
            {
                "empresa": "=1+1",
                "ciudad": "Bogotá",
                "web_encontrada": "https://acme.co",
                "email_encontrado": "info@acme.co",
                "mx_valido": True,
                "estado_final": "éxito",
            }
        ]
    )
    out = export_to_excel(df, tmp_path / "out.xlsx")
    wb = openpyxl.load_workbook(out)
    ws = wb.active
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    assert headers == [
        "empresa",
        "ciudad",
        "web_encontrada",
        "email_encontrado",
        "mx_valido",
        "estado_final",
    ]
    assert ws.cell(2, 1).value == "'=1+1"
    assert ws.cell(2, 5).value is True
    assert ws.cell(2, 6).value == "éxito"
    wb.close()


def test_process_row_all_final_states() -> None:
    with patch(
        "main.find_company_website",
        return_value=SearchOutcome(url="", kind="sin_web", source="ddgs"),
    ):
        r = cli_main.process_row("Inexistente SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "sin_web"

    with patch(
        "main.find_company_website",
        return_value=SearchOutcome(
            url="https://www.paginasamarillas.com.co/x", kind="directory", source="ddgs"
        ),
    ):
        r = cli_main.process_row("Solo Directorio SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "directorio"

    with (
        patch(
            "main.find_company_website",
            return_value=SearchOutcome(
                url="https://acme.co", kind="corporate", source="ddgs"
            ),
        ),
        patch(
            "main.scrape_emails",
            return_value=MagicMock(emails=[], reachable=True),
        ),
    ):
        r = cli_main.process_row("Sin Email SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "sin_email"

    with (
        patch(
            "main.find_company_website",
            return_value=SearchOutcome(
                url="https://broken-ssl.co",
                kind="corporate",
                source="ddgs",
                corporate_candidates=("https://broken-ssl.co", "https://valid-backup.co"),
            ),
        ),
        patch(
            "main.scrape_emails",
            side_effect=[
                MagicMock(emails=[], reachable=False, error="SSLError"),
                MagicMock(emails=["ventas@valid-backup.co"], reachable=True),
            ],
        ),
        patch(
            "main.validate_email_mx",
            return_value=MxOutcome(valid=True, records=["mx.valid-backup.co"], reason="ok"),
        ),
    ):
        r = cli_main.process_row("Empresa Con Fallback SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "éxito"
        assert r["web_encontrada"] == "https://valid-backup.co"
        assert r["email_encontrado"] == "ventas@valid-backup.co"

    with (
        patch(
            "main.find_company_website",
            return_value=SearchOutcome(
                url="https://all-dead.co",
                kind="corporate",
                source="ddgs",
                corporate_candidates=("https://all-dead.co",),
            ),
        ),
        patch(
            "main.scrape_emails",
            return_value=MagicMock(emails=[], reachable=False, error="SSLError"),
        ),
    ):
        r = cli_main.process_row("Web Caida SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "sin_web"
        assert r["web_encontrada"] == ""

    with (
        patch(
            "main.find_company_website",
            return_value=SearchOutcome(
                url="https://acme.co", kind="corporate", source="ddgs"
            ),
        ),
        patch(
            "main.scrape_emails",
            return_value=MagicMock(emails=["info@acme.co"]),
        ),
        patch(
            "main.validate_email_mx",
            return_value=MxOutcome(valid=False, records=[], reason="nxdomain"),
        ),
    ):
        r = cli_main.process_row("MX Malo SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "mx_fallido"
        assert r["mx_valido"] is False

    with (
        patch(
            "main.find_company_website",
            return_value=SearchOutcome(
                url="https://acme.co", kind="corporate", source="ddgs"
            ),
        ),
        patch(
            "main.scrape_emails",
            return_value=MagicMock(emails=["contacto@acme.co"]),
        ),
        patch(
            "main.validate_email_mx",
            return_value=MxOutcome(valid=True, records=["mx.acme.co"], reason="ok"),
        ),
    ):
        r = cli_main.process_row("Acme Real SAS", "Colombia", delay_seconds=0)
        assert r["estado_final"] == "éxito"
        assert r["mx_valido"] is True


def test_run_pipeline_end_to_end_pandas_dtypes(tmp_path: Path) -> None:
    csv_in = tmp_path / "in.csv"
    csv_in.write_text(
        "empresa,municipio\nAcme Uno,Bogota\nAcme Dos,Medellin\n",
        encoding="utf-8",
    )
    xlsx_out = tmp_path / "out.xlsx"

    with (
        patch(
            "main.find_company_website",
            side_effect=[
                SearchOutcome(url="https://acme1.co", kind="corporate", source="ddgs"),
                SearchOutcome(url="https://acme2.co", kind="corporate", source="ddgs"),
            ],
        ),
        patch(
            "main.scrape_emails",
            side_effect=[
                MagicMock(emails=["info@acme1.co"]),
                MagicMock(emails=["info@acme2.co"]),
            ],
        ),
        patch(
            "main.validate_email_mx",
            side_effect=[
                MxOutcome(valid=False, records=[], reason="nxdomain"),
                MxOutcome(valid=True, records=["mx.acme2.co"], reason="ok"),
            ],
        ),
    ):
        saved = cli_main.run_pipeline(
            input_path=csv_in,
            output_path=xlsx_out,
            delay_seconds=0,
            save_every=1,
        )

    assert saved.exists()
    out_df = pd.read_excel(saved, dtype=str, keep_default_na=False)
    assert list(out_df["estado_final"]) == ["mx_fallido", "éxito"]
    assert list(out_df["mx_valido"]) == ["False", "True"]
