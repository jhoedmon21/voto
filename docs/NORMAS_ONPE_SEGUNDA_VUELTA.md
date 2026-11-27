# Segunda vuelta regional — Arequipa 2026

Módulo de cómputo de la **segunda elección de gobernador y vicegobernador
regional de Arequipa**, jornada del **domingo 6 de diciembre de 2026**.
Sustituye al cómputo de primera vuelta como vista principal del sistema; la
primera vuelta queda disponible en `#/primera-vuelta` para consulta.

> Verificado el 2026-11-12 ejecutando la API y la interfaz: `python -m
> app.seed_sv --demo`, `GET /api/sv/*`, captura del tablero y las 13 pruebas
> de `tests/test_sv_validator.py`.

---

## 1. Qué cambia respecto de la primera vuelta

| | Primera vuelta (ERM, 4 oct) | Segunda vuelta (6 dic) |
|---|---|---|
| Elecciones en la cédula | 4 columnas (distrital, provincial, consejero, regional) | **1 columna**: gobernador y vicegobernador |
| Organizaciones | 16 en Arequipa | **2** |
| Regla de victoria | lista más votada + consejeros por cifra repartidora | **mayoría simple de votos válidos**; no hay tercera vuelta |
| Orden de la cédula | sorteo de la ONPE (10-jun-2026) | **votación de la primera vuelta**, de mayor a menor |
| Voto en blanco | ~8–13 % | **alto y muy disperso por provincia** (15–30 %): el balotaje castiga a ambas listas |
| Actas | 4 actas por mesa (una por nivel) | 1 acta por mesa |

Por eso el módulo tiene **tablas propias** (`sv_*`) y no reutiliza
`records`/`acta_metadata`: forzar el acta de dos candidatos en un modelo de
cuatro columnas obligaría a dejar tres columnas en cero y a mezclar votos de
elecciones que ya no compiten. El padrón (`venues`, `tables`) **sí se
comparte**: las 4.194 mesas / 491 locales son los mismos que ya estaban
cargados del Excel de la ONPE. Los **electores hábiles por mesa no se conocen**:
el padrón descargado trae un 250 de relleno, así que el sistema los deja en
blanco y sólo usa el número que declare el acta física (S2 y S8 se aplican
únicamente cuando el acta lo imprime).

Desde el **2026-11-12** el sistema está dedicado al balotaje: la vista de
primera vuelta ya no se monta (`frontend/src/ONPEPaucarpataDashboard.tsx` queda
archivado y `tsconfig.json` compila sólo lo que cuelga de `main.tsx`), y su PWA
de campo se movió a `frontend/legacy/`. Los datos históricos siguen intactos en
sus tablas.

---

## 2. Marco normativo aplicado

| Norma | Qué aporta al sistema |
|---|---|
| **Ley N° 26859** — Ley Orgánica de Elecciones | Jornada (instalación de mesa, sufragio 07:00–17:00), escrutinio en acto público, contenido del acta y entrega de la documentación. |
| **Ley N° 27683** — Ley de Elecciones Regionales | Segunda elección entre las dos listas más votadas cuando ninguna alcanza el **30 % de los votos válidos**; se realiza dentro de los 30 días siguientes. |
| **Ley N° 29490** — Ley de Organizaciones Políticas | Personería y representación de los personeros ante la mesa. |
| **Reglamento de Elecciones Regionales (ONPE/JNE)** | Cédula de sufragio, formato del acta, cómputo y publicación de resultados acta por acta. |

Consecuencias directas en el diseño:

1. **Sólo dos organizaciones.** El modelo `sv_candidatos` no limita el número,
   pero la validación de la API rechaza cualquier `candidato_id` que no
   compita en el proceso (`POST /api/sv/actas` → 422).
2. **Una sola columna.** No existe la regla de coherencia entre columnas A y B
   del acta municipal (R3 de primera vuelta); se reemplaza por reglas propias
   del balotaje (S6 empate, S7 concentración).
3. **Los impugnados no son votos válidos.** Se registran y se excluyen del
   porcentaje; su resolución corresponde al JEE.
