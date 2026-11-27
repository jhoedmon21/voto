# Manual de uso — Cómputo electoral Arequipa 2026

**Segunda elección regional (balotaje) · 6 de diciembre de 2026**

Este manual explica la aplicación pantalla por pantalla: qué muestra cada
sección, qué puede hacer cada rol, cómo se registra un acta, cómo se cargan los
Excel de la jornada y qué significan las reglas que deciden si un acta suma al
cómputo. Las capturas son de la aplicación real con la cuenta de administrador;
las pantallas con datos personales (personeros y usuarios) se capturaron con
DNI, correos y teléfonos difuminados.

- [Video del recorrido](video/recorrido.mp4) (30 s, sin audio)
- [Diapositivas para presentar](diapositivas.html) (abrir en el navegador; `←` `→` para avanzar, `N` para las notas del expositor)

---

## 1. Qué es y cómo está organizada

La aplicación es la sala de cómputo del balotaje regional de Arequipa. Concentra
tres cosas que en la jornada suelen estar separadas: **digitación de actas**,
**validación normativa** (reglas S0–S9) y **resultados territoriales** con el
alcance de cada usuario.

El menú lateral se agrupa en tres bloques:

| Bloque | Sección | Para qué |
|---|---|---|
| Cómputo | **Sala de cómputo** | Marcador en vivo, indicadores, resultado por provincia y distritos reñidos |
| Cómputo | **Actas** | Registrar, rectificar y auditar actas; plantilla y carga de Excel |
| Territorio | **Cobertura** | Qué locales tienen acta y cuántas mesas faltan por contar |
| Territorio | **Personeros** | Cobertura del equipo, acreditación y colegios sin coordinador |
| Territorio | **Mapa** | Quién gana cada distrito al corte |
| Sistema | **Normas ONPE** | Base legal, reglas del acta y checklist de la jornada |
| Sistema | **Usuarios** | Altas, claves, alcance territorial y estado de las cuentas |

Abajo del menú están **Acta móvil** (la misma digitación en el teléfono, en el
local de votación) y la tarjeta de la sesión, con el botón para cerrar sesión.

> El sistema es un cómputo propio: **no es el cómputo oficial de la ONPE**.

---

## 2. Roles y alcance

El alcance se resuelve **en el servidor**: no es un filtro de la pantalla. Un
coordinador ve sus totales, no los de la región, y las escrituras fuera de su
territorio se rechazan aunque se teclee el número de mesa.

| Rol | Qué ve | Qué puede hacer |
|---|---|---|
| **Super Admin** | Toda la región | Todo: rectificar actas contabilizadas (con motivo), dar de alta mesas, gestionar usuarios |
| **Digitador Global** | Toda la región | Digitar y rectificar cualquier acta, plantilla completa; **no** administra cuentas |
| **Coord. Provincial** | Su provincia | Digitar en su provincia, gestionar usuarios y personeros de su ámbito |
| **Coord. Distrital** | Su distrito | Digitar en su distrito, gestionar usuarios y personeros de su distrito |
| **Coord. Local** | Sólo sus colegios | Digitar las actas de sus locales; sin acceso a Usuarios |
| **Personero / Delegado de mesa** | Sólo sus mesas asignadas | Digitar el acta de sus mesas (normalmente desde el teléfono) |

Reglas de alcance que conviene tener presentes:

- Un **coordinador de local sin colegio asignado no ve nada**: la pantalla lo
  explica («Sin colegio asignado todavía») en vez de mostrar ceros opacos.
- La lectura está recortada **y** la escritura también: acta, foto y validación
  de una mesa ajena responden `403`.
- El **Excel no depende del filtro de pantalla**: se puede generar por distrito
  y cargar archivos de cualquier distrito, porque cada fila se resuelve por su
  número de mesa.

---

## 3. Acceso

![Pantalla de acceso](img/01-acceso.png)

1. Abrir la dirección del sistema y escribir el **correo institucional** y la
   **contraseña** asignados por el administrador de tu ámbito.
2. «Entrar al cómputo». La sesión dura **12 horas** y se cierra sola al expirar.
3. Si aparece «Tu sesión venció o se cerró desde otro equipo», descartá el aviso
   y volvé a entrar.

No hay registro público: las cuentas las crea un administrador o un coordinador
de tu territorio. Cuando una cuenta se crea o se le restablece la clave, queda
marcada como **clave inicial** y el panel de Usuarios lo indica.

