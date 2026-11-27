# PROYECTO.md — Contexto para sesiones futuras

> Última verificación: 2026-10-07. Todo lo escrito aquí fue leído del código o verificado ejecutándolo.
> Lo no confirmado está marcado **POR CONFIRMAR**.

## 1. Resumen

**VotoPaucarpata Engine**: sistema de cómputo rápido y transmisión de actas para las Elecciones Regionales y Municipales de Arequipa 2026, sobre el padrón real de la ONPE (109 distritos, 491 locales, 4.194 mesas).
Backend FastAPI: ingesta de actas (OCR opcional + captura manual), validación contra reglas ONPE (R0–R7), auditoría de intervención y analytics con mapa coroplético.
Frontend React (SPA) estilo "Sala de Cómputo" con identidad Fuerza Arequipeña, más la PWA móvil de campo de la segunda vuelta (`frontend/public/actas-sv.html`). El tablero de primera vuelta y su PWA de 4 columnas quedaron archivados (`frontend/src/ONPEPaucarpataDashboard.tsx`, `frontend/legacy/`): no se montan en la app.
Los resultados se calculan por nivel de cédula: distrital, provincial, consejero regional y regional (gobernación).

**Módulo de segunda vuelta (único vigente desde 2026-11-12).** El proceso
vigente es la segunda elección regional del **6-dic-2026**: sólo dos fórmulas
(Ahora Nación — Huisa / Fuerza Arequipeña — Zegarra), **una sola columna** en
el acta y mayoría simple de votos válidos. La cédula va **primero Huisa
(casilla 1) y después Zegarra (casilla 2)**. Vive en tablas propias `sv_*`, con
router `/api/sv`, reglas S0–S9 y dashboard dedicado. **La primera vuelta ya no
se monta**: su tablero quedó archivado y su PWA se movió a `frontend/legacy/`;
los datos históricos siguen en `records` / `acta_metadata` / `regional_candidates`.
Documento normativo: `docs/NORMAS_ONPE_SEGUNDA_VUELTA.md`. **El estado por
defecto es `DEMO`** (conteo simulado sobre el padrón real, marcado en la UI).

## 2. Stack

| Capa | Tecnología | Versión |
|---|---|---|
| Backend | Python / FastAPI | 3.12.14 / 0.115.6 |
| Servidor | uvicorn[standard] | 0.34.0 |
| ORM / validación | SQLAlchemy / Pydantic | 2.0.36 / 2.10.4 |
| BD principal | PostgreSQL (`computo_arequipa`, :5432) | 16 |
| BD fallback | SQLite (`backend/votopaucarpata.db`) | — |
| Otros backend | psycopg2-binary 2.9.10, bcrypt 4.2.1, openai 1.59.6, pytesseract + opencv (OCR), reportlab + qrcode (credenciales) | ver `backend/requirements.txt` |
| Frontend | React / Vite / TypeScript | 18.3.1 / 6.0.3 / 5.6.3 |
| UI | Tailwind CSS 4.3.3, Leaflet + react-leaflet 4.2.1, recharts 3.10.1, react-router-dom 6.28.0 | ver `frontend/package.json` |
| Gestores | pip (venv en `backend/venv`) / npm | Node 24.21, npm 11.19 |

## 3. Cómo ejecutarlo

Comandos verificados el 2026-10-07: venv/dependencias (pip), uvicorn (estado 0), npm/node (24.21/11.19), node_modules instalado y tests (ver detalle). Los seeds y la migración **no se ejecutaron** contra la BD activa (hacen upserts): su comando y módulos fueron leídos del README y confirmados en el árbol:

```bash
# Backend — SIEMPRE desde backend/ (usa app.* como paquete)
cd backend
venv/Scripts/python.exe -m pip install -r requirements.txt          # solo primera vez
venv/Scripts/python.exe -m app.seed_arequipa                        # catálogo territorial
venv/Scripts/python.exe -m app.load_jne_data                        # oferta electoral JNE (4 niveles)
venv/Scripts/python.exe -m app.seed_padron_real --dry-run           # padrón ONPE real: SOLO informa
venv/Scripts/python.exe -m app.seed_padron_real --reemplazar        # aplica: reemplaza mesas sintéticas (idempotente, no borra actas)

# Segunda vuelta regional (vista principal). Crea las tablas sv_* al arrancar.
venv/Scripts/python.exe -m app.seed_sv                              # proceso + 2 fórmulas (modo REAL, sin votos)
venv/Scripts/python.exe -m app.seed_sv --demo --reset               # + conteo simulado (3.267 actas) para operar

venv/Scripts/python.exe -m uvicorn app.main:app --port 8000         # API

# Migración SQLite → PostgreSQL (idempotente; --dry-run solo informa)
venv/Scripts/python.exe -m app.migrate_to_postgres --dry-run
venv/Scripts/python.exe -m app.migrate_to_postgres --truncate

# Importador de resultados oficiales ONPE (ERM 2026) → zona onpe_* separada.
# Requiere CSV/ZIP en onpe-scraper/data/onpe/erm2026/ (colocado a mano:
# dataset "resultados por mesa" de datosabiertos o muestras del portal).
# Niveles: regional|provincial|distrital|consejero|todos; --ubigeo 04XXXX.
venv/Scripts/python.exe -m app.importar_onpe_actas --dry-run
venv/Scripts/python.exe -m app.importar_onpe_actas --nivel todos
# Flags: --actualizar-electores (aplica EH reales vía la semántica de
# /api/digitador/mesas/padron, con auditoría) · --archivo <nombre.csv>

# Tests — unittest directo, NO hay pytest instalado. Verificado: cada archivo pasa
# individualmente (~1-2 s); la suite completa con `discover` tiene 2 colisiones (ver §10)
venv/Scripts/python.exe tests/test_resumen_status.py                # ejecuta cada archivo directamente
venv/Scripts/python.exe -m unittest discover -s tests -v            # 62 tests; hoy reporta 2 errores de colisión
venv/Scripts/python.exe -m unittest tests.test_sv_validator -v      # 13 pruebas del acta de 2.ª vuelta (S0–S9)
venv/Scripts/python.exe -m unittest tests.test_sv_api -v            # 15 pruebas de /api/sv (cédula, foto, guardas)
venv/Scripts/python.exe -m unittest tests.test_sv_personeros -v     # 13 pruebas: alta con DNI, mesas sin personero, cobertura
venv/Scripts/python.exe -m unittest tests.test_sv_cobertura_pdf -v  # 18 pruebas: hoja del distrito y consolidado provincial

# Frontend (puerto 3000, escucha 0.0.0.0; proxy /api y /storage → 127.0.0.1:8000)
cd frontend
npm install
npm run dev

# Arranque de un clic (modo red): doble clic en iniciar_sistema.bat (raíz)
```

