# Sesiones — lead_finder_standalone

## 2026-12-11 | a9e8954f-6289-4f62-8d83-895df5b456df | Depuración de Filtros (`8bb532e`) y Lote 4 en Vivo (100 Leads, `--offset 205`)

- **1. Depuración Previa (`core/searcher.py` 354L, `core/scraper.py` 335L, `8bb532e`):**
  - Añadidos a `DIRECTORY_DOMAINS`: `informacolombia.com`, `findinindustry.com`, `findglocal.com`, `todosnegocios.com`, `laestamperia.com.co`, `edirectorio.net`, `colfirma.com`; añadido `yandex.` a `IGNORED_DOMAINS`.
  - Añadidos `IGNORED_PLACEHOLDER_LOCALS` y dominios plantilla (`misitio.com`, `empresa.com`, `ejemplo.com`, etc.) en `core/scraper.py`. Suite `pytest -v`: **13/13 PASS** (`2.97s`).
- **2. Ejecución Lote 4 (`main.py --offset 205 --limit 100 --output data/output_lote4_100.xlsx`):**
  - Duración: `12m24s` (`exit 0`). Archivo verificado: `100` filas, `18` columnas (`EMPACOLOR S.A.S` hasta `FLEXO LABEL S.A.S`).
  - Resultados: `éxito: 67`, `sin_web: 15`, `sin_email: 13`, `mx_fallido: 3`, `directorio: 2` (`70` correos extraídos, `67` MX válidos). Cero fugas de los dominios/placeholders recién bloqueados.
  - Avance acumulado: `305/731` procesados (`5` + `100` + `100` + `100`); restan `426` desde `--offset 305`.
- **3. Nuevos candidatos de directorio detectados en Lote 4:** `aiyellow.com`, `emis.com`, `colombiabz.com`, `empresas.larepublica.co`.

---

## 2026-12-11 | a9e8954f-6289-4f62-8d83-895df5b456df | Lote 3 en Vivo (100 Leads, `--offset 105`) y Seguimiento de Ruido

- **1. Ejecución Lote 3 (`main.py --offset 105 --limit 100 --output data/output_lote3_100.xlsx`):**
  - Duración: `13m16s` (`exit 0`). Archivo verificado: `100` filas, `18` columnas (`Centro Digital PRS` hasta `Emmy Bolsas & Empaques`).
  - Resultados: `éxito: 60`, `sin_web: 15`, `sin_email: 12`, `directorio: 8`, `mx_fallido: 5` (`65` correos extraídos, `60` MX válidos).
  - Avance acumulado: `205/731` procesados (`5` + `100` + `100`); restan `526` desde `--offset 205`.
- **2. Hallazgos adicionales en Lote 3:**
  - Directorios/mapas capturados como web: `informacolombia.com`, `colfirma.com`, `yandex.com` (`maps`).
  - Placeholder en HTML: `nombre@empresa.com` (`[2/100] Centro envases la 14`, marcado `mx_fallido`).

---

## 2026-12-08 | a9e8954f-6289-4f62-8d83-895df5b456df | Lote 2 en Vivo (100 Leads, `--offset 5`) y Auditoría de Ruido

- **1. Ejecución Lote 2 (`main.py --offset 5 --limit 100 --output data/output_lote2_100.xlsx`):**
  - Duración: `16m12s` (`exit 0`). Archivo verificado: `100` filas, `18` columnas.
  - Resultados: `éxito: 62`, `sin_email: 14`, `sin_web: 9`, `mx_fallido: 9`, `directorio: 6`.
  - Avance acumulado del listado: `105/731` procesados (`5` en `data/output.xlsx` + `100` en `data/output_lote2_100.xlsx`), restan `626` desde `--offset 105`.
- **2. Hallazgos de Calidad Detectados para Próxima Mejora:**
  - Directorios adicionales encontrados en vivo aún no listados en `DIRECTORY_DOMAINS`: `informacolombia.com`, `findinindustry.com`, `findglocal.com`, `todosnegocios.com`, `laestamperia.com.co`.
  - Placeholder en HTML: `nombre.apellido@mail.com` (capturado en `[81/100] Calzado Prodigy`).

---

