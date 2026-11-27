/* Personeros de la SEGUNDA VUELTA: cobertura, alta y fichas en una pantalla.
 *
 * Antes eran dos pestañas —«Personeros» y «Registrar personero»— y las dos
 * listaban el mismo universo: la primera, a quien tenía mesas; la segunda, a
 * todas las cuentas con su DNI. Un mismo equipo repartido en dos listas obliga
 * a cambiar de pantalla para responder una sola pregunta —*¿tengo gente, y
 * dónde falta?*—, así que aquí van juntas: la cobertura arriba, el alta en un
 * bloque que se abre cuando se necesita y, debajo, una única lista con las
 * mesas, las presencias y las dos caras del DNI de cada personero.
 *
 * La lista se arma con `/personeros/registro` (todas las cuentas PERSONERO del
 * alcance, tengan o no mesas) y se completa con `/personeros` (asignaciones y
 * presencias por usuario). Las mesas vienen de la propia ficha, de modo que si
 * el endpoint de cobertura falla la lista sigue siendo correcta.
 *
 * El alta es un acto de campo: se hace con el DNI en la mano, en la puerta del
 * local. Por eso pide lo mínimo y dedica un bloque a la foto del DNI. El
 * personero se registra primero y las fotos se suben después; si una foto
 * falla, la ficha permite reintentar sin reescribir nada. No se crean
 * credenciales: el personero no inicia sesión.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  Check,
  ChevronRight,
  CreditCard,
  Eye,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { ROLES_GLOBALES, ROLES_REGISTRAN_PERSONEROS, sesionGuardada } from "../api";
import { svApi } from "./api";
import type {
  SvCargoCampo,
  SvCobertura,
  SvCoordinador,
  SvDistritoResultado,
  SvMesaLocal,
  SvPersoneroCreado,
  SvPersoneroRegistro,
  SvPersoneros,
  SvPersonerosRegistro,
} from "./types";
import EncabezadoPagina from "./EncabezadoPagina";
import CoberturaDistrito from "./CoberturaDistrito";
import CoordinadoresColegio from "./CoordinadoresColegio";
import FichaPersonero from "./FichaPersonero";

const fmt = (n: number) => n.toLocaleString("es-PE");

const CAMPO =
  "h-10 w-full rounded-lg border border-[#D6D6D6] bg-white px-3 text-[12px] font-medium text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5 disabled:bg-[#F6F6F7] disabled:text-[#707070]";
const ETIQUETA = "fa-label mb-1.5 block";

const mensaje = (e: unknown) => (e instanceof Error ? e.message : String(e));

const prefijo = (ubigeo: string) => ubigeo.replace(/0+$/, "") || ubigeo;

const fechaCorta = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleDateString("es-PE", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "—";

const distritoDe = (p: SvPersoneroRegistro) =>
  p.distrito ?? p.provincia ?? p.ubigeo ?? "Sin distrito";

/* Descarga un blob con un nombre legible (patrón de las credenciales). */
function descargarBlob(blob: Blob, nombre: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

/* Ficha del alta + lo que sólo sabe la cobertura (asistencias). */
type FilaPersonero = SvPersoneroRegistro & {
  asignaciones: number;
  presencias: number;
};

/* El coordinador de colegio puede tener mesas o no. La ficha ya trae el cargo
 * y los colegios a su cargo, así que el filtro de la lista no pide nada más al
 * servidor. */
const esCoordinador = (p: FilaPersonero) =>
  p.cargo === "COORDINADOR_LOCAL" || p.coordina_locales.length > 0;

type Filtro = "todos" | "personeros" | "coordinadores" | "sin_dni" | "sin_mesas";

/* La lista del equipo se ordena por lo que se necesita en el momento: a quién
 * tiene más territorio, cómo se llama o dónde está. */
type Orden = "mesas" | "nombre" | "distrito";

/* Casilla de una cara del DNI: cámara o archivo, con vista previa. */
function CasillaDni({
  etiqueta,
  ayuda,
  previa,
  obligatoria,
  onArchivo,
  onQuitar,
}: {
  etiqueta: string;
  ayuda: string;
  previa: string | null;
  obligatoria?: boolean;
  onArchivo: (archivo: File) => void;
  onQuitar: () => void;
}) {
  return (
    <div className="rounded-xl border border-[#D6D6D6] bg-[#FAFAFC] p-2.5">
      <div className="flex items-center justify-between gap-2">
        <p className="fa-label">
          {etiqueta}
          {obligatoria && <span className="ml-1 text-[#C21C16]">*</span>}
        </p>
        {previa && (
          <button
            type="button"
            onClick={onQuitar}
            title="Quitar la foto"
            aria-label={`Quitar ${etiqueta}`}
            className="rounded-md p-1 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#C21C16]"
          >
            <Trash2 size={12} />
          </button>
        )}
      </div>
      <label className="mt-2 block cursor-pointer overflow-hidden rounded-lg border border-dashed border-[#C7C7CC] bg-white transition hover:border-[#1D1D1F]">
        <input
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          onChange={(e) => {
            const archivo = e.target.files?.[0];
            if (archivo) onArchivo(archivo);
            e.currentTarget.value = "";
          }}
        />
        {previa ? (
          <img src={previa} alt={etiqueta} className="h-32 w-full object-cover" />
        ) : (
          <span className="flex flex-col items-center gap-1 px-3 py-8 text-center">
            <Camera size={18} className="text-[#707070]" aria-hidden="true" />
            <span className="text-[11px] font-medium text-[#48484A]">
              Tomar foto o subir
            </span>
            <span className="text-[10px] leading-snug text-[#707070]">{ayuda}</span>
          </span>
        )}
      </label>
      {previa && (
        <label className="mt-1.5 flex cursor-pointer items-center justify-center gap-1 rounded-md py-1 text-[10px] font-medium text-[#48484A] transition hover:bg-[#F0F0F2]">
          <RefreshCw size={10} />
          Reemplazar
          <input
            type="file"
            accept="image/*"
            capture="environment"
            className="sr-only"
            onChange={(e) => {
              const archivo = e.target.files?.[0];
              if (archivo) onArchivo(archivo);
              e.currentTarget.value = "";
            }}
          />
        </label>
      )}
    </div>
  );
}

/* Miniatura de la fila: abre el visor o permite subir la cara que falta.
 * Es pequeña a propósito: catorce casillas grandes repetidas en la lista pesan
 * más que la información. La ficha lateral es la que muestra el DNI en grande. */
function MiniaturaDni({
  url,
  cara,
  subiendo,
  onVer,
  onArchivo,
}: {
  url: string | null;
  cara: "anverso" | "reverso";
  subiendo: boolean;
  onVer: () => void;
  onArchivo: (archivo: File) => void;
}) {
  const etiqueta = cara === "anverso" ? "Anverso" : "Reverso";
  if (url) {
    return (
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onVer();
        }}
        title={`Ver ${etiqueta.toLowerCase()} del DNI`}
        className="group relative h-10 w-[58px] shrink-0 overflow-hidden rounded-md bg-[#F0F0F2] ring-1 ring-[#D6D6D6]"
      >
        <img src={url} alt={`DNI ${etiqueta}`} className="h-full w-full object-cover" />
        <span className="absolute inset-0 flex items-center justify-center bg-[#1D1D1F]/55 opacity-0 transition group-hover:opacity-100">
          <Eye size={12} className="text-white" />
        </span>
        <span className="absolute inset-x-0 bottom-0 bg-[#1D1D1F]/60 py-px text-center text-[8px] font-medium text-white">
          {etiqueta}
        </span>
      </button>
    );
  }
  return (
    <label
      title={`Subir el ${etiqueta.toLowerCase()} del DNI`}
      onClick={(e) => e.stopPropagation()}
      className="flex h-10 w-[58px] shrink-0 cursor-pointer flex-col items-center justify-center gap-px rounded-md border border-dashed border-[#C7C7CC] bg-white text-[#707070] transition hover:border-[#1D1D1F] hover:text-[#1D1D1F]"
    >
      <input
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        disabled={subiendo}
        onChange={(e) => {
          const archivo = e.target.files?.[0];
          if (archivo) onArchivo(archivo);
          e.currentTarget.value = "";
        }}
      />
      {subiendo ? (
        <Loader2 size={12} className="animate-spin" />
      ) : (
        <>
          <CreditCard size={11} aria-hidden="true" />
          <span className="text-[8px] font-medium leading-none">+ {etiqueta}</span>
        </>
      )}
    </label>
  );
}

/* Cifra de la ficha: rótulo arriba, número en mono debajo. */
function Dato({ etiqueta, valor, sufijo }: { etiqueta: string; valor: number; sufijo?: string }) {
  return (
    <div className="min-w-[52px]">
      <p className="fa-label">{etiqueta}</p>
      <p className="mt-1 font-mono text-[14px] font-semibold tabular-nums text-[#1D1D1F]">
        {valor === 0 ? "—" : fmt(valor)}
        {valor > 0 && sufijo ? (
          <span className="ml-0.5 text-[10px] font-normal text-[#86868B]">{sufijo}</span>
        ) : null}
      </p>
    </div>
  );
}

interface Props {
  distritos: SvDistritoResultado[];
}

