/* Contratos de la API de SEGUNDA VUELTA (`/api/sv`). */

/** Pestañas de la aplicación (se reflejan en el hash de la URL). */
export type SvTab = "sala" | "actas" | "cobertura" | "personeros" | "mapa" | "normas" | "usuarios";

export interface SvProceso {
  id: number;
  codigo: string;
  nombre: string;
  tipo: string;
  vuelta: number;
  ambito_ubigeo: string;
  ambito_nombre: string;
  fecha_jornada: string | null;
  estado: string;
  modo: "REAL" | "DEMO";
  norma_ref: string | null;
}

export interface SvCandidato {
  id: number;
  nombre: string;
  organizacion: string;
  dni: string | null;
  vice_nombre: string | null;
  cargo: string;
  color: string;
  symbol: string | null;
  foto_url: string | null;
  orden_cedula: number;
  votos_primera_vuelta: number | null;
  pct_primera_vuelta: number | null;
}

export interface SvProcesoOut {
  proceso: SvProceso;
  candidatos: SvCandidato[];
  estados_acta: string[];
}

export interface SvCandidatoResultado {
  candidato_id: number;
  nombre: string;
  organizacion: string;
  color: string;
  symbol: string | null;
  foto_url: string | null;
  orden_cedula: number;
  vice_nombre: string | null;
  votos: number;
  pct_validos: number;
  pct_emitidos: number;
  votos_primera_vuelta: number | null;
  pct_primera_vuelta: number | null;
}

export interface SvTotales {
  padron: number;
  con_acta: number;
  contabilizadas: number;
  observadas: number;
  enviadas_jee: number;
  anuladas: number;
  digitadas: number;
  pendientes: number;
  votantes: number;
  electores_habiles: number;
  votos_por_candidato: Record<string, number>;
  votos_validos: number;
  blancos: number;
  nulos: number;
  impugnados: number;
  no_validos: number;
  emitidos: number;
  participacion: number;
  ausentismo: number;
  avance_actas: number;
  avance_registradas: number;
  pct_blancos: number;
  pct_nulos: number;
  pct_impugnados: number;
}

export interface SvProyeccion {
  escenario: string;
  mesas_restantes: number;
  promedio_validos_por_mesa?: number;
  proyeccion?: Array<{
    candidato_id: number;
    nombre: string;
    votos_actuales: number;
    votos_proyectados: number;
  }>;
  margen_proyectado?: number;
  brecha_actual?: number;
  diferencia_neta_por_mesa?: number;
  mesas_para_empatar?: number;
  remontada_posible?: boolean;
  mensaje: string;
}

/** Ámbito que el servidor aplicó a esta sesión (permisos de lectura).
 * TOTAL = toda la región; LOCALES = coordinador de local; DISTRITO =
 * coordinador distrital; SIN_* = cuenta sin territorio asignado (no ve datos). */
export interface SvAlcance {
  alcance:
    | "TOTAL"
    | "PROVINCIA"
    | "DISTRITO"
    | "LOCALES"
    | "TERRITORIO"
    | "SIN_ALCANCE"
    | "SIN_LOCAL";
  etiqueta: string;
  locales: number | null;
  locales_nombres?: string[];
  ubigeos: string[];
  filtro_ubigeo?: string | null;
}

export interface SvResumen {
  proceso: SvProceso;
  candidatos: SvCandidatoResultado[];
  totales: SvTotales;
  alcance: SvAlcance;
  ganador: { candidato_id: number; nombre: string; organizacion: string; color: string; votos: number } | null;
  segundo: { candidato_id: number; nombre: string; organizacion: string; color: string; votos: number } | null;
  diferencia: { votos: number; pp: number };
  empate: boolean;
  proyeccion: SvProyeccion;
}

export interface SvProvincia {

  ubigeo: string;
  provincia: string;
  mesas: number;
  contabilizadas: number;
  observadas: number;
  enviadas_jee: number;
  anuladas: number;
  pendientes: number;
  avance: number;
  votos_validos: number;
  ranking: Array<{
    candidato_id: number;
    nombre: string;
    organizacion: string;
    color: string;
    votos: number;
    pct: number;
  }>;
  ganador: {
    candidato_id: number;
    nombre: string;
    organizacion: string;
    color: string;
    votos: number;
    pct: number;
  } | null;
  diferencia: number;
}

export interface SvDistritoMapa {
  ubigeo: string;
  distrito: string;
  provincia: string;
  mesas: number;
  contabilizadas: number;
  avance: number;
  ganador: {
    candidato_id: number;
    nombre: string;
    color: string;
    votos: number;
    pct: number;
  } | null;
  diferencia: number;
}

