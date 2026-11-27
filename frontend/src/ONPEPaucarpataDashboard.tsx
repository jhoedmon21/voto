/* ARCHIVADO — 1.ª vuelta (ERM 4-oct-2026).
 *
 * Este tablero corresponde a la elección con CUATRO columnas en la cédula y 16
 * organizaciones. Ya NO se monta en la aplicación: desde el 2026-11-12 el
 * sistema opera sólo la segunda elección regional (`src/sv/SegundaVueltaApp`).
 *
 * Se conserva porque documenta el modelo anterior y porque sus componentes
 * (actas de 4 columnas, personeros, credenciales) siguen sirviendo de
 * referencia histórica. No agregar funcionalidad nueva aquí.
 */
import { useEffect, useState } from "react";
import {
  api, logout, ROLES_CAMPO, ROLES_GESTIONAN_USUARIOS,
  ROLES_GESTORES_CAMPO, sesionGuardada,
} from "./api";
import {
  BarChart3, ClipboardList, FileSearch, HardDrive, IdCard, LayoutDashboard, MapPin, PieChart, ShieldAlert, ShieldCheck, UserCheck, Users, Vote,
} from "lucide-react";
import Actas from "./Actas";
import ActaDetailModal from "./components/ActaDetailModal";
import type { ActaRecord } from "./types";
import ActasOnpeOficial from "./components/ActasOnpeOficial";
import CoberturaPanel from "./components/CoberturaPanel";
import Credenciales from "./components/Credenciales";
import Dashboard from "./Dashboard";
import MapView from "./MapView";
import ChoroplethMap from "./components/ChoroplethMap";
import MaterialShell, { type NavItem } from "./components/MaterialShell";
import MiPanel from "./components/MiPanel";
import PersonerosPanel from "./components/PersonerosPanel";
import SalaOnpeOficial from "./components/SalaOnpeOficial";
import UsuariosPanel from "./components/UsuariosPanel";

type Scope = "REGIONAL" | "CONSEJERO" | "PROVINCIAL" | "DISTRITAL";

interface DistritoOpt {
  ubigeo: string;
  provincia: string;
  provincia_nombre: string;
  distrito: string;
  mesas: number;
}

/* Respuesta de GET /v1/almacenamiento/estadisticas. */
interface AlmacenStats {
  total_mesas: number;
  con_foto: number;
  sin_foto: number;
  cobertura_foto_pct: number;
  imagenes_procesadas: number;
  peso_original_kb: number;
  peso_final_kb: number;
  ahorro_kb: number;
  ahorro_pct: number;
  actas_vacias_rechazadas: number;
  rechazos_integridad: number;
}