4. **El acta observada no adelanta resultado.** Es el mismo principio de la
   ONPE: se publica el % de actas contabilizadas junto a los votos, y las
   observadas se resuelven antes de la proclamación.

---

## 3. Las dos fórmulas del balotaje

Tomadas del padrón de candidatos que ya tenía el sistema
(`regional_candidates`, oferta JNE de la primera vuelta):

| Casilla | Fórmula | Organización | 1.ª vuelta* |
|---|---|---|---|
| 1 | Jenry Federico **Huisa** Calapuja | Ahora Nación — AN | 13,7 % |
| 2 | Florentino Alfredo **Zegarra** Tejada | Fuerza Arequipeña | 24,6 % |

\* Porcentaje del **conteo propio del sistema** (`onpe_votos`, nivel regional,
1.586 actas importadas), no del cómputo oficial. La proclamación de qué dos
listas pasan al balotaje la hace el JNE; el sistema la refleja, no la decide.
El nombre del vicegobernador de cada fórmula queda en `NULL` hasta que el JNE
publique la fórmula completa (`sv_candidatos.vice_nombre`).

El orden de la cédula (`orden_cedula`) lo fija la semilla
(`ORGANIZACIONES_FINALISTAS` en `app/seed_sv.py`): **Huisa 1, Zegarra 2**. No
es el sorteo de la primera cédula ni el orden de la votación de la primera
vuelta.

---

## 4. Reglas del acta (S0–S9)

Implementadas en `backend/app/services/sv_validator.py`. Igual que en primera
vuelta, el acta **se guarda tal como está en el papel**; lo que se controla es
la **contabilización**.

| Código | Regla | Severidad | Efecto |
|---|---|---|---|
| `S0_ACTA_VACIA` | El acta no está toda en ceros | BLOQUEANTE | No se guarda como contabilizada |
| `S1_CUADRE` | Σ votos de las 2 organizaciones + blancos + nulos + impugnados = **total de votantes** | ADVERTENCIA | Queda `OBSERVADA`; no suma hasta resolverse |
| `S2_TOPE_PADRON` | Total de votantes ≤ electores hábiles **que declara el acta** | BLOQUEANTE | Sólo si el acta trae el dato; sin él, no hay tope que comparar |
| `S3_VOTOS_NEGATIVOS` | Ninguna casilla negativa | BLOQUEANTE | Error de digitación |
| `S4_ACTA_DUPLICADA` | Una sola acta contabilizada por mesa | BLOQUEANTE | Rectificación sólo con rol global + motivo |
| `S5_FOTO_AUSENTE` | Falta la foto del acta (**opcional**) | ADVERTENCIA | Se contabiliza igual; la foto se agrega después |
| `S6_CONCENTRACION` | Una organización con > 90 % de votos válidos | ADVERTENCIA | Exige doble confirmación |
| `S7_EMPATE` | Empate exacto en la mesa | ADVERTENCIA | Se registra sin ganador; lo resuelve el cómputo/JEE |
| `S8_PARTICIPACION` | Participación < 25 % de los electores hábiles **del acta** | ADVERTENCIA al guardar / BLOQUEANTE al contabilizar | Sólo si el acta declara electores; posible acta incompleta |
| `S9_SIN_VALIDOS` | Acta con todo blanco/nulo (0 votos válidos) | INFO | Cuenta para el avance, no suma a ninguna organización |

La regla de oro se mantiene: **el dato se guarda, lo contabilizado se prueba**.
Un descuadre de un voto en un balotaje puede decidir una elección, así que el
sistema no lo corrige ni lo promedia: lo marca y lo saca del cómputo.

Se verifican con 13 pruebas automáticas del validador y 11 de la API (sin
pytest, que no está en el venv):

```bash
cd backend
venv/Scripts/python.exe -m unittest tests.test_sv_validator -v
venv/Scripts/python.exe -m unittest tests.test_sv_api -v
```

### Estados del acta