/* Resultado por distrito (`GET /api/sv/distritos`): igual que el mapa, pero con
 * el ranking completo, para el desglose provincia → distrito de la sala. */
export interface SvDistritoResultado {
  ubigeo: string;
  distrito: string;
  provincia: string;
  mesas: number;
  contabilizadas: number;
  observadas: number;
  pendientes: number;
  avance: number;
  votos_validos: number;
  ranking: Array<{
    candidato_id: number;
    nombre: string;
    color: string;
    votos: number;
    pct: number;
  }>;
  ganador: {
    candidato_id: number;
    nombre: string;
    color: string;
    votos: number;
    pct: number;
  } | null;
  diferencia: number;
}

/* Avance por local de votación (`GET /api/sv/cobertura`): sirve para saber qué
 * locales están en cero y mandar refuerzo de digitadores. */
export interface SvCobertura {
  local_id: number;
  nombre: string;
  ubigeo: string;
  distrito: string;
  provincia: string;
  sector: string | null;
  mesas: number;
  con_acta: number;
  contabilizadas: number;
  observadas: number;
  pendientes: number;
  avance: number;
  nivel: "ROJO" | "AMBAR" | "VERDE";
}

/* Mesa del padrón que aún no tiene acta: bandeja de trabajo del digitador. */
export interface SvMesaPendiente {
  numero_mesa: string;
  ubigeo: string;
  distrito: string;
  provincia: string;
  local: string;
  sector: string | null;
  /* Sin acta no hay dato: el padrón no publica electores hábiles por mesa. */
  electores_habiles: number | null;
  estado: string;
}

export interface SvPendientesLista {
  total: number;
  page: number;
  page_size: number;
  paginas: number;
  items: SvMesaPendiente[];
}

export interface SvVotoActa {
  candidato_id: number;
  nombre: string;
  organizacion: string;
  color: string;
  votos: number;
  pct: number;
}

export interface SvActa {
  id: number;
  numero_mesa: string;
  ubigeo: string;
  distrito: string;
  provincia: string;
  local: string;
  /* En blanco hasta que el acta lo declare (`null`). */
  electores_habiles: number | null;
  total_votantes: number;
  blancos: number;
  nulos: number;
  impugnados: number;
  votos_validos: number;
  votos: SvVotoActa[];
  estado: string;
  diferencia: number;
  observacion: string | null;
  imagen_url: string | null;
  confirmada_doble: boolean;
  digitador_email: string | null;
  digitada_at: string | null;
  participacion_pct: number;
}

export interface SvActaLista {
  total: number;
  page: number;
  page_size: number;
  paginas: number;
  items: SvActa[];
}

export interface SvHallazgo {
  regla: string;
  severidad: "BLOQUEANTE" | "ADVERTENCIA" | "INFO";
  mensaje: string;
  diferencia: number | null;
}

export interface SvValidacion {
  numero_mesa: string;
  electores_habiles: number;
  /** Valor del padrón, para comparar con el del acta. */
  electores_habiles_padron?: number | null;
  estado_actual: string;
  consistente: boolean;
  estado_sugerido: string;
  puede_contabilizar: boolean;
  total_votantes: number;
  votos_validos: number;
  blancos: number;
  nulos: number;
  impugnados: number;
  suma_total: number;
  diferencia: number;
  participacion_pct: number;
  pct_blancos: number;
  pct_nulos: number;
  pct_impugnados: number;
  ganador_candidato_id: number | null;
  empate: boolean;
  hallazgos: SvHallazgo[];
}

export interface SvNormas {
  proceso: SvProceso | null;
  base_legal: Array<{ norma: string; aporte: string }>;
  reglas_acta: Array<{ codigo: string; regla: string; severidad: string }>;
  checklist_jornada: string[];
  plazos: string[];
}

/* Cobertura de personeros: cuántos hay, qué mesas cubren y cuántas faltan. */
export interface SvPersoneroCobertura {
  usuario_id: number;
  nombre: string;
  email: string;
  telefono: string | null;
  activo: boolean;
  mesas: number;
  asignaciones: number;
  presencias: number;
}

export interface SvPersoneroProvincia {
  ubigeo: string;
  provincia: string;
  mesas: number;
  cubiertas: number;
  faltan: number;
  cobertura: number;
}

/* Mismo dato de cobertura un nivel más abajo: el distrito. */
export interface SvPersoneroDistrito {
  ubigeo: string;
  distrito: string;
  provincia: string;
  mesas: number;
  cubiertas: number;
  faltan: number;
  cobertura: number;
}

