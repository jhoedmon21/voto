# votacion

Sistema de cómputo rápido y transmisión de actas para las **Elecciones Regionales y Municipales de Arequipa 2026**, sobre el padrón real de la ONPE.

El sistema está dedicado hoy a la **segunda vuelta regional del 6 de diciembre de
2026** (gobernador y vicegobernador: sólo dos fórmulas). La primera vuelta del
4 de octubre quedó **archivada**: su código no se monta en la aplicación y sus
datos viven en las tablas históricas `records` / `acta_metadata`.

Identidad visual **Fuerza Arequipeña** (rojo `#E02020` · blanco · negro, según el Estatuto del partido, art. 3) y **Sala de Cómputo** oscura con mapa de ganadores por distrito.

## Segunda vuelta regional 2026

| | |
|---|---|
| Proceso | Segunda elección regional — Arequipa (`ERM2026-SV-AREQUIPA`) |
| Jornada | domingo 6 de diciembre de 2026 |
| Fórmulas | Ahora Nación — AN (Huisa) · Fuerza Arequipeña (Zegarra) |
| Regla | mayoría simple de votos válidos; no hay tercera vuelta |
| Padrón | 491 locales y 4.194 mesas de los 109 distritos |

```bash
cd backend
venv/Scripts/python.exe -m app.seed_sv                # proceso + fórmulas (modo REAL)
venv/Scripts/python.exe -m app.seed_sv --demo --reset # + conteo simulado para operar/probar
```

- **Sala de cómputo** (`/`): duelo de los dos candidatos, % sobre votos válidos,
  avance de actas, participación, voto en blanco, proyección y mesas para remontar.
- **Actas**: lista filtrable, digitación con validación ONPE en vivo (reglas S0–S9)
  y rectificación auditada.
- **Acta móvil** (`/actas-sv.html`): digitación desde el celular en el local de
  votación, con dos casillas, cuadre en vivo, foto del acta y cola offline. Es la
  única app de campo: la de la primera vuelta quedó archivada en `frontend/legacy/`.
- **Mapa**: ganador por distrito y avance, con los distritos más reñidos.
- **Normas ONPE**: base legal, reglas del acta y checklist de la jornada.

API propia en `/api/sv` (lectura pública, escritura con sesión). Documentación
completa en [`docs/NORMAS_ONPE_SEGUNDA_VUELTA.md`](docs/NORMAS_ONPE_SEGUNDA_VUELTA.md).

> En modo `DEMO` el tablero muestra una franja de advertencia: los votos son una
> simulación sobre el padrón real, no resultados oficiales de la ONPE.


## Qué incluye

- **Padrón real ONPE**: 491 locales de votación y 4.194 mesas de los 109 distritos de Arequipa, importados desde el Excel oficial (`actas.xlsx`) con resolución de ubigeos RENIEC → INEI.
- **Cédula oficial**: partidos y candidatos en el orden del sorteo ONPE del 10-jun-2026 (bloque nacional + movimientos regionales), con numeración de casilla en la interfaz.
- **Carga de actas** con OCR (GPT-4o-mini / Gemini Flash / Tesseract local como respaldo) y evidencia fotográfica.
- **Ficha de acta/mesa**: ubicación, padrón, votos distrital/provincial/regional, checklist ONPE y visor de foto.
- **Mapa coroplético vectorial** (Leaflet + GeoJSON INEI) con las siluetas de los 109 distritos: clic → zoom al distrito → KPIs y ranking recalculados en vivo. Niveles distrito/provincia, modos "por avance" y "por ganador".
- **Sala de Cómputo** (`#salacomputo`): dashboard oscuro estilo sala electoral — header con % global, Top 2, lista de candidatos (40 %) y mapa vectorial por UBIGEO (60 %) coloreado por ganador distrital, con hover y clic que filtra toda la vista.
- **Cobertura de personeros**: semáforo verde/amarillo/rojo por local de votación sobre `v_cobertura_locales`, con mapa Leaflet y detalle de mesas críticas.
- **Credenciales FA**: fotochecks con QR y PDF por personero o por distrito.
- **PWA móvil** de campo (`frontend/public/actas-movil.html`) y formulario raíz (`registro_acta.html`), ambos alimentados por el padrón real.
- **Verificación de integridad**: reconciliación de actas y contratos JSON (`docs/schemas/`).

## Arquitectura

```
backend/    FastAPI + SQLAlchemy (PostgreSQL 16, SQLite como fallback) — app/, sql/, tools/
frontend/   React + Vite + Tailwind (dashboard) + Leaflet — src/, public/
onpe-scraper/   Crawler del padrón de locales y mesas (CSV/XLSX → JSON/SQL)
jne-scraper/    Crawler de candidatos y organizaciones (JNE)
js/         PWA estática ligera
```

## Base de datos PostgreSQL

El backend corre sobre **PostgreSQL 16**, en su **propia base** `voto_paucarpata`
(puerto 5432, rol de aplicación `voto_app`). No usar `computo_arequipa`: esa base
es compartida con el proyecto de la alcaldía y quedó como copia parcial del
prototipo (14 usuarios frente a los 70 reales).

La conexión se configura en `backend/.env` (ver `backend/.env.example`); la
contraseña vive solo allí y `.env` está en `.gitignore`:

```
DATABASE_URL=postgresql+psycopg2://voto_app:CLAVE@127.0.0.1:5432/voto_paucarpata
# Respaldo: DATABASE_URL=sqlite:///./votopaucarpata.db
```

Migración de datos desde SQLite (atómica, preserva IDs, reposiciona secuencias,
copia las 27 tablas incluidos `onpe_*` y `sv_*`):

