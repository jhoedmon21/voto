# onpe-scraper — Locales y mesas de Arequipa + resultados oficiales ONPE

Dos cosas distintas, con fuentes distintas:

1. **Locales y mesas** (lo de siempre): relación de centros de votación y mesas
   de la Región Arequipa (8 provincias / 109 distritos), en el formato que
   consume la PWA (`frontend/public/data/locales_mesas_arequipa.json`).
2. **Resultados oficiales (ERM 2026)**: cliente del portal
   `resultadoelectoral.onpe.gob.pe` y cargador de sus agregados a la base de
   datos. Documentado en [§8](#8-resultados-oficiales-del-portal-de-la-onpe).

---

## 1. Por qué esto no es un crawler de barrido

La investigación del origen (2026-09-16) dio tres hechos que cambian el diseño:

**a) La data de las ERM 2026 todavía no está publicada.** El portal oficial
    `erm2026.onpe.gob.pe/electores-y-miembros-de-mesa/conoce-tu-local-de-votacion/`
    responde, literalmente:

> *"¡Próximamente! El sistema se habilitará con la información para que puedas
> consultar tu local de votación."*

**b) El backend de consulta aún no está expuesto.** El portal ciudadano
    `consultaelectoral.onpe.gob.pe` es una SPA Angular detrás de **AWS WAF**
    (el bundle declara el challenge de `token.awswaf.com`). Su contrato,
    extraído de `main-2BIJKEBZ.js`:

```js
apiUrl     = ""            // Object.assign sobreescribe "/clv-ciudadano-backend"
apiVersion = "v1/api"

POST /v1/api/busqueda/dni          { numeroDocumento: "<DNI>" }
POST /v1/api/consulta/provisional  {}
POST /v1/api/consulta/definitiva   {}
POST /v1/api/configuracion/listar  {}
```

Hoy los cuatro devuelven el `index.html` de la SPA: el reverse proxy todavía no
tiene backend detrás. Es decir, la ruta existe pero la data no.

**c) La API es POR CIUDADANO, y eso no es un detalle de implementación.**
    `busqueda/dni` devuelve el local y la mesa de *una* persona. **No existe
    ningún endpoint que devuelva la relación completa de locales y mesas de un
    distrito**, y no puede existir: el padrón es dato personal protegido.

> Barrer DNI para reconstruir el padrón no sería una técnica de extracción, sería
> un abuso. Este programa **no lo hace** y no expone ninguna opción para hacerlo.

### Entonces, ¿de dónde sale la data en producción?

Del **archivo oficial** de locales y mesas que la ONPE entrega a las
organizaciones políticas y publica como dataset antes de la jornada electoral.
Ésa es la vía real, y es la que implementa `--importar`.

---

## 2. Los tres modos

| Modo | Qué hace | Necesita navegador |
|---|---|---|
| `--estado` | Consulta si el backend de la ONPE ya responde JSON. **Vigilante de disponibilidad**: se puede repetir sin costo hasta que habiliten la data. | No |
| `--descubrir` | Abre el portal con un navegador real (resuelve el WAF) y **captura los XHR hacia `/v1/api`**, guardando método, cuerpo de petición y respuesta. Fija el contrato exacto el día que habiliten la información, sin adivinar rutas. | Sí |
| `--importar` | Normaliza el archivo oficial (CSV, XLSX o JSON) al formato de la PWA, y opcionalmente genera un seed SQL. | No |

Además, `--dry-run` imprime el plan territorial (los 109 distritos) sin tocar la red.

---

## 3. Uso

```bash
# Plan territorial, sin red
python onpe-scraper/crawler_locales_mesas.py --dry-run

# ¿Ya publicaron la data? (repetible; sale 1 mientras no esté)
python onpe-scraper/crawler_locales_mesas.py --estado

# El día que habiliten: capturar el contrato real del portal
python onpe-scraper/crawler_locales_mesas.py --descubrir          # guarda data/descubrimiento.json
python onpe-scraper/crawler_locales_mesas.py --descubrir --headful # viendo el navegador

# Producción: normalizar el archivo oficial de locales y mesas
python onpe-scraper/crawler_locales_mesas.py --importar relacion_onpe.csv
python onpe-scraper/crawler_locales_mesas.py --importar actas.xlsx  # acepta el Excel oficial
python onpe-scraper/crawler_locales_mesas.py --importar relacion_onpe.csv --sql ../backend/sql/seed_locales_mesas_arequipa.sql
```