- Config: `backend/.env` (ver `backend/.env.example`). **A fecha de verificación el `.env` activo apunta a SQLite** (`sqlite:///./votopaucarpata.db`), no a PostgreSQL.
- Login demo: `admin@computoarequipa.gob.pe` / `Demo.Voto2026!` (SUPER_ADMIN; lo siembra `app/services/seed_auth.py` al arrancar). Solo válido en local: para un entorno real, fijar `SEED_DEMO_CLAVE` antes del primer arranque.
- Verificación de arquitectura: `python -m tools.validate_schema` (verificar en cada entorno) **POR CONFIRMAR**.

## 4. Estructura de carpetas (2 niveles)

```
votacion/
├── backend/                # API FastAPI (app) + herramientas
│   ├── app/core/           # config.py (.env), database.py, models.py (ORM), schemas.py (Pydantic), auth.py
│   ├── app/routers/        # 13 routers: actas, analytics, auth, campo, credenciales, digitador_global, elector, imagenes, ingesta, museo_ia, plantilla, realtime, v1
│   ├── app/services/       # lógica: processor (cierre acta), acta_validator, auditoria_actas, consejeros, credenciales, image_processing, vision (OCR), storage
│   ├── app/                # seeds raíz: seed_arequipa, load_jne_data, seed_padron_real, migrate_to_postgres
│   ├── tests/              # 13 archivos unittest (sin pytest) + sql/ de apoyo
│   ├── tools/              # ordenar_cedula, generar_geo_arequipa, importar_candidatos, validate_schema
│   ├── storage/            # fotos de actas y candidatos (montado en /storage)
│   ├── sql/ y .env*        # DDL de apoyo y configuración
├── frontend/               # SPA React+Vite+Tailwind
│   ├── src/components/     # paneles y modales (GestionActas, UsuariosPanel, PersonerosPanel, ui.tsx…)
│   ├── src/components/actas/  # flujo de digitación: ActaTable, SideBySideDigitization, ActaValidationView, ActaHistoryPanel, ActaSummaryPanel
│   ├── src/lib/            # validacionCuadre.ts
│   ├── src/                # api.ts (cliente HTTP + sesión), types.ts, LoginGate; el resto es 1.ª vuelta archivada
│   ├── src/sv/             # SPA de la 2.ª vuelta: SegundaVueltaApp, ActasPanel, ActaForm, SalaComputo, PersonerosPanel (CoberturaDistrito + MapaCobertura + MesasDistrito + FichaPersonero), MapaGanadores, NormasPanel, texto.ts
│   ├── public/             # actas-sv.html (PWA de campo 2.ª vuelta), data/ (GeoJSON)
│   ├── legacy/             # actas-movil-primera-vuelta.html (archivado, no se sirve)
├── onpe-scraper/           # crawler del padrón de locales/mesas (Excel ONPE → JSON/SQL)
├── jne-scraper/            # crawler de candidatos y organizaciones (API JNE)
├── docs/                   # REGLAS_DE_NEGOCIO.md, ARQUITECTURA_AREQUIPA.md, schemas/ (contratos JSON)
├── sql/                    # onpe_locales_mesas_schema.sql
├── js/                     # electoral_logic.js (lógica electoral estática ligera)
├── iniciar_sistema.bat / start_backend.bat / start_frontend.bat   # arranque en Windows
├── registro_acta.html      # formulario raíz estático
└── PROYECTO.md             # este archivo
```

## 5. Modelo de datos

Fuentes: `backend/app/core/models.py` (ORM del prototipo), espejado en esquema PostgreSQL vía scripts `sql/` y migraciones. Claves marcadas con `UK` = unique.