function formatKB(kb: number): string {
  return kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${Math.round(kb)} KB`;
}

/* Orden oficial de la jornada: 1º Regional (Gobernador), 1º-bis Consejeros
   Regionales (columna de la cédula regional, se elige POR PROVINCIA),
   2º Provincial, 3º Distrital. */
const TABS: Array<{ value: Scope; desc: string }> = [
  { value: "REGIONAL", desc: "GOBIERNO REGIONAL DE AREQUIPA" },
  { value: "CONSEJERO", desc: "CONSEJO REGIONAL — POR PROVINCIA" },
  { value: "PROVINCIAL", desc: "MUNICIPAL PROVINCIAL (AREQUIPA)" },
  { value: "DISTRITAL", desc: "MUNICIPAL DISTRITAL" },
];

/* Vistas del panel. Cada una tiene su hash en la URL (#actas, #computo…) para
   compartir el enlace, que el botón atrás del navegador funcione y que recargar
   la página no devuelva siempre al panel principal. */
const VISTAS = ["panel", "actas", "actas-onpe", "computo", "oficial", "credenciales",
  "personeros", "usuarios"] as const;
type Vista = (typeof VISTAS)[number];

function vistaDeHash(): Vista {
  const h = (window.location.hash || "").replace(/^#\/?/, "").toLowerCase();
  return (VISTAS as readonly string[]).includes(h) ? (h as Vista) : "panel";
}

function formatVotes(n: number): string {
  return n.toLocaleString("es-PE");
}

/* Sombrea un color hex para degradados estilo Material. */
function sombrear(hex: string, factor: number): string {
  const h = (hex || "#E02020").replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  const f = (v: number) => Math.max(0, Math.min(255, Math.round(v * factor)));
  const r = f((n >> 16) & 255);
  const g = f((n >> 8) & 255);
  const b = f(n & 255);
  return `rgb(${r}, ${g}, ${b})`;
}

const ROL_BADGE: Record<string, string> = {
  SUPER_ADMIN: "bg-violet-600",
  DIGITADOR_GLOBAL: "bg-indigo-600",
  COORD_PROVINCIAL: "bg-red-700",
  RESPONSABLE_DISTRITAL: "bg-sky-600",
  COORD_LOCAL: "bg-cyan-700",
  DELEGADO_MESA: "bg-emerald-700",
  PERSONERO: "bg-emerald-700",
};

const ROL_CORTO: Record<string, string> = {
  SUPER_ADMIN: "Super Admin",
  DIGITADOR_GLOBAL: "Digitador Global",
  COORD_PROVINCIAL: "Coord. Provincial",
  RESPONSABLE_DISTRITAL: "Coord. Distrital",
  COORD_LOCAL: "Coord. Local",
  DELEGADO_MESA: "Delegado",
  PERSONERO: "Personero",
};

function fechaHoy(): string {
  try {
    return new Date().toLocaleDateString("es-PE", {
      weekday: "short",
      day: "numeric",
      month: "short",
    });
  } catch {
    return "";
  }
}

export default function ONPEPaucarpataDashboard() {
  const [activeScope, setActiveScope] = useState<Scope>("REGIONAL");
  const [summary, setSummary] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [vista, setVista] = useState<Vista>(vistaDeHash);
  const [seccion, setSeccion] = useState<"votos" | "personeros">("votos");
  // Mapa de la sección Ubicación Electoral: coroplético por defecto.
  const [vistaMapa, setVistaMapa] = useState<"coropletico" | "locales">("coropletico");
  // Orden del listado de agrupaciones: por defecto el del acta (sorteo ONPE),
  // que es el que el personero ve en el papel; "votos" para el ranking.
  const [ordenPartidos, setOrdenPartidos] = useState<"cedula" | "votos">("cedula");
  const [distritos, setDistritos] = useState<DistritoOpt[]>([]);
  const [ubigeoSel, setUbigeoSel] = useState<string>("");
  const miRol = sesionGuardada()?.usuario.rol ?? "";
  const esCampo = ROLES_CAMPO.includes(miRol);
  const puedeGestionarUsuarios = ROLES_GESTIONAN_USUARIOS.includes(miRol);
  const puedeVerPersoneros = ROLES_GESTORES_CAMPO.includes(miRol);

  const vistasPermitidas = new Set<Vista>([
    // "oficial" y "actas-onpe" van siempre: son datos publicados por la ONPE,
    // no datos de campo, asi que cualquier rol autenticado puede verlos (solo lectura).
    "panel", "actas", "actas-onpe", "computo", "oficial", "credenciales",
    ...(puedeVerPersoneros ? (["personeros"] as Vista[]) : []),
    ...(puedeGestionarUsuarios ? (["usuarios"] as Vista[]) : []),
  ]);

  const irA = (destino: Vista) => {
    if (!vistasPermitidas.has(destino)) return;
    setVista(destino);
    if (window.location.hash !== `#${destino}`) {
      window.history.pushState(null, "", `#${destino}`);
    }
  };

  /* El hash manda: atrás/adelante del navegador y los enlaces directos
     (#actas) reabren el panel correspondiente. */
  useEffect(() => {
    const sincronizar = () =>
      setVista(vistasPermitidas.has(vistaDeHash()) ? vistaDeHash() : "panel");
    window.addEventListener("hashchange", sincronizar);
    window.addEventListener("popstate", sincronizar);
    return () => {
      window.removeEventListener("hashchange", sincronizar);
      window.removeEventListener("popstate", sincronizar);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [puedeVerPersoneros, puedeGestionarUsuarios]);

  const [coberturaResumen, setCoberturaResumen] = useState<{
    rojos: number;
    amarillos: number;
    verdes: number;
    total: number;
  } | null>(null);
  /* Almacenamiento: cobertura de foto del acta y ahorro WebP. */
  const [almacen, setAlmacen] = useState<AlmacenStats | null>(null);
  /* Ficha del acta (ActaDetailModal): se abre desde las alertas del panel. */
  const [ficha, setFicha] = useState<{ id: number; numeroMesa: string | null } | null>(null);
  const [fichaActa, setFichaActa] = useState<ActaRecord | null>(null);
  const abrirFicha = (id: number, numeroMesa: string) => {
    setFicha({ id, numeroMesa });
    api.getActa(id).then(setFichaActa).catch(() => setFichaActa(null));
  };

  useEffect(() => {
    fetch("/api/v1/ubigeo/distritos", {
      headers: sesionGuardada() ? { Authorization: `Bearer ${sesionGuardada()!.token}` } : {},
    })
      .then((r) => (r.ok ? r.json() : []))
      .then((d) => setDistritos(d as DistritoOpt[]))
      .catch(() => setDistritos([]));

    // Estadísticas de almacenamiento de fotos de actas (tarjeta del panel).
    fetch("/api/v1/almacenamiento/estadisticas", {
      headers: sesionGuardada() ? { Authorization: `Bearer ${sesionGuardada()!.token}` } : {},
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setAlmacen(d as AlmacenStats | null))
      .catch(() => setAlmacen(null));

    // Resumen ejecutivo de cobertura (una sola carga, todo el alcance).
    api
      .cobertura()
      .then((locs) => {
        const cuenta = (n: string) => locs.filter((l) => l.nivel === n).length;
        setCoberturaResumen({
          rojos: cuenta("ROJO"),
          amarillos: cuenta("AMARILLO"),
          verdes: cuenta("VERDE"),
          total: locs.length,
        });
      })
      .catch(() => setCoberturaResumen(null));
  }, []);

  /* Latido de actualización (Día D): el panel se refresca cada 30 s y al
     volver a él desde otra pestaña, así las alertas de cómputo se mueven
     en tiempo real sin recargar manualmente. */
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setTick((v) => v + 1), 30_000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const scopeParam = activeScope.toLowerCase();
    api.summary(scopeParam, ubigeoSel || undefined)
      .then(data => {
        setSummary(data);
        setError(null);
      })
      .catch(err => {
        setError(`Error: ${err.message}`);
        setSummary(null);
      });
    // tick: latido de 30 s; vista: refetch al volver a este panel.
  }, [activeScope, ubigeoSel, tick, vista]);

  const distSel = distritos.find((d) => d.ubigeo === ubigeoSel) ?? null;
  const nombreDistrito = distSel?.distrito ?? null;
  const etiquetaAmbito = distSel
    ? `${distSel.distrito} (${distSel.provincia_nombre})`
    : "Toda la región";

  const distritosPorProvincia = (() => {
    const mapa = new Map<string, { nombre: string; items: DistritoOpt[] }>();
    for (const d of distritos) {
      const g = mapa.get(d.provincia) ?? { nombre: d.provincia_nombre, items: [] };
      g.items.push(d);
      mapa.set(d.provincia, g);
    }
    return [...mapa.entries()];
  })();

  const onShowActas = () => irA("actas");

  /* Personal de campo: portada propia, sin dashboard general ni datos
     de la región. Sólo sus mesas, su check-in y sus actas. */
  if (esCampo) {
    return (
      <MaterialShell
        nav={[{ id: "mesas", etiqueta: "Mis mesas", icono: "📋", activo: true, onClick: () => undefined }]}
        titulo="Registro en campo"
        bajada={`${sesionGuardada()?.usuario.nombre_completo ?? ""} · ${ROL_CORTO[miRol] ?? miRol}`}
        usuario={sesionGuardada()?.usuario.nombre_completo ?? ""}
        insignia={ROL_CORTO[miRol] ?? miRol}
        colorInsignia={ROL_BADGE[miRol] ?? "bg-slate-500"}
        onSalir={() => { void logout().finally(() => window.location.reload()); }}
      >
        <MiPanel />
      </MaterialShell>
    );
  }

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8F9FA] text-[#A82B24]">
        <div className="text-center">
          <h2 className="text-2xl font-bold mb-4">Error de Conexión</h2>
          <p className="text-lg">{error}</p>
          <div className="mt-6">
            <button 
              onClick={() => window.location.reload()}
              className="px-4 py-2 bg-[#E02020] text-white rounded hover:bg-[#A01010]"
            >
              Recargar
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8F9FA]">
        <div className="text-center">
          <h2 className="text-2xl font-bold mb-4">Cargando Dashboard...</h2>
          <p className="text-lg">Espere un momento mientras se cargan los datos...</p>
          <div className="mt-6 flex justify-center space-x-4">
            <div className="w-8 h-8 border-3 border-t-2 border-l-2 border-r-transparent border-b-transparent rounded-full animate-spin border-[#E02020]"></div>
            <span className="ml-2 text-sm text-slate-600">Cargando...</span>
          </div>
        </div>
      </div>
    );
  }

  // Calculate derived values
  // "Resultados Generales por Agrupación Política": se agrega por partido
  // (un mismo partido compite en decenas de distritos; la fila nominal es
  // por distrito y no debe sumarse como serie separada).
  const porPartido: Array<{
    party: string;
    votes: number;
    color: string;
    symbol?: string | null;
    candidato: string;
    /** Bloque y posición del sorteo oficial de la cédula (null si no está). */
    cedula: [number, number] | null;
    /** Casitas que ocupa el partido: son varias cuando la vista agrega ámbitos. */
    casitas: number[];
  }> = (() => {
    const mapa = new Map<
      string,
      {
        party: string;
        votes: number;
        color: string;
        symbol?: string | null;
        nombres: Set<string>;
        cedulas: Set<string>;
        casitas: Set<number>;
      }
    >();
    for (const c of summary.ranking ?? []) {
      const clave = c.party || c.name;
      const actual = mapa.get(clave) ?? {
        party: clave,
        votes: 0,
        color: c.color,
        symbol: c.symbol,
        nombres: new Set<string>(),
        cedulas: new Set<string>(),
        casitas: new Set<number>(),
      };
      actual.votes += c.votes;
      if (c.name) actual.nombres.add(c.name);
      if (!actual.symbol && c.symbol) actual.symbol = c.symbol;
      if (c.bloque_cedula !== null && c.bloque_cedula !== undefined
        && c.posicion_cedula !== null && c.posicion_cedula !== undefined) {
        actual.cedulas.add(`${c.bloque_cedula}:${c.posicion_cedula}`);
      }
      if (typeof c.candidate_id === "number") actual.casitas.add(c.candidate_id);
      mapa.set(clave, actual);
    }
    return [...mapa.values()]
      .map((p) => {
        const [unica] = [...p.cedulas];
        return {
          party: p.party,
          votes: p.votes,
          color: p.color,
          symbol: p.symbol,
          candidato:
            p.nombres.size === 1
              ? [...p.nombres][0]
              : `${p.nombres.size} candidatos`,
          cedula: unica
            ? ([Number(unica.split(":")[0]), Number(unica.split(":")[1])] as [number, number])
            : null,
          casitas: [...p.casitas].sort((a, b) => a - b),
        };
      })
      .sort((a, b) => b.votes - a.votes);
  })();

  // Cédula primero: nacional (bloque 0) en el orden del sorteo, después los
  // movimientos regionales. Quien no pasó por el sorteo va al final.
  const compararCedula = (a: (typeof porPartido)[number], b: (typeof porPartido)[number]) => {
    if (a.cedula && b.cedula) {
      return a.cedula[0] - b.cedula[0] || a.cedula[1] - b.cedula[1];
    }
    if (a.cedula) return -1;
    if (b.cedula) return 1;
    return a.party.localeCompare(b.party);
  };
  const porPartidoOrdenado = ordenPartidos === "cedula"
    ? [...porPartido].sort(compararCedula)
    : porPartido;
  const totalValidVotes = porPartido.reduce((sum, p) => sum + p.votes, 0);
  const sorted = [...(summary.ranking ?? [])].sort((a, b) => b.votes - a.votes);
  const topTwo = sorted.slice(0, 2);
  /* Consejo Regional POR PROVINCIA: cuando el tab CONSEJERO está activo, el
     cómputo no se mezcla en un ranking general — cada provincia es una
     circunscripción con sus propios curules y escaños (d'Hondt). */
  const consejerosPorProvincia: Array<{
    provincia: string; ubigeo: string; curules: number;
    ganador: { organizacion: string; color: string; votos: number; electos: string[]; foto?: string | null; logo?: string | null } | null;
    escanos: Array<{ organizacion: string; color: string; votos: number; electos: string[]; curules_ganados?: number; foto?: string | null; logo?: string | null }>;
  }> = summary?.consejeros ?? [];
  /* Brecha del Top 2: votos y puntos porcentuales entre el 1º y el 2º. */
  const brechaVotos = topTwo.length === 2 ? topTwo[0].votes - topTwo[1].votes : 0;
  const brechaPp = topTwo.length === 2
    ? Math.abs(
        (totalValidVotes > 0 ? (100 * topTwo[0].votes) / totalValidVotes : 0) -
        (totalValidVotes > 0 ? (100 * topTwo[1].votes) / totalValidVotes : 0)
      )
    : 0;
  const processed = summary.processed_tables ?? 0;
  const observed = summary.review_tables ?? 0;
  /* Actas CONTABILIZADAS cuya suma no cuadra con la cabecera (el backend
     ya las descuenta de processed_tables): datos erróneos visibles. */
  const inconsistentes: Array<{
    acta_id: number; numero_mesa: string; distrito: string; local: string;
    suma_votos: number; total_votantes: number; tipo: string; mensaje: string;
  }> = summary.actas_inconsistentes ?? [];
  /* ALERTAS DE CÓMPUTO = actas observadas (JEE) + actas contabilizadas con
     datos erróneos detectados por integridad (descuadre, excede padrón,
     sin votantes). Mismo criterio que lista la pestaña Cómputo: un solo
     número en el panel y desglose por tipo en el tooltip. */
  const alertasComputo = observed + inconsistentes.length;
  const porTipoAlerta = inconsistentes.reduce<Record<string, number>>(
    (acc, i) => ({ ...acc, [i.tipo]: (acc[i.tipo] ?? 0) + 1 }), {});
  const pending = Math.max(0, (summary.total_tables ?? 0) - processed - observed);
  const progressPct = summary.progress_pct ?? 0;

  const algunaVista = vista !== "panel";
  const vistaActual: Vista = vista;

  const TITULOS: Record<string, [string, string]> = {
    panel: ["Panel principal", `${etiquetaAmbito} · Regionales y Municipales 2026 · ${fechaHoy()}`],
    actas: ["Gestión de Actas", "Registro, revisión y validación"],
    computo: ["Cómputo Electoral", "KPIs y resultados en vivo"],
    // OJO: toda vista de VISTAS necesita su entrada aqui. Si falta,
    // `TITULOS[vistaActual]` es undefined, la destructuracion de abajo lanza
    // "undefined is not iterable" y la pantalla queda EN BLANCO.
    oficial: ["Resultados oficiales ONPE", "Espejo de la ONPE · solo lectura"],
    "actas-onpe": ["Actas ONPE por mesa", "Espejo oficial · ficha y validación ONPE"],
    personeros: ["Personeros en Campo", "Equipo, cobertura y check-ins"],
    usuarios: ["Gestión de Usuarios", "Alta y alcance por rol"],
    credenciales: ["Credenciales FA", "Fotochecks Fuerza Arequipeña + QR"],
  };

  const nav: NavItem[] = [
    { id: "panel", etiqueta: "Panel", icono: <LayoutDashboard className="h-5 w-5" />,
      activo: vistaActual === "panel", onClick: () => irA("panel") },
    ...(!esCampo
      ? [
          { id: "actas", etiqueta: "Actas", icono: <ClipboardList className="h-5 w-5" />,
            activo: vistaActual === "actas", onClick: onShowActas },
          { id: "computo", etiqueta: "Cómputo", icono: <BarChart3 className="h-5 w-5" />,
            activo: vistaActual === "computo",
            onClick: () => irA("computo") },
          { id: "oficial", etiqueta: "Oficial ONPE", icono: <BarChart3 className="h-5 w-5" />,
            activo: vistaActual === "oficial",
            onClick: () => irA("oficial") },
          { id: "actas-onpe", etiqueta: "Actas ONPE", icono: <FileSearch className="h-5 w-5" />,
            activo: vistaActual === "actas-onpe",
            onClick: () => irA("actas-onpe") },
          { id: "credenciales", etiqueta: "Credenciales", icono: <IdCard className="h-5 w-5" />,
            activo: vistaActual === "credenciales",
            onClick: () => irA("credenciales") },
        ]
      : []),
    ...(puedeVerPersoneros
      ? [{ id: "personeros", etiqueta: "Personeros", icono: <UserCheck className="h-5 w-5" />,
            activo: vistaActual === "personeros",
            onClick: () => irA("personeros") }]
      : []),
    ...(puedeGestionarUsuarios
      ? [{ id: "usuarios", etiqueta: "Usuarios", icono: <Users className="h-5 w-5" />,
            activo: vistaActual === "usuarios",
            onClick: () => irA("usuarios") }]
      : []),
  ];

  const [tituloVista, bajadaVista] = TITULOS[vistaActual];

  return (
    <MaterialShell
      nav={nav}
      titulo={tituloVista}
      bajada={bajadaVista}
      usuario={sesionGuardada()?.usuario.nombre_completo ?? ""}
      insignia={ROL_CORTO[miRol] ?? miRol}
      colorInsignia={ROL_BADGE[miRol] ?? "bg-slate-500"}
      onSalir={() => { void logout().finally(() => window.location.reload()); }}
    >

      {vista === "actas" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <Actas />
        </div>
      )}

      {vista === "usuarios" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <UsuariosPanel />
        </div>
      )}

      {vista === "computo" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <Dashboard />
        </div>
      )}

      {vista === "oficial" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <SalaOnpeOficial />
        </div>
      )}

      {vista === "actas-onpe" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <ActasOnpeOficial />
        </div>
      )}


      {vista === "credenciales" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <Credenciales />
        </div>
      )}

      {vista === "personeros" && (
        <div className="rounded-2xl bg-white p-4 shadow-md sm:p-6">
          <PersonerosPanel />
        </div>
      )}

      {/* MAIN CONTENT: dos secciones separadas — Votos y Personeros */}
      {!algunaVista && (
        <div className="space-y-6">
          {/* ALERTAS OPERATIVAS: cada alerta clicable lleva al acta o sección */}
          {(observed > 0 || inconsistentes.length > 0 || (coberturaResumen?.rojos ?? 0) > 0) && (
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-2xl border border-amber-300 bg-[#FFF8E9] px-5 py-3.5">
              <span className="text-sm font-black uppercase tracking-wider text-[#8A5410]">
                ⚠ Requiere atención
              </span>
              {inconsistentes.length > 0 && inconsistentes.slice(0, 3).map((i) => (
                <button
                  key={`inc-${i.acta_id}`}
                  onClick={() => abrirFicha(i.acta_id, i.numero_mesa)}
                  title="Abrir la ficha del acta"
                  className="text-xs font-bold text-[#A82B24] underline decoration-red-400 underline-offset-2 hover:text-red-900"
                >
                  🚨 Mesa {i.numero_mesa}: {i.tipo === "EXCEDE_PADRON"
                    ? `declara ${i.total_votantes} votantes > ${i.suma_votos ? "" : ""}padrón`
                    : `suma ${i.suma_votos} ≠ votantes ${i.total_votantes || "—"}`} →
                </button>
              ))}
              {inconsistentes.length > 3 && (
                <span className="text-[11px] font-bold text-[#A82B24]">
                  …y {inconsistentes.length - 3} más
                </span>
              )}
              {observed > 0 && (
                <button
                  onClick={onShowActas}
                  className="text-xs font-bold text-[#8A5410] underline decoration-amber-400 underline-offset-2 hover:text-amber-900"
                >
                  {observed} acta{observed === 1 ? "" : "s"} observada{observed === 1 ? "" : "s"} por revisar →
                </button>
              )}
              {(coberturaResumen?.rojos ?? 0) > 0 && (
                <button
                  onClick={() => setSeccion("personeros")}
                  className="text-xs font-bold text-[#8A5410] underline decoration-amber-400 underline-offset-2 hover:text-amber-900"
                >
                  {coberturaResumen?.rojos}{" "}
                  {coberturaResumen?.rojos === 1 ? "local sin cubrir" : "locales sin cubrir"} →
                </button>
              )}
            </div>
          )}

          {/* KPIs EJECUTIVOS (estilo Material: baldosa + dato) */}
          <section aria-label="Indicadores" className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
            {/* ALERTAS DE CÓMPUTO: observadas JEE + actas con datos erróneos.
                Clic → abre la pestaña Cómputo (donde se resuelven). */}
            <button
              type="button"
              onClick={() => irA("computo")}
              title={`Desglose: ${observed} observada(s) JEE · ${porTipoAlerta.EXCEDE_PADRON ?? 0} excede padrón · ${porTipoAlerta.SIN_VOTANTES ?? 0} sin votantes · ${porTipoAlerta.DESCUADRE ?? 0} descuadre`}
              className={`flex items-center gap-3 rounded-2xl border-2 p-4 text-left shadow-xs transition hover:shadow-md active:scale-[0.99] ${
                alertasComputo > 0 ? "border-amber-400 bg-[#FFF8E9]/70" : "border-slate-200 bg-white"
              }`}
            >
              <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-white shadow-xs ${alertasComputo > 0 ? "bg-[#FFF8E9]0" : "bg-slate-300"}`}>
                <ShieldAlert className="h-5 w-5" />
              </span>
              <span className="min-w-0">
                <span className="block text-[10px] font-black uppercase tracking-wider text-slate-400">
                  Alertas de Cómputo
                </span>
                <span className="block font-mono text-xl font-black tabular-nums text-slate-900">
                  {formatVotes(alertasComputo)}
                </span>
                <span className="block text-[11px] font-bold leading-snug text-[#8A5410]">
                  {formatVotes(observed)} JEE · {inconsistentes.length} datos erróneos →
                </span>
              </span>
            </button>
            {([
              ["Mesas en padrón", formatVotes(summary.total_tables ?? 0), "locales en tu alcance",
                <ClipboardList key="k1" className="h-5 w-5" />, "bg-[#E02020]"],
              ["Contabilizadas", formatVotes(processed), `${formatVotes(observed)} observadas`,
                <BarChart3 key="k2" className="h-5 w-5" />, "bg-emerald-600"],
              ["Observadas", formatVotes(observed), "requieren revisión",
                <ShieldCheck key="k3" className="h-5 w-5" />, "bg-[#FFF8E9]0"],
              ["Avance", `${progressPct}%`, "actas sobre mesas",
                <PieChart key="k4" className="h-5 w-5" />, "bg-red-700"],
              ["Sin cubrir", formatVotes(coberturaResumen?.rojos ?? 0), `de ${formatVotes(coberturaResumen?.total ?? 0)} locales`,
                <MapPin key="k5" className="h-5 w-5" />, "bg-red-600"],
              ["Con foto", formatVotes(almacen?.con_foto ?? 0), `${formatVotes(almacen?.sin_foto ?? 0)} sin imagen`,
                <IdCard key="k6" className="h-5 w-5" />, "bg-sky-600"],
              ["Ahorro WebP", formatKB(almacen?.ahorro_kb ?? 0), `${almacen?.ahorro_pct ?? 0}% · ${formatVotes(almacen?.imagenes_procesadas ?? 0)} fotos`,
                <HardDrive key="k7" className="h-5 w-5" />, "bg-violet-600"],
              ["Actas vacías", formatVotes(almacen?.actas_vacias_rechazadas ?? 0), `${formatVotes(almacen?.rechazos_integridad ?? 0)} otros rechazos (R0-R2)`,
                <ShieldCheck key="k8" className="h-5 w-5" />, "bg-rose-700"],
            ] as const).map(([etiqueta, valor, bajada, icono, color]) => (
              <div key={etiqueta} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-white shadow-xs ${color}`}>
                  {icono}
                </span>
                <span className="min-w-0">
                  <span className="block text-[10px] font-black uppercase tracking-wider text-slate-400">
                    {etiqueta}
                  </span>
                  <span className="block font-mono text-xl font-black tabular-nums text-slate-900">
                    {valor}
                  </span>
                  {/* Sin truncate: el texto de apoyo se envuelve para que
                      siempre sea legible (antes se cortaba y no se entendía). */}
                  <span className="block text-[11px] leading-snug text-slate-400">{bajada}</span>
                </span>
              </div>
            ))}
          </section>

          {/* SELECTOR DE SECCIÓN */}
          <div className="grid grid-cols-2 gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-xs">
            {([
              ["votos", "Votos", "Actas, resultados y cómputo", <Vote key="v" className="h-5 w-5" />],
              ["personeros", "Personeros", "Cobertura, mapa y equipo de campo", <UserCheck key="p" className="h-5 w-5" />],
            ] as const).map(([valor, titulo, bajada, icono]) => (
              <button
                key={valor}
                onClick={() => setSeccion(valor)}
                aria-pressed={seccion === valor}
                className={`flex min-h-[64px] items-center gap-3 rounded-xl px-4 py-2.5 text-left transition active:scale-[0.99] ${
                  seccion === valor
                    ? "bg-[#E02020] text-white shadow"
                    : "bg-white text-slate-500 hover:bg-slate-50"
                }`}
              >
                <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                  seccion === valor ? "bg-white/20 text-white" : "bg-slate-100 text-slate-500"
                }`}>
                  {icono}
                </span>
                <span>
                  <span className="block text-sm font-black">{titulo}</span>
                  <span className={`block text-[11px] ${seccion === valor ? "text-red-200" : "text-slate-400"}`}>
                    {bajada}
                  </span>
                </span>
              </button>
            ))}
          </div>

          {seccion === "votos" && (
          <>
          {/* SCOPE TABS (orden oficial R → P → D) + SELECTOR DE DISTRITO */}
          <nav className="border-b border-slate-200 bg-slate-100">
            <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-2 px-6">
              {TABS.map(({ value, desc }) => (
                <button
                  key={value}
                  onClick={() => setActiveScope(value)}
                  className={`flex items-center gap-2 border-b-4 px-6 py-3.5 text-xs font-black transition ${
                    activeScope === value
                      ? "border-[#E02020] bg-white text-[#E02020]"
                      : "border-transparent text-slate-500 hover:bg-slate-200"
                  }`}
                >
                  <span>{value === "DISTRITAL" && nombreDistrito ? `MUNICIPAL DISTRITAL (${nombreDistrito})` : desc}</span>
                </button>
              ))}
              <label className="ml-auto flex items-center gap-2 py-2 text-xs font-bold text-slate-600">
                Distrito
                <select
                  value={ubigeoSel}
                  onChange={(e) => setUbigeoSel(e.target.value)}
                  className="max-w-64 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-bold text-slate-700"
                >
                  <option value="">Toda la región (8 provincias)</option>
                  {distritosPorProvincia.map(([prov, g]) => (
                    <optgroup key={prov} label={g.nombre}>
                      {g.items.map((d) => (
                        <option key={d.ubigeo} value={d.ubigeo}>
                          {d.distrito} ({d.mesas} mesas)
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </label>
            </div>
          </nav>

          {/* PROGRESS STATUS — cabecera de métricas estilo Sala de Cómputo */}
          <section className="mb-8 rounded-2xl border border-slate-200 border-t-[3px] border-t-[#E02020] bg-white px-5 py-4 shadow-xs">
            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              {/* Marca + progreso */}
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E02020] text-sm font-black text-white shadow-lg shadow-red-900/40">
                  FA
                </span>
                <span>
                  <span className="block text-sm font-black tracking-wide text-slate-900">
                    Cómputo Electoral · Arequipa 2026
                  </span>
                  <span className="block text-[11px] font-semibold text-slate-500">
                    {etiquetaAmbito} · {fechaHoy()}
                  </span>
                </span>
              </div>

              <div className="ml-auto flex flex-wrap items-center gap-x-7 gap-y-2">
                <div className="w-44">
                  <span className="block text-[10px] font-black uppercase tracking-wider text-[#C41616]">
                    Actas procesadas
                  </span>
                  <span className="flex items-baseline gap-2">
                    <span className="font-mono text-xl font-black text-slate-900">{progressPct}%</span>
                    <span className="font-mono text-[11px] text-slate-500">
                      {formatVotes(processed)}/{formatVotes(summary.total_tables)}
                    </span>
                  </span>
                  <span className="mt-1 block h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <span
                      className="block h-full rounded-full bg-gradient-to-r from-[#E02020] to-[#A01010] transition-all duration-700"
                      style={{ width: `${progressPct}%` }}
                    />
                  </span>
                </div>
                {([
                  ["Contabilizadas", formatVotes(processed), "text-slate-900"],
                  ["Observadas JEE", formatVotes(observed), "text-amber-600"],
                  ["Pendientes", formatVotes(pending), "text-slate-500"],
                ] as const).map(([k, v, cls]) => (
                  <div key={k} className="max-w-52">
                    <span className="block text-[10px] font-black uppercase tracking-wider text-[#C41616]">
                      {k}
                    </span>
                    <span className={`block font-mono text-sm font-black ${cls}`}>{v}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* CONSEJO REGIONAL POR PROVINCIA — sección dedicada del tab
              CONSEJERO: una tarjeta legible por provincia con su ganador,
              sus curules y sus escaños (cabeza de lista incluida). */}
          {activeScope === "CONSEJERO" && consejerosPorProvincia.length > 0 && (
            <section className="mb-10 overflow-hidden rounded-2xl border border-slate-200 border-t-[3px] border-t-[#E02020] bg-white shadow-md">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-3.5">
                <h3 className="flex items-center gap-2 text-sm font-black uppercase tracking-wider text-slate-700">
                  <PieChart className="h-4 w-4 text-[#E02020]" />
                  Consejo Regional · Resultado por Provincia
                </h3>
                <span className="rounded-full bg-[#FDF3F2] px-3 py-1 text-[11px] font-black text-[#C41616]">
                  16 curules · 8 circunscripciones provinciales
                </span>
              </div>
              <p className="px-5 pt-3 text-[11px] text-slate-400">
                Cada provincia elige sus consejeros con su propia columna del acta (lista cerrada,
                sin voto preferencial). Escaños proyectados por cifra repartidora (d'Hondt) sobre
                las actas procesadas; entran los primeros de cada lista.
              </p>
              <div className="grid gap-4 p-5 md:grid-cols-2 xl:grid-cols-4">
                {consejerosPorProvincia.map((p) => (
                  <article key={p.ubigeo}
                    className={`rounded-xl border p-4 transition hover:shadow-md ${
                      p.ganador ? "border-slate-200 bg-white" : "border-dashed border-slate-200 bg-slate-50/60"}`}>
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="truncate text-sm font-black uppercase tracking-wide text-slate-800">
                        {p.provincia}
                      </h4>
                      <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-bold text-slate-500">
                        {p.curules} {p.curules === 1 ? "curul" : "curules"}
                      </span>
                    </div>
                    {p.ganador ? (
                      <>
                        {/* Ganador estilo Top 2: avatar con anillo del partido +
                            gradiente + foto del candidato cabecera */}
                        <div
                          className="-mx-4 -mt-3 mb-3 flex items-center gap-3 rounded-t-xl px-4 py-3"
                          style={{
                            background: `linear-gradient(135deg, ${p.ganador.color}1A 0%, transparent 70%)`,
                          }}
                        >
                          <span
                            className="shrink-0 rounded-full p-[3px] shadow-md"
                            style={{ background: `linear-gradient(135deg, ${p.ganador.color}, ${p.ganador.color}99)` }}
                          >
                            {p.ganador.foto ? (
                              <img
                                src={p.ganador.foto}
                                alt={p.ganador.electos[0] || p.ganador.organizacion}
                                className="h-14 w-14 rounded-full border-2 border-white object-cover"
                              />
                            ) : (
                              <span
                                className="flex h-14 w-14 items-center justify-center rounded-full border-2 border-white text-lg font-black text-white"
                                style={{ backgroundColor: p.ganador.color }}
                              >
                                {(p.ganador.organizacion ?? "?").charAt(0)}
                              </span>
                            )}
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[13px] font-black leading-tight text-slate-800" title={p.ganador.organizacion}>
                              {p.ganador.organizacion}
                            </p>
                            {p.ganador.electos[0] && (
                              <p className="truncate text-[11px] font-semibold text-slate-500" title={p.ganador.electos[0]}>
                                {p.ganador.electos[0]}
                              </p>
                            )}
                            <p className="mt-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                              Lista más votada
                            </p>
                          </div>
                          <span className="shrink-0 font-mono text-lg font-black tabular-nums text-[#E02020]">
                            {formatVotes(p.ganador.votos)}
                          </span>
                        </div>
                        {/* Escaños d'Hondt con cabeza de lista y logo */}
                        <div className="space-y-1.5">
                          {p.escanos.map((e) => (
                            <div key={e.organizacion}
                              className="flex items-center gap-2.5 rounded-lg border border-slate-100 bg-slate-50 px-2.5 py-2">
                              {/* Logo mini del partido o avatar de respaldo */}
                              {e.logo ? (
                                <img src={e.logo} alt={e.organizacion} title={e.organizacion}
                                  className="h-8 w-8 shrink-0 rounded-lg border border-slate-200 bg-white object-contain p-0.5"
                                />
                              ) : (
                                <span
                                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[11px] font-black text-white"
                                  style={{ backgroundColor: e.color }}
                                  title={e.organizacion}
                                >
                                  {(e.organizacion ?? "?").charAt(0)}
                                </span>
                              )}
                              <span className="min-w-0 flex-1">
                                <span className="block truncate text-[11px] font-bold text-slate-700" title={e.organizacion}>
                                  {e.organizacion}
                                </span>
                                <span className="block truncate text-[10px] font-medium text-slate-400" title={e.electos.join(", ")}>
                                  {e.electos.join(", ") || "—"}
                                </span>
                              </span>
                              <span
                                className="shrink-0 rounded-full bg-white px-2 py-0.5 font-mono text-[11px] font-black text-slate-700 shadow-xs"
                                title={`${e.curules_ganados ?? 1} curul(es) por d'Hondt`}
                              >
                                ×{e.curules_ganados ?? 1}
                              </span>
                            </div>
                          ))}
                        </div>
                      </>
                    ) : (
                      <p className="mt-3 text-[11px] leading-relaxed text-slate-400">
                        Sin actas procesadas todavía.
                        <span className="block">Sus {p.curules} consejeros se definen sólo con votos de esta provincia.</span>
                      </p>
                    )}
                  </article>
                ))}
              </div>
            </section>
          )}

          {/* TOP 2 — tarjetas con brecha en vivo entre el 1º y el 2º.
              En CONSEJERO no aplica (la contienda es por provincia, no
              regional): se omite el ranking general mezclado. */}
          {activeScope !== "CONSEJERO" && (<>
          <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-[#E02020]">
              <PieChart className="h-4 w-4" />
              <span>Primeros Lugares (Top 2 Candidatos)</span>
            </div>
            {topTwo.length === 2 && totalValidVotes > 0 && (
              <span className="flex items-center gap-2 rounded-full border border-[#E02020]/25 bg-[#FDF3F2] px-3.5 py-1.5 text-[11px] font-black text-[#C41616]">
                <span className="h-2 w-2 animate-pulse rounded-full bg-[#E02020]" />
                Brecha: +{formatVotes(brechaVotos)} votos ({brechaPp.toFixed(1)} pp) para{" "}
                {topTwo[0].name.split(" ")[0]}
              </span>
            )}
          </div>

          {!summary ? (
            <p className="py-12 text-center text-slate-400">Cargando resultados…</p>
          ) : (
            <section className="mb-10 grid grid-cols-1 gap-6 md:grid-cols-2">
              {topTwo.map((c, idx) => {
                const base = c.color || "#E02020";
                const pctValidos =
                  totalValidVotes > 0 ? (100 * c.votes) / totalValidVotes : 0;
                return (
                  <article
                    key={c.candidate_id}
                    className="overflow-hidden rounded-2xl border border-slate-200 border-t-[3px] bg-white shadow-md transition duration-300 hover:-translate-y-0.5 hover:shadow-xl"
                    style={{ borderTopColor: base }}
                  >
                    {/* Identidad estilo Sala: foto + insignia + % en una fila */}
                    <div
                      className="flex items-center gap-4 px-5 py-4"
                      style={{
                        background: `linear-gradient(135deg, ${base}1A 0%, transparent 70%)`,
                      }}
                    >
                      {/* Avatar con anillo del color del partido */}
                      <span
                        className="shrink-0 rounded-full p-[3px] shadow-md"
                        style={{ background: `linear-gradient(135deg, ${base}, ${sombrear(base, 0.6)})` }}
                      >
                        {c.photo_url ? (
                          <img
                            src={c.photo_url}
                            alt={c.name}
                            className="h-16 w-16 rounded-full border-2 border-white object-cover"
                          />
                        ) : (
                          <span
                            className="flex h-16 w-16 items-center justify-center rounded-full border-2 border-white text-xl font-black text-white"
                            style={{ backgroundColor: base }}
                          >
                            {(c.name ?? "?").charAt(0)}
                          </span>
                        )}
                      </span>
                      <div className="min-w-0 flex-1">
                        <span
                          className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-black uppercase tracking-widest text-white shadow-xs"
                          style={{ backgroundColor: base }}
                        >
                          {idx === 0 && <span aria-hidden>👑</span>}
                          #{idx + 1} · {etiquetaAmbito}
                        </span>
                        <h3 className="mt-1 truncate text-lg font-black text-slate-900">
                          {c.name}
                        </h3>
                        <p className="truncate text-xs font-bold uppercase tracking-wide text-slate-500">
                          {c.party}
                        </p>
                      </div>
                      <div className="shrink-0 text-right">
                        <p className="font-mono text-3xl font-black tabular-nums text-slate-900">
                          {pctValidos.toFixed(1)}
                          <span className="text-base">%</span>
                        </p>
                        <p className="font-mono text-xs font-bold text-slate-700">
                          {formatVotes(c.votes)} votos
                        </p>
                        <p className="font-mono text-[10px] text-slate-400">
                          de {formatVotes(totalValidVotes)} válidos
                        </p>
                      </div>
                    </div>
                    {/* Logo del partido + barra + lectura de ventaja */}
                    <div className="flex items-center gap-4 px-5 pb-5">
                      {c.symbol ? (
                        <img
                          src={c.symbol}
                          alt={c.party}
                          title={c.party}
                          className="h-10 w-10 shrink-0 rounded-xl border border-slate-200 bg-white object-contain p-1 shadow-xs"
                        />
                      ) : (
                        <span
                          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-sm font-black text-white shadow-xs"
                          style={{ backgroundColor: base }}
                          title={c.party}
                        >
                          {(c.party ?? "?").charAt(0)}
                        </span>
                      )}
                      <div className="flex-1">
                        <div className="h-3 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full transition-all duration-700 ease-out"
                            style={{
                              width: `${Math.min(100, pctValidos)}%`,
                              background: `linear-gradient(90deg, ${base}, ${sombrear(base, 0.7)})`,
                            }}
                          />
                        </div>
                        {topTwo.length === 2 && totalValidVotes > 0 && (
                          <p className="mt-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                            {idx === 0
                              ? `Ventaja de ${formatVotes(brechaVotos)} votos sobre el 2º lugar`
                              : `A ${formatVotes(brechaVotos)} votos del primer lugar`}
                          </p>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </section>
          )}
          </>) }

          {/* RESULTADOS + MAPA lado a lado (3:2). En CONSEJERO el ranking
              general se omite: el cómputo legible es el de la sección por
              provincia de arriba; el mapa sigue mostrando la cobertura. */}
          <section className={`grid gap-4 items-start ${activeScope === "CONSEJERO" ? "" : "lg:grid-cols-5"}`}>
            {activeScope !== "CONSEJERO" && (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-3">
              <div className="mb-6 flex items-center justify-between border-b border-slate-100 pb-3">
                <h3 className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-[#E02020]">
                  <BarChart3 className="h-4 w-4" />
                  <span>Resultados Generales por Agrupación Política</span>
                </h3>
                <div className="flex items-center gap-3">
                  <div
                    className="flex items-center gap-0.5 rounded-lg bg-slate-100 p-0.5"
                    role="group"
                    aria-label="Orden del listado de agrupaciones"
                  >
                    <button
                      type="button"
                      onClick={() => setOrdenPartidos("cedula")}
                      aria-pressed={ordenPartidos === "cedula"}
                      title="Orden de la cédula (sorteo de la ONPE): nacionales primero, movimientos regionales después"
                      className={`rounded-md px-2.5 py-1 text-[11px] font-black uppercase transition ${
                        ordenPartidos === "cedula"
                          ? "bg-white text-[#E02020] shadow-xs"
                          : "text-slate-500 hover:text-slate-700"
                      }`}
                    >
                      Cédula
                    </button>
                    <button
                      type="button"
                      onClick={() => setOrdenPartidos("votos")}
                      aria-pressed={ordenPartidos === "votos"}
                      title="Ordenar por votos (ranking)"
                      className={`rounded-md px-2.5 py-1 text-[11px] font-black uppercase transition ${
                        ordenPartidos === "votos"
                          ? "bg-white text-[#E02020] shadow-xs"
                          : "text-slate-500 hover:text-slate-700"
                      }`}
                    >
                      Votos
                    </button>
                  </div>
                  <span className="text-[11px] font-bold uppercase text-slate-400">
                    Votos Válidos: {formatVotes(totalValidVotes)}
                  </span>
                </div>
              </div>

              <div className="space-y-2">
                {porPartido.length === 0 && (
                  <p className="py-4 text-center text-sm text-slate-400">
                    Sin votos contabilizados en este ámbito.
                  </p>
                )}
                {porPartidoOrdenado.map((p, idx) => {
                  const pct =
                    totalValidVotes > 0
                      ? ((p.votes / totalValidVotes) * 100).toFixed(2)
                      : "0.00";
                  // Con un solo ámbito la casita es inequívoca; si la vista
                  // agrega distritos, el mismo partido ocupa varias y no se
                  // muestra un número que no correspondería a ninguna acta.
                  const casita = p.casitas.length === 1 ? p.casitas[0] : null;
                  return (
                    <div
                      key={p.party}
                      className="flex items-center gap-3 rounded-xl px-3 py-2.5 transition hover:bg-slate-50"
                    >
                      <span className="w-6 shrink-0 font-mono text-xs font-black text-slate-300">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      {p.symbol ? (
                        <img
                          src={p.symbol}
                          alt={p.party}
                          className="h-10 w-10 shrink-0 rounded-xl border border-slate-200 bg-white object-contain p-1 shadow-xs"
                        />
                      ) : (
                        <span
                          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-sm font-black text-white shadow-xs"
                          style={{ backgroundColor: p.color }}
                        >
                          {p.party.charAt(0)}
                        </span>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-baseline justify-between gap-2">
                          <p className="truncate text-sm font-black text-slate-800">
                            {p.party}
                          </p>
                          <p className="shrink-0 font-mono text-xs font-bold text-[#E02020]">
                            {pct}% · {formatVotes(p.votes)}
                          </p>
                        </div>
                        <p className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                          <span className="truncate">{p.candidato}</span>
                          {casita !== null && (
                            <span
                              className="shrink-0 rounded border border-slate-200 bg-slate-50 px-1 py-px font-mono text-[10px] font-bold text-slate-500"
                              title="Casita del acta: la fila de la columna en la cédula"
                            >
                              casita {casita}
                            </span>
                          )}
                        </p>
                        <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full transition-all duration-500"
                            style={{
                              width: `${pct}%`,
                              background: `linear-gradient(90deg, ${p.color}, ${sombrear(p.color, 0.7)})`,
                            }}
                          />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            )}

            {/* MAPA ELECTORAL — ganadores por distrito (herencia de la Sala de Cómputo) */}
            <div className={`flex w-full flex-col items-center justify-between rounded-2xl border border-slate-200 bg-white p-6 shadow-xs ${activeScope === "CONSEJERO" ? "" : "lg:col-span-2"}`}>
              <div className="mb-4 w-full border-b border-slate-100 pb-2 text-left">
                <h3 className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-[#E02020]">
                  <MapPin className="h-4 w-4" />
                   <span>Mapa Electoral: ganadores por distrito — {etiquetaAmbito}</span>
                </h3>
                <p className="text-[11px] text-slate-500">
                  Siluetas INEI por UBIGEO sobre el padrón real ONPE de Arequipa
                </p>
              </div>

              {/* Pestañas: coroplético territorial vs. puntos por local. */}
              <div className="mb-3 flex w-full items-center gap-2">
                <div className="flex overflow-hidden rounded-lg border border-slate-200">
                  {([
                    ["coropletico", "Mapa coroplético"],
                    ["locales", "Locales de votación"],
                  ] as const).map(([id, etiqueta]) => (
                    <button
                      key={id}
                      onClick={() => setVistaMapa(id)}
                      className={`px-3 py-1.5 text-[11px] font-black ${
                        vistaMapa === id
                          ? "bg-[#E02020] text-white"
                          : "bg-white text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      {etiqueta}
                    </button>
                  ))}
                </div>
                {vistaMapa === "coropletico" && !ubigeoSel && (
                  <span className="text-[11px] font-semibold text-slate-400">
                    Clic en un distrito para filtrar el tablero
                  </span>
                )}
              </div>

              <div className="my-4 h-[30rem] w-full overflow-hidden rounded-xl border border-slate-100 bg-slate-50">
                {vistaMapa === "coropletico" ? (
                  <ChoroplethMap
                    ubigeoSel={ubigeoSel}
                    onSelectUbigeo={(u) => setUbigeoSel(u)}
                    alto="30rem"
                    modoInicial="ganador"
                  />
                ) : (
                  <MapView ubigeo={ubigeoSel || undefined} alto="30rem" />
                )}
              </div>

              <div className="w-full text-center text-[11px] font-medium text-slate-400">
                {vistaMapa === "coropletico"
                  ? "Siluetas oficiales INEI coloreadas por ganador distrital (o avance de actas). " +
                    "El clic sobre un distrito o provincia enfoca su silueta y recalcula KPIs, Top 2 y ranking."
                  : "Locales reales del padrón ONPE de Arequipa. Cada marcador se ubica " +
                    "en el centro de su distrito: el padrón no publica coordenadas por local."}
              </div>
            </div>
          </section>
          </>
          )}

          {/* ============ SECCIÓN PERSONEROS ============ */}
          {seccion === "personeros" && (
          <>
          {/* Acceso directo a la gestión del equipo */}
          <button
            onClick={() => irA("personeros")}
            className="mb-6 flex w-full min-h-[64px] items-center justify-between gap-3 rounded-2xl border-2 border-[#E02020] bg-[#FDF3F2] px-5 py-3 text-left transition hover:bg-[#FAE6E4] active:scale-[0.99]"
          >
            <span>
              <span className="block text-sm font-black text-[#E02020]">
                🦺 Gestionar personeros y asignaciones
              </span>
              <span className="block text-[11px] text-slate-500">
                Equipo de campo, mesas asignadas y check-ins del día
              </span>
            </span>
            <span className="text-xl font-black text-[#E02020]">→</span>
          </button>

          {/* Semáforo de cobertura */}
          <CoberturaPanel />
          </>
          )}

      {ficha && (
        <ActaDetailModal
          acta={fichaActa}
          numeroMesa={fichaActa ? null : ficha.numeroMesa}
          onClose={() => { setFicha(null); setFichaActa(null); }}
        />
      )}

          {/* BARRA DE ESTADO */}
          <footer className="mt-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 rounded-2xl border border-slate-200 bg-white px-6 py-4 text-xs text-slate-500 shadow-xs">
            <span className="flex items-center gap-2 font-bold text-slate-600">
              <ShieldCheck className="h-4 w-4 text-[#0E7A4A]" />
              Reconciliación de actas verificada
            </span>
            <span className="flex items-center gap-1.5 font-semibold">
              <span className="h-2 w-2 animate-pulse rounded-full bg-[#F1F8F4]0" />
              API operativa
            </span>
            <span className="hidden sm:block">
              {etiquetaAmbito} · {activeScope}
            </span>
            <span className="font-mono text-slate-400">Cómputo Arequipa 2026 · v1</span>
          </footer>
        </div>
      )}
    </MaterialShell>
  );
}