Salida por defecto: `frontend/public/data/locales_mesas_arequipa.json`.

La PWA (`.html`) **prefiere ese archivo** sobre `locales_mesas_demo.json` en cuanto
existe, y el chip de la cabecera cambia de `DEMO` a `PADRÓN · N/109`, de modo que
nunca se confunde un ejemplo con el padrón.

### Instalación del navegador (sólo para `--descubrir`)

```bash
python -m pip install -r onpe-scraper/requirements-crawler.txt
python -m playwright install chromium
```

> La versión de Playwright y la del navegador descargado **deben coincidir**.
> Si en la caché de Playwright hay un Chromium de otra versión, no se reutiliza:
> hay que ejecutar `playwright install chromium` una vez.

---

## 4. Formato de entrada aceptado

CSV o JSON, con cabeceras flexibles (se ignoran acentos, mayúsculas y signos).
Columnas reconocidas:

| Interno | Alias aceptados |
|---|---|
| `ubigeo` | `ubigeo`, `ubigeo_inei`, `codigo_ubigeo`, `ub_digito` |
| `distrito` | `distrito`, `nombre_distrito` |
| `provincia` | `provincia`, `nombre_provincia` |
| `local_codigo` | `local_codigo`, `codigo_local`, `cod_local`, `codigo` |
| `local_nombre` | `local_nombre`, `nombre_local`, `local_votacion`, `local`, `nombre` |
| `local_direccion` | `local_direccion`, `direccion`, `direccion_local` |
| `mesa` | `mesa`, `numero_mesa`, `nro_mesa`, `mesa_sufragio`, `n_mesa` |
| `mesas` | `mesas`, `lista_mesas` (lista separada por comas o espacios) |
| `electores` | `electores`, `electores_habiles`, `padron` |
| `latitud`/`longitud` | `latitud`/`lat`, `longitud`/`lon`/`lng` |

Ejemplo mínimo (una fila por mesa):

```csv
ubigeo,distrito,local_codigo,local_nombre,local_direccion,mesa,electores
040112,PAUCARPATA,023001,I.E. Manuel Veramendi,Av. Arequipa 123,023001,250
```

---

## 5. Guardas de validación

El normalizador **rechaza y reporta** en vez de publicar datos que no se puedan
defender. Cada descarte queda en `data/_errores.log` con el motivo:

- ubigeo con formato inválido (no son 6 dígitos)
- ubigeo fuera de Arequipa (prefijo `04`)
- ubigeo que no está entre los 109 distritos del ubigeo oficial
- mesa con formato inválido (no son 6 dígitos)
- **mesa repetida** entre locales distintos (el mismo candado anti-duplicado
  que `R4` impone sobre las actas)
- `electores` no numérico (se ignora el valor, no la fila)

`fixtures/locales_mesas_hostil.csv` ejercita todas esas guardas y se espera que
produzca 7 descartes; `fixtures/locales_mesas_ejemplo.csv` es el caso limpio.

---

## 6. Relación con el resto del sistema

- La PWA usa los locales y las mesas para el tope del padrón (`R2_TOPE_ELECTORES`).
  Con `DEMO`, ese tope se prueba contra 250 electores por mesa y no contra el
  padrón real: por eso la distinción está visible en el chip.
- El seed SQL que genera `--sql` respeta los `UNIQUE` de `schema_arequipa.sql`
  (`locales_codigo_por_ubigeo` y `mesas_unica_por_local`) con `ON CONFLICT`,
  así que es idempotente.
- Los candidatos son otro problema y otra fuente (JNE): ver `jne-scraper/`.

## 7. Verificación

```bash
python onpe-scraper/crawler_locales_mesas.py --dry-run
python onpe-scraper/crawler_locales_mesas.py --estado
python onpe-scraper/crawler_locales_mesas.py --importar onpe-scraper/fixtures/locales_mesas_ejemplo.csv --salida /tmp/prueba.json -v
python onpe-scraper/crawler_locales_mesas.py --importar onpe-scraper/fixtures/locales_mesas_hostil.csv  --salida /tmp/hostil.json -v
```