| Estado | Suma al cómputo | Cuenta en el avance |
|---|---|---|
| `PENDIENTE` (mesa del padrón sin acta) | No | No |
| `DIGITADA` | No | Sí |
| `CONTABILIZADA` | **Sí** | Sí |
| `OBSERVADA` | No | Sí |
| `ENVIADA_JEE` | No | Sí |
| `ANULADA` | No | Sí |

---

## 5. Fórmulas del cómputo

```
votos válidos   = Σ votos de las dos organizaciones
votos emitidos  = total de ciudadanos que votaron (cabecera del acta)
% válidos       = votos del candidato / votos válidos × 100
participación   = votantes / electores hábiles × 100   (sólo actas contabilizadas)
                  · sin electores declarados en el acta queda sin dato («—»)
ausentismo      = 100 − participación
avance de actas = actas contabilizadas / mesas del padrón × 100
```

Sólo las actas `CONTABILIZADA` entran en los totales. Las observadas, enviadas
al JEE y anuladas se informan aparte: son las que todavía pueden mover el
resultado y por eso el tablero las muestra siempre.

### Proyección y mesas para remontar

`GET /api/sv/resumen` devuelve un escenario explícito, no un pronóstico
estadístico: **las mesas que faltan votan como las ya contabilizadas**.

```
votos_proyectados = votos_actuales + (share_actual × válidos_promedio_por_mesa × mesas_restantes)
mesas_para_empatar = brecha_actual / diferencia_neta_por_mesa
remontada_posible  = mesas_para_empatar <= mesas_restantes
```

Es la referencia que usa la sala de cómputo para saber si la diferencia es
reversible con las actas pendientes.

---

## 6. Operación de la jornada

Checklist que muestra el panel **Normas ONPE**:

1. Instalación de mesa con los tres miembros y personeros acreditados.
2. Sufragio de 07:00 a 17:00.
3. Escrutinio público, voto por voto, ante los personeros.
4. Se consigna en el acta: electores hábiles, ciudadanos que votaron, votos por
   organización, blancos, nulos e impugnados.
5. Firmas de los tres miembros y de los personeros que lo deseen; observaciones
   por escrito.
6. Entrega del acta al personal de la ONPE para su transmisión; el personero
   conserva su copia.
7. Las actas observadas o impugnadas se elevan al JEE.

### Flujo en el sistema

```
Personero / digitador                API                        BD
─────────────────────────────────────────────────────────────────────
digita el acta en el panel  →  POST /api/sv/actas/validar  →  (dry-run)
                             ←  hallazgos S0–S8
confirma y guarda           →  POST /api/sv/actas         →  sv_actas + sv_votos
                             ←  estado (CONTABILIZADA / OBSERVADA)
                             →  sv_auditoria (CREAR / MODIFICAR)
```

Rectificar un acta ya contabilizada exige rol `SUPER_ADMIN` o
`DIGITADOR_GLOBAL` **y** un motivo escrito; queda registrado en `sv_auditoria`
con el diff completo (valores anteriores y nuevos).

---

## 7. Endpoints

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `/api/sv/proceso` | público | Proceso y fórmulas |
| GET | `/api/sv/resumen` | público | KPIs, duelo, proyección (`?provincia=0401`) |
| GET | `/api/sv/provincias` | público | Resultado por provincia |
| GET | `/api/sv/distritos` | público | Resultado por distrito |
| GET | `/api/sv/mapa` | público | Ganador y avance por distrito (coroplético) |
| GET | `/api/sv/cobertura` | público | Mesas por local, ordenadas por lo que falta |
| GET | `/api/sv/actas` | público | Lista paginada (`estado`, `provincia`, `distrito`, `q`, `page`) |
| GET | `/api/sv/actas/{mesa}` | público | Ficha del acta + auditoría; si la mesa aún no tiene acta, devuelve local y distrito con los electores hábiles **en blanco** (el padrón no publica el dato por mesa) |
| GET | `/api/sv/normas` | público | Base legal, reglas y checklist |
| GET | `/api/sv/export/actas.csv` | público | Exportación para el acta de cómputo / JEE |
| POST | `/api/sv/actas/validar` | público | Validación previa (dry-run) |
| POST | `/api/sv/actas` | **sesión** | Registrar / rectificar acta |
| POST | `/api/sv/actas/{mesa}/foto` | **sesión** | Sube la foto del acta (multipart), la estandariza y devuelve `imagen_url` |