---

## 4. Sala de cómputo

![Sala de cómputo](img/02-sala-computo.png)

Es la pantalla que se deja abierta el día de la jornada, incluso en un televisor
(«Modo pantalla»).

- **Marcador**: los dos candidatos con su porcentaje de votos válidos, la
  diferencia en puntos y el reparto de votos válidos. Sólo aparecen los **votos
  válidos**; blancos, nulos e impugnados van aparte.
- **Indicadores del cómputo**: contabilizadas sobre el padrón, participación,
  votos válidos, blancos, observadas y enviadas al JEE. Si las actas no declaran
  electores hábiles, la participación se muestra «—» en vez de un 0 % falso.
- **Resultado por provincia**: al hacer clic en una provincia se abren sus
  distritos con avance, votos y ganador con ventaja.
- **Distritos más reñidos**: donde cada acta que falta puede cambiar el ganador.
- **En vivo**: refresco automático del cómputo. El botón circular fuerza una
  actualización y el ícono de descarga baja las actas en CSV.
- **Cargar acta**: acceso directo al registro por número de mesa.

El encabezado declara el **corte** (hora del último cálculo) y el avance de
actas. Si el servidor no responde, la pantalla avisa y mantiene los últimos
datos recibidos.

---

## 5. Actas

### 5.1 Las dos bandejas y los filtros

![Actas · por cargar](img/03-actas-por-cargar.png)

Arriba, la tarjeta de **carga directa**: se escribe el número de mesa del padrón
y se abre el formulario. Debajo, los accesos al Excel y el alta de una mesa que
falte.

Los filtros por estado funcionan como bandejas de trabajo:

| Filtro | Qué muestra |
|---|---|
| **Todas** | Todas las actas registradas, con sus votos por candidato |
| **Por cargar** | Mesas del padrón que todavía no tienen acta (con el número de mesas pendientes en el menú) |
| **Contabilizadas** | Las que ya suman al cómputo |
| **Observadas** | Guardadas pero fuera del cómputo hasta resolverse |
| **Enviadas al JEE / Anuladas / Digitadas** | Estados de trámite |

Además se filtra por **provincia**, **distrito** y texto libre (número de mesa o
nombre del local). El botón **CSV** descarga la lista filtrada.

Cada fila de una mesa con acta permite **Ver** (detalle, auditoría y foto) y
**Rectificar**. La rectificación de un acta ya contabilizada exige rol global
(Super Admin o Digitador Global) y un **motivo**; queda auditada con el valor
anterior y el nuevo.

### 5.2 Registrar un acta a mano

![Formulario del acta](img/04-formulario-acta.png)

El formulario copia el acta de papel, en **orden de cédula** (casilla 1 arriba):

1. **Electores hábiles (opcional)**. El padrón descargado no publica este dato
   por mesa, así que la casilla nace vacía y puede quedar así. Sólo se llena si
   el acta impresa lo trae.
2. **Asistieron / No asistieron** se calculan: asistieron es el total de
   votantes que se escribe abajo; los ausentes son la diferencia con los
   electores hábiles, cuando ese dato existe.
3. **Votos de cada fórmula**, blancos, nulos, impugnados y **votantes que
   asistieron**. «Usar la suma de casillas» copia el total calculado.
4. **Cuadre en vivo**: la suma de casillas debe igualar el total del acta. Si no
   cuadra, el acta se guarda como **Observada** y no suma hasta resolverse.
5. **Foto del acta (opcional)**: se adjunta desde el teléfono o el archivo. El
   acta se contabiliza igual sin foto; la imagen se puede agregar después.
6. «Guardar acta». El sistema aplica las reglas S0–S9 y responde si quedó
   contabilizada o en qué estado.

> **Regla de oro**: el sistema guarda lo que dice el papel y controla la
> contabilización. No corrige ni promedia: marca y saca del cómputo.

### 5.3 Las reglas del acta (S0–S9)