---

## 8. Resultados oficiales del portal de la ONPE

Todo lo de arriba es *padrón* (estructura electoral). Esto es otra cosa:
**los resultados publicados**, en `resultadoelectoral.onpe.gob.pe/main/actas`.

### 8.1 Qué hay que saber antes de tocar nada

El portal es una SPA Angular detrás de **AWS WAF con CAPTCHA**, y tres detalles
condicionan todo el código (los tres se midieron, no se suponieron):

| Detalle | Consecuencia en el código |
|---|---|
| La cookie `aws-waf-token` **no basta**: el WAF también mide la huella TLS | `requests` recibe **403**. Toda petición sale con `fetch` **dentro** de la página (`onpe_client.JS_GET`) |
| El WAF **re-emite el challenge cada pocas llamadas** (medido: 1–10) | La carga es **por lotes**, con pausa para el CAPTCHA. Recorrer las 5.496 mesas sería ~22.000 CAPTCHAs: inviable |
| La SPA llama `post()` pero en realidad hace **GET** con los parámetros del cuerpo | Todos los endpoints de abajo son `GET` |

No se intenta eludir el CAPTCHA en ningún punto: **lo resuelve una persona** en
una ventana de navegador real, y el script detecta que ya pasó y sigue.

### 8.2 El contrato (leído del bundle, no adivinado)

Base: `https://resultadoelectoral.onpe.gob.pe/presentacion-backend`

```
GET /proceso/proceso-electoral-activo
GET /proceso/{id}/elecciones
GET /ubigeos/locales?idUbigeo=
GET /ubigeos/distritos?idEleccion=&idAmbitoGeografico=&idUbigeoProvincia=
GET /actas?pagina=&tamanio=&codigoLocalVotacion=&idAmbitoGeografico=&idUbigeo=
GET /actas/buscar/mesa?codigoMesa=
GET /actas/{idActa}                       <- detalle: votos por organización
GET /resumen-general/totales?idEleccion=&tipoFiltro=&...
GET /resumen-general/participantes?idEleccion=&tipoFiltro=&...
GET /resumen-general/mapa-calor?idEleccion=&...
```

Proceso activo: **ERM2026**, `id=4` (`ELECCIONES REGIONALES Y MUNICIPALES 2026`).

`idEleccion` → nivel del sistema (`onpe_client.ELECCION_A_NIVEL`):

| idEleccion | Elección | Nivel local |
|---|---|---|
| 1 | Gobernador y Vicegobernador | `regional` |
| 2 | Consejero Regional | `consejero` |
| 3 | Municipal Provincial | `provincial` |
| 4 | Municipal Distrital | `distrital` |

En el `detalle` de un acta, la **posición 80 = blancos, 81 = nulos,
82 = impugnados** (`onpe_client.POS_BLANCO/NULOS/IMPUGNADOS`); no son
organizaciones. `nPosicion` es la posición en la cédula (equivale a nuestro
`sort_order`).

> **Aviso de cruce**: el número de mesa de la ONPE **no es global**.
> `codigoMesa=023001` existe en varios departamentos y `buscar/mesa` devuelve
> la primera coincidencia del país. El cruce real es *(codigoMesa, idUbigeo)*.

### 8.3 Por qué se cargan AGREGADOS y no mesas

`resumen-general/*` trae el ranking, los totales y los datos del mapa de **toda
una región, provincia o distrito en una llamada**; es lo que usa la propia Sala
de Cómputo de la ONPE. Recorrer 5.496 mesas × 4 elecciones son ~22.000
llamadas que el WAF no deja hacer. Los agregados son **16 llamadas para lo
esencial** (4 niveles) y 484 para el detalle completo.

### 8.4 Uso

```bash
# 1. Sesión: abre Chrome y espera a que resuelvas el CAPTCHA (una vez)
python onpe-scraper/sesion_onpe.py

# 2. Cargar los agregados (pausa y te pide el CAPTCHA cuando hace falta)
python onpe-scraper/cargar_resumen_arequipa.py --listar      # qué falta
python onpe-scraper/cargar_resumen_arequipa.py --prioridad 4  # lo esencial (16)
python onpe-scraper/cargar_resumen_arequipa.py                # todo (484)
python onpe-scraper/cargar_resumen_arequipa.py --reanudar     # continuar

# 3. Importar a la base de datos (desde backend/)
venv/Scripts/python.exe -m app.importar_onpe_resumen --dry-run
venv/Scripts/python.exe -m app.importar_onpe_resumen
```