La lectura es pública a propósito: el escrutinio es público y la ONPE publica
sus resultados en abierto. La escritura exige sesión.

### Blindaje de la cédula

El proceso tiene **exactamente dos fórmulas**. Tanto la validación previa como
el registro rechazan (`422`) cualquier `candidato_id` que no pertenezca al
proceso: así una app móvil o un cliente antiguo de la primera vuelta no puede
inyectar votos de las otras 14 organizaciones en el cómputo del balotaje.

### Acta móvil (`/actas-sv.html`)

Página de campo, sin dependencias externas (carga sin internet en el local):
login con la cuenta del sistema, búsqueda de mesa por número, **dos casillas**
en el orden de la cédula, blancos/nulos/impugnados, total de votantes con
cuadre en vivo, foto del acta (opcional, como evidencia) y **cola offline**
en el teléfono si no hay señal. La PWA de la primera vuelta quedó archivada en
`frontend/legacy/actas-movil-primera-vuelta.html`.

---

## 8. Datos y modos

| Modo | Qué contiene | Cómo se carga |
|---|---|---|
| `REAL` | Sólo proceso y fórmulas. Ningún voto. | `python -m app.seed_sv` |
| `DEMO` | Conteo simulado sobre el padrón real (3.267 actas). | `python -m app.seed_sv --demo` |

En modo `DEMO` el tablero muestra una franja ámbar permanente: *"Los votos
cargados son una simulación… No son resultados oficiales de la ONPE"*. El modo
vive en `sv_procesos.modo` y viaja en cada respuesta de la API, así que no
puede "olvidarse" en el frontend.

### Modelo de la simulación (reproducible)

Para cada mesa se parte de los **votos reales de la primera vuelta** importados
en `onpe_votos` (1.586 mesas con acta). Los votos de las listas que no pasaron
se reparten 34 % a Zegarra y 28 % a Huisa; el 38 % restante engrosa blanco y
nulo. El resultado se comprime hacia el centro (factor 0,15) y se aplica un
sesgo provincial —Zegarra en la capital, Huisa en Caylloma (Majes) y
provincias— más un ruido determinista por número de mesa: la misma semilla
produce siempre el mismo conteo. Las actas observadas llevan un descuadre real
de 1 a 3 votos para ejercitar la regla S1.

Resultado de la simulación: **53,9 % vs 46,1 %**, con Zegarra ganando Arequipa,
Camaná, Castilla y Condesuyos, y Huisa ganando Caravelí, Caylloma, Islay y La
Unión — el mismo clivaje capital/provincias que describe la prensa local.

---

## 9. Para pasar a datos reales

1. `python -m app.seed_sv` (sin `--demo`) deja el proceso en modo `REAL` sin
   actas; si había demo: `--reset`.
2. Cargar las actas por `POST /api/sv/actas` desde el panel **Actas** o desde
   la PWA de campo.
3. Completar `sv_candidatos.vice_nombre` con la fórmula que publique el JNE.
4. Si se quiere comparar contra el portal, importar los resultados oficiales
   con el importador ONPE existente (`app/importar_onpe_actas.py`); la zona
   `onpe_*` es independiente y no se mezcla con `sv_*`.

---

## 10. Límites conocidos

- **Cifras de la primera vuelta**: los porcentajes que muestra el tablero son
  del conteo propio (parcial), no del cómputo oficial del JNE.
- **Vicegobernadores**: `NULL` hasta que el JNE publique la fórmula completa.
- **Actas del JEE**: el sistema las marca `ENVIADA_JEE` pero no modela el
  expediente ni la resolución; eso vive en el Jurado Electoral Especial.
- **Sin reparto de escaños**: en un balotaje no hay d'Hondt ni curules.
- **Un solo ámbito**: el proceso está fijado a Arequipa (`040000`). Otro
  departamento exige una fila nueva en `sv_procesos` y su padrón.
