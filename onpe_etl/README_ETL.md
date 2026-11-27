# ETL ONPE — Resultados y actas de Arequipa (ERM 2026)

Pipeline completo para extraer del portal oficial
`https://resultadoelectoral.onpe.gob.pe/main/actas` los resultados de **TODO
Arequipa** (8 provincias, 109 distritos, 491 locales, 4.193 mesas; 4 niveles
por mesa: regional, consejero, provincial, distrital) y cargarlos en la base
de datos del sistema sin duplicar.

---

## ⛔ Bloqueo conocido y cómo lo resuelve este diseño

El portal es una **SPA Angular detrás de AWS WAF con CAPTCHA**:

- HTTP directo (curl/requests): `403 Forbidden` en todo el dominio.
- Playwright headless: aparece el challenge antes de la app.

**Este pipeline NO evade el control.** El CAPTCHA lo resuelve una persona una
sola vez, en el navegador visible que abre el Paso 1; la sesión (cookies WAF)
queda viva en el contexto del navegador y el resto del recorrido usa esa
sesión con ritmo respetuoso. Si el WAF reaparece a mitad de la corrida, el
script **se detiene, avisa en consola** y espera resolución humana (15 min).
Nunca resuelve captchas de forma automática.

---

## Arquitectura

```
onpe_etl/
├── .env.example              # configuración (copiar a .env)
├── config.py                 # lee .env; rutas, ritmo, niveles
├── discover_endpoints.py     # PASO 1: grabadora de red (Playwright)
├── extract_actas.py          # PASO 2: extracción masiva + checkpoint
├── parsers.py                # normalización tolerante + fail-fast con muestras
├── load_database.py          # PASO 3: upsert idempotente (hash_origen)
├── validate_results.py       # PASO 4: cuadre + cobertura + reporte
├── run_etl.bat               # orquestador
└── data/
    ├── endpoints_descubiertos.json   # capturas crudas del Paso 1
    ├── endpoints.json                # borrador EDITABLE (usa el Paso 2)
    ├── muestras/                     # respuestas de muestra por endpoint
    ├── raw/{mesa}/{nivel}.json       # respuestas por mesa/nivel
    ├── actas_img/                    # {ubigeo}_{mesa}_{nro_acta}.jpg|.pdf
    ├── checkpoint.json               # progreso reanudable
    └── reporte_final.md              # informe del Paso 4
```

**Decisión clave:** la jerarquía territorial **no se pide al portal**. El
sistema ya tiene el padrón oficial (`actas.xlsx`, importado como
`padron_arequipa_oficial.csv` con las 4.193 mesas reales). El extractor
recorre ese padrón y por cada mesa sólo consulta el endpoint de resultados
(+ imagen del acta). Esto minimiza las peticiones y permite validar
cobertura: esperadas vs. descargadas.

---

## Ejecución (desde `D:\votacion`)

```cmd
copy onpe_etl\.env.example onpe_etl\.env   :: ajusta si quieres
onpe_etl\run_etl.bat
```

O paso a paso (todos con `backend\venv\Scripts\python.exe`):

| Paso | Comando | Qué hace |
|------|---------|----------|
| 1 | `onpe_etl\discover_endpoints.py` | Abre Firefox visible. **Tú resuelves el CAPTCHA una vez.** Selecciona AREQUIPA solo. Tú navegas UNA rama (prov→dist→local→mesa→acta y su imagen). Pulsa Enter → vuelca endpoints + muestras. |
| 2 | `onpe_etl\extract_actas.py` | Abre Firefox, espera tu CAPTCHA otra vez (si expiró) y recorre las 4.193 mesas a **0.7 req/s** con reintentos 2^n. `Ctrl+C` seguro: checkpoint atómico. Re-ejecutar **continúa donde quedó**. |
| 3 | `onpe_etl\load_database.py` | Re-parsea `data/raw/` y hace **upsert idempotente** en `onpe_actas`/`onpe_votos` (hash SHA-1 del renglón: si no cambió, se salta). Copia imágenes a `backend/storage/actas/` y deja `imagen_ref`. Con `--actualizar-electores` usa la MISMA semántica auditada del endpoint de padrón (reset del acta + auditoría), nunca SQL directo. |
| 4 | `onpe_etl\validate_results.py` | Cuadre por acta (votos+pie vs votantes), cobertura por distrito vs padrón, % contabilizadas, orgs sin cruzar. Escribe `data/reporte_final.md`. |