Cada respuesta se anota **al instante** en `data/resumen_erl.jsonl`, así que la
carga se puede cortar y reanudar sin repetir trabajo.

Prioridades de la cola: **1** totales nacionales · **2** totales de Arequipa ·
**3** ranking de Arequipa · **4** mapa por distrito · **5** ranking por
provincia · **6** ranking por distrito.

### 8.5 Destino en la base de datos

Tres tablas nuevas, en zona **separada** de `records`/`acta_metadata`/`onpe_actas`:

| Tabla | Qué guarda |
|---|---|
| `onpe_resumen_totales` | totales por (nivel, ámbito, elección) |
| `onpe_resumen_organizacion` | ranking por organización y ámbito |
| `onpe_resumen_mapa` | dato por distrito para el mapa coroplético |

Las tres guardan **siempre el `payload` crudo** que devolvió la ONPE: las
columnas son una proyección cómoda, no la fuente de verdad. Si mañana la ONPE
añade un campo, está en el JSON y no se pierde.

Las actas **por mesa** van a `onpe_actas`/`onpe_votos`, que es otro camino
(`app/importar_onpe_actas.py`, alimentado por el CSV/XLSX oficial).

### 8.6 Estado a 2026-10-11

* Contrato descubierto y verificado ✔
* Agregados nacionales de los 4 niveles, cargados ✔
* **Actas por MESA**: la vía real. `buscar_mesas_locales.py` recorre el padrón
  local (5.496 mesas) y guarda votos por organización y pie por nivel en
  `data/mesas_onpe.jsonl`; `app/importar_onpe_mesas.py` lo sube a `onpe_actas`/
  `onpe_votos`. Marcha en orden de distrito grande a pequeño:

  ```bash
  # los 5 distritos mas grandes, encadenados (040104, 040112, 040103, 040101, 040102)
  powershell -ExecutionPolicy Bypass -File onpe-scraper/run_mesas_grandes.ps1

  # provincia completa de Islay (hecha el 2026-10-11: 177/177 mesas, sin fallos)
  backend/venv/Scripts/python.exe onpe-scraper/buscar_mesas_locales.py --distrito 040702

  # como va, sin abrir nada mas que la BD
  backend/venv/Scripts/python.exe onpe-scraper/estado_descarga.py
  ```

  Acumulado: **1.586 mesas** (Arequipa ciudad provincia 0401 completa +
  Islay 0407xx completo). El acta **distrital de Mollendo (040701) todavía no
  la publica la ONPE** (3 actas por mesa en vez de 4), igual que la de los
  distritos de Arequipa ciudad (ver §8.7b y la tabla de abajo).

* **Alineación del padrón (2026-10-11)**: el `votopaucarpata.db` guardaba
  ubigeos RENIEC (`40101`…) y mesas sin ceros a la izquierda (`5174`). Se
  alineó al convenio del proyecto (INEI 6 dígitos, mesa `005174`) copiando el
  ubigeo del dump PG `actas` por id de venue (491/491) y rellenando
  `numero_mesa` (4.148 filas). Sin esa alineación el cruce `tables ↔ onpe_actas`
  daba 0. Backup previo: `backend/backups/votopaucarpata_pre_inei_20261011_221419.db`.

* **Actas escaneadas (PDF)**: SIGUEN SIN publicarse al 2026-10-11 (sonda real:
  `actas/file?id=` responde HTTP 406 y `mostrarBtnActa` sigue en null/false).
  Cuando la ONPE las publique, basta:

  ```bash
  python onpe-scraper/bajar_figuras_actas.py --listar   # ¿ya hay?
  python onpe-scraper/bajar_figuras_actas.py            # bajar todas
  ```

* Pendiente: totales de Arequipa, ranking y mapa por distrito (requiere CAPTCHA por lote)
* Los electores hábiles reales por mesa YA vienen en el detalle de `buscar/mesa`
  (`totalElectoresHabiles`), así que quedan en `onpe_actas.electores_habiles`;
  solo se aplican al padrón local con `--actualizar-electores` (auditoría del
  endpoint de padrón).