export default function PersonerosPanel({ distritos }: Props) {
  const sesion = sesionGuardada();
  const miRol = sesion?.usuario.rol ?? "";
  const miAlcance = sesion?.usuario.alcance_ubigeos ?? [];
  const esGlobal = ROLES_GLOBALES.includes(miRol);
  const puedeRegistrar = ROLES_REGISTRAN_PERSONEROS.includes(miRol);

  const [registro, setRegistro] = useState<SvPersonerosRegistro | null>(null);
  const [cobertura, setCobertura] = useState<SvPersoneros | null>(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [busqueda, setBusqueda] = useState("");
  const [filtro, setFiltro] = useState<Filtro>("todos");
  /* Dos tareas, dos pestañas: mirar la cobertura (dónde falta) y administrar el
   * equipo (quién está acreditado). Antes convivían en una página de 3 142 px. */
  const [vista, setVista] = useState<"cobertura" | "equipo" | "colegios">(
    "cobertura"
  );
  /* El contador de la pestaña lo manda su propio endpoint: el padrón de
   * colegios está acotado al alcance del usuario, no al de la región. */
  const [colegiosTotal, setColegiosTotal] = useState<number | null>(null);
  const onResumenColegios = useCallback(
    (r: { locales: number; sin_coordinador: number }) =>
      setColegiosTotal(r.locales),
    []
  );
  /* Qué PDF se está generando, por destino: `040112` o el prefijo `0401`. */
  const [bajandoPdf, setBajandoPdf] = useState<string | null>(null);

  const [abierto, setAbierto] = useState(false);
  const [nombres, setNombres] = useState("");
  const [apellidos, setApellidos] = useState("");
  const [dni, setDni] = useState("");
  const [telefono, setTelefono] = useState("");
  const [ubigeo, setUbigeo] = useState("");
  const [venueId, setVenueId] = useState("");
  /* Cargo con el que se acredita: personero de mesa o coordinador del colegio.
   * En la puerta se acredita a la misma persona para las dos cosas, así que el
   * cargo se pregunta aquí en vez de mandar a una segunda pantalla. */
  const [cargo, setCargo] = useState<SvCargoCampo>("PERSONERO");
  /* Cubrir mesas es una decisión aparte del cargo: un coordinador de local
   * puede además tener mesas, o no tener ninguna. Arranca en el valor natural
   * de cada cargo —personero sí, coordinador no— y el operador lo cambia. */
  const [conMesas, setConMesas] = useState(true);
  /* Las dos fotos del DNI son evidencia opcional: ocupan media pantalla y casi
   * nunca se toman en el primer minuto, así que viven plegadas. */
  const [fotosAbiertas, setFotosAbiertas] = useState(false);
  /* Buscador de colegio: ~490 locales en 109 distritos no se recorren en una
   * lista; se escriben tres letras y se elige. */
  const [buscaLocal, setBuscaLocal] = useState("");
  /* El distrito suelto —persona acreditada antes de saber su colegio— está
   * detrás de un enlace para no ensuciar el camino normal. */
  const [distritoSuelto, setDistritoSuelto] = useState(false);
  /* Quién coordina hoy el colegio elegido: si ya hay alguien, el alta no lo
   * desplaza sin que se pida explícitamente. */
  const [coordActual, setCoordActual] = useState<SvCoordinador | null>(null);
  const [reemplazarCoord, setReemplazarCoord] = useState(false);
  const [cargandoCoord, setCargandoCoord] = useState(false);
  const [locales, setLocales] = useState<SvCobertura[]>([]);
  const [mesas, setMesas] = useState<SvMesaLocal[]>([]);
  const [mesasSel, setMesasSel] = useState<string[]>([]);
  const [cargandoMesas, setCargandoMesas] = useState(false);
  /* Lectura terminada (bien o mal): sin esto el estado vacío se confunde con
   * "todavía cargando" y con "falló la petición". */
  const [mesasListas, setMesasListas] = useState(false);
  const [mesasError, setMesasError] = useState<string | null>(null);
  const [intentoMesas, setIntentoMesas] = useState(0);
  /* La consulta del nombre: el único dato que se pide de más es el nombre, y
   * lo trae el DNI. */
  const [consulta, setConsulta] = useState<
    "idle" | "buscando" | "ok" | "sin_servicio" | "no_encontrado"
  >("idle");
  const nombreEditado = useRef(false);

  const [anverso, setAnverso] = useState<File | null>(null);
  const [reverso, setReverso] = useState<File | null>(null);
  const [previaAnverso, setPreviaAnverso] = useState<string | null>(null);
  const [previaReverso, setPreviaReverso] = useState<string | null>(null);

  const [enviando, setEnviando] = useState(false);
  const [paso, setPaso] = useState<string | null>(null);
  const [creado, setCreado] = useState<SvPersoneroCreado | null>(null);
  const [visor, setVisor] = useState<SvPersoneroRegistro | null>(null);
  /* Ficha lateral: la fila de la lista abre a la persona, no a su DNI. */
  const [ficha, setFicha] = useState<FilaPersonero | null>(null);
  const [orden, setOrden] = useState<Orden>("mesas");
  const [subiendo, setSubiendo] = useState<string | null>(null);
  /* Gestión de una cuenta ya creada: corregirla o sacarla del equipo. Van en
   * diálogos propios y no dentro de la ficha para que el borrado nunca quede
   * a un clic de las acciones de todos los días. */
  const [editando, setEditando] = useState<FilaPersonero | null>(null);
  const [borrando, setBorrando] = useState<FilaPersonero | null>(null);
  const [eNombres, setENombres] = useState("");
  const [eApellidos, setEApellidos] = useState("");
  const [eTelefono, setETelefono] = useState("");
  const [eActivo, setEActivo] = useState(true);
  /* Destino en el editor: el alta se hace en la puerta y el colegio o los
   * números salen mal. Se guarda aparte del alta para no mezclar formularios.
   * El distrito va primero porque el colegio nuevo puede estar en otro: en la
   * jornada una mesa se cae y hay que mandar gente al distrito de al lado. */
  const [eUbigeo, setEUbigeo] = useState("");
  const [eVenueId, setEVenueId] = useState("");
  const [eMesas, setEMesas] = useState<SvMesaLocal[]>([]);
  const [eMesasSel, setEMesasSel] = useState<string[]>([]);
  const [eCargandoMesas, setECargandoMesas] = useState(false);
  const [eMesasError, setEMesasError] = useState<string | null>(null);
  /* Sólo se manda el destino si el usuario lo tocó: así abrir y guardar sin
   * cambiar nada no reescribe asignaciones. */
  const [eDestinoTocado, setEDestinoTocado] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [errorGestion, setErrorGestion] = useState<string | null>(null);
  /* Borrar una cuenta es irreversible y en la lista las filas se parecen: se
   * pide el DNI escrito a mano para que el botón rojo no se pulse por error. */
  const [confirmacionDni, setConfirmacionDni] = useState("");

  /* Los dos endpoints describen el mismo equipo: si uno falla, el otro alcanza
   * para pintar la pantalla (las mesas vienen también en la ficha). */
  const cargar = useCallback(async () => {
    setCargando(true);
    try {
      const [fichas, cob, localesCob] = await Promise.allSettled([
        svApi.personerosRegistro(),
        svApi.personeros(),
        svApi.cobertura(),
      ]);
      if (fichas.status === "fulfilled") setRegistro(fichas.value);
      if (cob.status === "fulfilled") setCobertura(cob.value);
      if (localesCob.status === "fulfilled") setLocales(localesCob.value);
      if (fichas.status === "rejected" && cob.status === "rejected") {
        setError(mensaje(fichas.reason));
      } else {
        setError(null);
      }
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  /* Colegios del alcance agrupados por distrito. El alta pide el colegio —que es
   * lo que el operador tiene delante, en la puerta— y de ahí sale el distrito.
   * Antes eran dos selects encadenados: un campo obligatorio de más y la fuente
   * del error «el local no pertenece al distrito elegido». */
  const gruposLocal = useMemo(() => {
    const enAlcance = (ub: string) =>
      esGlobal || miAlcance.some((a) => ub.startsWith(prefijo(a)));
    const porDistrito = new Map<string, SvCobertura[]>();
    for (const l of locales) {
      if (!enAlcance(l.ubigeo)) continue;
      const lista = porDistrito.get(l.ubigeo) ?? [];
      lista.push(l);
      porDistrito.set(l.ubigeo, lista);
    }
    return [...porDistrito.entries()]
      .map(([ub, lista]) => ({
        ubigeo: ub,
        distrito: lista[0].distrito,
        locales: [...lista].sort((a, b) => a.nombre.localeCompare(b.nombre)),
      }))
      .sort((a, b) => a.distrito.localeCompare(b.distrito));
  }, [locales, esGlobal, miAlcance]);

  /* Resultado de la búsqueda de colegio: por nombre o por distrito, y acotado
   * a ocho para que la decisión quepa en pantalla. */
  const resultadosLocal = useMemo(() => {
    const q = buscaLocal.trim().toLowerCase();
    if (!q) return [];
    return gruposLocal
      .flatMap((g) => g.locales)
      .filter((l) =>
        `${l.nombre} ${l.distrito}`.toLowerCase().includes(q)
      )
      .slice(0, 8);
  }, [gruposLocal, buscaLocal]);

  const localElegido = useMemo(
    () => locales.find((l) => String(l.local_id) === venueId) ?? null,
    [locales, venueId]
  );

  /* La cobertura dice cuántas mesas tiene el local; sirve para no confundir
   * un fallo de lectura con un local realmente vacío. */
  const localesRef = useRef<SvCobertura[]>([]);
  useEffect(() => {
    localesRef.current = locales;
  }, [locales]);

  /* Mesas del local elegido (con quién las tiene ya, para no duplicar). */
  useEffect(() => {
    setMesasSel([]);
    setMesasError(null);
    // Sin local, o con «no asignar mesas», no hay nada que leer: el alta puede
    // ser sólo del cargo (coordinador que no cubre mesa).
    if (!venueId || !conMesas) {
      setMesas([]);
      setMesasListas(false);
      setCargandoMesas(false);
      return;
    }
    let vigente = true;
    setCargandoMesas(true);
    setMesasListas(false);
    svApi
      .mesasLocal(Number(venueId))
      .then((filas) => {
        if (!vigente) return;
        setMesas(filas);
        const esperadas = localesRef.current.find(
          (l) => String(l.local_id) === venueId
        )?.mesas ?? 0;
        if (filas.length === 0 && esperadas > 0) {
          setMesasError(
            `El padrón reporta ${fmt(esperadas)} mesa(s) en este local y la lectura devolvió 0. Reintentá.`
          );
        }
      })
      .catch((e) => {
        if (vigente) {
          setMesas([]);
          setMesasError(mensaje(e));
        }
      })
      .finally(() => {
        if (vigente) {
          setCargandoMesas(false);
          setMesasListas(true);
        }
      });
    return () => {
      vigente = false;
    };
  }, [venueId, conMesas, intentoMesas]);

  /* Coordinador que ya responde por el colegio. Sólo se consulta cuando el
   * cargo es coordinador de local y hay colegio: es la única situación en la
   * que este dato cambia lo que se va a guardar. */
  useEffect(() => {
    setReemplazarCoord(false);
    if (cargo !== "COORDINADOR_LOCAL" || !venueId || !ubigeo) {
      setCoordActual(null);
      setCargandoCoord(false);
      return;
    }
    let vigente = true;
    setCargandoCoord(true);
    svApi
      .coordinadoresLocal(ubigeo, Number(venueId))
      .then((r) => {
        if (vigente) setCoordActual(r.actual ?? null);
      })
      .catch(() => {
        if (vigente) setCoordActual(null);
      })
      .finally(() => {
        if (vigente) setCargandoCoord(false);
      });
    return () => {
      vigente = false;
    };
  }, [cargo, venueId, ubigeo]);

  /* Sin ninguna cuenta, el alta es lo único que se puede hacer: se abre sola. */
  useEffect(() => {
    if (puedeRegistrar && registro && registro.personeros.length === 0) {
      setAbierto(true);
    }
  }, [puedeRegistrar, registro]);

  /* Vista previa de las fotos elegidas (se libera al cambiar o desmontar). */
  useEffect(() => {
    if (!anverso) {
      setPreviaAnverso(null);
      return;
    }
    const url = URL.createObjectURL(anverso);
    setPreviaAnverso(url);
    return () => URL.revokeObjectURL(url);
  }, [anverso]);

  useEffect(() => {
    if (!reverso) {
      setPreviaReverso(null);
      return;
    }
    const url = URL.createObjectURL(reverso);
    setPreviaReverso(url);
    return () => URL.revokeObjectURL(url);
  }, [reverso]);

  /* El visor y los cajones se cierran con Escape, como el resto de la app; el
   * visor manda cuando está encima, luego los diálogos de gestión y la ficha
   * antes que el alta. */
  useEffect(() => {
    if (!visor && !ficha && !abierto && !editando && !borrando) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (visor) {
        setVisor(null);
        return;
      }
      if (editando || borrando) {
        setEditando(null);
        setBorrando(null);
        setErrorGestion(null);
        return;
      }
      if (ficha) {
        setFicha(null);
        return;
      }
      setAbierto(false);
    };
    window.addEventListener("keydown", cerrar);
    return () => window.removeEventListener("keydown", cerrar);
  }, [visor, ficha, abierto, editando, borrando]);

  /* Distritos del alcance, agrupados por provincia para que la lista sea corta. */
  const gruposDistrito = useMemo(() => {
    const enAlcance = (ub: string) =>
      esGlobal || miAlcance.some((a) => ub.startsWith(prefijo(a)));
    const porProvincia = new Map<string, Array<{ ubigeo: string; texto: string }>>();
    for (const d of distritos) {
      if (!enAlcance(d.ubigeo)) continue;
      const acumulado = porProvincia.get(d.provincia) ?? [];
      acumulado.push({ ubigeo: d.ubigeo, texto: d.distrito });
      porProvincia.set(d.provincia, acumulado);
    }
    return [...porProvincia.entries()]
      .sort((a, b) => a[0].localeCompare(b[0]))
      .map(([provincia, lista]) => ({
        provincia,
        distritos: lista.sort((a, b) => a.texto.localeCompare(b.texto)),
      }));
  }, [distritos, esGlobal, miAlcance]);

  const totalDistritos = useMemo(
    () => gruposDistrito.reduce((n, g) => n + g.distritos.length, 0),
    [gruposDistrito]
  );

  /* Provincias que se pueden imprimir enteras: sólo aquellas cuyos distritos
   * caen por completo en el alcance. Un responsable distrital no puede —el
   * servidor también lo rechaza—, un coordinador provincial sí. */
  const provinciasPdf = useMemo(() => {
    const enAlcance = (ub: string) =>
      esGlobal || miAlcance.some((a) => ub.startsWith(prefijo(a)));
    const porPrefijo = new Map<string, { provincia: string; completa: boolean }>();
    for (const d of distritos) {
      const clave = d.ubigeo.slice(0, 4);
      const fila = porPrefijo.get(clave) ?? {
        provincia: d.provincia,
        completa: true,
      };
      fila.completa = fila.completa && enAlcance(d.ubigeo);
      porPrefijo.set(clave, fila);
    }
    return [...porPrefijo.entries()]
      .filter(([, f]) => f.completa)
      .map(([prefijoP, f]) => ({ prefijo: prefijoP, provincia: f.provincia }))
      .sort((a, b) => a.provincia.localeCompare(b.provincia));
  }, [distritos, esGlobal, miAlcance]);

  /* Una sola lista: la ficha manda (DNI, distrito) y la cobertura aporta las
   * presencias. Orden por mesas y luego por nombre: el equipo de campo primero. */
  const equipo = useMemo<FilaPersonero[]>(() => {
    const porId = new Map(
      (cobertura?.personeros ?? []).map((p) => [p.usuario_id, p])
    );
    return (registro?.personeros ?? [])
      .map((p) => {
        const c = porId.get(p.usuario_id);
        return {
          ...p,
          mesas: p.mesas || c?.mesas || 0,
          asignaciones: c?.asignaciones ?? 0,
          presencias: c?.presencias ?? 0,
        };
      })
      .sort((a, b) => b.mesas - a.mesas || a.nombre.localeCompare(b.nombre));
  }, [registro, cobertura]);

  const conDni = useMemo(
    () => equipo.filter((p) => p.foto_dni_url).length,
    [equipo]
  );
  const sinMesas = useMemo(
    () => equipo.filter((p) => p.mesas === 0).length,
    [equipo]
  );
  /* El cargo ya viene en la ficha: el filtro de la lista no necesita otra
   * petición. «Coordina» incluye a quien tiene colegios a cargo aunque su
   * cargo base sea PERSONERO. */
  const coordinadores = useMemo(
    () => equipo.filter(esCoordinador).length,
    [equipo]
  );
  const soloPersoneros = equipo.length - coordinadores;

  const lista = useMemo(() => {
    const q = busqueda.trim().toLowerCase();
    const filtrados = equipo.filter((p) => {
      if (filtro === "personeros" && esCoordinador(p)) return false;
      if (filtro === "coordinadores" && !esCoordinador(p)) return false;
      if (filtro === "sin_dni" && p.foto_dni_url) return false;
      if (filtro === "sin_mesas" && p.mesas > 0) return false;
      if (!q) return true;
      return `${p.nombre} ${p.dni} ${p.email ?? ""} ${p.distrito ?? ""} ${p.provincia ?? ""}`
        .toLowerCase()
        .includes(q);
    });
    const porNombre = (a: FilaPersonero, b: FilaPersonero) =>
      a.nombre.localeCompare(b.nombre, "es");
    if (orden === "nombre") return [...filtrados].sort(porNombre);
    if (orden === "distrito")
      return [...filtrados].sort(
        (a, b) => distritoDe(a).localeCompare(distritoDe(b), "es") || porNombre(a, b)
      );
    return [...filtrados].sort((a, b) => b.mesas - a.mesas || porNombre(a, b));
  }, [equipo, busqueda, filtro, orden]);

  /* La ficha se lee del equipo ya cargado: al subir una foto, el panel se
   * refresca solo en vez de quedarse con la copia que abrió el cajón. */
  const fichaActual = useMemo(
    () =>
      ficha ? equipo.find((p) => p.usuario_id === ficha.usuario_id) ?? ficha : null,
    [equipo, ficha]
  );

  /* Provincias con más faltantes primero: la tabla ordena la acción, no el mapa. */
  const cambiarDni = (valor: string) => {
    setDni(valor.replace(/\D/g, "").slice(0, 8));
  };

  /* Elegir colegio fija también el distrito: es el mismo dato, pedido una sola
   * vez. Quitar el colegio lo borra, para que el distrito se elija a mano. */
  const elegirLocal = (valor: string) => {
    setVenueId(valor);
    setBuscaLocal("");
    if (!valor) {
      setUbigeo("");
      return;
    }
    setDistritoSuelto(false);
    const local = locales.find((l) => String(l.local_id) === valor);
    if (local) setUbigeo(local.ubigeo);
  };

  /* Cambiar de cargo cambia lo que se espera de la persona: un personero cubre
   * mesas, un coordinador responde por el colegio. El valor por defecto de
   * «mesas» sigue al cargo, y el operador lo puede corregir después. */
  const cambiarCargo = (nuevo: SvCargoCampo) => {
    setCargo(nuevo);
    setConMesas(nuevo === "PERSONERO");
  };

  const limpiar = () => {
    setNombres("");
    setApellidos("");
    setDni("");
    setTelefono("");
    setUbigeo("");
    setVenueId("");
    setMesasSel([]);
    setMesasError(null);
    setCargo("PERSONERO");
    setConMesas(true);
    setFotosAbiertas(false);
    setBuscaLocal("");
    setDistritoSuelto(false);
    setCoordActual(null);
    setReemplazarCoord(false);
    setAnverso(null);
    setReverso(null);
    setError(null);
    setConsulta("idle");
    nombreEditado.current = false;
  };

  const registrar = async () => {
    setError(null);
    setAviso(null);
    if (!/^\d{8}$/.test(dni)) return setError("El DNI debe tener 8 dígitos.");
    if (!nombres.trim() || !apellidos.trim())
      return setError("Nombres y apellidos son obligatorios.");
    // El coordinador es del colegio: sin colegio no hay nada que coordinar.
    if (cargo === "COORDINADOR_LOCAL" && !venueId)
      return setError("Un coordinador de local necesita el colegio que va a coordinar.");
    if (!ubigeo)
      return setError("Elegí el colegio; si todavía no tiene, elegí el distrito.");
    if (
      cargo === "COORDINADOR_LOCAL" &&
      coordActual &&
      !reemplazarCoord
    )
      return setError(
        `${coordActual.nombre} ya coordina este local. Confirmá el reemplazo para poner a esta persona a cargo.`
      );

    setEnviando(true);
    try {
      setPaso("Creando la cuenta…");
      const nuevo = await svApi.registrarPersonero({
        nombres: nombres.trim(),
        apellidos: apellidos.trim(),
        dni,
        telefono: telefono.trim() || null,
        ubigeo,
        cargo,
        venue_id: venueId ? Number(venueId) : null,
        // Lista vacía = sin mesas. El interruptor vive sólo en la pantalla.
        numeros_mesa: venueId && conMesas ? mesasSel : [],
        reemplazar_coordinador: reemplazarCoord,
      });

      const fallidas: string[] = [];
      if (anverso) {
        setPaso("Subiendo el anverso del DNI…");
        try {
          await svApi.subirFotoDni(nuevo.usuario_id, "anverso", anverso);
        } catch (e) {
          fallidas.push(`anverso (${mensaje(e)})`);
        }
      }
      if (reverso) {
        setPaso("Subiendo el reverso del DNI…");
        try {
          await svApi.subirFotoDni(nuevo.usuario_id, "reverso", reverso);
        } catch (e) {
          fallidas.push(`reverso (${mensaje(e)})`);
        }
      }

      setCreado(nuevo);
      limpiar();
      setAbierto(false);
      // Quien acaba de dar de alta viene a ver a su gente: se le deja en la
      // lista del equipo, no en el mapa de cobertura, que es donde estaba.
      setVista("equipo");
      if (fallidas.length) {
        setAviso(
          `La ficha quedó registrada, pero no se pudo subir: ${fallidas.join(", ")}. Reintentá desde la ficha del personero.`
        );
      }
      await cargar();
    } catch (e) {
      setError(mensaje(e));
    } finally {
      setEnviando(false);
      setPaso(null);
    }
  };

  /* Los PDF dejaron de ser una tarjeta con dos desplegables: se piden desde el
   * lugar donde ya estás mirando —el distrito abierto o la provincia filtrada—.
   * La hoja del distrito va completa (cubiertas y sin cubrir): es el papel que
   * se lleva a la reunión, no el filtro de la pantalla. */
  const descargarDistrito = async (ubigeo: string) => {
    setBajandoPdf(ubigeo);
    setError(null);
    try {
      const pdf = await svApi.personerosCoberturaPdf(ubigeo, false);
      descargarBlob(pdf, `cobertura-personeros-${ubigeo}.pdf`);
    } catch (e) {
      setError(mensaje(e));
    } finally {
      setBajandoPdf(null);
    }
  };

  const descargarProvincia = async (prefijoP: string) => {
    setBajandoPdf(prefijoP);
    setError(null);
    try {
      const pdf = await svApi.personerosCoberturaProvinciaPdf(prefijoP);
      descargarBlob(pdf, `cobertura-personeros-${prefijoP}.pdf`);
    } catch (e) {
      setError(mensaje(e));
    } finally {
      setBajandoPdf(null);
    }
  };

  const subirDesdeFicha = async (
    personero: SvPersoneroRegistro,
    cara: "anverso" | "reverso",
    archivo: File
  ) => {
    const llave = `${personero.usuario_id}-${cara}`;
    setSubiendo(llave);
    setError(null);
    setAviso(null);
    try {
      await svApi.subirFotoDni(personero.usuario_id, cara, archivo);
      setAviso(`Foto del ${cara} actualizada para ${personero.nombre}.`);
      await cargar();
    } catch (e) {
      setError(mensaje(e));
    } finally {
      setSubiendo(null);
    }
  };

  /* Abrir la edición con lo que ya hay escrito. Si un servidor viejo no manda
   * nombres y apellidos por separado, el campo de nombres arranca con el
   * nombre completo y el digitador lo reparte: mejor eso que un campo vacío. */
  const abrirEdicion = (p: FilaPersonero) => {
    setEditando(p);
    setErrorGestion(null);
    setENombres(p.nombres ?? p.nombre);
    setEApellidos(p.apellidos ?? "");
    setETelefono(p.telefono ?? "");
    setEActivo(p.activo);
    /* El destino arranca con lo que ya tiene: se corrige, no se reescribe. */
    setEUbigeo(p.ubigeo ?? "");
    setEVenueId(p.venue_id ? String(p.venue_id) : "");
    setEMesasSel(p.mesas_numeros ?? []);
    setEMesas([]);
    setEMesasError(null);
    setEDestinoTocado(false);
  };

  /* Locales del distrito elegido en el editor. El distrito se puede cambiar
   * aquí: el colegio nuevo puede estar en otro —una mesa se cae y hay que
   * mover gente al distrito de al lado— y el servidor mueve el alcance del
   * personero con él, para que no quede colgado del distrito viejo. */
  const localesEditando = useMemo(
    () =>
      locales
        .filter((l) => l.ubigeo === eUbigeo)
        .sort((a, b) => a.nombre.localeCompare(b.nombre)),
    [locales, eUbigeo]
  );

  /* Distritos que se pueden elegir: los del alcance, agrupados por provincia.
   * Si el personero ya está en uno que no cae en el alcance (lo movió alguien
   * con más jurisdicción), se agrega igual para no mostrarlo en blanco. */
  const gruposEditando = useMemo(() => {
    if (!eUbigeo) return gruposDistrito;
    const esta = gruposDistrito.some((g) =>
      g.distritos.some((d) => d.ubigeo === eUbigeo)
    );
    if (esta) return gruposDistrito;
    return [
      {
        provincia: "Distrito actual",
        distritos: [
          { ubigeo: eUbigeo, texto: editando?.distrito ?? eUbigeo },
        ],
      },
      ...gruposDistrito,
    ];
  }, [gruposDistrito, eUbigeo, editando?.distrito]);

  /* Mesas del local elegido en el editor. No limpia la selección: al abrir el
   * diálogo las mesas del personero ya están marcadas y hay que respetarlas. */
  useEffect(() => {
    if (!eVenueId) {
      setEMesas([]);
      setEMesasError(null);
      return;
    }
    let vigente = true;
    setECargandoMesas(true);
    setEMesasError(null);
    svApi
      .mesasLocal(Number(eVenueId))
      .then((filas) => {
        if (vigente) setEMesas(filas);
      })
      .catch((e) => {
        if (vigente) {
          setEMesas([]);
          setEMesasError(mensaje(e));
        }
      })
      .finally(() => {
        if (vigente) setECargandoMesas(false);
      });
    return () => {
      vigente = false;
    };
  }, [eVenueId]);

  const guardarEdicion = async () => {
    if (!editando) return;
    if (!eNombres.trim() || !eApellidos.trim()) {
      setErrorGestion("El nombre y los apellidos no pueden quedar vacíos.");
      return;
    }
    setGuardando(true);
    setErrorGestion(null);
    try {
      const hecho = await svApi.editarPersonero(editando.usuario_id, {
        nombres: eNombres.trim(),
        apellidos: eApellidos.trim(),
        telefono: eTelefono.trim() || null,
        activo: eActivo,
        /* Sólo viaja si se tocó: guardar sin cambios no reescribe el destino. */
        ...(eDestinoTocado
          ? {
              ubigeo: eUbigeo || undefined,
              venue_id: eVenueId ? Number(eVenueId) : null,
              mesas: eVenueId ? eMesasSel : [],
            }
          : {}),
      });
      setAviso(
        `Datos de ${eNombres.trim()} ${eApellidos.trim()} actualizados.` +
          (hecho.mesas_asignadas !== null
            ? hecho.mesas_asignadas
              ? ` Cubre ${hecho.mesas_asignadas} mesa(s).`
              : " Quedó sin mesas asignadas."
            : "")
      );
      setEditando(null);
      await cargar();
    } catch (e) {
      setErrorGestion(mensaje(e));
    } finally {
      setGuardando(false);
    }
  };

  const eliminarCuenta = async () => {
    if (!borrando) return;
    setGuardando(true);
    setErrorGestion(null);
    try {
      const hecho = await svApi.eliminarPersonero(borrando.usuario_id);
      setAviso(
        `${hecho.eliminado} se eliminó del registro` +
          (hecho.mesas_liberadas
            ? `; ${hecho.mesas_liberadas} mesa(s) volvieron a quedar sin personero.`
            : ".")
      );
      setBorrando(null);
      setFicha(null);
      await cargar();
    } catch (e) {
      setErrorGestion(mensaje(e));
    } finally {
      setGuardando(false);
    }
  };

  /* El servidor se niega a borrar cuando hay check-ins. En vez de dejar al
   * usuario con un error, se le ofrece la salida correcta en el mismo sitio. */
  const desactivarEnLugar = async () => {
    if (!borrando) return;
    setGuardando(true);
    setErrorGestion(null);
    try {
      await svApi.editarPersonero(borrando.usuario_id, { activo: false });
      setAviso(
        `${borrando.nombre} quedó desactivado: sale del equipo y conserva sus check-ins.`
      );
      setBorrando(null);
      await cargar();
    } catch (e) {
      setErrorGestion(mensaje(e));
    } finally {
      setGuardando(false);
    }
  };

  const r = cobertura?.resumen;
  const sinAsignar = r ? r.personeros_asignados === 0 : false;
  const visorNombre = visor?.nombre ?? "";

  /* Cuatro cifras en una franja, no en tarjetas: el número manda y el color
   * sólo aparece cuando hay algo que hacer (faltantes en rojo, cero en verde). */
  const cifras = [
    {
      etiqueta: "Con mesas",
      valor: r?.personeros_asignados ?? 0,
      tono: "text-[#1D1D1F]",
    },
    {
      etiqueta: "Mesas cubiertas",
      valor: r?.mesas_cubiertas ?? 0,
      tono: "text-[#1D1D1F]",
    },
    {
      etiqueta: "Faltan",
      valor: r?.mesas_sin_personero ?? 0,
      tono: (r?.mesas_sin_personero ?? 0) > 0 ? "text-[#C21C16]" : "text-[#0E7A4A]",
    },
    {
      etiqueta: "Presencias",
      valor: r?.presencias ?? 0,
      tono: "text-[#1D1D1F]",
    },
  ];

  /* El cajón del alta se cierra sin borrar lo escrito: en la puerta se corta a
   * media ficha y se vuelve, y reescribir el DNI es el peor castigo. */
  const abrirAlta = () => {
    setFicha(null);
    setAbierto(true);
  };
  const cerrarAlta = () => {
    setAbierto(false);
  };

  /* El DNI es único: si ya está en el equipo, se avisa aquí y no al enviar. */
  const dniDuplicado = useMemo(
    () => (dni.length === 8 ? equipo.find((p) => p.dni === dni) ?? null : null),
    [equipo, dni]
  );

  /* Con 8 dígitos se le pide el nombre a RENIEC (vía el proveedor configurado).
   * Si el operador ya escribió el nombre, no se pisa; si el servicio no está,
   * el alta sigue a mano sin ruido. */
  useEffect(() => {
    if (dni.length !== 8 || dniDuplicado) {
      setConsulta("idle");
      return;
    }
    let vivo = true;
    setConsulta("buscando");
    const t = setTimeout(() => {
      svApi
        .consultaDni(dni)
        .then((r) => {
          if (!vivo) return;
          if (!r.disponible) {
            setConsulta(r.motivo === "no_encontrado" ? "no_encontrado" : "sin_servicio");
            return;
          }
          setConsulta("ok");
          if (!nombreEditado.current) {
            if (r.nombres) setNombres(r.nombres);
            if (r.apellidos) setApellidos(r.apellidos);
          }
        })
        .catch(() => {
          if (vivo) setConsulta("sin_servicio");
        });
    }, 350);
    return () => {
      vivo = false;
      clearTimeout(t);
    };
  }, [dni, dniDuplicado]);

  const opciones: Array<{ id: Filtro; texto: string; n: number }> = [
    { id: "todos", texto: "Todos", n: equipo.length },
    { id: "personeros", texto: "Personeros", n: soloPersoneros },
    { id: "coordinadores", texto: "Coordinadores", n: coordinadores },
    { id: "sin_dni", texto: "Sin DNI", n: equipo.length - conDni },
    { id: "sin_mesas", texto: "Sin mesas", n: sinMesas },
  ];

  return (
    <div className="space-y-5">
      <EncabezadoPagina
        kicker="Territorio · Acreditación"
        titulo="Personeros"
        descripcion="Dónde falta gente, quién está acreditado y qué colegios no tienen coordinador."
        acciones={
          puedeRegistrar ? (
            <button
              onClick={abrirAlta}
              className="flex h-9 items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3.5 text-[12px] font-semibold text-white transition hover:bg-[#333336]"
            >
              <UserPlus size={13} />
              Acreditar
            </button>
          ) : null
        }
      />

      {/* Dos tareas, dos pestañas. Cada una cabe en una pantalla. */}
      <div
        role="tablist"
        aria-label="Secciones de personeros"
        onKeyDown={(e) => {
          if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
          e.preventDefault();
          const tabs = ["cobertura", "equipo", "colegios"] as const;
          const i = tabs.indexOf(vista);
          const paso = e.key === "ArrowRight" ? 1 : -1;
          const siguiente = tabs[(i + paso + tabs.length) % tabs.length];
          setVista(siguiente);
          document.getElementById(`tab-${siguiente}`)?.focus();
        }}
        className="flex w-fit items-center gap-1 rounded-xl border border-[#E4E4E8] bg-white p-1"
      >
        {(
          [
            {
              id: "cobertura" as const,
              texto: "Cobertura",
              n: `${fmt(r?.mesas_cubiertas ?? 0)}/${fmt(r?.mesas_total ?? 0)}`,
            },
            { id: "equipo" as const, texto: "Equipo", n: String(equipo.length) },
            {
              id: "colegios" as const,
              texto: "Colegios",
              n: colegiosTotal === null ? "…" : String(colegiosTotal),
            },
          ]
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={vista === t.id}
            aria-controls={`panel-${t.id}`}
            onClick={() => setVista(t.id)}
            className={`flex h-8 items-center gap-2 rounded-lg px-3 text-[12px] transition ${
              vista === t.id
                ? "bg-[#1D1D1F] font-semibold text-white"
                : "font-medium text-[#6E6E73] hover:bg-[#F5F5F7] hover:text-[#1D1D1F]"
            }`}
          >
            {t.texto}
            <span
              className={`font-mono text-[10.5px] tabular-nums ${
                vista === t.id ? "text-white/60" : "text-[#A1A1A6]"
              }`}
            >
              {t.n}
            </span>
          </button>
        ))}
      </div>

      {/* Confirmación del alta. No hay credenciales que entregar: el
          personero es un registro del equipo, no una cuenta del sistema. */}
      {creado && (
        <section className="rounded-xl border border-[#CFE0D6] bg-[#F1F8F4] p-4">
          <div className="flex items-start gap-3">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#0E7A4A] text-white">
              <Check size={16} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold text-[#0B5F39]">
                {creado.nombre} registrado
              </p>
              <p className="mt-0.5 text-[11px] text-[#0E7A4A]">
                DNI {creado.dni}.{" "}
                {creado.cargo === "COORDINADOR_LOCAL"
                  ? "Queda a cargo del colegio"
                  : "Queda en el equipo con su distrito y sus mesas"}
                ; no se creó correo ni clave.
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <span className="rounded-md bg-[#E7F2EC] px-2 py-0.5 text-[10px] font-medium text-[#0E7A4A]">
                  {creado.distrito ?? creado.provincia ?? creado.ubigeo}
                </span>
                {creado.local && (
                  <span className="rounded-md bg-[#E7F2EC] px-2 py-0.5 text-[10px] font-medium text-[#0E7A4A]">
                    {creado.cargo === "COORDINADOR_LOCAL"
                      ? `Coordina ${creado.local}`
                      : creado.local}
                    {creado.mesas_asignadas
                      ? ` · ${creado.mesas_asignadas} mesa(s)`
                      : ""}
                  </span>
                )}
              </div>
            </div>
            <button
              onClick={() => setCreado(null)}
              aria-label="Cerrar confirmación"
              className="rounded-md p-1.5 text-[#0E7A4A] transition hover:bg-[#E7F2EC]"
            >
              <X size={15} />
            </button>
          </div>
        </section>
      )}

      {aviso && (
        <p className="flex items-start gap-2 rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-4 py-2.5 text-[12px] font-medium text-[#8A5410]">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" />
          {aviso}
        </p>
      )}
      {error && (
        <p
          role="alert"
          className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-4 py-2.5 text-[12px] font-medium text-[#C21C16]"
        >
          {error === "Not Found"
            ? "El servidor no tiene habilitado el registro de personeros. Reiniciá el API con la versión actual y volvé a intentar."
            : error}
        </p>
      )}

      {/* ------------------------- Cobertura ------------------------- */}
      {vista === "cobertura" && (
        <div
          id="panel-cobertura"
          role="tabpanel"
          aria-labelledby="tab-cobertura"
          className="space-y-5"
        >
          {/* Cifras en una franja: los cuatro números y la barra, sin tarjetas
              que empujen el mapa fuera de la primera pantalla. */}
          <section
            aria-label="Cobertura de mesas"
            className="rounded-2xl border border-[#E4E4E8] bg-white px-5 py-4 sm:px-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <div className="flex min-w-0 items-center gap-2">
                <h2 className="flex items-center gap-1.5 text-[14px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  <UserCheck size={15} className="text-[#86868B]" aria-hidden="true" />
                  Cobertura de mesas
                </h2>
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium tabular-nums ${
                    !r
                      ? "border-[#E4E4E8] bg-[#F6F6F7] text-[#6E6E73]"
                      : r.cobertura >= 80
                        ? "border-[#CFE0D6] bg-[#F1F8F4] text-[#0E7A4A]"
                        : r.cobertura >= 40
                          ? "border-[#EFE0C4] bg-[#FFF8E9] text-[#B26A00]"
                          : "border-[#F2D3D0] bg-[#FDF3F2] text-[#C21C16]"
                  }`}
                >
                  {r ? `${r.cobertura.toFixed(1)} %` : "—"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#86868B]">
                {fmt(r?.mesas_cubiertas ?? 0)} de {fmt(r?.mesas_total ?? 0)} mesas
                del padrón · {fmt(r?.cuentas_personero ?? 0)} fichas de personero
              </p>
            </div>

            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
              {cifras.map((c) => (
                <div key={c.etiqueta} className="min-w-0">
                  <dt className="fa-label truncate">{c.etiqueta}</dt>
                  <dd
                    className={`mt-0.5 text-[22px] font-semibold leading-none tabular-nums ${c.tono}`}
                  >
                    {cargando && !r ? "—" : fmt(c.valor)}
                  </dd>
                </div>
              ))}
            </dl>

            <div className="mt-3 flex items-center gap-3">
              <div
                className="flex h-1.5 flex-1 overflow-hidden rounded-full bg-[#F0F0F2]"
                role="img"
                aria-label={`Cobertura de personeros: ${(r?.cobertura ?? 0).toFixed(1)} % de las mesas`}
              >
                <div
                  className="h-full rounded-full bg-[#1D1D1F] transition-[width] duration-700"
                  style={{ width: `${Math.min(100, Math.max(0, r?.cobertura ?? 0))}%` }}
                />
              </div>
              <span className="shrink-0 font-mono text-[11px] tabular-nums text-[#C21C16]">
                {fmt(r?.mesas_sin_personero ?? 0)} sin personero
              </span>
            </div>
          </section>

          {sinAsignar && (
            <div className="flex items-start gap-3 rounded-xl border border-[#EFE0C4] bg-[#FFF8E9] px-5 py-3.5">
              <AlertTriangle
                size={16}
                className="mt-0.5 shrink-0 text-[#B26A00]"
                aria-hidden="true"
              />
              <p className="text-[12.5px] leading-relaxed text-[#8A5410]">
                Ninguna de las {fmt(r?.mesas_total ?? 0)} mesas del padrón tiene
                personero asignado.
                {puedeRegistrar
                  ? " Acreditá al equipo con «Acreditar»: el colegio y las mesas se asignan en el mismo formulario."
                  : " Pedí al coordinador de tu ámbito que asigne el equipo de campo."}
              </p>
            </div>
          )}

          {/* El mapa manda: al elegir un distrito, el panel derecho pasa de
              «dónde falta» a «qué mesas faltan» en ese distrito. */}
          <CoberturaDistrito
            distritos={cobertura?.por_distrito ?? []}
            cargando={cargando}
            onDescargarDistrito={descargarDistrito}
            bajandoPdf={bajandoPdf}
            provinciasImprimibles={provinciasPdf.map((p) => p.provincia)}
            onDescargarProvincia={(nombreProvincia) => {
              const encontrada = provinciasPdf.find(
                (p) => p.provincia === nombreProvincia
              );
              if (encontrada) void descargarProvincia(encontrada.prefijo);
            }}
          />
        </div>
      )}

      {/* --------------------------- Equipo --------------------------- */}
      {vista === "equipo" && (
        <div id="panel-equipo" role="tabpanel" aria-labelledby="tab-equipo">
          <section
            aria-label="Equipo de personeros"
            className="overflow-hidden rounded-2xl border border-[#E4E4E8] bg-white"
          >
            <div className="flex flex-col gap-3 border-b border-[#E4E4E8] px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="min-w-0">
                <h2 className="flex items-center gap-2 text-[14px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  <Users size={15} className="text-[#86868B]" aria-hidden="true" />
                  Equipo acreditado
                </h2>
                <p className="mt-0.5 text-[11.5px] text-[#6E6E73]">
                  {cargando
                    ? "Leyendo el registro…"
                    : `${
                        lista.length === equipo.length
                          ? `${equipo.length} acreditado(s)`
                          : `${lista.length} de ${equipo.length}`
                      } · ${conDni} con DNI completo · ${sinMesas} sin mesas`}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-0.5 rounded-lg bg-[#F6F6F7] p-0.5">
                  {opciones.map((o) => {
                    const activo = filtro === o.id;
                    return (
                      <button
                        key={o.id}
                        type="button"
                        onClick={() => setFiltro(o.id)}
                        aria-pressed={activo}
                        className={`h-7 rounded-md border px-2.5 text-[11px] transition ${
                          activo
                            ? "border-[#E4E4E8] bg-white font-semibold text-[#1D1D1F]"
                            : "border-transparent font-medium text-[#6E6E73] hover:text-[#1D1D1F]"
                        }`}
                      >
                        {o.texto}
                        <span
                          className={`ml-1 font-mono text-[10px] ${
                            activo ? "text-[#86868B]" : "text-[#A1A1A6]"
                          }`}
                        >
                          {o.n}
                        </span>
                      </button>
                    );
                  })}
                </div>

                <label className="relative block">
                  <Search
                    size={12}
                    className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#707070]"
                  />
                  <input
                    value={busqueda}
                    onChange={(e) => setBusqueda(e.target.value)}
                    placeholder="Buscar por nombre, DNI o distrito"
                    className="h-8 w-full rounded-lg border border-[#D6D6D6] bg-white pl-7 pr-2 text-[11px] font-medium text-[#1D1D1F] placeholder:text-[#707070] focus:border-[#1D1D1F] focus:outline-none sm:w-56"
                  />
                </label>

                <label className="block">
                  <span className="sr-only">Ordenar el equipo</span>
                  <select
                    value={orden}
                    onChange={(e) => setOrden(e.target.value as Orden)}
                    title="Ordenar el equipo"
                    className="h-8 rounded-lg border border-[#D6D6D6] bg-white pl-2 pr-6 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] focus:border-[#1D1D1F] focus:outline-none"
                  >
                    <option value="mesas">Más mesas</option>
                    <option value="nombre">Nombre</option>
                    <option value="distrito">Distrito</option>
                  </select>
                </label>
              </div>
            </div>

            {cargando ? (
              <p className="flex items-center gap-2 px-5 py-10 text-[12px] text-[#6E6E73]">
                <Loader2 size={14} className="animate-spin" /> Leyendo el registro…
              </p>
            ) : lista.length === 0 ? (
              <div className="px-5 py-12 text-center">
                <p className="text-[12.5px] font-medium text-[#48484A]">
                  {equipo.length
                    ? "Ningún personero coincide con la búsqueda."
                    : "Todavía no hay personeros en tu alcance."}
                </p>
                <p className="mt-1 text-[11.5px] text-[#707070]">
                  {equipo.length
                    ? "Probá con otro nombre, DNI o distrito."
                    : puedeRegistrar
                      ? "Acreditá al primero con «Acreditar»."
                      : "El alta la hacen los coordinadores de tu ámbito."}
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-[#EDEDF0]">
                {lista.map((p) => (
                  /* La fila entera abre la ficha: en campo se toca el nombre,
                     no un icono. El chevron es la misma acción para teclado. */
                  <li
                    key={p.usuario_id}
                    onClick={() => setFicha(p)}
                    className="group cursor-pointer px-4 py-2.5 transition-colors hover:bg-[#FAFAFC] sm:px-5"
                  >
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
                      <div className="flex min-w-0 flex-1 items-center gap-3">
                        <div className="flex shrink-0 gap-1">
                          <MiniaturaDni
                            url={p.foto_dni_url}
                            cara="anverso"
                            subiendo={subiendo === `${p.usuario_id}-anverso`}
                            onVer={() => setVisor(p)}
                            onArchivo={(f) => void subirDesdeFicha(p, "anverso", f)}
                          />
                          <MiniaturaDni
                            url={p.foto_dni_reverso_url}
                            cara="reverso"
                            subiendo={subiendo === `${p.usuario_id}-reverso`}
                            onVer={() => setVisor(p)}
                            onArchivo={(f) => void subirDesdeFicha(p, "reverso", f)}
                          />
                        </div>

                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <p className="truncate text-[12.5px] font-semibold text-[#1D1D1F]">
                              {p.nombre}
                            </p>
                            <span className="font-mono text-[10.5px] tabular-nums text-[#A1A1A6]">
                              {p.dni}
                            </span>
                            {!p.activo && (
                              <span className="rounded border border-[#E4E4E8] bg-[#F6F6F7] px-1.5 py-px text-[9.5px] font-medium text-[#6E6E73]">
                                Inactivo
                              </span>
                            )}
                            {(p.cargo === "COORDINADOR_LOCAL" ||
                              p.coordina_locales.length > 0) && (
                              <span
                                title={
                                  p.coordina_locales.length
                                    ? `Coordina: ${p.coordina_locales.join(", ")}`
                                    : "Coordinador de local"
                                }
                                className="rounded border border-[#D6DCE8] bg-[#F2F5FA] px-1.5 py-px text-[9.5px] font-medium text-[#2E4A78]"
                              >
                                Coord. de local
                              </span>
                            )}
                            <span
                              className={`rounded border px-1.5 py-px text-[9.5px] font-medium ${
                                p.foto_dni_url && p.foto_dni_reverso_url
                                  ? "border-[#CFE0D6] bg-[#F1F8F4] text-[#0E7A4A]"
                                  : p.foto_dni_url
                                    ? "border-[#EFE0C4] bg-[#FFF8E9] text-[#B26A00]"
                                    : "border-[#F2D3D0] bg-[#FDF3F2] text-[#C21C16]"
                              }`}
                            >
                              {p.foto_dni_url && p.foto_dni_reverso_url
                                ? "DNI completo"
                                : p.foto_dni_url
                                  ? "Falta reverso"
                                  : "Falta DNI"}
                            </span>
                            {p.debe_cambiar_clave && (
                              <span className="rounded border border-[#EFE0C4] bg-[#FFF8E9] px-1.5 py-px text-[9.5px] font-medium text-[#B26A00]">
                                Clave inicial
                              </span>
                            )}
                          </div>

                          <p className="mt-0.5 truncate text-[11px] text-[#6E6E73]">
                            {distritoDe(p)}
                            {p.local ? ` · ${p.local}` : ""}
                            {p.telefono ? ` · ${p.telefono}` : ""}
                          </p>
                          <p className="truncate text-[10.5px] text-[#A1A1A6]">
                            {p.mesas_numeros.length
                              ? `Mesas ${p.mesas_numeros.slice(0, 6).join(", ")}${
                                  p.mesas_numeros.length > 6
                                    ? ` +${p.mesas_numeros.length - 6} más`
                                    : ""
                                }`
                              : p.coordina_locales.length
                                ? `Coordina ${p.coordina_locales[0]}${
                                    p.coordina_locales.length > 1
                                      ? ` +${p.coordina_locales.length - 1}`
                                      : ""
                                  } · sin mesas`
                                : "Sin mesas asignadas"}
                            {p.email ? ` · ${p.email}` : ""}
                          </p>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center justify-end gap-4">
                        <Dato etiqueta="Mesas" valor={p.mesas} />
                        <Dato
                          etiqueta="Presencias"
                          valor={p.presencias}
                          sufijo={p.asignaciones > 0 ? `/${p.asignaciones}` : undefined}
                        />
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setFicha(p);
                          }}
                          title="Ver ficha"
                          aria-label={`Ver ficha de ${p.nombre}`}
                          className="-mr-1 flex h-8 w-8 items-center justify-center rounded-lg text-[#C7C7CC] transition group-hover:bg-[#F0F0F2] group-hover:text-[#48484A] hover:!text-[#1D1D1F]"
                        >
                          <ChevronRight size={15} />
                        </button>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <p className="border-t border-[#E4E4E8] bg-[#FAFAFC] px-5 py-2.5 text-[11px] leading-relaxed text-[#707070]">
              Las presencias son check-in GPS dentro del radio del local; un
              personero puede cubrir varias mesas del mismo local. Las fichas sin
              mesas existen pero todavía no tienen territorio asignado.
            </p>
          </section>
        </div>
      )}

      {/* --------------------- Coordinadores de colegio --------------------- */}
      {vista === "colegios" && (
        <CoordinadoresColegio onResumen={onResumenColegios} />
      )}

      {/* ------------------------- Alta (cajón) ------------------------- */}
      {/* El alta se hace en la puerta del local, con el DNI en la mano: en vez de
          un bloque que empuja la página, un cajón lateral en dos pasos. */}
      {abierto && puedeRegistrar && (
        <div className="fixed inset-0 z-[70]">
          <div
            className="absolute inset-0 bg-[#1D1D1F]/35 backdrop-blur-[1.5px]"
            aria-hidden="true"
            onClick={() => {
              if (!enviando) cerrarAlta();
            }}
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Acreditar personero"
            className="absolute inset-y-0 right-0 flex w-full max-w-[540px] flex-col bg-white shadow-[-18px_0_50px_rgba(0,0,0,0.14)]"
          >
            <header className="shrink-0 border-b border-[#E4E4E8] px-5 py-3.5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                    Acreditar
                  </h2>
                  <p className="mt-0.5 text-[11.5px] text-[#6E6E73]">
                    Personero de mesa o coordinador del local. Es solo registro:
                    no se crea correo ni clave.
                  </p>
                </div>
                <button
                  onClick={cerrarAlta}
                  disabled={enviando}
                  aria-label="Cerrar"
                  className="rounded-md p-1.5 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F] disabled:opacity-40"
                >
                  <X size={16} />
                </button>
              </div>
            </header>

            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
              <section className="space-y-3" aria-label="Persona">
                {/* El DNI va primero: es el dato que trae el nombre y el que
                    decide si la persona ya tiene cuenta. Los nombres quedan
                    debajo, que es donde se ven aparecer solos. */}
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className={ETIQUETA}>DNI (8 dígitos)</span>
                    <input
                      value={dni}
                      onChange={(e) => cambiarDni(e.target.value)}
                      inputMode="numeric"
                      placeholder="41112233"
                      autoFocus
                      className={`${CAMPO} tabular-nums`}
                    />
                  </label>
                  <label className="block">
                    <span className={ETIQUETA}>Teléfono</span>
                    <input
                      value={telefono}
                      onChange={(e) => setTelefono(e.target.value)}
                      placeholder="959111222"
                      className={CAMPO}
                    />
                  </label>
                </div>

                {/* Qué pasó con la consulta del DNI. Nunca bloquea: si no hay
                    proveedor, se escribe el nombre a mano y listo. */}
                {consulta !== "idle" && consulta !== "sin_servicio" && (
                  <p
                    aria-live="polite"
                    className={`flex items-start gap-1.5 text-[10.5px] leading-relaxed ${
                      consulta === "ok"
                        ? "text-[#0E7A4A]"
                        : consulta === "buscando"
                          ? "text-[#6E6E73]"
                          : "text-[#B26A00]"
                    }`}
                  >
                    {consulta === "buscando" ? (
                      <Loader2 size={11} className="mt-0.5 shrink-0 animate-spin" />
                    ) : consulta === "ok" ? (
                      <Check size={11} className="mt-0.5 shrink-0" />
                    ) : (
                      <AlertTriangle size={11} className="mt-0.5 shrink-0" />
                    )}
                    {consulta === "buscando"
                      ? "Buscando el nombre en RENIEC…"
                      : consulta === "ok"
                        ? "Datos cargados del DNI. Podés corregirlos."
                        : "No encontramos ese DNI. Revisá el número o escribí el nombre a mano."}
                  </p>
                )}


                {/* El aviso de DNI repetido aparece al escribir los 8 dígitos,
                    no al enviar: en la puerta del local no hay tiempo de
                    descubrir que la cuenta ya existía. */}
                {dniDuplicado && (
                  <div className="flex items-start gap-2 rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2">
                    <AlertTriangle
                      size={13}
                      className="mt-0.5 shrink-0 text-[#C21C16]"
                      aria-hidden="true"
                    />
                    <div className="min-w-0 flex-1">
                      <p className="text-[11.5px] font-medium text-[#C21C16]">
                        Ese DNI ya tiene cuenta: {dniDuplicado.nombre}
                      </p>
                      <p className="mt-0.5 text-[10.5px] text-[#A82B24]">
                        {distritoDe(dniDuplicado)} ·{" "}
                        {dniDuplicado.mesas === 0
                          ? "sin mesas"
                          : `${fmt(dniDuplicado.mesas)} mesa(s)`}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setAbierto(false);
                        setFicha(dniDuplicado);
                      }}
                      className="shrink-0 rounded-md border border-[#E5B6B2] bg-white px-2 py-1 text-[10px] font-semibold text-[#C21C16] transition hover:bg-[#FBE9E8]"
                    >
                      Ver ficha
                    </button>
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className={ETIQUETA}>Nombres</span>
                    <input
                      value={nombres}
                      onChange={(e) => {
                        nombreEditado.current = true;
                        setNombres(e.target.value);
                      }}
                      placeholder="Rosa"
                      className={CAMPO}
                    />
                  </label>
                  <label className="block">
                    <span className={ETIQUETA}>Apellidos</span>
                    <input
                      value={apellidos}
                      onChange={(e) => {
                        nombreEditado.current = true;
                        setApellidos(e.target.value);
                      }}
                      placeholder="Delgado Vela"
                      className={CAMPO}
                    />
                  </label>
                </div>
              </section>

              {/* 2 · Dónde y con qué cargo. Un solo selector de colegio: el
                  distrito sale de ahí, y las mesas sólo si el cargo las cubre. */}
              <section className="space-y-3" aria-label="Puesto">
                {/* Cargo: la misma persona puede acreditarse para cubrir
                    mesas o para quedar a cargo del colegio. Se pregunta antes
                    del destino porque el coordinador exige colegio. */}
                <div>
                  <span className={ETIQUETA}>Cargo en la jornada</span>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {(
                      [
                        {
                          id: "PERSONERO" as SvCargoCampo,
                          titulo: "Personero de mesa",
                          ayuda: "Cubre una o varias mesas del local.",
                        },
                        {
                          id: "COORDINADOR_LOCAL" as SvCargoCampo,
                          titulo: "Coordinador de local",
                          ayuda: "Queda a cargo de todo el colegio.",
                        },
                      ] as const
                    ).map((c) => {
                      const activo = cargo === c.id;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => cambiarCargo(c.id)}
                          aria-pressed={activo}
                          className={`rounded-xl border px-3 py-2 text-left transition ${
                            activo
                              ? "border-[#1D1D1F] bg-[#F6F6F7]"
                              : "border-[#D6D6D6] bg-white hover:border-[#C7C7CC]"
                          }`}
                        >
                          <span className="flex items-center gap-1.5 text-[12px] font-semibold text-[#1D1D1F]">
                            <span
                              className={`flex h-3.5 w-3.5 items-center justify-center rounded-full border ${
                                activo
                                  ? "border-[#1D1D1F] bg-[#1D1D1F]"
                                  : "border-[#C7C7CC] bg-white"
                              }`}
                              aria-hidden="true"
                            >
                              {activo && <Check size={8} className="text-white" />}
                            </span>
                            {c.titulo}
                          </span>
                          <span className="mt-0.5 block pl-5 text-[10.5px] leading-snug text-[#6E6E73]">
                            {c.ayuda}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Colegio por búsqueda, no por lista: son ~490 colegios en 109
                    distritos y nadie los recorre en la puerta. Se escribe parte
                    del nombre, se elige de tres o cuatro resultados, y el
                    distrito sale del colegio. */}
                <div>
                  <span className={ETIQUETA}>
                    {cargo === "COORDINADOR_LOCAL"
                      ? "Colegio que coordinará"
                      : "Colegio donde trabajará"}
                  </span>

                  {venueId ? (
                    <div className="flex items-center gap-2 rounded-lg border border-[#1D1D1F] bg-[#F6F6F7] px-3 py-2">
                      <MapPin size={13} className="shrink-0 text-[#6E6E73]" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[12px] font-semibold text-[#1D1D1F]">
                          {localElegido?.nombre ?? "Colegio"}
                        </span>
                        <span className="block truncate text-[10.5px] text-[#707070]">
                          {localElegido?.distrito}
                          {localElegido ? ` · ${localElegido.mesas} mesa(s)` : ""}
                        </span>
                      </span>
                      <button
                        type="button"
                        onClick={() => elegirLocal("")}
                        className="shrink-0 rounded-md px-2 py-1 text-[10.5px] font-medium text-[#48484A] transition hover:bg-white hover:text-[#1D1D1F]"
                      >
                        Cambiar
                      </button>
                    </div>
                  ) : (
                    <>
                      <label className="relative block">
                        <Search
                          size={12}
                          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#707070]"
                        />
                        <input
                          value={buscaLocal}
                          onChange={(e) => setBuscaLocal(e.target.value)}
                          placeholder="Escribí el nombre del colegio"
                          className={`${CAMPO} pl-8`}
                        />
                      </label>

                      {buscaLocal.trim().length > 0 && (
                        <ul className="mt-1.5 max-h-52 divide-y divide-[#EDEDF0] overflow-y-auto rounded-lg border border-[#D6D6D6] bg-white">
                          {resultadosLocal.map((l) => (
                            <li key={l.local_id}>
                              <button
                                type="button"
                                onClick={() => elegirLocal(String(l.local_id))}
                                className="flex w-full items-center gap-2 px-3 py-2 text-left transition hover:bg-[#FAFAFC]"
                              >
                                <span className="min-w-0 flex-1">
                                  <span className="block truncate text-[11.5px] font-medium text-[#1D1D1F]">
                                    {l.nombre}
                                  </span>
                                  <span className="block truncate text-[10.5px] text-[#707070]">
                                    {l.distrito} · {l.mesas} mesa(s)
                                  </span>
                                </span>
                                <ChevronRight
                                  size={12}
                                  className="shrink-0 text-[#C7C7CC]"
                                />
                              </button>
                            </li>
                          ))}
                          {resultadosLocal.length === 0 && (
                            <li className="px-3 py-2.5 text-[11px] text-[#707070]">
                              Ningún colegio coincide. Probá con otra parte del
                              nombre.
                            </li>
                          )}
                        </ul>
                      )}
                    </>
                  )}

                  {/* El aviso de obligatorio sólo cuando no está buscando: con
                      resultados en pantalla sería ruido debajo de la lista. */}
                  {cargo === "COORDINADOR_LOCAL" &&
                    !venueId &&
                    buscaLocal.trim() === "" && (
                      <span className="mt-1 block text-[10px] text-[#B26A00]">
                        Obligatorio: sin colegio no hay a quién coordinar.
                      </span>
                    )}
                </div>

                {/* Hay gente acreditada antes de saber en qué colegio cae: el
                    distrito es la salida, y queda a un clic para no ensuciar el
                    camino normal. */}
                {!venueId && (
                  <div>
                    {distritoSuelto ? (
                      <label className="block">
                        <span className={ETIQUETA}>Distrito</span>
                        <select
                          value={ubigeo}
                          onChange={(e) => setUbigeo(e.target.value)}
                          className={CAMPO}
                        >
                          <option value="">— elegir distrito —</option>
                          {gruposDistrito.map((g) => (
                            <optgroup key={g.provincia} label={g.provincia}>
                              {g.distritos.map((d) => (
                                <option key={d.ubigeo} value={d.ubigeo}>
                                  {d.texto}
                                </option>
                              ))}
                            </optgroup>
                          ))}
                        </select>
                        <span className="mt-1 block text-[10px] text-[#86868B]">
                          {totalDistritos} distrito(s) en tu alcance.
                        </span>
                      </label>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setDistritoSuelto(true)}
                        className="text-[10.5px] font-medium text-[#48484A] underline decoration-[#C7C7CC] underline-offset-2 transition hover:text-[#1D1D1F]"
                      >
                        Todavía no tiene colegio: asignar solo distrito
                      </button>
                    )}
                  </div>
                )}

                {/* El colegio puede tener ya coordinador. No se reemplaza por
                    accidente: se avisa y se pide confirmación explícita. */}
                {cargo === "COORDINADOR_LOCAL" && venueId && (
                  cargandoCoord ? (
                    <p className="flex items-center gap-2 text-[10.5px] text-[#6E6E73]">
                      <Loader2 size={11} className="animate-spin" /> Revisando quién
                      coordina hoy ese local…
                    </p>
                  ) : coordActual ? (
                    <div className="rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-3 py-2">
                      <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-[#8A5410]">
                        <AlertTriangle size={12} className="mt-0.5 shrink-0" />
                        <span>
                          Este local ya tiene coordinador:{" "}
                          <span className="font-semibold">{coordActual.nombre}</span>
                          {coordActual.telefono ? ` · ${coordActual.telefono}` : ""}.
                        </span>
                      </p>
                      <label className="mt-1.5 flex cursor-pointer items-center gap-1.5 text-[10.5px] font-medium text-[#8A5410]">
                        <input
                          type="checkbox"
                          checked={reemplazarCoord}
                          onChange={(e) => setReemplazarCoord(e.target.checked)}
                          className="h-3.5 w-3.5 accent-[#B26A00]"
                        />
                        Reemplazarlo y dejar a esta persona a cargo
                      </label>
                    </div>
                  ) : null
                )}

                {/* Mesas: para el personero son su razón de ser y aparecen
                    directo, sin un interruptor de por medio. El coordinador
                    sólo las ve si además cubre mesa, que es lo excepcional. */}
                {venueId && cargo === "COORDINADOR_LOCAL" && (
                  <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#E4E4E8] bg-[#FAFAFC] px-3 py-2">
                    <input
                      type="checkbox"
                      checked={conMesas}
                      onChange={(e) => setConMesas(e.target.checked)}
                      className="h-3.5 w-3.5 accent-[#1D1D1F]"
                    />
                    <span className="text-[11.5px] font-medium text-[#1D1D1F]">
                      Además cubre mesas
                      <span className="ml-1 font-normal text-[#707070]">
                        (opcional)
                      </span>
                    </span>
                  </label>
                )}

                {venueId && conMesas && (
                  <div>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <span className={ETIQUETA}>Mesas que cubre</span>
                      <span className="mb-1.5 font-mono text-[10.5px] text-[#86868B]">
                        {mesasSel.length} seleccionada(s)
                      </span>
                    </div>
                    {cargandoMesas || !mesasListas ? (
                      <p className="flex items-center gap-2 rounded-xl border border-[#E4E4E8] px-3 py-4 text-[11.5px] text-[#6E6E73]">
                        <Loader2 size={13} className="animate-spin" /> Leyendo las
                        mesas del local…
                      </p>
                    ) : mesasError ? (
                      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2.5">
                        <AlertTriangle
                          size={13}
                          className="shrink-0 text-[#C21C16]"
                        />
                        <p className="min-w-0 flex-1 text-[11.5px] font-medium text-[#C21C16]">
                          {mesasError}
                        </p>
                        <button
                          type="button"
                          onClick={() => setIntentoMesas((n) => n + 1)}
                          className="flex h-7 items-center gap-1 rounded-md border border-[#E5B6B2] bg-white px-2 text-[10.5px] font-semibold text-[#C21C16] transition hover:bg-[#FBE9E8]"
                        >
                          <RefreshCw size={10} /> Reintentar
                        </button>
                      </div>
                    ) : mesas.length === 0 ? (
                      <p className="rounded-xl border border-[#E4E4E8] px-3 py-3 text-[11.5px] text-[#707070]">
                        Este local no tiene mesas en el padrón.
                      </p>
                    ) : (
                      <div className="max-h-40 divide-y divide-[#EDEDF0] overflow-y-auto rounded-xl border border-[#D6D6D6] bg-white">
                        {mesas.map((m) => {
                          const marcada = mesasSel.includes(m.numero_mesa);
                          return (
                            <label
                              key={m.id}
                              className="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-[11.5px] text-[#424245] transition hover:bg-[#FAFAFC]"
                            >
                              <input
                                type="checkbox"
                                checked={marcada}
                                onChange={() =>
                                  setMesasSel((sel) =>
                                    marcada
                                      ? sel.filter((n) => n !== m.numero_mesa)
                                      : [...sel, m.numero_mesa]
                                  )
                                }
                                className="h-3.5 w-3.5 accent-[#1D1D1F]"
                              />
                              <span className="font-mono tabular-nums">
                                Mesa {m.numero_mesa}
                              </span>
                              {m.electores_habiles ? (
                                <span className="text-[10.5px] text-[#86868B]">
                                  {fmt(m.electores_habiles)} electores
                                </span>
                              ) : null}
                              {m.asignado_a ? (
                                <span className="ml-auto truncate text-[10.5px] text-[#B26A00]">
                                  Ya: {m.asignado_a}
                                </span>
                              ) : null}
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}

              </section>

              {/* 3 · Evidencia. Opcional y plegada: en la puerta primero se
                  acredita; la foto se toma si hay tiempo. */}
              <section aria-label="Evidencia del DNI">
                <div className="rounded-xl border border-[#E4E4E8]">
                  <button
                    type="button"
                    onClick={() => setFotosAbiertas((v) => !v)}
                    aria-expanded={fotosAbiertas}
                    className="flex w-full items-center gap-2 px-3 py-2.5 text-left"
                  >
                    <CreditCard size={13} className="shrink-0 text-[#86868B]" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[11.5px] font-medium text-[#1D1D1F]">
                        Fotos del DNI
                        <span className="ml-1 font-normal text-[#707070]">
                          (opcional)
                        </span>
                      </span>
                      <span className="mt-0.5 block text-[10.5px] leading-snug text-[#707070]">
                        {anverso || reverso
                          ? `${[anverso, reverso].filter(Boolean).length} de 2 cargas listas`
                          : "Se pueden subir después desde la ficha."}
                      </span>
                    </span>
                    <ChevronRight
                      size={13}
                      className={`shrink-0 text-[#A1A1A6] transition ${
                        fotosAbiertas ? "rotate-90" : ""
                      }`}
                    />
                  </button>
                  {fotosAbiertas && (
                    <div className="grid gap-3 border-t border-[#E4E4E8] p-3 sm:grid-cols-2">
                      <CasillaDni
                        etiqueta="Anverso (frente)"
                        ayuda="La cara con la foto y el número"
                        previa={previaAnverso}
                        onArchivo={setAnverso}
                        onQuitar={() => setAnverso(null)}
                      />
                      <CasillaDni
                        etiqueta="Reverso (dorso)"
                        ayuda="La cara con el código y la huella"
                        previa={previaReverso}
                        onArchivo={setReverso}
                        onQuitar={() => setReverso(null)}
                      />
                    </div>
                  )}
                </div>
              </section>
            </div>

            <footer className="shrink-0 border-t border-[#E4E4E8] bg-[#FAFAFC] px-5 py-3">
              <div className="flex items-center justify-between gap-3">
                <p className="min-w-0 flex-1 text-[10.5px] leading-relaxed text-[#707070]">
                  {paso ??
                    (dniDuplicado
                      ? "Ese DNI ya tiene cuenta: abrí su ficha o corregí el número."
                      : !/^\d{8}$/.test(dni)
                        ? "Empezá por el DNI de 8 dígitos."
                        : !nombres.trim() || !apellidos.trim()
                          ? "Faltan los nombres."
                          : cargo === "COORDINADOR_LOCAL" && !venueId
                            ? "Elegí el colegio que va a coordinar."
                            : !ubigeo
                              ? "Elegí el colegio o, si todavía no tiene, el distrito."
                              : "Listo para acreditar.")}
                </p>
                <button
                  onClick={() => void registrar()}
                  disabled={enviando}
                  className="flex h-9 shrink-0 items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3.5 text-[11.5px] font-semibold text-white transition hover:bg-[#333336] disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {enviando ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <UserPlus size={13} />
                  )}
                  {enviando
                    ? "Acreditando…"
                    : cargo === "COORDINADOR_LOCAL"
                      ? "Acreditar coordinador"
                      : "Acreditar personero"}
                </button>
              </div>
            </footer>
          </aside>
        </div>
      )}

      {/* ------------------------ Ficha lateral ------------------------ */}
      {fichaActual && (
        <FichaPersonero
          personero={fichaActual}
          subiendo={subiendo}
          onCerrar={() => setFicha(null)}
          onVerDni={() => setVisor(fichaActual)}
          onSubir={(cara, archivo) => void subirDesdeFicha(fichaActual, cara, archivo)}
          onEditar={() => abrirEdicion(fichaActual)}
          onEliminar={() => {
            setErrorGestion(null);
            setConfirmacionDni("");
            setBorrando(fichaActual);
          }}
        />
      )}

      {/* ------------------------ Editar personero ------------------------ */}
      {editando && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Editar personero"
          className="fixed inset-0 z-[85] flex items-end justify-center bg-[#1D1D1F]/45 backdrop-blur-[2px] sm:items-center sm:p-4"
        >
          <div className="flex max-h-[92dvh] w-full max-w-[420px] flex-col rounded-t-2xl bg-white shadow-[0_-8px_40px_rgba(0,0,0,0.18)] sm:rounded-2xl">
            <header className="flex items-start justify-between gap-3 border-b border-[#E4E4E8] px-5 py-3.5">
              <div className="min-w-0">
                <p className="fa-label">Editar personero</p>
                <p className="mt-0.5 truncate font-mono text-[11px] tabular-nums text-[#6E6E73]">
                  DNI {editando.dni} · el DNI no se cambia
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditando(null)}
                aria-label="Cerrar edición"
                className="rounded-md p-1 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              >
                <X size={15} />
              </button>
            </header>

            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 py-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block">
                  <span className={ETIQUETA}>Nombres</span>
                  <input
                    value={eNombres}
                    onChange={(e) => setENombres(e.target.value)}
                    autoFocus
                    className={CAMPO}
                  />
                </label>
                <label className="block">
                  <span className={ETIQUETA}>Apellidos</span>
                  <input
                    value={eApellidos}
                    onChange={(e) => setEApellidos(e.target.value)}
                    className={CAMPO}
                  />
                </label>
              </div>
              <label className="block">
                <span className={ETIQUETA}>Teléfono</span>
                <input
                  value={eTelefono}
                  onChange={(e) => setETelefono(e.target.value)}
                  inputMode="tel"
                  placeholder="Sin teléfono"
                  className={`${CAMPO} tabular-nums`}
                />
              </label>

              {/* El destino se corrige aquí: el alta se hace en la puerta y el
                  colegio o los números salen mal. */}
              <div className="rounded-xl border border-[#E4E4E8] p-3">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[11.5px] font-semibold text-[#1D1D1F]">
                    Mesas que cubre
                  </span>
                  <span className="font-mono text-[10.5px] tabular-nums text-[#86868B]">
                    {eVenueId ? `${eMesasSel.length} de ${eMesas.length}` : "sin local"}
                  </span>
                </div>
                <p className="mt-0.5 text-[10px] leading-relaxed text-[#86868B]">
                  {editando.distrito ?? "Sin distrito"} · cambiá el distrito si
                  el colegio queda en otro, y marcá sus mesas.
                </p>
                <div className="mt-2 space-y-2">
                  <label className="block">
                    <span className={ETIQUETA}>Distrito</span>
                    <select
                      value={eUbigeo}
                      onChange={(e) => {
                        /* Otro distrito es otro padrón de colegios: el local
                         * anterior deja de existir en la lista. */
                        setEUbigeo(e.target.value);
                        setEVenueId("");
                        setEMesasSel([]);
                        setEDestinoTocado(true);
                      }}
                      className={CAMPO}
                      aria-label="Distrito del personero"
                    >
                      <option value="">— sin distrito —</option>
                      {gruposEditando.map((g) => (
                        <optgroup key={g.provincia} label={g.provincia}>
                          {g.distritos.map((d) => (
                            <option key={d.ubigeo} value={d.ubigeo}>
                              {d.texto}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className={ETIQUETA}>Colegio (IE)</span>
                    <select
                      value={eVenueId}
                      onChange={(e) => {
                        setEVenueId(e.target.value);
                        setEMesasSel([]);
                        setEDestinoTocado(true);
                      }}
                      className={CAMPO}
                      aria-label="Local de votación"
                      disabled={!eUbigeo}
                    >
                      <option value="">
                        {eUbigeo ? "— sin local —" : "elegí distrito…"}
                      </option>
                      {localesEditando.map((l) => (
                        <option key={l.local_id} value={l.local_id}>
                          {l.nombre} · {l.mesas} mesa(s)
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                {eVenueId ? (
                  eCargandoMesas ? (
                    <p className="mt-2 flex items-center gap-2 text-[11px] text-[#6E6E73]">
                      <Loader2 size={12} className="animate-spin" /> Leyendo las
                      mesas…
                    </p>
                  ) : eMesasError ? (
                    <p className="mt-2 text-[11px] font-medium text-[#C21C16]">
                      {eMesasError}
                    </p>
                  ) : eMesas.length === 0 ? (
                    <p className="mt-2 text-[11px] text-[#707070]">
                      Este local no tiene mesas en el padrón.
                    </p>
                  ) : (
                    <div className="mt-2 max-h-36 divide-y divide-[#EDEDF0] overflow-y-auto rounded-lg border border-[#D6D6D6] bg-white">
                      {eMesas.map((m) => {
                        const marcada = eMesasSel.includes(m.numero_mesa);
                        return (
                          <label
                            key={m.id}
                            className="flex cursor-pointer items-center gap-2 px-2.5 py-1.5 text-[11px] text-[#424245] transition hover:bg-[#FAFAFC]"
                          >
                            <input
                              type="checkbox"
                              checked={marcada}
                              onChange={() => {
                                setEDestinoTocado(true);
                                setEMesasSel((sel) =>
                                  marcada
                                    ? sel.filter((n) => n !== m.numero_mesa)
                                    : [...sel, m.numero_mesa]
                                );
                              }}
                              className="h-3.5 w-3.5 accent-[#1D1D1F]"
                            />
                            <span className="font-mono tabular-nums">
                              {m.numero_mesa}
                            </span>
                            {m.electores_habiles ? (
                              <span className="text-[10px] text-[#86868B]">
                                {fmt(m.electores_habiles)} electores
                              </span>
                            ) : null}
                            {m.asignado_a && !marcada ? (
                              <span className="ml-auto truncate text-[10px] text-[#B26A00]">
                                Ya: {m.asignado_a}
                              </span>
                            ) : null}
                          </label>
                        );
                      })}
                    </div>
                  )
                ) : null}

                {eDestinoTocado ? (
                  <p className="mt-1.5 text-[10px] leading-relaxed text-[#B26A00]">
                    Al guardar se reemplazan las mesas actuales
                    {editando.mesas ? ` (${editando.mesas})` : ""}
                    {eUbigeo && eUbigeo !== (editando.ubigeo ?? "")
                      ? " y el personero pasa al distrito elegido."
                      : "."}
                  </p>
                ) : null}
              </div>

              <label className="flex items-center justify-between gap-3 rounded-lg border border-[#E4E4E8] px-3 py-2.5">
                <span className="min-w-0">
                  <span className="block text-[11.5px] font-medium text-[#1D1D1F]">
                    Personero activo
                  </span>
                  <span className="mt-0.5 block text-[10px] leading-relaxed text-[#86868B]">
                    Desactivado sale de la cobertura y no recibe mesas nuevas;
                    su historial se conserva.
                  </span>
                </span>
                <input
                  type="checkbox"
                  checked={eActivo}
                  onChange={(e) => setEActivo(e.target.checked)}
                  className="h-4 w-4 shrink-0 accent-[#1D1D1F]"
                />
              </label>

              {errorGestion && (
                <p className="text-[11px] leading-relaxed text-[#C21C16]">
                  {errorGestion}
                </p>
              )}
            </div>

            <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-[#E4E4E8] bg-[#FAFAFC] px-5 py-3">
              <button
                type="button"
                onClick={() => setEditando(null)}
                className="rounded-lg px-3 py-1.5 text-[11.5px] font-medium text-[#48484A] transition hover:bg-white hover:text-[#1D1D1F]"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => void guardarEdicion()}
                disabled={guardando}
                className="flex items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3.5 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-[#333336] disabled:opacity-50"
              >
                {guardando && <Loader2 size={12} className="animate-spin" />}
                {guardando ? "Guardando…" : "Guardar cambios"}
              </button>
            </footer>
          </div>
        </div>
      )}

      {/* ----------------------- Eliminar personero ----------------------- */}
      {borrando && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Eliminar personero"
          className="fixed inset-0 z-[85] flex items-center justify-center bg-[#1D1D1F]/45 p-4 backdrop-blur-[2px]"
        >
          <div className="w-full max-w-[390px] rounded-2xl bg-white p-5 shadow-[0_18px_50px_rgba(0,0,0,0.2)]">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#FDF1F0] text-[#C21C16]">
                <Trash2 size={15} aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <p className="text-[13.5px] font-semibold text-[#1D1D1F]">
                  ¿Eliminar a {borrando.nombre}?
                </p>
                <p className="mt-1 text-[11.5px] leading-relaxed text-[#6E6E73]">
                  Se borra la cuenta
                  {borrando.mesas > 0
                    ? ` y sus ${borrando.mesas} mesa(s) asignada(s) vuelven a quedar libres`
                    : ""}
                  . No se puede deshacer.
                </p>
              </div>
            </div>

            {errorGestion && (
              <p className="mt-3 rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-3 py-2 text-[11px] leading-relaxed text-[#8A5200]">
                {errorGestion}
              </p>
            )}

            {!errorGestion && (
              <label className="mt-3 block">
                <span className="mb-1 block text-[10.5px] text-[#6E6E73]">
                  Escribí el DNI <span className="font-mono tabular-nums">{borrando.dni}</span> para confirmar
                </span>
                <input
                  value={confirmacionDni}
                  onChange={(e) => setConfirmacionDni(e.target.value.replace(/\D/g, "").slice(0, 8))}
                  inputMode="numeric"
                  placeholder="8 dígitos"
                  aria-label="DNI para confirmar la eliminación"
                  className="w-full rounded-lg border border-[#D6D6D6] bg-white px-3 py-1.5 font-mono text-[12px] tabular-nums text-[#1D1D1F] outline-none transition focus:border-[#C21C16] focus:ring-2 focus:ring-[#C21C16]/15"
                />
              </label>
            )}

            <div className="mt-4 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setBorrando(null)}
                className="rounded-lg px-3 py-1.5 text-[11.5px] font-medium text-[#48484A] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              >
                Cancelar
              </button>
              {errorGestion ? (
                /* El borrado falló por los check-ins: se ofrece la salida que
                   el servidor sí permite, sin obligar a volver a la ficha. */
                <button
                  type="button"
                  onClick={() => void desactivarEnLugar()}
                  disabled={guardando}
                  className="flex items-center gap-1.5 rounded-lg bg-[#B26A00] px-3.5 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-[#955900] disabled:opacity-50"
                >
                  {guardando && <Loader2 size={12} className="animate-spin" />}
                  Desactivar en su lugar
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void eliminarCuenta()}
                  disabled={guardando || confirmacionDni !== borrando.dni}
                  className="flex items-center gap-1.5 rounded-lg bg-[#C21C16] px-3.5 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-[#A81712] disabled:cursor-not-allowed disabled:opacity-30"
                >
                  {guardando && <Loader2 size={12} className="animate-spin" />}
                  {guardando ? "Eliminando…" : "Eliminar"}
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* --------------------------- Visor DNI --------------------------- */}
      {visor && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`DNI de ${visorNombre}`}
          onClick={() => setVisor(null)}
          className="fixed inset-0 z-[80] flex items-center justify-center bg-[#1D1D1F]/70 p-4 backdrop-blur-sm"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-4xl overflow-hidden rounded-2xl bg-white"
          >
            <div className="flex items-start justify-between gap-3 border-b border-[#E4E4E8] px-4 py-3">
              <div>
                <p className="text-[13px] font-semibold text-[#1D1D1F]">{visorNombre}</p>
                <p className="text-[11px] text-[#6E6E73]">
                  DNI {visor.dni} · {distritoDe(visor)}
                  {visor.dni_foto_registrada_at
                    ? ` · archivado ${fechaCorta(visor.dni_foto_registrada_at)}`
                    : ""}
                </p>
              </div>
              <button
                onClick={() => setVisor(null)}
                aria-label="Cerrar visor"
                className="rounded-md p-1.5 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              >
                <X size={16} />
              </button>
            </div>
            <div className="grid gap-3 bg-[#F6F6F7] p-4 sm:grid-cols-2">
              {[
                ["Anverso", visor.foto_dni_url],
                ["Reverso", visor.foto_dni_reverso_url],
              ].map(([titulo, url]) => (
                <figure
                  key={String(titulo)}
                  className="overflow-hidden rounded-xl border border-[#E4E4E8] bg-white"
                >
                  <figcaption className="fa-label border-b border-[#E8E8ED] px-3 py-1.5">
                    {titulo}
                  </figcaption>
                  {url ? (
                    <img
                      src={String(url)}
                      alt={`DNI ${titulo} de ${visorNombre}`}
                      className="max-h-[52vh] w-full object-contain"
                    />
                  ) : (
                    <p className="flex h-40 items-center justify-center text-[11px] text-[#707070]">
                      Sin foto del {String(titulo).toLowerCase()}
                    </p>
                  )}
                </figure>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