export interface SvPersoneros {
  resumen: {
    cuentas_personero: number;
    personeros_asignados: number;
    asignaciones: number;
    mesas_total: number;
    mesas_cubiertas: number;
    mesas_sin_personero: number;
    cobertura: number;
    presencias: number;
  };
  personeros: SvPersoneroCobertura[];
  por_provincia: SvPersoneroProvincia[];
  por_distrito: SvPersoneroDistrito[];
}

/* El último escalón del embudo: la mesa concreta.
 *
 * El mapa dice en qué distrito falta gente; esta ficha dice en qué mesa, con
 * el local y el número que se lee en la puerta del aula. `cubierta` y
 * `personero` sólo vienen informados cuando se piden también las cubiertas.
 */
export interface SvPersoneroMesa {
  mesa_id: number;
  numero_mesa: string;
  electores_habiles: number | null;
  cubierta: boolean;
  personero: string | null;
  /* Id de la asignación activa: permite «Quitar» desde la lista de mesas
   * (POST /v1/campo/desasignar) sin otra consulta. */
  asignacion_id: number | null;
}

/* Cargo con el que una persona entra al equipo de campo: cubre mesas o queda
 * a cargo de un colegio entero. Son decisiones distintas de las mesas: un
 * coordinador de local puede además cubrir mesa, o no cubrir ninguna. */
export type SvCargoCampo = "PERSONERO" | "COORDINADOR_LOCAL";

/* El local agrupa las mesas. Sus totales son los del padrón, no los de la
 * página: `items` trae sólo las mesas que pasan el filtro. */
/* Coordinador del colegio: la cuenta que responde por esa IE el día de la
 * jornada. Cuelga del local, así que todos los personeros de la misma IE
 * comparten el mismo. */
export interface SvCoordinador {
  usuario_id: number;
  nombre: string;
  telefono: string | null;
  email: string | null;
  rol: string;
  /* Sólo en personeros: el colegio donde tienen sus mesas. null = todavía sin
   * local asignado; igual pueden coordinar uno. */
  local?: string | null;
}

export interface SvPersoneroLocal {
  venue_id: number;
  local: string;
  sector: string | null;
  direccion: string | null;
  ubigeo: string;
  distrito: string;
  provincia: string;
  mesas: number;
  cubiertas: number;
  faltan: number;
  /* Sin coordinador propio el colegio no está huérfano: responde el del
   * distrito, que es lo que ya muestra la ficha del personero. */
  coordinador: SvCoordinador | null;
  items: SvPersoneroMesa[];
}

export interface SvPersonerosMesas {
  /** Locales que cumplen el filtro (la paginación va por local). */
  total: number;
  page: number;
  page_size: number;
  paginas: number;
  ubigeo: string;
  mesas: number;
  cubiertas: number;
  faltan: number;
  locales: SvPersoneroLocal[];
}

/* Colegio con su coordinador: la unidad de la pestaña «Coordinadores».
 * El resumen describe el ámbito consultado, no la página, para que los
 * contadores de «con / sin coordinador» no cambien al filtrar o paginar. */
export interface SvColegioCoordinador {
  venue_id: number;
  local: string;
  sector: string | null;
  direccion: string | null;
  ubigeo: string;
  distrito: string;
  provincia: string;
  mesas: number;
  cubiertas: number;
  faltan: number;
  /* Personeros activos con al menos una mesa en este colegio. */
  personeros: number;
  coordinador: SvCoordinador | null;
}

export interface SvColegiosCoordinadores {
  total: number;
  page: number;
  page_size: number;
  paginas: number;
  ubigeo: string;
  resumen: {
    locales: number;
    con_coordinador: number;
    sin_coordinador: number;
    mesas: number;
    cubiertas: number;
    faltan: number;
  };
  locales: SvColegioCoordinador[];
}

/* Distrito del catálogo INEI: alimenta el alta de mesas fuera del padrón. */
export interface SvCatalogoDistrito {
  ubigeo: string;
  distrito: string;
  provincia: string;
}

/* Registro de personeros: ficha del alta con las dos caras del DNI. */
export interface SvPersoneroRegistro {
  usuario_id: number;
  nombre: string;
  /* Nombre y apellidos por separado: el formulario de edición los corrige
   * uno por uno y «nombre completo» no se puede partir sin adivinar. */
  nombres: string | null;
  apellidos: string | null;
  dni: string;
  /* null cuando el personero es sólo registro (no tiene cuenta). */
  email: string | null;
  telefono: string | null;
  activo: boolean;
  ubigeo: string | null;
  distrito: string | null;
  provincia: string | null;
  foto_dni_url: string | null;
  foto_dni_reverso_url: string | null;
  dni_foto_registrada_at: string | null;
  mesas: number;
  /* Local y mesas concretas del personero (vacío si aún no tiene asignación). */
  local: string | null;
  /* Local donde están sus mesas: es lo que preselecciona el editor. */
  venue_id: number | null;
  mesas_numeros: string[];
  /* Heredado del colegio: el personero no elige a su coordinador de local. */
  coordinador_local: SvCoordinador | null;
  /* Cargo en la jornada: cubre mesas o queda a cargo de un colegio. */
  rol?: string | null;
  cargo: SvCargoCampo;
  /* Colegios que tiene a cargo. Sólo el coordinador de local los tiene. */
  coordina_locales: string[];
  debe_cambiar_clave: boolean;
  creado_at: string | null;
}