| Código | Regla | Severidad |
|---|---|---|
| S0 | El acta no está toda en ceros | BLOQUEANTE |
| S1 | Σ votos + blancos + nulos + impugnados = total de votantes | ADVERTENCIA |
| S2 | Votantes ≤ electores hábiles **del acta** (sólo si el acta lo declara) | BLOQUEANTE |
| S3 | Ninguna casilla negativa | BLOQUEANTE |
| S4 | Una sola acta contabilizada por mesa (rectificación con rol global + motivo) | BLOQUEANTE |
| S5 | Foto ausente (opcional: se contabiliza igual) | ADVERTENCIA |
| S6 | Una fórmula con más del 90 % de votos válidos (exige doble confirmación) | ADVERTENCIA |
| S7 | Empate exacto en la mesa | ADVERTENCIA |
| S8 | Participación menor al 25 % de los electores del acta | ADVERTENCIA / BLOQUEANTE al contabilizar |
| S9 | Acta sin votos válidos (todo blanco/nulo) | INFO |

### 5.4 Excel: plantilla por distrito y carga masiva

El plan B de la jornada es capturar en Excel cuando la red o el teléfono fallan.

**Generar la plantilla**

1. Elegí **provincia** y/o **distrito** en los filtros de Actas.
2. «Plantilla Excel». El botón muestra el territorio (`Plantilla Excel · Cayma`)
   y el archivo se nombra con el distrito.
3. La hoja `actas` trae una fila por mesa, ordenada por provincia → distrito →
   local → mesa, con filtro en el encabezado y las columnas `NUMERO_MESA` y
   `LOCAL` congeladas. La hoja `LEEME` explica cada columna.

Columnas: `NUMERO_MESA`, `LOCAL`, `DISTRITO`, `PROVINCIA`,
`ELECTORES_HABILES` (opcional), `ESTADO` (informativa), una columna `VOTOS` por
fórmula, `BLANCOS`, `NULOS`, `IMPUGNADOS`, `VOTANTES`, `IMAGEN_URL`.

**Cargar**

1. «Cargar Excel» permite elegir **varios archivos a la vez** (.xlsx de hasta
   5 MB).
2. Cada archivo se sube completo, sin importar el distrito que esté filtrado en
   la pantalla: las filas se resuelven por número de mesa.
3. Al terminar se abre el **resumen consolidado por distrito**:

| Columna | Significado |
|---|---|
| Registradas | Filas con datos que se guardaron (contabilizadas u observadas) |
| Contabilizadas | Las que ya suman al cómputo |
| Sin contar | Filas del padrón que quedaron vacías en el Excel |
| Errores | Filas rechazadas (mesa inexistente, ya contabilizada, cifra inválida) |

Los errores se listan con **fila, mesa, distrito y archivo**. Un archivo
ilegible no detiene la tanda: se informa y los demás se cargan.

> Una mesa **ya contabilizada no se toca desde el Excel**: su rectificación es
> manual, con motivo, y queda auditada.

### 5.5 Alta de una mesa que no está en el padrón

Si la mesa existe en campo pero no en el padrón, «¿La mesa no está en el padrón?
Agregarla» (roles globales) pide número, distrito, local y, opcionalmente,
sector, dirección y electores hábiles. La mesa entra como **Por cargar** y se
puede digitar enseguida; queda registrada para el avance del cómputo.

---

## 6. Cobertura

![Cobertura de locales](img/05-cobertura.png)

Responde «¿qué locales ya tienen acta y a cuáles les falta?», provincia por
provincia:

- Cuatro indicadores: locales de votación, locales completos, locales en cero y
  mesas pendientes.
- Filtros por provincia y texto (IE, colegio, sector), y vistas **Con
  pendientes / En cero / Completos / Todos**.
- Una fila por local con distrito, mesas, contabilizadas, pendientes y barra de
  avance. Es la lista con la que se prioriza a quién llamar.

---

## 7. Personeros

![Personeros](img/06-personeros.png)

Tres pestañas:

- **Cobertura**: mesas cubiertas sobre el total, por provincia y por distrito,
  y la lista de locales con mesas sin personero.
- **Equipo**: fichas del personal acreditado (con foto del DNI), su distrito,
  sus mesas y el coordinador del colegio.
- **Colegios**: qué local tiene coordinador y cuáles no.

«Acreditar» da de alta a un personero: identidad, distrito, local y mesas. Un
personero es un **registro**, no una cuenta: no se le crea correo ni clave. Los
roles de coordinación pueden exportar la cobertura en PDF por distrito y por
provincia.

---

## 8. Mapa

![Mapa de ganadores](img/07-mapa.png)

Mapa de Arequipa coloreado por el ganador de cada distrito al corte, con el
porcentaje y la ventaja. Sirve para leer de un vistazo dónde se concentra cada
fórmula y qué distritos están todavía sin votos. Se llega también desde la Sala
(«Ver mapa»).