* El portal **no tiene descarga masiva** para el ERM 2026: los `reportes/*` son
  solo de diputados/senadores/parlamento andino. Se comprobó en
  `datosabiertos.gob.pe`: hay 116 datasets "resultados por mesa" y **ninguno de
  2026** (el mas reciente es de las municipales complementarias de 2025).

### 8.7 Hallazgos definitivos (medidos el 2026-10-10)

Todo lo de aquí se comprobó contra respuestas reales del portal, no se dedujo.

#### a) Las figuras NO se pueden descargar

`GET actas/file?id=<idActa>` responde **404** (la SPA entera, 16 KB) para las
actas del ERM 2026. El detalle del acta lo dice de forma explícita:

```json
{ "mostrarBtnActa": false, "archivos": [{"descripcion": "ACTA DE ESCRUTINIO", ...}] }
```

Cuando `mostrarBtnActa` es `false`, el portal pinta el cartel *"acta no
disponible"*: **la ONPE todavía no ha publicado las actas escaneadas.** Se
probaron las 8 variantes de cabecera `Accept` (`*/*`, `application/pdf`,
`application/octet-stream`, `image/png`, ...) y ninguna cambia el resultado.

`bajar_figuras_actas.py` **queda listo** para cuando las publiquen, pero ahora
mismo no tiene nada que bajar. No es un fallo del script.

Para comprobar en cualquier momento si la ONPE ya lo publicó:

```bash
python onpe-scraper/bajar_figuras_actas.py --listar
```

> Ojo con ese `--listar`: hasta ahora **mentía**. `ya en disco` se calculaba
> como `len(conocidas) - len(esta tanda)`, es decir, **después** de aplicar
> `--limite`, así que con `--limite 20` (el default) y cero figuras descargadas
> anunciaba `conocidas: 511 · ya descargadas: 491 · a bajar ahora: 20`. Los 491
> no eran descargas: eran las que no tocaban ese lote. Ahora mira el disco
> (`figuras_actas.ya_tenida`) en vez del log `figuras.jsonl`, que además puede no
> existir. Con `--reanudar` se vuelve a bajarlo todo aunque esté en disco.

#### b) El acta distrital de Arequipa no está publicada

| Distritos | Actas que devuelve la ONPE |
|---|---|
| Paucarpata (040112) | regional, consejero, provincial, **distrital** |
| Arequipa (040101) y resto | regional, consejero, provincial (**sin distrital**) |

No son "dos Actas" ni "tres Actas" al azar: la que falta siempre es la distrital
de Arequipa. No se rellena con ceros ni se estima; el sistema lo refleja como
no disponible, y al reanudar la descarga se completará sola cuando la ONPE lo
publique.

#### c) La ONPE publica RENIEC y nosotros INEI — el cruce es por NOMBRE

Es la trampa que hace que un cruce ingenuo dé **cero coincidencias**:

| | Quequeña |
|---|---|
| ONPE (`idUbigeo`) | `40112` |
| INEI / `ubigeo_catalogo` | `040115` |

Los códigos **no son comparables**. La provincia sí coincide (los 4 primeros
dígitos), el distrito no. El cruce correcto es por `ubigeoNivel01/02/03` (el
nombre), resuelto con `app.core.ubigeo_catalogo.ubigeo_inei_por_ubigeo_onpe`.

`buscar/mesa` **no** trae los `ubigeoNivel0x` (solo el detalle), así que el
cruce va en cascada: nombre del distrito → mapa RENIEC→INEI → nombre del local.
Si nada cuadra, la fila **se descarta**: es preferible no tener el dato a
atribuirle al distrito equivocado.

El mapa RENIEC→INEI se aprende solo: cada coincidencia confirmada empareja el
`idUbigeo` con el distrito del padrón local (`mapa_ubigeos_reniec.json`).

#### d) Límite real del WAF (medido, no supuesto)

Se probó si speeding up ayudaba. **No**:

| Configuración | Llamadas por ventana | Ritmo |
|---|---|---|
| concurrencia 2 | 8 – 10 | ~130/min |
| concurrencia 6 | 42 – 126 | ~278/min |

