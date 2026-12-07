# Lead Finder Standalone

Extractor y validador autónomo de leads B2B a partir de archivos CSV o Excel locales.
No depende de bases de datos, Google Sheets ni módulos externos.

## Estructura

- `main.py`: CLI principal del pipeline.
- `core/loader.py`: Lector genérico CSV/Excel (`.csv`, `.xlsx`, `.xls`) con autodetección flexible de columnas de empresa y ubicación.
- `core/searcher.py`: Búsqueda web con `ddgs` (fallback opcional con `google-genai` si existe `GEMINI_API_KEY`) y filtro de redes sociales y directorios.
- `core/scraper.py`: Scraping HTTP seguro (validación anti-SSRF, redirects y tope de tamaño) sobre página inicial y subpáginas de contacto (`/contacto`, `/nosotros`, etc.).
- `core/mx_validator.py`: Validación DNS de registros MX con `dnspython`.
- `core/exporter.py`: Exportación atómica a Excel (`.xlsx`) conservando las columnas originales más `web_encontrada`, `email_encontrado`, `mx_valido` y `estado_final`.
- `data/input.csv`: Archivo de entrada de trabajo.
- `tests/test_pipeline.py`: Pruebas unitarias.

## Instalación aislada

```powershell
cd lead_finder_standalone
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

## Variables de entorno (Gate 3)

- Modo estándar (`ddgs`): **0 variables requeridas**.
- Fallback opcional Gemini (`google-genai`, modelo `gemini-4-hydrogen`): definir `GEMINI_API_KEY` si se desea activar cuando `ddgs` no devuelva resultados.

## Uso

Ejecutar sobre todas las filas de `data/input.csv`:

```powershell
.\.venv\Scripts\python.exe main.py
```

Ejecutar sobre un subconjunto o archivo personalizado:

```powershell
.\.venv\Scripts\python.exe main.py --limit 5
.\.venv\Scripts\python.exe main.py --input ruta/otro.xlsx --output data/resultado.xlsx --column RazonSocial
```