---

## 9. Normas ONPE

![Normas ONPE](img/08-normas.png)

La referencia normativa dentro del sistema:

- **Base legal** del balotaje (Ley 26859, Ley 27683, Ley 29490 y el reglamento).
- **Reglas del acta** S0–S9 con su severidad y efecto.
- **Checklist de la jornada**: instalación, sufragio, escrutinio y entrega.

Es la pantalla para resolver dudas el mismo día sin salir del sistema.

---

## 10. Usuarios y accesos

![Usuarios](img/09-usuarios.png)

Disponible para Super Admin, Coordinador Provincial y Coordinador Distrital.
Permite:

- **Listar y buscar** cuentas por nombre, correo, DNI o rol, con su alcance y
  estado (activa/inactiva, clave inicial).
- **Crear** una cuenta con nombres, apellidos, DNI, teléfono, correo, rol y
  alcance territorial. El DNI completa nombres y apellidos desde el servicio de
  identidad y avisa si ya tiene cuenta.
- **Editar el alcance** (provincia o distrito) y **activar/desactivar**.
- **Restablecer la clave** y compartir las credenciales por WhatsApp, o bajar el
  **Excel de contingencia** con las cuentas y sus claves respaldadas.

Un coordinador sólo puede crear cuentas **dentro de su jurisdicción** y de rol
igual o inferior; el servidor lo valida aunque la pantalla lo permita.

---

## 11. Acta móvil

![Acta móvil](img/10-acta-movil.png)

`/actas-sv.html` es la versión de teléfono para el local de votación. Se abre
desde el menú («Acta móvil») y usa la misma sesión y las mismas reglas:

1. Se escribe el **número de mesa** y se busca: muestra local, distrito,
   provincia y estado del acta.
2. Se digitan las dos casillas, blancos, nulos, impugnados y votantes.
3. Se adjunta la foto (opcional) y se guarda. El cuadre se ve en vivo.

Es la vía recomendada para personeros y coordinadores de local: evita cargar el
acta dos veces y funciona con pantalla de teléfono.

---

## 12. La jornada, paso a paso

1. **Antes**: verificar que cada coordinador y personero entra con su cuenta y ve
   su territorio (Sala → encabezado del alcance).
2. **Descargar** las plantillas por distrito y repartirlas como respaldo.
3. **Durante**: digitar en Acta móvil o en Actas; el acta queda contabilizada si
   cuadra y cumple S0–S9.
4. **Al cerrar cada local**: revisar Cobertura para ver qué mesas faltan.
5. **Consolidar**: cargar los Excel pendientes (varios a la vez) y revisar el
   resumen por distrito.
6. **Observadas**: resolverlas una por una; la rectificación de una
   contabilizada exige rol global y motivo.
7. **Cierre**: exportar el CSV de actas y el PDF de cobertura para el acta final.

---

## 13. Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| «Tu sesión venció» | Volver a entrar; la sesión dura 12 h |
| «No veo nada, todo en cero» | La cuenta no tiene territorio asignado: pedir el alcance a un coordinador |
| «La mesa está fuera de tu alcance» | Es una mesa de otro distrito o colegio; pedir el traslado del alcance |
| El acta queda **Observada** | Revisar el descuadre (S1) o la participación (S8); corregir y rectificar |
| «Ya está CONTABILIZADA» | La rectificación es manual, con rol global y motivo |
| El Excel rechaza filas | Leer el resumen: fila, mesa, distrito y motivo; corregir y volver a cargar sólo esas filas |
| La plantilla dice «descargá de nuevo» | Cambió la cédula o el número de columnas de votos: generar la plantilla actual |
| No aparece la foto del acta | Es opcional; se agrega después desde el detalle del acta |

---

## Anexo · Regenerar capturas y video

El recorrido se genera con Playwright sobre la aplicación en marcha:

```bash
cd backend
MANUAL_EMAIL=... MANUAL_PASS=... venv/Scripts/python.exe tools/capturar_manual.py
```

Deja las capturas en `docs/manual/img/` y el video en
`docs/manual/video/recorrido.webm`. El script sólo navega y lee: no escribe en
la base. Para el MP4 se convierte con ffmpeg:

```bash
ffmpeg -i docs/manual/video/recorrido.webm -c:v libx264 -pix_fmt yuv420p \
  -crf 24 -movflags +faststart docs/manual/video/recorrido.mp4
```
