/* Cobertura de personeros distrito por distrito: mapa + prioridad.
 *
 * La pregunta operativa es «¿dónde falta gente?», y se responde de dos maneras
 * que se complementan:
 *
 * - **Mapa**: el territorio. Cada distrito se colorea por lo que falta (o por
 *   el % cubierto, según el conmutador) y los filtros atenúan el resto, así se
 *   ve de un golpe en qué zona está el hueco.
 * - **Prioridad**: la lista corta, ordenada por mesas sin personero. El mapa
 *   dice dónde; la lista dice por dónde empezar.
 *
 * Los tres filtros (provincia, estado y nombre) mueven las dos vistas a la vez.
 * Se dibuja con Leaflet sobre las capas INEI que ya usa la pestaña Mapa.
 */
import { useMemo, useState } from "react";
import { ChevronRight, FileDown, Loader2, MapPin, Search } from "lucide-react";
import type { SvPersoneroDistrito } from "./types";
import MapaCobertura from "./MapaCobertura";
import MesasDistrito from "./MesasDistrito";
import { normalizar } from "./texto";

const fmt = (n: number) => n.toLocaleString("es-PE");

type Estado = "todos" | "sin" | "parcial" | "completo";

/** Alto del mapa; la lista de prioridad se estira a la misma altura. */
const ALTO_MAPA = 440;

interface Props {
  distritos: SvPersoneroDistrito[];
  cargando?: boolean;
  /** Hoja A4 del distrito abierto, completa. */
  onDescargarDistrito?: (ubigeo: string) => void;
  /** Qué PDF se está generando (`ubigeo` o prefijo provincial), si hay alguno. */
  bajandoPdf?: string | null;
  /** Provincias que el alcance del usuario permite imprimir enteras. */
  provinciasImprimibles?: string[];
  onDescargarProvincia?: (provincia: string) => void;
}