export interface SvPersonerosRegistro {
  resumen: {
    registrados: number;
    con_foto: number;
    sin_foto: number;
    activos: number;
  };
  personeros: SvPersoneroRegistro[];
}

/* Lo que se puede corregir de una ficha ya creada. El DNI no: es la identidad
 * de la persona. El destino sí, porque el alta se hace en la puerta. */
export interface SvPersoneroEditarIn {
  nombres?: string;
  apellidos?: string;
  telefono?: string | null;
  activo?: boolean;
  /* `mesas` ausente = no tocar el destino; [] = dejarlo sin mesas. */
  venue_id?: number | null;
  mesas?: string[];
  /* Distrito del destino: mueve el alcance del personero cuando el colegio
   * nuevo está en otro distrito. Ausente = no tocar. */
  ubigeo?: string;
}

export interface SvPersoneroEditado {
  usuario_id: number;
  nombre: string;
  dni: string;
  email: string;
  telefono: string | null;
  activo: boolean;
  /* Cuántas mesas quedaron asignadas, o null si el destino no se tocó. */
  mesas_asignadas: number | null;
  /* Distrito en el que quedó el personero después de la edición. */
  ubigeo?: string | null;
}

/* Consulta del nombre por DNI. `disponible: false` significa «no hay proveedor
 * o no respondió»: el alta sigue a mano, no es un error de la pantalla. */
export interface SvConsultaDni {
  disponible: boolean;
  dni?: string;
  nombres: string | null;
  apellidos: string | null;
  motivo?: string;
}

/* Alta de personero: email y clave son opcionales (el servidor los genera).
 * El local y las mesas también: si llegan, la cuenta nace ya asignada. */
export interface SvPersoneroIn {
  nombres: string;
  apellidos: string;
  dni: string;
  telefono?: string | null;
  ubigeo: string;
  /* Cargo en la jornada. El coordinador de local exige `venue_id`. */
  cargo?: SvCargoCampo;
  venue_id?: number | null;
  /* Vacío = la ficha nace sin mesas (coordinador que sólo coordina). */
  numeros_mesa?: string[];
  /* Autoriza mover el colegio a este coordinador aunque ya tenga otro. */
  reemplazar_coordinador?: boolean;
}

export interface SvPersoneroCreado {
  usuario_id: number;
  nombre: string;
  dni: string;
  /* Sin correo: el alta no crea credenciales. */
  email: string | null;
  telefono: string | null;
  rol: string;
  cargo?: SvCargoCampo;
  ubigeo: string;
  distrito: string | null;
  provincia: string | null;
  venue_id: number | null;
  local: string | null;
  /* Colegio que quedó a su cargo (sólo coordinador de local). */
  coordina_local?: string | null;
  mesas_asignadas: number;
  sin_acceso: boolean;
  foto_dni_url: string | null;
  foto_dni_reverso_url: string | null;
}

/* Mesa de un local con su estado de asignación (`/api/v1/campo/mesas-local`). */
export interface SvMesaLocal {
  id: number;
  numero_mesa: string;
  electores_habiles: number | null;
  estado: string;
  asignacion_id: number | null;
  asignado_a: string | null;
  asignado_a_id: number | null;
  tipo: string | null;
  es_del_personero: boolean;
}

/* Alta administrativa de una mesa que el padrón descargado no trae. */
export interface SvMesaIn {
  numero_mesa: string;
  ubigeo: string;
  local: string;
  electores_habiles: number | null;
  sector?: string | null;
  direccion?: string | null;
  venue_id?: number | null;
}

export interface SvActaIn {
  numero_mesa: string;
  votos: Record<string, number>;
  blancos: number;
  nulos: number;
  impugnados: number;
  total_votantes: number | null;
  /** Electores hábiles del acta física; si falta, el backend usa el padrón. */
  electores_habiles?: number | null;
  imagen_url: string | null;
  confirmada_doble: boolean;
  contabilizar: boolean;
  motivo?: string | null;
}