```mermaid
erDiagram
    usuarios ||--o{ usuario_alcance : "alcance territorial (ubigeos)"
    usuarios ||--o{ sesiones : "tokens"
    usuarios ||--o{ asignacion_personeros : "asignado/por"
    asignacion_personeros ||--o{ checkins_personero : "check-in GPS"
    venues ||--o{ tables : "local de votación"
    tables ||--o{ records : "votos por candidato"
    tables ||--o| acta_metadata : "pie y totales del acta"
    tables ||--o{ acta_auditoria_global : "intervenciones"
    tables ||--o{ acta_rechazos : "rechazos R0-R2"
    onpe_actas ||--o{ onpe_votos : "votos por organización"
    tables ||--o{ onpe_validaciones : "validaciones ONPE (append-only)"

    usuarios {
        int id PK
        string email UK
        string dni UK
        string password_hash
        string rol "SUPER_ADMIN|DIGITADOR_GLOBAL|COORD_PROVINCIAL|RESPONSABLE_DISTRITAL|COORD_LOCAL|DELEGADO_MESA|PERSONERO"
        bool activo
        string foto_dni_url "anverso del DNI (evidencia del alta de personero)"
        string foto_dni_reverso_url
        datetime dni_foto_registrada_at
    }
    usuario_alcance {
        int usuario_id PK, FK
        string ubigeo PK "INEI 6 dígitos"
    }
    sesiones {
        int id PK
        int usuario_id FK
        string token_hash UK "SHA-256 del token opaco"
        datetime expira_at
        bool revocada
    }
    venues {
        int id PK
        string name
        string sector
        float latitude
        float longitude
        string ubigeo "INEI del distrito (default 040112 Paucarpata)"
        int coordinador_id FK "coordinador del colegio (usuarios); NULL = sin coordinador propio"
    }
    tables {
        int id PK
        int venue_id FK
        string numero_mesa UK "número ONPE"
        int electores_habiles "tope regla R2; seed usa 250"
        bool processed
        bool requires_review
        string status
        text observacion "descuadre R1 al cierre"
    }
    records {
        int id PK
        int table_id FK
        string candidate_type "district|provincial|consejero|regional"
        int candidate_id "ID polimórfico según candidate_type"
        int votes
        bool verified
    }
    acta_metadata {
        int id PK
        int table_id FK
        int total_votantes "cabecera: cifra contra la que cuadra CADA columna"
        int total_electores
        int blancos_distrital
        int nulos_distrital
        int impugnados_distrital
        int blancos_provincial
        int blancos_consejero
        int blancos_regional "ídem nulos/impugnados por columna"
        int votos_blancos "DERIVADO: lo reconstruye sincronizar_consolidado_pie"
        float image_peso_original_kb
    }
    district_candidates {
        int id PK
        string name
        string party
        string ubigeo "ámbito distrital"
        string color
        int sort_order "posición física en la cédula (1-based)"
    }
    provincial_candidates {
        int id PK
        string ubigeo "provincial"
        int sort_order
    }
    consejero_candidates {
        int id PK
        string ubigeo "provincial (040X00): el consejero se elige por provincia"
        int sort_order
    }
    regional_candidates {
        int id PK
        string ubigeo "regional (040000)"
        int sort_order
    }
    asignacion_personeros {
        int id PK
        int usuario_id FK
        int mesa_id FK
        string tipo "TITULAR|SUPLENTE"
        string estado "ASIGNADO|CONFIRMADO|PRESENTE|RETIRADO|INHABILITADO"
    }
    checkins_personero {
        int id PK
        int asignacion_id FK
        float latitud
        float longitud
        bool dentro_de_radio "Haversine validado en API"
    }
    acta_auditoria_global {
        int id PK
        int acta_id FK "= tables.id"
        string accion "CREAR|MODIFICAR"
        int usuario_id FK
        string usuario_email
        text valores_anteriores "JSON diff"
        text valores_nuevos "JSON diff"
    }
    acta_rechazos {
        int id PK
        string numero_mesa
        string tipo_eleccion
        string regla "R0|R1|R2…"
    }
    onpe_actas {
        int id PK
        string numero_mesa
        string nivel "regional|provincial|distrital|consejero"
        string estado_onpe "CONTABILIZADA|OBSERVADA|ANULADA|ENVIADA_A_JEE"
        int electores_habiles "real ONPE: solo se reporta"
        int total_votantes
        int blancos
        int nulos
        int impugnados
        string imagen_ref "URL/ruta; NO satisface R5"
        string fuente
        string hash_origen "SHA-1 del renglón"
    }
    onpe_votos {
        int id PK
        int acta_id FK
        string organizacion "texto ONPE tal cual"
        int candidato_id "nullable: cruce no resuelto no se adivina"
        int votos
    }
    onpe_validaciones {
        int id PK
        int acta_id FK "= tables.id; append-only"
        string nivel
        string resultado "COINCIDE|DIFIERE|ONPE_NO_DISPONIBLE|ONPE_OBSERVADA|LOCAL_INCOMPLETA"
        text diff_json
        string usuario_email
    }
```

Zona ONPE (`onpe_actas`/`onpe_votos`/`onpe_validaciones`): espejo SEPARADO de
los resultados oficiales publicados por la ONPE; nunca toca `records` ni
`acta_metadata` (la comparación es solo lectura; DDL espejo PG en
`sql/onpe_resultados_schema.sql`). UK: `onpe_actas(numero_mesa, nivel)`.

### 5.1 Zona de segunda vuelta (`sv_*`) — `backend/app/core/models_sv.py`

Zona propia para el balotaje, separada de `records`/`acta_metadata` porque el
acta tiene **una sola columna** y **dos organizaciones**. El padrón se
comparte: `sv_actas.mesa_id → tables.id` (UK por proceso).

