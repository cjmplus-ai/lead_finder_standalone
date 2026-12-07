# ARCHITECTURE_SSOT — lead_finder_standalone

## 1. Topología del Activo

- **Naturaleza:** Herramienta CLI local 100% autocontenida en Python (`3.12+`) con entorno virtual aislado (`.venv`).
- **Aislamiento:** Cero dependencias de repositorios externos (`compai-sales-bot`, Google Sheets, bases de datos o servicios cloud obligatorios).
- **Entrada:** Cualquier archivo `.csv`, `.xlsx` o `.xls` con columnas heterogéneas.
- **Salida:** Archivo `.xlsx` generado de forma atómica con todas las columnas originales + `web_encontrada`, `email_encontrado`, `mx_valido`, `estado_final`.

## 2. Flujo de Datos

`[CSV / Excel]` -> `core/loader.py` (autodetección de columna empresa/ubicación o prompt TTY) -> `core/searcher.py` (`ddgs` multi-motor con `max_results=15`; fallback opcional `google-genai` `gemini-4-hydrogen` si existe `GEMINI_API_KEY`) -> `core/scraper.py` (guard anti-SSRF + HTTP `timeout=10` en inicio y subpáginas de contacto) -> `core/mx_validator.py` (consulta DNS `MX` con `dnspython` + caché por dominio) -> `core/exporter.py` (sanitización anti-fórmulas Excel + `openpyxl` atómico).

## 3. Estados Canónicos (`estado_final`)

- `éxito`: web corporativa encontrada + email extraído + MX válido.
- `sin_web`: sin resultados web válidos (o solo ruido/redes sociales sin web ni directorio).
- `directorio`: únicamente se hallaron listados en directorios (`yelp`, `tripadvisor`, `paginasamarillas`, `elempaque`, etc.).
- `sin_email`: web corporativa accesible pero sin correos válidos en inicio ni rutas de contacto.
- `mx_fallido`: correo extraído cuyo dominio no tiene registros MX válidos.

## 4. Trampas Evitadas

- `google-generativeai` (EOL) sustituido por `google-genai>=3.5.0` opcional.
- `ddgs` con `max_results=3` fallaba en `auto` (`brave` 429 / `duckduckgo` 202); calibrado a `max_results=15` con prioridad `startpage,yahoo,mojeek,duckduckgo`.
- `openpyxl` interpreta strings iniciados por `=` como fórmulas; neutralizado en `sanitize_excel_value`.
- `requests` protegido contra SSRF en redirects hacia IPs privadas o loopback.
- Validación estricta de `reachable=True` al scrapear candidatos corporativos (hasta 3 intentos; si ninguno responde por SSL expirado/404/timeout, cae a `directorio` si existe o `sin_web`).