```bash
cd backend
python -m app.migrate_to_postgres --dry-run   # informa cuántas filas copiaría
python -m app.migrate_to_postgres --truncate  # vacía el destino y copia
```

SQLite no aplica FKs por defecto, así que el origen puede tener filas huérfanas
(el prototipo tenía 2 en `onpe_validaciones`). La migración las detecta: anula
la FK si la columna admite NULL o descarta la fila si es obligatoria, y deja el
detalle en el log. Verifica los conteos al final y aborta si no cuadran.

Tras migrar, reejecutar las semillas contra PG es seguro (todas idempotentes):

```bash
python -m app.load_jne_data      # oferta electoral JNE (4 niveles: regional, consejero, provincial, distrital)
python -m app.seed_padron_real   # padrón ONPE (109 distritos, 491 locales, 4.194 mesas)
```

## Cómo correr

Backend (puerto 8000):

```bash
cd backend
python -m venv venv
./venv/Scripts/python -m pip install -r requirements.txt   # Linux/Mac: venv/bin/python
cp .env .env.local 2>/dev/null || true
./venv/Scripts/python -m app.seed_arequipa                 # catálogo territorial
./venv/Scripts/python -m app.load_jne_data                 # cédula oficial
./venv/Scripts/python -m app.seed_padron_real              # padrón real (locales/mesas)
./venv/Scripts/python -m uvicorn app.main:app --port 8000
```

Frontend (puerto 3000):

```bash
cd frontend
npm install
npm run dev
```

## Arranque de un clic (modo red)

Doble clic en **`iniciar_sistema.bat`** (raíz del proyecto): levanta backend y frontend,
espera a que respondan, abre el navegador y muestra la URL para compartir con otras PCs
de la misma red:

```
http://192.168.1.11:3000
```

- El frontend escucha en `0.0.0.0` (todas las interfaces) y hace de proxy de `/api` y `/storage`;
  el backend no necesita puerto abierto en el firewall.
- Requiere la regla de firewall para el puerto 3000 (se creó con permisos de administrador;
  en otra PC: `netsh advfirewall firewall add rule name="Computo 3000" dir=in action=allow protocol=TCP localport=3000`).
- Si el router cambia la IP de la PC, edita `IP_LOCAL` al inicio del script (o reserva la IP en el router).
- Para detener el sistema, cierra las dos ventanas minimizadas (API 8000 y Web 3000).

## Datos y semillas

- `backend/app/seed_padron_real.py` reemplaza locales/mesas sintéticos por el padrón oficial; es idempotente y no borra actas reales.
- `backend/tools/ordenar_cedula.py` reordena los JSON de oferta electoral según la cédula del sorteo (verificador incluido).
- `backend/tools/generar_geo_arequipa.py` genera las capas GeoJSON ligeras de Arequipa (región, provincias, distritos) a partir del GeoJSON nacional INEI.

## Acceso demo

| Campo | Valor |
|---|---|
| Correo | `admin@computoarequipa.gob.pe` |
| Contraseña | `Demo.Voto2026!` |
| Rol | `SUPER_ADMIN` (sembrado por `backend/app/services/seed_auth.py`) |

> Esa contraseña es **solo del prototipo local**. Antes de exponer el sistema en
> cualquier entorno real, define `SEED_DEMO_CLAVE` en `backend/.env` con otra
> clave y cambia las de los usuarios ya sembrados: el seed no sobreescribe
> contraseñas existentes.

### Credenciales: WhatsApp, Excel y restauración

Desde **Sistema → Usuarios** (SUPER_ADMIN):

- **WhatsApp** (por fila): abre `wa.me` con el mensaje de acceso de la cuenta
  (URL del sistema, correo y clave). Requiere teléfono registrado y una clave
  respaldada: si la cuenta no la tiene, se restablece con el botón «Clave» y
  vuelve a estar lista.
- **Excel**: descarga todas las cuentas con sus claves (plan B si el sistema
  cae). Las claves viajan en claro —guardar bajo llave—.
- **Cargar Excel**: reconstruye o actualiza las cuentas desde ese mismo Excel
  (casando por Email, o por DNI si el correo cambió; una fila con error no
  aborta las demás). Las filas con clave vacía no tocan la contraseña.

El respaldo vive en la tabla `usuario_credenciales`: se escribe en el alta y
en cada restablecimiento de clave, que son los únicos momentos en que el
sistema conoce la clave en claro. Borrar la cuenta limpia su respaldo.

### Excel de actas: captura fuera del sistema y carga en lote

Desde **Actas** (botones «Plantilla Excel» y «Cargar Excel»):

- **Plantilla Excel**: una fila por mesa del padrón (con LOCAL, DISTRITO,
  ELECTORES_HABILES y las dos casillas de la cédula). Es el plan B de la
  jornada: si la app o la red fallan, los votos se capturan ahí (o en papel y
  luego al Excel). Respeta el filtro de provincia/distrito activo.
- **Cargar Excel**: registra en lote las filas llenas por el MISMO núcleo que
  la digitación manual (reglas ONPE S0–S9, auditoría `sv_auditoria`). Las
  filas sin contar se saltan; los errores se reportan por fila sin abortar la
  carga. Sin foto el acta se guarda pero NO se contabiliza (S5); una mesa ya
  CONTABILIZADA no se toca desde el Excel — la rectificación es manual y
  queda auditada.

## Convenciones clave

- El `sort_order` de una organización **es** la posición física en la cédula (1-based), no orden alfabético.
- Ubigeos internos siempre en código **INEI** (el padrón ONPE viene en RENIEC; el importador resuelve por nombre).
- El padrón no trae electores por mesa: se usa 250 (tope de la regla R2) hasta contar con la cifra real.
- Las fotos de candidatos servidas viven en `backend/storage/candidatos` (montado en `/storage`).