Las llamadas que deja pasar cada CAPTCHA son las mismas (~50-125) vaya lento o
rápido: acelerar solo quema el presupuesto antes. **El tiempo total depende del
número de CAPTCHA, no de la velocidad.** Por eso `max_por_segundo` está fijado
en un valor modesto a propósito: es un portal público del Estado en plena
publicación de resultados.

Coste aproximado en CAPTCHAs:

| tarea | llamadas | CAPTCHAs |
|---|---|---|
| agregados de los 4 niveles | ~16 | **1** |
| datos de las 5.496 mesas | 5.496 | ~67 |
|~~figuras~~ | ~11.000 | — (no publicables) |

**El suelo es 1 llamada por mesa, y ya se está encima.** `buscar/mesa` es el
único endpoint que devuelve, en una sola respuesta, los cuatro niveles del acta
con sus votos y su pie. Las otras vías son más caras, no más baratas:

| vía | llamadas | por qué no sirve |
|---|---|---|
| `buscar/mesa` (la que se usa) | **1 por mesa** | — |
| `actas?pagina&tamanio` | ~20 por **local** y devuelve `detalle: null` | enumera, pero los votos hay que ir a buscarlos uno a uno: 4 llamadas por mesa |
| `actas/{id}` | 4 por mesa (una por nivel) | el detalle también trae `ubigeoNivel0x`, que el listado no trae, pero cuesta el doble |

En consecuencia, **acelerar no sirve y solo quema presupuesto**: el numero de
CAPTCHAs depende del numero de llamadas, no del ritmo. Lo que lo reduce es
reducir el numero de llamadas, y para el detalle por mesa ese numero ya es el
minimo. Asi que cargar Arequipa entera tiene un coste fijo en CAPTCHAs, y la
alternativa no es "mas rapido" sino otra pregunta: si lo que se quiere es el
ranking por partido, los agregados lo dan en 16 llamadas.

Lo que sí está resuelto y es lo que hace que la corrida sea tolerable:

- **Reanudable sin perder trabajo**: cada mesa se anota en cuanto se descarga
  (`data/mesas_onpe.jsonl`) y cada N se importa a la BD. Cortar con `Ctrl+C` no
  cuesta nada: se relanza y sigue.
- **No se pide el CAPTCHA antes de tiempo**: solo se abre la ventana de
  resolución cuando el WAF corta de verdad, que es cuando el presupuesto se ha
  gastado entero.
- **Una sola sesión para datos y figuras**: abrir un segundo navegador pelea por
  el perfil y parte el presupuesto por la mitad.

Lo que **no** se hace, deliberadamente: no se automatiza la resolución del
CAPTCHA ni se dissimula el cliente. Es un portal público del Estado en plena
publicación de resultados, y el coste de un CAPTCHA lo absorbe una persona.

#### e) `DATABASE_URL` era una ruta relativa (fallo silencioso)

`backend/.env` traía `DATABASE_URL=sqlite:///./votopaucarpata.db`. Funciona
solo si el proceso arranca con CWD=backend. **Lanzado desde la raíz del repo se
conecta a otra base de datos vacía, sin error de conexión**: simplemente faltan
las tablas. Ya está corregido en `app/core/config.py` (las rutas relativas se
anclan a `BACKEND_DIR`, y el `.env` se busca por ruta absoluta).

#### f) El navegador se cae y no volvía (fallo de recuperación, no del portal)

A los ~50 minutos de corrida la pestaña de Chrome moría en medio de la carga y
`Page.evaluate: Target page, context or browser has been closed` salía para
**todas** las mesas siguientes. No era un fallo transitorio: la corrida no se
recuperaba y follow-on consumía el padrón mesa a mesa descartándolas, todas con
el mismo error, sin avanzar. Peor: el `finally` importaba a la BD y la corrida
"terminaba" con normalidad, así que parecía un éxito con un agujero.

La causa está en el propio módulo y es una contradicción con su docstring:
`onpe_client.py` documenta que *"el perfil persistente se degradaba a los pocos
segundos, se usa por eso un navegador efímero"*, pero todos los cargadores
pasaban `perfil_persistente=PERFIL`. Y `_cerrar_y_reabrir` reintentaba una sola
vez: cerrar un contexto persistente no libera al instante el candado del
directorio del perfil, y relanzarlo enseguida vuelve a fallar.