| Tabla | Rol | Campos clave |
|---|---|---|
| `sv_procesos` | Proceso electoral (código, vuelta, fecha, estado, **modo REAL/DEMO**) | `codigo` UK, `ambito_ubigeo` 040000, `norma_ref` |
| `sv_candidatos` | Fórmula (gobernador + vice) y su organización | `orden_cedula` (orden de la cédula = votación de 1.ª vuelta), `pct_primera_vuelta` |
| `sv_actas` | Cabecera del acta por mesa | `electores_habiles`, `total_votantes`, `blancos`, `nulos`, `impugnados`, `estado`, `diferencia` |
| `sv_votos` | Votos por organización (1 fila por candidato×acta) | UK `(acta_id, candidato_id)` |
| `sv_auditoria` | Rectificaciones (append-only) | `accion`, `motivo`, diff JSON antes/después |

Estados del acta: `PENDIENTE`, `DIGITADA`, `CONTABILIZADA`, `OBSERVADA`,
`ENVIADA_JEE`, `ANULADA`. **Sólo `CONTABILIZADA` suma al cómputo**
(`ESTADOS_QUE_SUMAN` en `models_sv.py`); el resto cuenta para el avance.

**Qué entidad representa cada concepto del dominio:**

| Concepto | Entidad (tabla) |
|---|---|
| Elección / proceso | **No hay tabla `eleccion`**; el proceso es único y estático (ERMA 2026). El "tipo de elección" vive en `records.candidate_type` + las 4 tablas de candidatos, y en el parámetro `scope` de analytics (`distrital|provincial|consejero|regional`) |
| Tipo de elección (nivel de cédula) | `records.candidate_type`: `district`, `provincial`, `consejero`, `regional` |
| Ubigeo (dep/prov/dist) | Columnas `ubigeo` (String 6 INEI) en `venues`, `usuario_alcance` y las 4 tablas de candidatos; catálogo territorial lo siembra `app/seed_arequipa.py`. *El ORM no tiene tabla `ubigeos`* — **POR CONFIRMAR** si existe tabla catálogo en el esquema PostgreSQL |
| Local de votación | `venues` |
| Mesa | `tables` (número único ONPE) |
| Acta | `tables` (cabecera/estado) + `acta_metadata` (pie por columna) + `records` (votos) |
| Organización política | **No hay tabla `organizacion`**: `party` es texto en las tablas de candidatos — **POR CONFIRMAR** si existe en el esquema PG de JNE |
| Candidato | `district_candidates`, `provincial_candidates`, `consejero_candidates`, `regional_candidates` (mismo patrón: name/party/ubigeo/color/sort_order) |
| Votos por acta | `records` (una fila por candidato×mesa) |
| Resultados agregados | **No se persisten**: se calculan on-the-fly en `analytics.py` y `v1.py` (SUM sobre `records` + `acta_metadata`) |

## 6. Flujos principales

### Registro de acta (dígito manual u OCR)

```mermaid
sequenceDiagram
    participant U as Usuario (Delegado/Personero/Digitador)
    participant F as Frontend (SPA / PWA)
    participant A as API actas/v1
    participant P as services.processor
    participant DB as PostgreSQL/SQLite

    U->>F: digitiza votos + pie + foto del acta
    F->>A: POST /api/actas (o /api/v1/actas/registrar, /api/actas/movil)
    A->>A: Reglas ONPE R0-R7
    Note over A: R0 acta vacía bloquea (409)<br/>R1 cuadre por columna vs votantes (aviso/observación)<br/>R2 votantes <= electores_habiles bloquea<br/>R6 concentración >90% pide doble confirmación
    A->>P: validar_cierre_acta + sincronizar_consolidado_pie
    P->>DB: upsert Table, Records, ActaMetadata
    A->>DB: INSERT acta_rechazos (si rechaza) / acta_auditoria_global (si Digitador Global)
    A-->>F: 201 + estado de mesa (o 409 con regla)
    F-->>U: ficha de acta con checklist ONPE
```

### Cálculo y consulta de resultados

```mermaid
sequenceDiagram
    participant F as Frontend (Sala de Cómputo)
    participant AN as /api/analytics
    participant DB as BD

    F->>AN: GET /summary?scope=distrital|provincial|consejero|regional
    AN->>DB: SUM(records.votes) por candidato + pies de acta_metadata (solo mesas procesadas)
    AN-->>F: totales, ranking, % avance, Top N
    F->>AN: GET /map | /choropleth | /cobertura
    AN->>DB: agregación por ubigeo (ganador distrital, cobertura v_cobertura_locales)
    AN-->>F: GeoJSON/KPIs para el mapa coroplético
    Note over F: GET /api/realtime/estado o /ws/dashboard para push en vivo
```

### Validación (reglas activas en código)

- **R0** acta vacía (todo en ceros) → bloquea. **R1** suma de columna ≠ `total_votantes` → no rechaza: registra observación y envía a revisión. **R2** votantes > electores hábiles → bloquea. **R5** acta sin foto → PUT rechaza. **R6** concentración atípica (>90% a un candidato) → doble confirmación. **R7** cabecera 0 con votos colgados → bloqueo/coherencia. Fuente: `app/routers/actas.py`, `app/services/acta_validator.py`, `docs/REGLAS_DE_NEGOCIO.md`.

## 7. API / rutas y vistas