## 2026-12-07 | a9e8954f-6289-4f62-8d83-895df5b456df | Opción B: Validación de Accesibilidad HTTP (`reachable=True`) y Fallback Multi-Candidato en `searcher.py` / `main.py`

- **1. Fix de URLs rotas / SSL vencido (`core/searcher.py` 346L, `main.py` 280L):**
  - `SearchOutcome` ahora retorna hasta 5 candidatos corporativos (`corporate_candidates`) y 3 directorios (`directory_candidates`), y `_search_ddgs` rota `wt-wt`, `es-es` y `us-en` sin usar el motor roto `wikipedia`.
  - `process_row` evalúa hasta 3 candidatos corporativos exigiendo `scrape.reachable=True`: si la URL #1 falla por SSL expirado (`abastecete.com`), 404 o timeout, pasa al candidato #2; si ninguno responde, cae a `directorio` o `sin_web` (nunca marca `sin_email` sobre una web caída).
- **2. Certificación (`pytest` + Live 5):**
  - `pytest -v`: **13/13 PASS** (`2.46s`).
  - `main.py --limit 5`: `éxito: 4`, `directorio: 1`, `sin_email: 0` (`abastecete.com` con SSL expirado fue descartado automáticamente y reemplazado por `https://abastecete.cl/` -> `ventas@abastecete.cl`, `mx=True`).

---

## 2026-12-07 | a9e8954f-6289-4f62-8d83-895df5b456df | Creación de Pipeline Standalone Aislado y Validación en Vivo (5 Empresas)

- **1. Aislamiento y Entorno (`.venv`, `requirements.txt`):** Creado proyecto independiente en `D:\IA-Workspace\lead_finder_standalone\` con entorno virtual `.venv` aislado (`pandas==3.1.2`, `openpyxl==3.1.5`, `requests==2.34.2`, `ddgs==9.16.1`, `dnspython==2.9.2`, `google-genai==3.7.0`, `beautifulsoup4==4.15.0`, `pytest==9.2.0`). Cero dependencias de otros repositorios ni almacenamiento cloud.
- **2. Arquitectura Modular Gate 4 (`main.py` + `core/`):**
  - `core/loader.py` (164L): Lector genérico `.csv`/`.xlsx`/`.xls` con detección automática de columna de empresa y ubicación (o prompt TTY / `--column`).
  - `core/searcher.py` (314L): Búsqueda web `ddgs` multi-motor (`max_results=15`), filtro de redes/directorios, validación de afinidad de marca y fallback opcional con `google-genai` (`gemini-4-hydrogen` si existe `GEMINI_API_KEY`).
  - `core/scraper.py` (307L): Fetching seguro anti-SSRF (validación IP/redirecciones y límite 2 MB) en inicio y subpáginas de contacto (`/contacto`, `/nosotros`, etc.) con extracción de `mailto:` + regex filtrado.
  - `core/mx_validator.py` (82L): Validación DNS `MX` con `dnspython` (`timeout=1.5s`, `lifetime=5.0s` y fallback `1.1.1.1`/`8.8.8.8` ante nameservers locales inalcanzables).
  - `core/exporter.py` (63L): Exportación atómica a Excel (`.xlsx`) con neutralización anti-inyección de fórmulas (`=`, `+`, `-`, `@`).
  - `main.py` (254L): CLI con `--input`, `--output`, `--column`, `--limit`, `--offset`, `--delay`, `--timeout`, `--save-every`.
- **3. Verificación y Certificación:**
  - `pytest -v`: **13/13 PASS** (`2.95s`).
  - Ejecución en vivo `main.py --limit 5` sobre `data/input.csv` (`731` filas reales cargadas; columna `empresa`, ubicación `municipio`): `éxito: 3`, `sin_email: 1`, `directorio: 1`. `data/output.xlsx` verificado con `18` columnas (`14` originales + `4` enriquecidas) y `5` filas.
- **4. Repositorio GitHub (`cjmplus-ai/lead_finder_standalone`):**
  - Creado repositorio remoto `https://github.com/cjmplus-ai/lead_finder_standalone` vía GitHub REST API usando la credencial autorizada de `cjmplus-ai` en Git Credential Manager, y sincronizada la rama `main` (`3112c81` + actualización de logs).
