import { useCallback, useEffect, useMemo, useState } from "react";
import { api, sesionGuardada } from "./api";
import type { ActaRecord } from "./types";
import ActaDetailModal from "./components/ActaDetailModal";
import ChoroplethMap from "./components/ChoroplethMap";

/* ==================================================================== *
 *  Dashboard — Cómputo electoral en tiempo real (réplica ONPE)
 *
 *  Tarjetas de KPIs (actas procesadas, observadas, % avance, % participación)
 *  y resultados por organización política con barras de progreso.
 *  Fuente: GET /api/v1/resultados/resumen?tipo_eleccion=...&top=...
 * ==================================================================== */

interface Partido {
  organizacion: string;
  candidato: string;
  color: string;
  votos: number;
  porcentaje: number;
}

interface DistritoAvance {
  ubigeo: string;
  distrito: string;
  mesas: number;
  actas: number;
  observadas: number;
  avance_pct: number;
}

interface ActaObservada {
  numero_mesa: string;
  local: string;
  ubigeo: string;
  distrito: string;
  /* Id de la mesa: presente para abrir la ficha con un clic. */
  acta_id?: number | null;
}

interface EscanoConsejero {
  organizacion: string;
  color: string;
  votos: number;
  electos: string[];
  curules_ganados?: number;
  foto?: string | null;
  logo?: string | null;
}
interface ConsejeroProvincia {
  provincia: string;
  ubigeo: string;
  ganador: EscanoConsejero | null;
  escanos: EscanoConsejero[];
  curules: number;
}
interface Ganador {
  organizacion: string;
  color: string;
  votos: number;
}
interface InconsistenciaActa {
  acta_id: number;
  numero_mesa: string;
  local: string;
  distrito: string;
  suma_votos: number;
  total_votantes: number;
  electores_habiles: number;
  diferencia: number;
  tipo: "SIN_VOTANTES" | "DESCUADRE" | "EXCEDE_PADRON";
  mensaje: string;
}

interface Resumen {
  total_mesas: number;
  total_actas: number;
  actas_normales: number;
  actas_observadas: number;
  avance_pct: number;
  participacion_pct: number;
  tipo_eleccion: string;
  electores_habiles: number;
  votos_validos: number;
  votos_blancos: number;
  votos_nulos: number;
  votos_impugnados: number;
  votos_emitidos: number;
  partidos: Partido[];
  distritos: DistritoAvance[];
  observadas: ActaObservada[];
  ganadores?: Record<string, Ganador>;
  consejeros?: ConsejeroProvincia[];
  total_votantes_actas?: number;
  inconsistencias?: InconsistenciaActa[];
}

/* Orden oficial de la jornada; CONSEJERO = Consejo Regional (por provincia). */
const NIVELES = ["REGIONAL", "CONSEJERO", "PROVINCIAL", "DISTRITAL"] as const;
const ETIQUETA_NIVEL: Record<(typeof NIVELES)[number], string> = {
  REGIONAL: "GOBERNADOR",
  CONSEJERO: "CONSEJERO",
  PROVINCIAL: "PROVINCIAL",
  DISTRITAL: "DISTRITAL",
};

function authHeaders(): Record<string, string> {
  const s = sesionGuardada();
  return s ? { Authorization: `Bearer ${s.token}` } : {};
}

function Kpi({ etiqueta, valor, sub }: { etiqueta: string; valor: string; sub?: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
      <p className="text-[11px] font-black uppercase tracking-wider text-slate-500">{etiqueta}</p>
      <p className="mt-1 font-mono text-2xl font-black text-[#E02020]">{valor}</p>
      {sub && <p className="mt-0.5 text-[11px] text-slate-400">{sub}</p>}
    </div>
  );
}

const refrescoIcono = <span className="ml-1 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-[#F1F8F4]0" />;