Backend FastAPI en `:8000` (prefijos reales leídos de los routers):

| Router | Prefijo | Endpoints clave |
|---|---|---|
| auth | `/api/auth` | login, me, logout, refresh, sesion, usuarios (CRUD; PATCH corrige nombres/apellidos/teléfono/activo/alcance y DELETE borra la cuenta —nunca la propia, nunca el último SUPER_ADMIN activo, y 409 si es un personero con check-ins—), accesos |
| actas | `/api/actas` | POST raíz (registro), /process, /ocr, /validar, /movil, GET /review, /{id}, /{id}/auditoria, PUT /{id}, GET /plantilla |
| digitador_global | `/api/digitador` | POST/PATCH /actas, POST /mesas/padron (electores hábiles + reset acta), GET /auditoria |
| analytics | `/api/analytics` | /summary, /map, /choropleth, /cobertura |
| realtime | `/api/realtime` | /estado, /recalcular + WS `/ws/dashboard` |
| v1 | `/api/v1` | actas/registrar, actas/foto, ocr-preview, resumen-status, resultados/resumen, ubigeo/*, mesas |
| campo | `/api/v1` | campo/asignar(-lote), desasignar, mesas-local, checkin, mi-estado, personeros, actas/checklist |
| credenciales | `/api/v1/personeros` | credencial por usuario/distrito (PDF), verificar-qr |
| elector | `/api/v1/elector` | /buscar (padrón) |
| ingesta | `/api/ingesta` | POST /jornada (carga masiva), GET /estado |
| imagenes | `/api/imagenes` | /estandarizar, /procesar-lote |
| museo_ia | `/api/museo-ia` | POST/GET /prompt |
| onpe | `/api/onpe` | GET /actas/{mesa}/comparar?nivel=, POST /actas/{mesa}/validar, GET /estado, GET /resultados?mesas=, GET /actas (lista paginada: mesa/ubigeo/nivel/estado/validación/con_imagen), GET /actas/{mesa}/detalle?nivel= (ficha del acta oficial: pie, votos por organización, imagen, validaciones) || salud | `/api/health` | GET |
| **sv** (segunda vuelta) | `/api/sv` | GET /proceso, /resumen?provincia=, /provincias, /distritos, /mapa, /cobertura, /actas (paginada), /actas/{mesa} (ficha del padrón si aún no hay acta), /normas, /export/actas.csv · POST /actas/validar (dry-run, público) y /actas (sesión; rectificar exige SUPER_ADMIN/DIGITADOR_GLOBAL + motivo) · POST /actas/{mesa}/foto (multipart, sesión: sube y estandariza la foto del acta) · **personeros**: GET /personeros (cobertura con `resumen`, `por_provincia` y `por_distrito`), GET /personeros/mesas?ubigeo=&solo_faltan=&q= (**agrupado por local y paginado por local**: cada local trae `mesas`/`cubiertas`/`faltan` del padrón, su **`coordinador` del colegio** y en `items` las mesas con número, electores, `cubierta` y quién la cubre; ubigeo de 6 = distrito, de 4 = provincia, vacío = región), GET /personeros/registro (fichas con foto del DNI, filtradas por alcance, con el **`coordinador_local` heredado del colegio**), **GET /locales/coordinadores?ubigeo=&venue_id=** (quién puede quedar a cargo de un colegio: cuentas activas de coordinación cuyo alcance cubre el distrito y, con `venue_id`, **todos los personeros activos del distrito**, tengan o no mesas en ese local; la respuesta trae su `local`) y **PATCH /locales/{venue_id}/coordinador** (`usuario_id` o `null`; el coordinador **es del local, no del personero**, y lo heredan todas las mesas de esa IE; 422 si la cuenta no tiene rol de coordinación ni es PERSONERO, está desactivada o no alcanza el distrito, 403 fuera del alcance de quien asigna), POST /personeros (alta con rol PERSONERO; **no crea correo ni clave**: el personero es un registro, no una cuenta), **PATCH /personeros/{id}** (corrige nombres, apellidos, teléfono, `activo` y el **destino**: `ubigeo` + `venue_id` + `mesas`; con `ubigeo` el personero **se muda de distrito** y su alcance lo sigue —un colegio de otro distrito lo dejaría invisible para el coordinador que lo movió—; `mesas` ausente = no tocar el destino, `[]` = sin mesas; 422 si el local no es del distrito elegido, 403 si el distrito cae fuera del alcance de quien edita) y **DELETE /personeros/{id}** (borra cuenta y asignaciones; **409 si hay check-ins**, porque son la prueba de que estuvo en la mesa) y POST /personeros/{id}/dni?cara=anverso\|reverso (multipart; imagen estandarizada a 1200 px/300 KB en `storage/personeros_dni/`) · GET /personeros/consulta-dni?dni= (**sólo identidad**: nombres y apellidos desde un servicio gratuito; siempre 200 con `disponible` + `motivo`. El domicilio no se pide porque ningún proveedor de DNI lo entrega. Lo usan el alta de personeros **y el alta de usuarios**, que completa nombres y apellidos con el DNI y avisa si ese DNI ya tiene cuenta) · PDF de cobertura por distrito (una línea por colegio, con los **números de mesa** que faltan y la fila de totales) y por provincia (una fila por distrito)

Frontend (SPA única sin react-router en rutas — navegación interna por estado):

| Vista / componente | Rol |
|---|---|
| `LoginGate` | login + sesión en localStorage (`sesion_computo`, compartida con la PWA) |
| `ONPEPaucarpataDashboard` / `Dashboard` / `MapView` | sala de cómputo, KPIs, mapa coroplético |
| `GestionActas` (+ `components/actas/*`) | gestión y digitación lado a lado de actas, validación, historial |
| `SalaOnpeOficial` (#/oficial) | resultados oficiales agregados ONPE (solo lectura) |
| `ActasOnpeOficial` (#/actas-onpe) | **actas oficiales ONPE por mesa**: lista filtrable (provincia/distrito/nivel/estado/validación/mesa) + ficha con pie, votos por organización en orden de cédula, imagen escaneada y botón «Validar ONPE» |
| `ActaUploader` / `ActaIngresoForm` / `FormularioActaElectoral` | carga con OCR y formulario de votos |
| `UsuariosPanel`, `PersonerosPanel`, `MiPanel`, `CoberturaPanel`, `Credenciales` | administración RBAC, campo, cobertura, fotochecks |
| `sv/PersonerosPanel` (#personeros) | **dos pestañas**: *Cobertura* y *Equipo* (antes una sola página de 3 142 px). Cabecera con franja de cuatro cifras (`<dl>`: con mesas, cubiertas, faltan, presencias) y barra de avance; avisos (confirmación del alta, foto que no subió, error) arriba de las dos pestañas. *Cobertura*: **mapa + lista de prioridad** (`CoberturaDistrito` + `MapaCobertura`), coroplético Leaflet sobre las capas INEI con conmutador «Faltan / Cobertura», tres filtros que mueven mapa y lista a la vez (provincia, estado —todos / sin nadie / con faltantes / completos, con conteo— y búsqueda de distrito sin tildes), atenuación del resto (`resaltados`), encuadre del distrito elegido, **tarjeta de cobertura del ámbito** (cifra grande `cubiertas de mesas`, % y barra, con color por cobertura y leyenda «en el ámbito filtrado / en todo tu ámbito») y panel «Dónde falta gente» ordenado por mesas sin personero; **al elegir un distrito el panel baja a la mesa** (`MesasDistrito`: locales agrupados —cabecera pegajosa con `faltan/total` del padrón y la línea del **coordinador del colegio** («Coord. del local: nombre · teléfono», con «Asignar/Cambiar» en línea para quien coordina: un `select` de candidatos del distrito y de los personeros del propio local, y Guardar)—, número de mesa, electores, quién la cubre, búsqueda por mesa/local y «Copiar lista»; abre con **todas las mesas** —con quién cubre cada una— y un conmutador «Todas / Sin personero» con las cifras del distrito, porque un distrito ya copado dejaba la lista vacía). Los PDF se piden **donde se está mirando**: «PDF» en la cabecera del distrito abierto (hoja completa, cubiertas y sin cubrir) y «PDF de {provincia}» junto al filtro, sólo si el alcance cubre la provincia entera. *Equipo*: lista densa de tres líneas (nombre/DNI/chips, distrito·local·teléfono, mesas) con miniaturas del DNI de 58×40 para subir o ver, orden por mesas / nombre / distrito y cifras de mesas/presencias a la derecha; **al tocar una fila se abre `FichaPersonero`** (cajón de 440 px: contacto, territorio con las mesas numeradas, presencias/asignaciones, las dos caras del DNI para ver o reemplazar, «Copiar datos» y «Ver DNI completo»), que se refresca sola al subir una foto. **Alta en cajón lateral de dos pasos** (identidad → destino y DNI), con Escape para cerrar, validación del paso 1 antes de continuar y **aviso de DNI ya registrado** con acceso directo a la ficha existente. En el paso 1 **el DNI va primero** y con los 8 dígitos se consulta RENIEC (servicio gratuito, 350 ms de espera) para **traer nombres y apellidos**; el nombre queda editable. **No se generan credenciales**: el personero es un registro del equipo, no una cuenta que inicia sesión (`usuarios.email` y `password_hash` admiten NULL para ese rol, y al arrancar se limpian las que el alta antigua ya había escrito en las fichas existentes); si alguna vez necesita acceso, se le crea una cuenta aparte desde Usuarios. No hay campo de dirección: **ningún proveedor de DNI entrega el domicilio** (es dato protegido por la Ley 29733, no dato público; `api.apis.net.pe/v1/dni` responde `direccion: ""`), así que no se pide ni se guarda. La **foto del DNI no se puede traer de ningún servicio**: RENIEC no publica las imágenes de la tarjeta, así que anverso y reverso se toman con la cámara en el campo o se suben después desde la ficha |
| `public/actas-sv.html` | PWA móvil de campo del balotaje: dos casillas, cuadre en vivo, foto del acta y cola offline |
| `legacy/actas-movil-primera-vuelta.html` | PWA de la 1.ª vuelta (4 columnas), archivada y fuera de `public/` |

## 8. Convenciones

- **Idioma/nombres**: español en dominio y UI (`usuario`, `mesa`, `acta`, `contrasena`, `numero_mesa`); inglés residual en el ORM prototipo (`Venue`, `Table`, `Record`, `name`, `votes`).
- **`sort_order`** = posición física en la cédula (1-based, sorteo ONPE 10-jun-2026), no orden alfabético.
- **Cédula del balotaje**: casilla 1 = Ahora Nación (Huisa), casilla 2 = Fuerza Arequipeña (Zegarra). El orden vive en `orden_cedula` y manda en toda la app: filas del formulario de acta, columnas de la lista de actas, ficha del acta, PWA y portada. Las pantallas de resultados (duelo y modo pantalla) también fijan esa posición; quién lidera se marca con la insignia y se resuelve por votos, nunca por el índice del arreglo.
- **El acta va con el símbolo del partido, no con la cara**: en el formulario de digitación, la ficha y la tabla de actas se usa `SimboloPartido` (`symbol`). La sala de cómputo y la portada muestran **solo el símbolo** (sin retrato); `FotoCandidato` queda para el modo pantalla, donde el aro del porcentaje es el dato.
- **Topónimos sin tildes al comparar**: las capas INEI de `public/data/geo/` traen `CAMANA`, `LA UNION`; la base trae `Camaná`, `La Unión`. Toda comparación de nombres pasa por `sv/texto.ts` (`normalizar`), o el filtro falla en silencio (el mapa atenúa todo y no encuadra).
- **Ubigeos** siempre código INEI de 6 dígitos (el padrón ONPE viene en RENIEC; el importador resuelve por nombre).
- **Pie de acta por columna** (norma ONPE): blancos/nulos/impugnados por cada nivel (`*_distrital/_provincial/_consejero/_regional`); los consolidados `votos_blancos/nulos/impugnados` son DERIVADOS (los recalcula `sincronizar_consolidado_pie`; nunca asignarlos directo).
- **Cuadre** contra `total_votantes` (cabecera del acta física), no contra electores hábiles.
- **Auth**: token opaco, el backend guarda solo SHA-256; roles en `ROLES_SISTEMA`; alcance territorial en `usuario_alcance` (roles globales `SUPER_ADMIN`/`DIGITADOR_GLOBAL` ignoran filtro ubigeo via `es_rol_global()`).
- **Auditoría**: `acta_auditoria_global` es append-only (solo INSERT, con diff JSON antes/después).
- **Errores**: HTTP 409 con la regla violada (R0/R2/R5…), 401/403 para permisos; respuestas Pydantic versionadas (`V1*` en schemas).
- **Tests**: unittest por archivo (`python tests/test_X.py`), sin pytest; BD SQLite temporal por test.
- **Estilo frontend**: componentes funcionales + hooks, Tailwind, kit compartido en `components/ui.tsx` (`Boton`, `Alerta` con `tono`, `Card`), cliente API central en `src/api.ts`.
- **Color en el duelo y la pantalla**: el color de cada fórmula (`sv_candidatos.color`) es dato, no decoración: filete, halo, anillo del retrato, cifra y barra de reparto. La jerarquía la da el tamaño y el contraste, no el color.
- **CSS global en capas**: las reglas de `src/index.css` que tocan tipografía van dentro de `@layer base`. Sin capa ganan a las utilidades de Tailwind (lo no-capado tiene prioridad sobre cualquier `@layer`) y rompen `truncate`, porque `text-wrap` es el shorthand de `white-space`.

## 9. Puntos de extensión (importador de datos externos)

1. **Ingesta masiva de actas/datos**: `POST /api/ingesta/jornada` + contrato `docs/schemas/ingesta-jornada-v1.schema.json` (validado por `tools/validate_schema.py`). Un importador externo debería emitir ese JSON o llamar al endpoint; no tocar el flujo de registro individual.
2. **Padrón (locales/mesas)**: patrón a seguir es `app/seed_padron_real.py` + `onpe-scraper/` (Excel ONPE → resolver RENIEC→INEI → upsert idempotente). Cualquier nuevo importador de padrones debe ser idempotente y no borrar actas.
3. **Oferta electoral (candidatos/partidos)**: `app/load_jne_data.py` + `jne-scraper/` + `tools/importar_candidatos.py` (respeta `sort_order` del sorteo). Añadir niveles = añadir pestaña/campo `cargo` al expediente JNE.
4. **Nuevos endpoints**: crear `app/routers/<modulo>.py` con `APIRouter(prefix="/api/...")`, registrar en `main.py` **antes de** routers con rutas paramétricas que puedan capturar el literal (como ya hace `plantilla` antes de `actas`), esquemas en `core/schemas.py`.
5. **Reglas de negocio**: añadir reglas en `services/acta_validator.py` / `routers/actas.py` sin romper R0/R2 (bloqueantes); registrar rechazos en `acta_rechazos`.
6. **Resultados oficiales ONPE**: `app/importar_onpe_actas.py` (CSV/ZIP en
   `onpe-scraper/data/onpe/erm2026/`) escribe SOLO la zona `onpe_actas`/
   `onpe_votos`; `app/onpe_keys.py` concentra llaves y mapeo de niveles. La
   comparación vive en `routers/onpe.py` (solo lectura; registros append-only
   en `onpe_validaciones`). Para ampliar niveles/campos: tocar `onpe_keys.py`
   + `RESERVADAS` del importador, no el router.

## 10. Riesgos y deuda técnica

- **Tests sin aislamiento total**: cada `tests/test_X.py` fija su propia `DATABASE_URL` SQLite, pero `app.core.config` lee la URL al importar; al correr la suite con `unittest discover` (62 tests) todos comparten el engine del primer módulo importado y los fixtures de `test_elector_buscar` y `test_resumen_status` colisionan con `numero_mesa` ya insertados (2 errores de `setUpClass`). Individualmente cada archivo pasa. Fix futuro: números de mesa únicos por archivo o recarga del engine por módulo.
- **`npm run build` sí compila hoy** (verificado 2026-11-13: 1941 módulos, `dist/` en 6 s). El `tsconfig.json` incluye sólo lo que cuelga de `main.tsx`, así que el tablero archivado de la 1.ª vuelta no entra al build; los 64 errores TS de la nota anterior eran de esos archivos.
- **Doble fuente de verdad BD**: el ORM (`models.py`) espeja "a mano" el esquema PostgreSQL; no hay Alembic. `create_all` no añade columnas a tablas existentes, así que cada columna nueva necesita un `ALTER TABLE` idempotente en `app/core/migraciones.py` (lo ejecuta `main.py` al arrancar; ya cubre `foto_dni_url`, `foto_dni_reverso_url`, `dni_foto_registrada_at`, `venues.coordinador_id` —el coordinador del colegio, sin FK en SQLite: la integridad la cuida la aplicación—, la nulabilidad de `usuarios.email`/`password_hash` y la limpieza de las credenciales que el alta antigua dejó escritas en las fichas de personero).
- **Duplicados en :8000**: se han visto dos procesos uvicorn duplicados (Python de QGIS y `uv`); verificar el proceso antes de depurar la API.
- **Puerto 3000 compartido**: otra app del usuario (ProfePro, Next.js) usa 3000 en `D:\mine\simulacro-examenes` — coordinar antes de levantar el frontend de este proyecto.
- **`electores_habiles` = 250** por defecto (tope R2), no cifra real por mesa: afecta validación R2 y % de participación; se corrige por mesa vía `/api/digitador/mesas/padron`.
- **Tabla de usuarios PG ↔ ORM**: paridad parcial (ROLES y jerarquía definidos en migraciones SQL que el ORM no modela completo). **POR CONFIRMAR** alcance exacto.
- **OCR**: rutas GPT-4o-mini/Gemini dependen de API keys en `.env`; sin key, fallback Tesseract requiere binario instalado en el host (portátil actual: **POR CONFIRMAR**).
- **`votos_blancos/nulos/impugnados`** consolidados son derivados: escribirlos directo puede divergir del pie por columna.
- **`consejero`** existe en backend (`services/consejeros.py`, `candidate_type="consejero"`) pero el `Summary` del frontend no lo refleja completamente (types.ts desalineado con `/api/analytics/summary`).
- **Sesión en localStorage** (`sesion_computo`) compartida dashboard/PWA: cómoda para campo, pero vulnerable a XSS comparado con httpOnly cookie.
- **Filtros del mapa de cobertura y tildes**: comparar `provincia` (con tilde, de la BD) contra `pvn`/`n` de las capas INEI (sin tilde) hacía que el filtro no encontrara la provincia: el mapa quedaba atenuado al 12 % y sin encuadrar, sin ningún error en consola. Resuelto con `sv/texto.ts`; si se añaden capas nuevas, usar siempre ese `normalizar`.
- **Lista de prioridad limitada a 30 filas**: el panel «Dónde falta gente» muestra el top 30 por `faltan`; para el resto está el mapa y los filtros. Si se necesita el listado completo, paginar en vez de subir el corte.
- **Dos clases de test en un archivo que siembran el mismo ubigeo**: `test_sv_personeros` busca su local con `Venue.ubigeo == "040112" .first()`, así que una segunda clase que cree otro local en 040112 le cambia el `venue_id` y su alta falla con 422. La clase nueva usa un ubigeo propio (040105). Mismo patrón a vigilar en cualquier test que resuelva fixtures «por el primero que aparezca».
- **Varios módulos de test comparten el engine**: el `DATABASE_URL` de cada archivo sólo vale para el primero que se importa, así que al correr `unittest` con dos archivos los datos se mezclan. `test_sv_cobertura_pdf` cuenta colegios por ubigeo y fallaba (3 ≠ 2) cuando `test_sv_personeros` ya había sembrado un local en su distrito; ahora usa un ubigeo libre (040106) y lo deja anotado en el encabezado. Regla: **un ubigeo por módulo**.

---

## POR CONFIRMAR (pendiente de aclarar con el usuario)

1. **BD objetivo real**: el `.env` activo apunta a **SQLite**, no a PostgreSQL. ¿El esquema PG 16 (`computo_arequipa`) es el destino productivo y este `.env` es temporal?
2. **Esquema PostgreSQL completo**: tablas `eleccion`, `organizacion_politica`, catálogo `ubigeos`, vistas como `v_cobertura_locales` y jerarquía de roles viven en scripts `sql/`/migraciones que el ORM no modela completo. ¿Se puede auditar la paridad (y falta de Alembic) como tarea aparte?
3. **OCR**: ¿hay API keys (OpenAI/Gemini) activas en el entorno real de jornada, o la operación de día D será manual/Tesseract?
4. **`python -m tools.validate_schema`**: leído en el árbol pero no ejecutado; falta confirmar su uso exacto.
5. **Rol de `js/electoral_logic.js`** y `registro_acta.html` (raíz): ¿son legado del prototipo o se siguen manteniendo en paralelo a la PWA?
6. **Multi-elección**: ¿el sistema debe soportar futuros procesos (otras elecciones) o queda fijado a ERMA 2026? (hoy el "proceso" es estático y sin tabla).
