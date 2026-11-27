/* Cómo se presenta un candidato a coordinador de colegio.
 *
 * Lo comparten la lista de mesas del distrito (asignación rápida en la fila del
 * local) y la pestaña «Coordinadores» (asignación desde el padrón de colegios).
 * Es el mismo desplegable: el coordinador puede ser un COORD_LOCAL, el
 * responsable del distrito o un personero del propio colegio.
 */
import type { SvCoordinador } from "./types";

export const ROL_CORTO: Record<string, string> = {
  COORD_LOCAL: "Coord. local",
  RESPONSABLE_DISTRITAL: "Resp. distrital",
  COORD_PROVINCIAL: "Coord. provincial",
  PERSONERO: "Personero",
};

/* Etiqueta del desplegable: en los personeros se añade su colegio (o «sin
 * local») para no confundir a dos personas del mismo distrito. */
export const etiquetaCandidato = (c: SvCoordinador) =>
  [
    c.nombre,
    ROL_CORTO[c.rol] ?? c.rol,
    c.rol === "PERSONERO" ? c.local ?? "sin local" : null,
    c.telefono,
  ]
    .filter(Boolean)
    .join(" · ");