export default function CoberturaDistrito({
  distritos,
  cargando = false,
  onDescargarDistrito,
  bajandoPdf = null,
  provinciasImprimibles = [],
  onDescargarProvincia,
}: Props) {
  const [provincia, setProvincia] = useState("");
  const [estado, setEstado] = useState<Estado>("todos");
  const [texto, setTexto] = useState("");
  const [seleccion, setSeleccion] = useState("");

  const provincias = useMemo(
    () => [...new Set(distritos.map((d) => d.provincia))].sort((a, b) => a.localeCompare(b, "es")),
    [distritos],
  );

  const filtrados = useMemo(() => {
    const q = normalizar(texto.trim());
    return distritos
      .filter((d) => (provincia ? d.provincia === provincia : true))
      .filter((d) => {
        if (estado === "sin") return d.cubiertas === 0 && d.mesas > 0;
        if (estado === "parcial") return d.faltan > 0;
        if (estado === "completo") return d.faltan === 0 && d.mesas > 0;
        return true;
      })
      .filter((d) => (q ? normalizar(d.distrito).includes(q) : true));
  }, [distritos, provincia, estado, texto]);

  /* Conteo de cada estado dentro del ámbito elegido: los chips dicen cuánto
   * van a mostrar antes de pulsarlos. */
  const conteo = useMemo(() => {
    const base = distritos.filter((d) => (provincia ? d.provincia === provincia : true));
    return {
      todos: base.length,
      sin: base.filter((d) => d.cubiertas === 0 && d.mesas > 0).length,
      parcial: base.filter((d) => d.faltan > 0).length,
      completo: base.filter((d) => d.faltan === 0 && d.mesas > 0).length,
    };
  }, [distritos, provincia]);

  const mesas = filtrados.reduce((s, d) => s + d.mesas, 0);
  const cubiertas = filtrados.reduce((s, d) => s + d.cubiertas, 0);

  /* Cobertura del corte que se está mirando. Es el dato que decide si hay que
   * mandar gente, así que va con número grande, barra y color, no en gris 11. */
  const pct = mesas > 0 ? (100 * cubiertas) / mesas : 0;
  const tonoAmbito =
    pct >= 80
      ? { texto: "#0E7A4A", fondo: "#F1F8F4", borde: "#CFE0D6" }
      : pct >= 40
        ? { texto: "#B26A00", fondo: "#FFF8E9", borde: "#EFE0C4" }
        : { texto: "#C21C16", fondo: "#FDF3F2", borde: "#F2D3D0" };
  const hayFiltro = provincia !== "" || estado !== "todos" || texto.trim() !== "";

  const resaltados = useMemo(() => {
    return hayFiltro ? new Set(filtrados.map((d) => d.ubigeo)) : null;
  }, [filtrados, hayFiltro]);

  /* La lista corta: lo que hay que resolver primero. */
  const prioridad = useMemo(
    () => [...filtrados].sort((a, b) => b.faltan - a.faltan).slice(0, 30),
    [filtrados],
  );

  /* Distrito elegido: manda en el mapa y cambia el panel derecho a las mesas. */
  const distritoSel = useMemo(
    () => distritos.find((d) => d.ubigeo === seleccion) ?? null,
    [distritos, seleccion],
  );

  const chips: Array<{
    id: Estado;
    etiqueta: string;
    n: number;
    tono: string;
  }> = [
    { id: "todos", etiqueta: "Todos", n: conteo.todos, tono: "#1D1D1F" },
    { id: "sin", etiqueta: "Sin nadie", n: conteo.sin, tono: "#C21C16" },
    {
      id: "parcial",
      etiqueta: "Con faltantes",
      n: conteo.parcial,
      tono: "#B26A00",
    },
    {
      id: "completo",
      etiqueta: "Completos",
      n: conteo.completo,
      tono: "#0E7A4A",
    },
  ];

  return (
    <section
      aria-label="Cobertura por distrito"
      className="scroll-mt-[64px] overflow-hidden rounded-2xl border border-[#E4E4E8] bg-white"
    >
      <div className="px-5 pb-3 pt-5 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
              <MapPin size={17} className="text-[#86868B]" aria-hidden="true" />
              Cobertura por distrito
            </h2>
            <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-[#6E6E73]">
              Filtrá y el mapa atenúa lo que no coincide. Elegí un distrito y la lista baja del distrito
              a la mesa: número, local y quién la cubre.
            </p>
          </div>
          {/* La cifra del ámbito es la que dice si hay que mandar gente: va en
              tarjeta propia, con número grande, barra y color por cobertura. */}
          <div
            role="group"
            aria-label={`Cobertura del ámbito: ${pct.toFixed(1)} %, ${fmt(
              cubiertas
            )} de ${fmt(mesas)} mesas con personero`}
            className="w-full shrink-0 rounded-xl border px-3.5 py-2.5 sm:w-[250px]"
            style={{ borderColor: tonoAmbito.borde, background: tonoAmbito.fondo }}
          >
            <div className="flex items-baseline justify-between gap-2">
              <p className="flex items-baseline gap-1.5">
                <span className="font-mono text-[22px] font-semibold leading-none tabular-nums text-[#1D1D1F]">
                  {fmt(cubiertas)}
                </span>
                <span className="text-[11.5px] font-medium text-[#6E6E73]">de</span>
                <span className="font-mono text-[22px] font-semibold leading-none tabular-nums text-[#1D1D1F]">
                  {fmt(mesas)}
                </span>
              </p>
              <span
                className="shrink-0 rounded-full bg-white/80 px-2 py-0.5 text-[11.5px] font-semibold tabular-nums"
                style={{ color: tonoAmbito.texto }}
              >
                {pct.toFixed(1)} %
              </span>
            </div>
            <p className="mt-1 text-[10.5px] font-medium text-[#6E6E73]">
              mesas con personero
            </p>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/70">
              <div
                className="h-full rounded-full transition-[width] duration-500"
                style={{
                  width: `${Math.min(100, Math.max(0, pct))}%`,
                  background: tonoAmbito.texto,
                }}
              />
            </div>
            <p className="mt-1 text-[9.5px] text-[#86868B]">
              {hayFiltro ? "en el ámbito filtrado" : "en todo tu ámbito"}
            </p>
          </div>
        </div>

        {/* Filtros: provincia, estado y nombre del distrito. */}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <label className="block">
            <span className="sr-only">Provincia</span>
            <select
              value={provincia}
              onChange={(e) => setProvincia(e.target.value)}
              className="h-9 rounded-lg border border-[#D6D6D6] bg-white px-2.5 text-[12px] text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
            >
              <option value="">Toda la región</option>
              {provincias.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>

          {/* El consolidado provincial aparece donde se elige la provincia: si
              el alcance no cubre la provincia entera, el botón no existe. */}
          {provincia && provinciasImprimibles.includes(provincia) && onDescargarProvincia && (
            <button
              type="button"
              onClick={() => onDescargarProvincia(provincia)}
              disabled={Boolean(bajandoPdf)}
              title={`PDF con el resumen de ${provincia}, distrito por distrito`}
              className="flex h-9 items-center gap-1.5 rounded-lg border border-[#D6D6D6] px-2.5 text-[11.5px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
            >
              {bajandoPdf ? (
                <Loader2 size={12} className="animate-spin" aria-hidden="true" />
              ) : (
                <FileDown size={12} aria-hidden="true" />
              )}
              PDF de {provincia}
            </button>
          )}

          <div className="flex flex-wrap items-center gap-1.5">
            {chips.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => setEstado(c.id)}
                aria-pressed={estado === c.id}
                className={`flex h-9 items-center gap-1.5 rounded-lg border px-2.5 text-[11.5px] font-medium transition ${
                  estado === c.id
                    ? "border-[#1D1D1F] bg-[#1D1D1F] text-white"
                    : "border-[#D6D6D6] text-[#48484A] hover:border-[#C7C7CC]"
                }`}
              >
                <span
                  aria-hidden
                  className="h-1.5 w-1.5 rounded-full"
                  style={{ background: estado === c.id ? "#FFFFFF" : c.tono }}
                />
                {c.etiqueta}
                <span
                  className={`font-mono text-[10.5px] tabular-nums ${
                    estado === c.id ? "text-white/70" : "text-[#86868B]"
                  }`}
                >
                  {fmt(c.n)}
                </span>
              </button>
            ))}
          </div>

          <label className="relative ml-auto block w-full sm:w-56">
            <span className="sr-only">Buscar distrito</span>
            <Search
              size={13}
              aria-hidden="true"
              className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#A1A1A6]"
            />
            <input
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              placeholder="Buscar distrito…"
              className="h-9 w-full rounded-lg border border-[#D6D6D6] bg-white pl-7 pr-2.5 text-[12px] text-[#1D1D1F] transition placeholder:text-[#A1A1A6] focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
            />
          </label>
        </div>
      </div>

      {/* Sin tarjetas de resumen: los chips de arriba ya dicen cuántos distritos
          hay en cada estado, y repetirlos en tres cajas sólo empujaba el mapa. */}
      {distritos.length === 0 ? (
        <p className="px-5 pb-6 pt-2 text-[12.5px] text-[#707070] sm:px-6">
          {cargando ? "Cargando cobertura…" : "Sin datos de cobertura todavía."}
        </p>
      ) : (
        <div className="grid border-t border-[#EDEDF0] lg:grid-cols-[minmax(0,1.85fr)_minmax(0,1fr)] lg:divide-x lg:divide-[#EDEDF0]">
          <div className="min-w-0">
            <MapaCobertura
              distritos={distritos}
              provincia={provincia}
              resaltados={resaltados}
              seleccion={seleccion}
              onSeleccion={setSeleccion}
              alto={`${ALTO_MAPA}px`}
            />
          </div>

          {/* La lista se estira a la altura del mapa: los dos bordes cierran
              juntos y el sobrante se desplaza dentro del panel. Con un distrito
              elegido el panel cambia de escala: pasa de «dónde» a «qué mesa». */}
          <aside
            aria-label={distritoSel ? "Mesas sin personero del distrito" : "Prioridad por faltante"}
            style={{ ["--alto-mapa" as string]: `${ALTO_MAPA}px` }}
            className="flex min-w-0 flex-col border-t border-[#EDEDF0] lg:h-[var(--alto-mapa)] lg:border-t-0"
          >
            {distritoSel ? (
              <MesasDistrito
                key={distritoSel.ubigeo}
                ubigeo={distritoSel.ubigeo}
                distrito={distritoSel.distrito}
                provincia={distritoSel.provincia}
                mesas={distritoSel.mesas}
                faltan={distritoSel.faltan}
                onCerrar={() => setSeleccion("")}
                onDescargarPdf={
                  onDescargarDistrito
                    ? () => onDescargarDistrito(distritoSel.ubigeo)
                    : undefined
                }
                bajandoPdf={bajandoPdf === distritoSel.ubigeo}
              />
            ) : (
              <>
                <div className="flex shrink-0 items-baseline justify-between gap-2 px-4 pb-2 pt-3">
                  <h3 className="text-[12px] font-semibold text-[#1D1D1F]">Dónde falta gente</h3>
                  <span className="font-mono text-[10.5px] tabular-nums text-[#86868B]">
                    {fmt(filtrados.length)} distritos
                  </span>
                </div>

                {prioridad.length === 0 ? (
                  <p className="px-4 pb-4 text-[12px] text-[#707070]">
                    Ningún distrito coincide con el filtro.
                  </p>
                ) : (
                  <div className="relative max-h-[320px] min-h-0 flex-1 lg:max-h-none">
                    <ul className="h-full overflow-y-auto">
                      {prioridad.map((d) => {
                        const pct = d.mesas ? (100 * d.cubiertas) / d.mesas : 0;
                        return (
                          <li key={d.ubigeo}>
                            <button
                              type="button"
                              onClick={() => setSeleccion(d.ubigeo)}
                              title="Ver las mesas de este distrito"
                              className="w-full px-4 py-2 text-left transition hover:bg-[#FAFAFC]"
                            >
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="min-w-0 truncate text-[12px] font-medium text-[#1D1D1F]">
                                  {d.distrito}
                                </span>
                                <span className="flex shrink-0 items-baseline gap-1">
                                  <span
                                    className={`font-mono text-[11px] font-semibold tabular-nums ${
                                      d.faltan > 0 ? "text-[#C21C16]" : "text-[#0E7A4A]"
                                    }`}
                                  >
                                    {d.faltan > 0 ? `faltan ${fmt(d.faltan)}` : "completo"}
                                  </span>
                                  <ChevronRight
                                    size={11}
                                    aria-hidden="true"
                                    className="text-[#C7C7CC]"
                                  />
                                </span>
                              </div>
                              <div className="mt-1 flex items-center gap-2">
                                <div className="flex h-1 flex-1 overflow-hidden rounded-full bg-[#F0F0F2]">
                                  <div
                                    className="h-full bg-[#1D1D1F]"
                                    style={{
                                      width: `${Math.min(100, Math.max(0, pct))}%`,
                                    }}
                                  />
                                  <div
                                    className="h-full bg-[#E9A9A3]"
                                    style={{
                                      width: `${Math.min(100, Math.max(0, 100 - pct))}%`,
                                    }}
                                  />
                                </div>
                                <span className="shrink-0 font-mono text-[10px] tabular-nums text-[#86868B]">
                                  {fmt(d.cubiertas)}/{fmt(d.mesas)}
                                </span>
                              </div>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                    {/* Difumina la fila cortada: dice «hay más» sin una barra de scroll. */}
                    <div
                      aria-hidden
                      className="pointer-events-none absolute inset-x-0 bottom-0 h-6 bg-gradient-to-t from-white to-transparent"
                    />
                  </div>
                )}
              </>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}
