/* Cliente HTTP del módulo de segunda vuelta.
 *
 * Lectura pública (resultados y actas), escritura con la sesión del sistema
 * (`sesion_computo`, la misma que usa el resto de la app). */
import { sesionExpirada, sesionGuardada } from "../api";
import type {
  SvActa, SvActaIn, SvActaLista, SvCatalogoDistrito, SvCobertura, SvConsultaDni,
  SvCoordinador,
  SvDistritoMapa,
  SvDistritoResultado, SvMesaIn, SvMesaLocal, SvNormas, SvPendientesLista,
  SvPersoneroCreado, SvPersoneroEditarIn, SvPersoneroEditado, SvPersoneroIn,
  SvColegiosCoordinadores,
  SvPersoneros, SvPersonerosMesas,
  SvPersonerosRegistro,
  SvProcesoOut, SvProvincia, SvResumen, SvValidacion,
} from "./types";

const BASE = "/api/sv";

/* Un 401 significa token vencido o revocado: no es un error de la pantalla,
 * es la sesión que se acabó. Se centraliza aquí para que ninguna vista quede
 * mostrando «Token inválido, expirado o revocado» como si fuera un fallo de
 * los datos. */
function sesionVencida(res: Response): void {
  if (res.status === 401) sesionExpirada();
}

/* Las lecturas van con la sesión: el servidor recorta los resultados al
 * ámbito del usuario (coordinador de local → sus colegios; distrital → su
 * distrito; globales → toda la región). Sin token, el backend responde 401. */
async function leer<T>(path: string): Promise<T> {
  const sesion = sesionGuardada();
  const res = await fetch(`${BASE}${path}`, {
    headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
  });
  sesionVencida(res);
  if (!res.ok) throw new Error(await mensajeError(res, "No se pudo leer el cómputo"));
  return res.json() as Promise<T>;
}

async function escribir<T>(path: string, body: unknown): Promise<T> {
  const sesion = sesionGuardada();
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(sesion ? { Authorization: `Bearer ${sesion.token}` } : {}),
    },
    body: JSON.stringify(body),
  });
  sesionVencida(res);
  if (!res.ok) throw new Error(await mensajeError(res, "No se pudo guardar el acta"));
  return res.json() as Promise<T>;
}

async function subirArchivo<T>(path: string, file: File): Promise<T> {
  const sesion = sesionGuardada();
  const datos = new FormData();
  datos.append("file", file);
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
    body: datos,
  });
  sesionVencida(res);
  if (!res.ok) throw new Error(await mensajeError(res, "No se pudo subir la foto"));
  return res.json() as Promise<T>;
}

/* Lectura con sesión: datos internos (correos del equipo de campo). */
async function leerPrivado<T>(path: string): Promise<T> {
  const sesion = sesionGuardada();
  const res = await fetch(`${BASE}${path}`, {
    headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
  });
  sesionVencida(res);
  if (!res.ok) throw new Error(await mensajeError(res, "No se pudo leer la cobertura"));
  return res.json() as Promise<T>;
}

/* PATCH y DELETE no encajan en `escribir` (que fija POST) ni en `leerPrivado`
 * (que no manda cuerpo), y las dos escrituras de la ficha los necesitan. */