export default function Dashboard() {
  const [nivel, setNivel] = useState<string>("DISTRITAL");
  const [resumen, setResumen] = useState<Resumen | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(true);
  /* Foco geográfico sincronizado con el mapa: "" = toda la región. */
  const [ubigeoSel, setUbigeoSel] = useState("");
  /* Organización seleccionada en el ranking (resalta sus barras/detalle). */
  const [orgSel, setOrgSel] = useState<string | null>(null);
  const [ahora, setAhora] = useState(() => Date.now());
  /* Ficha del acta (ActaDetailModal): se abre desde las listas de
     inconsistencias y de observadas con un clic. */
  const [ficha, setFicha] = useState<{ id: number; numeroMesa: string | null } | null>(null);
  const [fichaActa, setFichaActa] = useState<ActaRecord | null>(null);
  const abrirFicha = (id: number, numeroMesa: string) => {
    setFicha({ id, numeroMesa });
    api.getActa(id).then(setFichaActa).catch(() => {
      // Sin detalle, la ficha igual abre con los datos de la mesa.
      setFichaActa(null);
    });
  };

  const cargar = useCallback(async (n: string, u: string) => {
    setCargando(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/v1/resultados/resumen?tipo_eleccion=${n}&top=10${u ? `&ubigeo=${u}` : ""}`,
        { headers: authHeaders() }
      );
      if (!res.ok) throw new Error(`Error ${res.status}`);
      setResumen((await res.json()) as Resumen);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setResumen(null);
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    void cargar(nivel, ubigeoSel);
  }, [cargar, nivel, ubigeoSel, ahora]);

  /* En vivo: recarga automática cada 30 s (Día D). */
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 30_000);
    return () => clearInterval(t);
  }, []);

  /* Agregado por agrupación: la misma organización compite en decenas de
     distritos; se suma y se conserva el candidato sólo si es único. */
  const partidos = (() => {
    const mapa = new Map<string, Partido>();
    for (const p of resumen?.partidos ?? []) {
      const actual = mapa.get(p.organizacion);
      if (!actual) {
        mapa.set(p.organizacion, { ...p });
      } else {
        actual.votos += p.votos;
        if (actual.candidato !== p.candidato) actual.candidato = "";
      }
    }
    return [...mapa.values()].sort((a, b) => b.votos - a.votos);
  })();

  const max = Math.max(1, ...partidos.map((p) => p.votos));
  const totalAgregado = partidos.reduce((s, p) => s + p.votos, 0) || 1;

  const ganadores = resumen?.ganadores ?? {};
  const resumenGanador = useMemo(() => {
    const m = new Map<string, number>();
    for (const g of Object.values(ganadores)) m.set(g.organizacion, (m.get(g.organizacion) ?? 0) + 1);
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [ganadores]);
  const nombreUbigeo = (() => {
    if (!ubigeoSel) return "Toda la región";
    const d = resumen?.distritos.find((x) => x.ubigeo === ubigeoSel);
    return d?.distrito ?? ubigeoSel;
  })();

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-sm font-black uppercase tracking-wider text-[#E02020]">
          Cómputo en tiempo real {refrescoIcono}
          <span className="ml-2 font-mono text-[10px] font-bold text-slate-400">
            {new Date(ahora).toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" })}
          </span>
        </h3>
        <div className="flex flex-wrap items-center gap-2">
          {ubigeoSel && (
            <button onClick={() => setUbigeoSel("")}
              className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-2.5 py-1.5 text-[11px] font-black text-[#A82B24]">
              ✕ {nombreUbigeo}
            </button>
          )}
          {NIVELES.map((n) => (
            <button
              key={n}
              onClick={() => setNivel(n)}
              className={`rounded-lg px-3 py-1.5 text-xs font-black uppercase tracking-wider ${
                nivel === n ? "bg-[#E02020] text-white" : "border bg-white text-slate-500"
              }`}
            >
              {ETIQUETA_NIVEL[n]}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <p className="rounded bg-[#FDF3F2] px-3 py-2 text-sm font-semibold text-[#A82B24]">{error}</p>
      )}
      {cargando && <p className="py-6 text-center text-sm text-slate-500">Cargando cómputo…</p>}

      {resumen && (
        <>
          {/* KPIs */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Kpi etiqueta="Mesas" valor={String(resumen.total_mesas)}
              sub="en padrón" />
            <Kpi etiqueta="Contabilizadas" valor={String(resumen.actas_normales)}
              sub={`${resumen.total_actas} registradas`} />
            <Kpi etiqueta="Observadas" valor={String(resumen.actas_observadas)}
              sub="para revisión" />
            <Kpi etiqueta="% Avance" valor={`${resumen.avance_pct}%`}
              sub="actas sobre mesas" />
            <Kpi etiqueta="% Participación" valor={`${resumen.participacion_pct}%`}
              sub={`${resumen.electores_habiles.toLocaleString("es-PE")} hábiles`} />
          </div>

          {/* ALERTA DE INTEGRIDAD: el total de votos de cada acta debe cuadrar
              con los VOTANTES de su cabecera y no exceder los electores
              hábiles del padrón. Si algo no cuadra, hay datos erróneos. */}
          {(resumen.inconsistencias?.length ?? 0) > 0 && (
            <div className="rounded-xl border border-amber-300 bg-[#FFF8E9] p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-[#FFF8E9]0 px-2.5 py-1 text-[11px] font-black uppercase tracking-wide text-white">
                  ⚠ Datos erróneos detectados
                </span>
                <span className="text-sm font-bold text-amber-900">
                  {resumen.inconsistencias!.length} acta{resumen.inconsistencias!.length === 1 ? "" : "s"} cuyo total NO coincide
                </span>
                <span className="ml-auto text-[11px] font-medium text-[#8A5410]">
                  Σ votos emitidos {resumen.votos_emitidos.toLocaleString("es-PE")} vs votantes declarados {(resumen.total_votantes_actas ?? 0).toLocaleString("es-PE")} · electores hábiles {resumen.electores_habiles.toLocaleString("es-PE")}
                </span>
              </div>
              <ul className="mt-3 space-y-1.5">
                {resumen.inconsistencias!.slice(0, 6).map((i) => (
                  <li key={`${i.acta_id}-${i.tipo}`}>
                    <button
                      onClick={() => abrirFicha(i.acta_id, i.numero_mesa)}
                      title="Abrir la ficha del acta"
                      className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition hover:shadow-sm ${
                        i.tipo === "EXCEDE_PADRON"
                          ? "border-red-300 bg-[#FDF3F2] text-[#A82B24] hover:border-red-400"
                          : "border-[#EFE0C4] bg-white text-amber-900 hover:border-amber-400"
                      }`}>
                      <span className="font-mono font-black underline decoration-dotted underline-offset-2">{i.numero_mesa}</span>
                      {" "}
                      <span className="font-semibold">{i.distrito || i.local}</span>
                      {" — "}{i.mensaje}
                      <span className="ml-1 font-mono">
                        (suma {i.suma_votos} vs votantes {i.total_votantes || "—"})
                      </span>
                    </button>
                  </li>
                ))}
                {(resumen.inconsistencias?.length ?? 0) > 6 && (
                  <li className="px-3 text-[11px] font-bold text-[#8A5410]">
                    …y {(resumen.inconsistencias?.length ?? 0) - 6} más. Revise la bandeja de actas.
                  </li>
                )}
              </ul>
            </div>
          )}

          {/* Mapa de resultados: color = ganador, clic = foca el cómputo */}
          <section className="rounded-2xl border border-slate-200 bg-white p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-xs font-black uppercase tracking-wider text-slate-500">
                Mapa de resultados · clic en un distrito para focar el cómputo
              </h4>
              <span className="text-[10px] font-bold text-slate-400">
                {Object.keys(ganadores).length} distritos con actas
              </span>
            </div>
            <div className="h-80 overflow-hidden rounded-xl border border-slate-100">
              <ChoroplethMap
                ubigeoSel={ubigeoSel}
                onSelectUbigeo={(u) => setUbigeoSel((prev) => (prev && prev === u ? "" : u))}
                modoInicial="ganador"
                alto="100%"
              />
            </div>
            {/* Fiscalías ganadas por organización (mini-ranking bajo el mapa) */}
            {resumenGanador.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {resumenGanador.map(([org, n], i) => (
                  <button key={org} onClick={() => setOrgSel((prev) => (prev === org ? null : org))}
                    title="Clic para resaltar en el ranking"
                    className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-bold transition ${
                      orgSel === org ? "border-[#E02020] bg-[#E02020] text-white" : "border-slate-200 bg-white text-slate-600 hover:border-slate-400"}`}>
                    <span className="inline-block h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: Object.values(ganadores).find((g) => g.organizacion === org)?.color }} />
                    {org}
                    <span className={`font-mono font-black ${orgSel === org ? "text-white" : "text-[#E02020]"}`}>×{n}</span>
                    {i === 0 && <span className="text-[9px] uppercase">· lidera</span>}
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* Estado de actas */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <h4 className="mb-3 text-xs font-black uppercase tracking-wider text-slate-500">
              Estado de las actas
            </h4>
            <div className="flex h-4 w-full overflow-hidden rounded-full bg-slate-100">
              <div className="h-full bg-[#F1F8F4]0" style={{
                width: `${resumen.total_mesas ? (100 * resumen.actas_normales) / resumen.total_mesas : 0}%` }} />
              <div className="h-full bg-[#FFF8E9]0" style={{
                width: `${resumen.total_mesas ? (100 * resumen.actas_observadas) / resumen.total_mesas : 0}%` }} />
            </div>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs font-bold text-slate-600">
              <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-[#F1F8F4]0" />
                {resumen.actas_normales} contabilizadas</span>
              <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-[#FFF8E9]0" />
                {resumen.actas_observadas} observadas</span>
              <span><span className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-slate-300" />
                {Math.max(0, resumen.total_mesas - resumen.total_actas)} pendientes</span>
            </div>
          </section>

          {/* Consejo Regional POR PROVINCIA: cada provincia es una
              circunscripción con sus propios curules (cifra repartidora). */}
          {nivel === "CONSEJERO" && (resumen.consejeros?.length ?? 0) > 0 && (
            <section className="rounded-2xl border border-slate-200 bg-white p-5">
              <h4 className="mb-1 text-xs font-black uppercase tracking-wider text-slate-500">
                Consejo Regional · Resultado por provincia
              </h4>
              <p className="mb-4 text-[11px] text-slate-400">
                Cada provincia elige sus consejeros con su propia columna del acta;
                los escaños se reparten por cifra repartidora (d'Hondt) proyectada
                sobre las actas procesadas.
              </p>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                {resumen.consejeros!.map((p) => (
                  <div key={p.ubigeo}
                    className={`rounded-xl border p-3 ${p.ganador ? "border-slate-200" : "border-slate-100 bg-slate-50"}`}>
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-black uppercase tracking-wide text-slate-700">
                        {p.provincia}
                      </span>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-bold text-slate-500">
                        {p.curules} {p.curules === 1 ? "curul" : "curules"}
                      </span>
                    </div>
                    {p.ganador ? (
                      <>
                        {/* Ganador estilo Top 2: avatar con anillo del partido +
                            gradiente + foto del candidato cabecera (igual al Panel). */}
                        <div
                          className="-mx-3 -mt-2 mb-3 flex items-center gap-2.5 rounded-t-xl px-3 py-2.5"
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
                                alt={p.ganador.electos?.[0] || p.ganador.organizacion}
                                className="h-12 w-12 rounded-full border-2 border-white object-cover"
                              />
                            ) : (
                              <span
                                className="flex h-12 w-12 items-center justify-center rounded-full border-2 border-white text-base font-black text-white"
                                style={{ backgroundColor: p.ganador.color }}
                              >
                                {(p.ganador.organizacion ?? "?").charAt(0)}
                              </span>
                            )}
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[12px] font-black leading-tight text-slate-800" title={p.ganador.organizacion}>
                              {p.ganador.organizacion}
                            </p>
                            {p.ganador.electos?.[0] && (
                              <p className="truncate text-[10px] font-semibold text-slate-500" title={p.ganador.electos[0]}>
                                {p.ganador.electos[0]}
                              </p>
                            )}
                            <p className="mt-0.5 text-[9px] font-bold uppercase tracking-wider text-slate-400">
                              Lista más votada
                            </p>
                          </div>
                          <span className="shrink-0 font-mono text-base font-black tabular-nums text-[#E02020]">
                            {p.ganador.votos.toLocaleString("es-PE")}
                          </span>
                        </div>
                        {/* Escaños d'Hondt: logo del partido, cabeza de lista y curules */}
                        <div className="space-y-1.5">
                          {p.escanos.map((e, i) => (
                            <div key={`${e.organizacion}-${i}`}
                              className="flex items-center gap-2 rounded-lg border border-slate-100 bg-slate-50 px-2 py-1.5">
                              {e.logo ? (
                                <img src={e.logo} alt={e.organizacion} title={e.organizacion}
                                  className="h-7 w-7 shrink-0 rounded-lg border border-slate-200 bg-white object-contain p-0.5"
                                />
                              ) : (
                                <span
                                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[10px] font-black text-white"
                                  style={{ backgroundColor: e.color }}
                                  title={e.organizacion}
                                >
                                  {(e.organizacion ?? "?").charAt(0)}
                                </span>
                              )}
                              <span className="min-w-0 flex-1">
                                <span className="block truncate text-[10px] font-bold text-slate-700" title={e.organizacion}>
                                  {e.organizacion}
                                </span>
                                <span className="block truncate text-[9px] font-medium text-slate-400" title={(e.electos ?? []).join(", ")}>
                                  {(e.electos ?? []).join(", ") || "—"}
                                </span>
                              </span>
                              <span
                                className="shrink-0 rounded-full bg-white px-1.5 py-0.5 font-mono text-[10px] font-black text-slate-700 shadow-xs"
                                title={`${e.curules_ganados ?? 1} curul(es) por d'Hondt`}
                              >
                                ×{e.curules_ganados ?? 1}
                              </span>
                            </div>
                          ))}
                        </div>
                      </>
                    ) : (
                      <p className="mt-2 text-[11px] text-slate-400">
                        Sin actas procesadas aún en esta provincia.
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Desglose de votos */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <h4 className="mb-3 text-xs font-black uppercase tracking-wider text-slate-500">
              Desglose de votos emitidos ({resumen.votos_emitidos.toLocaleString("es-PE")})
            </h4>
            <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
              {([
                ["Válidos", resumen.votos_validos, "#E02020"],
                ["Blancos", resumen.votos_blancos, "#94a3b8"],
                ["Nulos", resumen.votos_nulos, "#d97706"],
                ["Impugnados", resumen.votos_impugnados, "#dc2626"],
              ] as const).map(([et, v, color]) => (
                <div key={et} className="rounded-xl bg-slate-50 p-3 text-center">
                  <p className="text-[10px] font-black uppercase tracking-wider text-slate-500">{et}</p>
                  <p className="font-mono text-xl font-black" style={{ color }}>
                    {v.toLocaleString("es-PE")}
                  </p>
                  <p className="font-mono text-[11px] text-slate-400">
                    {resumen.votos_emitidos > 0
                      ? `${((100 * v) / resumen.votos_emitidos).toFixed(1)}%` : "—"}
                  </p>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <h4 className="mb-3 text-xs font-black uppercase tracking-wider text-slate-500">
              Resultados por organización política · {resumen.tipo_eleccion}
            </h4>
            {resumen.partidos.length === 0 && (
              <p className="py-4 text-center text-sm text-slate-400">
                Sin actas contabilizadas en este nivel.
              </p>
            )}
            <div className="space-y-2.5">
              {partidos.map((p) => (
                <button key={p.organizacion} onClick={() => setOrgSel((prev) => (prev === p.organizacion ? null : p.organizacion))}
                  title="Clic para resaltar esta organización en el mapa"
                  className={`block w-full rounded-lg p-1.5 text-left transition ${
                    orgSel === p.organizacion ? "bg-[#E02020]/5 ring-1 ring-[#E02020]/30" : "hover:bg-slate-50"}`}>
                  <div className="mb-1 flex items-baseline justify-between gap-2">
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-bold text-slate-800">
                        {p.organizacion}
                      </span>
                      {p.candidato && (
                        <span className="block truncate text-[11px] font-semibold text-slate-500">
                          {p.candidato}
                        </span>
                      )}
                    </span>
                    <span className="shrink-0 font-mono text-xs text-slate-500">
                      {p.votos.toLocaleString("es-PE")} ·{" "}
                      {((100 * p.votos) / totalAgregado).toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-3 overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full transition-all duration-700"
                      style={{
                        width: `${(p.votos / max) * 100}%`,
                        backgroundColor: p.color,
                        opacity: orgSel && orgSel !== p.organizacion ? 0.25 : 1,
                      }}
                    />
                  </div>
                </button>
              ))}
            </div>
          </section>

          {/* Avance por distrito */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <h4 className="mb-3 text-xs font-black uppercase tracking-wider text-slate-500">
              Avance por distrito ({resumen.distritos.length})
            </h4>
            {resumen.distritos.length === 0 ? (
              <p className="py-4 text-center text-sm text-slate-400">Sin distritos en el alcance.</p>
            ) : (
              <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                {resumen.distritos.map((d) => (
                  <div key={d.ubigeo} className="flex items-center gap-3">
                    <div className="w-40 shrink-0">
                      <p className="truncate text-xs font-bold text-slate-700">{d.distrito}</p>
                      <p className="font-mono text-[10px] text-slate-400">
                        {d.ubigeo} · {d.actas}/{d.mesas}{d.observadas > 0 ? ` · ${d.observadas} obs` : ""}
                      </p>
                    </div>
                    <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full rounded-full ${d.avance_pct >= 80 ? "bg-[#F1F8F4]0" : d.avance_pct >= 40 ? "bg-[#FFF8E9]0" : "bg-[#FDF3F2]0"}`}
                        style={{ width: `${Math.min(100, d.avance_pct)}%` }}
                      />
                    </div>
                    <span className="w-12 shrink-0 text-right font-mono text-xs font-bold text-slate-600">
                      {d.avance_pct}%
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Observadas */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <h4 className="mb-3 text-xs font-black uppercase tracking-wider text-slate-500">
              Actas observadas ({resumen.observadas.length})
            </h4>
            {resumen.observadas.length === 0 ? (
              <p className="py-4 text-center text-sm font-semibold text-[#0E7A4A]">
                ✓ Sin observadas en este corte.
              </p>
            ) : (
              <div className="max-h-64 overflow-y-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left uppercase tracking-wider text-slate-400">
                      <th className="py-1.5 pr-2">Mesa</th>
                      <th className="py-1.5 pr-2">Local</th>
                      <th className="py-1.5 pr-2">Distrito</th>
                    </tr>
                  </thead>
                  <tbody>
                    {resumen.observadas.map((o) => (
                      <tr key={o.numero_mesa}
                        className={`border-t border-slate-100 ${
                          o.acta_id ? "cursor-pointer hover:bg-slate-50" : ""}`}
                        onClick={() => o.acta_id && abrirFicha(o.acta_id, o.numero_mesa)}
                        title={o.acta_id ? "Abrir la ficha del acta" : undefined}>
                        <td className="py-1.5 pr-2 font-mono font-bold text-slate-800">
                          {o.acta_id
                            ? <span className="underline decoration-dotted underline-offset-2">{o.numero_mesa}</span>
                            : o.numero_mesa}
                        </td>
                        <td className="py-1.5 pr-2">{o.local}</td>
                        <td className="py-1.5 pr-2 text-slate-500">{o.distrito || o.ubigeo}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {ficha && (
        <ActaDetailModal
          acta={fichaActa}
          numeroMesa={fichaActa ? null : ficha.numeroMesa}
          onClose={() => { setFicha(null); setFichaActa(null); }}
        />
      )}
    </div>
  );
}