Corregido en tres partes:

| donde | qué hace ahora |
|---|---|
| `onpe_client._recuperar` | ante una pestaña muerta abre **una pestaña nueva en el mismo contexto**; solo si eso falla reinicia el contexto |
| `onpe_client._cerrar_y_reabrir` | reabre el perfil con espera creciente (2ⁿ, hasta 15 s) y, si insiste, cae a un navegador **efímero** con la cookie inyectada |
| `buscar_mesas_locales` | corta la corrida tras `--max-errores` (5) fallos **seguidos**, en vez de descartar mesas indefinidamente |

El orden de `_recuperar` es lo que importa, y no es un detalle de estilo.
Medido con el log de una corrida de 337 mesas:

```
captcha #1: tras  5 mesas
captcha #2: tras  9   (+4)
captcha #3: tras 13   (+4)
captcha #4: tras 17   (+4)
...
captcha #8: tras 89
```

Al principio el presupuesto se agotaba **cada cuatro llamadas**, y el orden de
eventos era `caida → reabierto → caida → reabierto → CAPTCHA`. El reinicio del
contexto, no el volumen de peticiones, era lo que quemaba el presupuesto: el
token del WAF vive en el **contexto** persistente, y al reiniciarlo la sesión
vuelve a empezar de cero. Recuperar con una pestaña nueva, que no toca el
contexto, es lo que deja el presupuesto intacto.

Lo que **no** hizo falta cambiar: el avance es idempotente, así que las mesas
que el fallo había saltado nunca se pierden — se recuperan relanzando. Eso es
lo que convierte un cuelgue de horas en un contratiempo de un minuto.

Con el arreglo anterior (solo `_cerrar_y_reabrir`), una corrida de 337 mesas
registró 183 caídas y 182 reaperturas correctas: el fallo dejó de ser terminal.
Pero 182 reinicios completos son 182 veces destruyendo el token del WAF, y eso
se pagaba en CAPTCHA.

#### g) El navegador efímero no sirve contra este WAF

Como el perfil persistente se degrada tanto, la lectura natural era usar la
otra vía que el propio módulo declara estable: navegador efímero con la cookie
`aws-waf-token` inyectada. **Medido, y no funciona**: el WAF corta la primera
petición (`202`), y el script se queda reintentando sin sacar ni una mesa.

| perfil | mesas | reinicios | resultado |
|---|---|---|---|
| `persistente` (defecto) | sí | 1 cada ~2, se recupera | funciona |
| `efimero` | **0** | 8 en 75 s, sin avance | bloqueado |

El token no viaja solo: está atado a la sesión que lo emitió. Así que el perfil
persistente no es una comodidad, es **la única opción**, y la degradación es el
peaje. Por eso `--perfil efimero` existe para documentar la prueba, pero el
defecto es `persistente`.

El cuello de botella real de la corrida no es el navegador: son los **23
CAPTCHAs** que hubo que resolver a mano. Las esperas acumuladas superan con
mucho el tiempo de descarga.

### 8.8 Ver los datos en la aplicación

Los resultados oficiales se ven en la vista **"Oficial ONPE"** del panel
(`#/oficial`), que consume `GET /api/onpe/sala?nivel=`.

```
GET /api/onpe/sala?nivel=regional|consejero|provincial|distrital
```

Devuelve cabecera (actas, mesas, electorado, emitidos, válidos, blancos,
nulos, participación), ranking por organización y ganador por distrito.

**Por qué es una vista aparte y no se vuelca en el sistema.** `/api/analytics/*`
calcula sobre `records` + `acta_metadata`, es decir, lo digitado en campo. Si se
metieran ahí los números de la ONPE, el sistema estaría reportando como propios
unos resultados que no son suyos. `/api/onpe/sala` lee **solo** la zona espejo
`onpe_actas`/`onpe_votos` y la pantalla lo rotula como dato oficial. Mientras no
haya digitación, el conteo propio sale vacío —que es lo correcto— y el oficial se
consulta en su propia pestaña.

Cuando haya actas escaneadas publicadas, `bajar_figuras_actas.py` las baja a
`backend/storage/actas_onpe/` y el importador deja la ruta en
`onpe_actas.imagen_ref`.