async function enviar<T>(
  metodo: "PATCH" | "DELETE",
  path: string,
  body?: unknown
): Promise<T> {
  const sesion = sesionGuardada();
  const res = await fetch(`${BASE}${path}`, {
    method: metodo,
    headers: {
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(sesion ? { Authorization: `Bearer ${sesion.token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  sesionVencida(res);
  if (!res.ok) {
    throw new Error(await mensajeError(res, "No se pudo guardar el cambio"));
  }
  return res.json() as Promise<T>;
}

async function mensajeError(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* cuerpo no JSON */
  }
  return `${fallback} (${res.status})`;
}

export const svApi = {
  proceso: () => leer<SvProcesoOut>("/proceso"),
  resumen: (provincia?: string) =>
    leer<SvResumen>(`/resumen${provincia ? `?provincia=${provincia}` : ""}`),
  provincias: () => leer<SvProvincia[]>("/provincias"),
  distritos: () => leer<SvDistritoResultado[]>("/distritos"),
  cobertura: () => leer<SvCobertura[]>("/cobertura"),
  mapa: () => leer<SvDistritoMapa[]>("/mapa"),
  normas: () => leer<SvNormas>("/normas"),
  catalogoDistritos: () => leer<SvCatalogoDistrito[]>("/catalogo-distritos"),
  personeros: () => leerPrivado<SvPersoneros>("/personeros"),
  crearMesa: (body: SvMesaIn) =>
    escribir<{
      numero_mesa: string;
      ubigeo: string;
      distrito: string;
      provincia: string;
      local: string;
      electores_habiles: number | null;
      estado: string;
    }>("/mesas", body),
  exportarCsv: () => `${BASE}/export/actas.csv`,
  actas: (params: {
    estado?: string;
    provincia?: string;
    distrito?: string;
    q?: string;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.estado) qs.set("estado", params.estado);
    if (params.provincia) qs.set("provincia", params.provincia);
    if (params.distrito) qs.set("distrito", params.distrito);
    if (params.q) qs.set("q", params.q);
    qs.set("page", String(params.page ?? 1));
    qs.set("page_size", String(params.page_size ?? 50));
    return leer<SvActaLista>(`/actas?${qs.toString()}`);
  },
  pendientes: (params: {
    provincia?: string;
    distrito?: string;
    q?: string;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.provincia) qs.set("provincia", params.provincia);
    if (params.distrito) qs.set("distrito", params.distrito);
    if (params.q) qs.set("q", params.q);
    qs.set("page", String(params.page ?? 1));
    qs.set("page_size", String(params.page_size ?? 50));
    return leer<SvPendientesLista>(`/pendientes?${qs.toString()}`);
  },
  acta: (mesa: string) => leer<SvActa>(`/actas/${mesa}`),
  /* Excel de actas: la plantilla trae el padrón (una fila por mesa) para
   * capturar votos fuera del sistema; la carga registra en lote con las
   * mismas reglas ONPE que la digitación manual. */
  plantillaActas: async (params: {
    provincia?: string;
    distrito?: string;
  }): Promise<Blob> => {
    const qs = new URLSearchParams();
    if (params.distrito) qs.set("ubigeo", params.distrito);
    else if (params.provincia) qs.set("ubigeo", params.provincia.slice(0, 4));
    const sesion = sesionGuardada();
    const res = await fetch(
      `${BASE}/actas/plantilla.xlsx${qs.size ? `?${qs.toString()}` : ""}`,
      { headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {} }
    );
    sesionVencida(res);
    if (!res.ok) {
      throw new Error(await mensajeError(res, "No se pudo generar la plantilla"));
    }
    return res.blob();
  },
  importarActas: async (file: File): Promise<{
    registradas: number;
    contabilizadas: number;
    omitidas: number;
    errores: Array<{
      fila: number;
      mesa: string;
      ubigeo: string;
      distrito: string;
      error: string;
    }>;
    /** Consolidado del archivo por distrito (puede traer mesas de varios). */
    por_distrito: Array<{
      ubigeo: string;
      distrito: string;
      registradas: number;
      contabilizadas: number;
      omitidas: number;
      errores: number;
    }>;
  }> => {
    const sesion = sesionGuardada();
    const datos = new FormData();
    datos.append("archivo", file);
    const res = await fetch(`${BASE}/actas/importar`, {
      method: "POST",
      headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
      body: datos,
    });
    sesionVencida(res);
    if (!res.ok) {
      throw new Error(await mensajeError(res, "No se pudo cargar el Excel"));
    }
    return res.json();
  },
  subirFoto: (mesa: string, file: File) =>
    subirArchivo<{ numero_mesa: string; imagen_url: string; bytes: number }>(
      `/actas/${encodeURIComponent(mesa)}/foto`,
      file
    ),
  validar: (body: SvActaIn) => escribir<SvValidacion>("/actas/validar", body),
  registrar: (body: SvActaIn) =>
    escribir<{ acta: SvActa; validacion: SvValidacion; contabilizada: boolean }>("/actas", body),
  /* Registro de personeros: alta, listado con DNI y subida de cada cara. */
  personerosRegistro: () => leerPrivado<SvPersonerosRegistro>("/personeros/registro"),
  /* Mesas concretas sin personero: distrito (6 dígitos), provincia (4) o región. */
  personerosMesas: (params: {
    ubigeo?: string;
    soloFaltan?: boolean;
    q?: string;
    page?: number;
    pageSize?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.ubigeo) qs.set("ubigeo", params.ubigeo);
    qs.set("solo_faltan", params.soloFaltan === false ? "false" : "true");
    if (params.q) qs.set("q", params.q);
    qs.set("page", String(params.page ?? 1));
    qs.set("page_size", String(params.pageSize ?? 20));
    return leerPrivado<SvPersonerosMesas>(`/personeros/mesas?${qs.toString()}`);
  },
  /* Colegios con su coordinador: la pestaña «Coordinadores» parte del local,
   * no de la cuenta. El resumen es del ámbito, no de la página. */
  colegiosCoordinadores: (params: {
    ubigeo?: string;
    q?: string;
    sinCoordinador?: boolean;
    page?: number;
    pageSize?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.ubigeo) qs.set("ubigeo", params.ubigeo);
    if (params.q) qs.set("q", params.q);
    if (params.sinCoordinador) qs.set("sin_coordinador", "true");
    qs.set("page", String(params.page ?? 1));
    qs.set("page_size", String(params.pageSize ?? 25));
    return leerPrivado<SvColegiosCoordinadores>(`/locales?${qs.toString()}`);
  },
  /* Coordinador del colegio: candidatos del distrito y asignación al local.
   * Es del local, no del personero: se pone una vez y lo heredan todos los de
   * esa IE. Con `venueId` se suman los personeros que trabajan en ese local,
   * que también pueden quedar a cargo. `usuarioId: null` deja el colegio sin
   * coordinador propio. */
  coordinadoresLocal: (ubigeo: string, venueId?: number) => {
    const qs = new URLSearchParams({ ubigeo });
    if (venueId) qs.set("venue_id", String(venueId));
    return leerPrivado<{
      ubigeo: string;
      /* Quién responde hoy por el colegio: el alta lo usa para avisar antes
       * de reemplazarlo. */
      actual: SvCoordinador | null;
      coordinadores: SvCoordinador[];
    }>(`/locales/coordinadores?${qs.toString()}`);
  },
  asignarCoordinadorLocal: (venueId: number, usuarioId: number | null) =>
    enviar<{
      venue_id: number;
      local: string;
      ubigeo: string | null;
      coordinador: SvCoordinador | null;
    }>("PATCH", `/locales/${venueId}/coordinador`, { usuario_id: usuarioId }),
  /* Reporte imprimible de la cobertura de un distrito (A4, una línea por
   * colegio). Lo arma el servidor para que la impresión no dependa del
   * navegador ni de la hoja de estilos de turno. */
  personerosCoberturaPdf: async (
    ubigeo: string,
    soloFaltantes = false
  ): Promise<Blob> => {
    const sesion = sesionGuardada();
    const qs = new URLSearchParams({ ubigeo });
    if (soloFaltantes) qs.set("solo_faltantes", "true");
    const res = await fetch(`${BASE}/personeros/cobertura.pdf?${qs.toString()}`, {
      headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
    });
    sesionVencida(res);
    if (!res.ok) {
      throw new Error(await mensajeError(res, "No se pudo generar el reporte"));
    }
    return res.blob();
  },
  /* Consolidado de la provincia (A4 horizontal, una fila por distrito). Mismo
   * servidor y misma fuente de cifras que la hoja del distrito. */
  personerosCoberturaProvinciaPdf: async (provincia: string): Promise<Blob> => {
    const sesion = sesionGuardada();
    const qs = new URLSearchParams({ provincia });
    const res = await fetch(
      `${BASE}/personeros/cobertura-provincia.pdf?${qs.toString()}`,
      { headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {} }
    );
    sesionVencida(res);
    if (!res.ok) {
      throw new Error(await mensajeError(res, "No se pudo generar el resumen"));
    }
    return res.blob();
  },
  registrarPersonero: (body: SvPersoneroIn) =>
    escribir<SvPersoneroCreado>("/personeros", body),
  /* Corregir una cuenta ya creada: nombre mal traído del DNI, teléfono mal
   * dictado o bajarlo del equipo sin perder su historial. */
  editarPersonero: (id: number, body: SvPersoneroEditarIn) =>
    enviar<SvPersoneroEditado>("PATCH", `/personeros/${id}`, body),
  /* Borrado definitivo. El servidor lo rechaza si hay check-ins registrados:
   * ahí el camino es desactivar. */
  eliminarPersonero: (id: number) =>
    enviar<{ ok: boolean; eliminado: string; mesas_liberadas: number }>(
      "DELETE",
      `/personeros/${id}`
    ),
  /* Nombre del DNI. El servidor siempre responde 200 y distingue el caso por
   * `disponible`/`motivo`; un 404 aquí es que la ruta no existe (servidor
   * viejo), no que el DNI falte. Ninguno de los dos rompe el alta. */
  consultaDni: async (dni: string): Promise<SvConsultaDni> => {
    const sesion = sesionGuardada();
    const res = await fetch(`${BASE}/personeros/consulta-dni?dni=${dni}`, {
      headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
    });
    sesionVencida(res);
    if (res.status === 404) {
      return {
        disponible: false,
        dni,
        nombres: null,
        apellidos: null,
        motivo: "sin_proveedor",
      };
    }
    if (!res.ok) {
      throw new Error(await mensajeError(res, "No se pudo consultar el DNI"));
    }
    return res.json() as Promise<SvConsultaDni>;
  },
  /* Mesas del local para el alta: permite dejar al personero ya asignado.
   * Sin sesión válida el vacío no significa "local sin mesas": se avisa. */
  mesasLocal: async (venueId: number): Promise<SvMesaLocal[]> => {
    const sesion = sesionGuardada();
    const res = await fetch(`/api/v1/campo/mesas-local?venue_id=${venueId}`, {
      headers: sesion ? { Authorization: `Bearer ${sesion.token}` } : {},
    });
    sesionVencida(res);
    if (!res.ok) {
      throw new Error(await mensajeError(res, "No se pudieron leer las mesas"));
    }
    return res.json() as Promise<SvMesaLocal[]>;
  },
  subirFotoDni: (usuarioId: number, cara: "anverso" | "reverso", file: File) =>
    subirArchivo<{
      usuario_id: number;
      cara: string;
      foto_url: string;
      bytes: number;
      registrada_at: string;
    }>(`/personeros/${usuarioId}/dni?cara=${cara}`, file),
};