### Flags útiles del extractor (debug / pruebas)

```cmd
:: sólo 3 mesas, para calibrar el mapeo sin esperar horas
onpe_etl\extract_actas.py --solo 005174 --solo 005175 --solo 005176

:: sólo un nivel
onpe_etl\extract_actas.py --niveles distrital

:: reanudar desde una mesa concreta
onpe_etl\extract_actas.py --desde 010000
```

---

## Base de datos

- **Por defecto:** SQLite `backend/votopaucarpata.db` (esquema ya existente).
- **PostgreSQL:** pon `ONPE_DB_URL=postgresql+psycopg2://user:pass@host/db`
  en `.env` (el sistema ya tiene `sql/` y `app/migrate_to_postgres.py`).

Tablas escritas (espejo de `app.importar_onpe_actas`, zona separada del
sistema; `records`/`acta_metadata` **nunca** se tocan):

| Tabla | Contenido | Idempotencia |
|-------|-----------|--------------|
| `onpe_actas` | cabecera por (numero_mesa, nivel): estado, electores, votantes, blancos/nulos/impugnados, imagen_ref, fuente | UNIQUE (mesa,nivel) + `hash_origen` |
| `onpe_votos` | (acta_id, organizacion, votos, candidato_id NULL hasta cruzar) | se reemplazan por acta |
| `tables.electores_habiles` | sólo con `--actualizar-electores` | misma semántica auditada del endpoint |

---

## Buenas prácticas implementadas

- **Ritmo:** 1 petición cada 1.5 s (+jitter) ≈ 0.7 req/s; timeout 30 s.
- **Reintentos:** backoff exponencial 2^n + jitter (4 intentos).
- **UA identificable** con finalidad declarada (datos públicos).
- **Checkpoint atómico** (escritura tmp + rename): jamás queda a medias.
- **Idempotencia total:** re-ejecutar cualquier paso no duplica nada.
- **Fail-fast con muestras:** si la respuesta no matchea el parser, se vuelca
  a `data/muestras/error_*.json` y el lote continúa; calibrar cuesta segundos.
- **No invención:** organizaciones sin cruce JNE quedan NULL y se listan;
  mesas del portal sin mesa local se reportan, no se crean.

## Vía ALTERNATIVA sin CAPTCHA (recomendada si existe dataset)

La ONPE publica los "resultados por mesa" en `datosabiertos.gob.pe` (sin
WAF). El sistema ya trae el importador oficial para ese formato:

```cmd
:: coloca los CSV/ZIP en onpe-scraper\data\onpe\erm2026\ y ejecuta:
cd backend
venv\Scripts\python.exe -m app.importar_onpe_actas --nivel todos --actualizar-electores
```

Mismo esquema destino, misma idempotencia por hash, sin interacción humana.
La imagen de cada acta, en cambio, sólo está en el portal (o solicitándola
oficialmente a la ONPE).

---

## Reporte esperado (Paso 4)

`data/reporte_final.md` incluye: mesas esperadas (4.193) vs cargadas con %,
actas por nivel y estado (% contabilizadas/observadas/anuladas), actas que
no cuadran (votos+pie ≠ votantes, tolerando OBSERVADAS), faltantes por
distrito, organizaciones sin resolver, errores del checkpoint y los comandos
para re-ejecutar cada paso.
