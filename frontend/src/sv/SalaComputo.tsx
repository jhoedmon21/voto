/* Sala de cómputo de la SEGUNDA VUELTA REGIONAL — Arequipa 2026.
 *
 * Una sola columna en la cédula y dos fórmulas: el tablero se organiza como un
 * duelo, no como un ranking de partidos. La lectura es de arriba a abajo:
 * resultado del duelo → indicadores → territorio.
 *
 * Sistema visual: el marcador del duelo es la única pieza oscura de la página
 * (fondo degradado, halos del color de cada fórmula, filete bicolor dimensionado
 * por el reparto) y el resto respira en blanco y gris niebla. La tipografía y
 * las cifras se mantienen monocromas; el color de la fórmula aparece como
 * puntuación: filete, punto, anillo del retrato y barra de reparto.
 */
import { Fragment, useCallback, useMemo, useState } from "react";
import {
  ArrowUpRight,
  BarChart3,
  ChevronDown,
  ChevronRight,
  MonitorPlay,
  TrendingUp,
} from "lucide-react";
import { SimboloPartido, tintaCandidato } from "./CandidatoMedia";
import FichaCandidato from "./FichaCandidato";
import MapaGanadores from "./MapaGanadores";
import PantallaSala from "./PantallaSala";
import type {
  SvDistritoMapa,
  SvDistritoResultado,
  SvProvincia,
  SvResumen,
  SvTab,
} from "./types";

const fmt = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString("es-PE");
const pct = (n: number | null | undefined, dec = 1) =>
  n == null ? "—" : `${n.toFixed(dec)} %`;

/* Nombres largos de organizaciones en la columna de ganador por provincia. */
const SIGLAS: Record<string, string> = {
  "FUERZA AREQUIPEÑA": "Fuerza Arequipeña",
  "AHORA NACIÓN": "Ahora Nación",
};
function orgCorta(nombre: string): string {
  const limpio = nombre.replace(/\s*[-·]\s*AN$/i, "").trim();
  if (SIGLAS[limpio]) return SIGLAS[limpio];
  return limpio.length > 15 ? `${limpio.slice(0, 14).trimEnd()}…` : limpio;
}

interface Props {
  resumen: SvResumen;
  provincias: SvProvincia[];
  distritos: SvDistritoResultado[];
  mapa: SvDistritoMapa[];
  ubigeo: string;
  onUbigeo: (ubigeo: string) => void;
  onIrA: (tab: SvTab) => void;
  onAbrirActas: (estado: string) => void;
  actualizado: Date | null;
}

export default function SalaComputo({
  resumen,
  provincias,
  distritos,
  mapa,
  ubigeo,
  onUbigeo,
  onIrA,
  onAbrirActas,
  actualizado,
}: Props) {
  const [provAbierta, setProvAbierta] = useState<string | null>(null);
  const [fichaId, setFichaId] = useState<number | null>(null);
  const [pantalla, setPantalla] = useState(false);
  const cerrarFicha = useCallback(() => setFichaId(null), []);

  const candidatos = resumen.candidatos;
  const ficha = candidatos.find((c) => c.candidato_id === fichaId) ?? null;
  const t = resumen.totales;
  /* Quién lidera se resuelve por votos, nunca por la posición en la lista: la
   * lista ya no está ordenada por el marcador, sino por la cédula. */
  const porVotos = useMemo(
    () => [...candidatos].sort((a, b) => b.votos - a.votos),
    [candidatos]
  );
  const lider = porVotos[0];
  const segundo = porVotos[1];
  const totalDuelo = (lider?.votos ?? 0) + (segundo?.votos ?? 0);
  /* Sin actas contabilizadas no hay diferencia ni favorito: el marcador lo dice
   * en vez de inventar un «a favor de». */
  const sinDatos = totalDuelo === 0;
  /* La posición es la de la cédula, no la del marcador: casilla 1 a la
   * izquierda y casilla 2 a la derecha, siempre. Quién lidera se marca con la
   * insignia, así el tablero no cambia de lados cuando cambia el conteo. */
  const enCedula = useMemo(
    () => [...candidatos].sort((a, b) => a.orden_cedula - b.orden_cedula),
    [candidatos]
  );
  const c1 = enCedula[0];
  const c2 = enCedula[1];
  const shareC1 = totalDuelo ? (100 * (c1?.votos ?? 0)) / totalDuelo : 50;
  const distritoSel = useMemo(
    () => mapa.find((d) => d.ubigeo === ubigeo) ?? null,
    [mapa, ubigeo]
  );
  const renidos = useMemo(
    () =>
      mapa
        .filter((d) => d.ganador)
        .map((d) => ({ ...d, margen: Math.abs(2 * (d.ganador?.pct ?? 50) - 100) }))
        .sort((a, b) => a.margen - b.margen)
        .slice(0, 8),
    [mapa]
  );

  const hora = actualizado
    ? actualizado.toLocaleTimeString("es-PE", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    : "—";

  const proy = resumen.proyeccion;
  const proyRows = proy.proyeccion ?? [];
  const maxProy = Math.max(1, ...proyRows.map((p) => p.votos_proyectados));
  const colorDe = (id: number) =>
    candidatos.find((c) => c.candidato_id === id)?.color ?? "#86868B";

  const segmentos = [
    { etiqueta: "Contabilizadas", n: t.contabilizadas, color: "#1D1D1F" },
    { etiqueta: "Observadas", n: t.observadas, color: "#B26A00" },
    { etiqueta: "Enviadas al JEE", n: t.enviadas_jee, color: "#C21C16" },
    { etiqueta: "Anuladas", n: t.anuladas, color: "#6E6E73" },
    { etiqueta: "Digitadas", n: t.digitadas, color: "#AEAEB2" },
    { etiqueta: "Por digitar", n: t.pendientes, color: "#C7C7CC" },
  ];
  const padron = t.padron || 1;

  /* Los indicadores forman una sola banda: misma retícula, misma tipografía y
   * un medidor bajo cada cifra, para que se lean como un tablero y no como seis
   * tarjetas sueltas. El medidor de las actas observadas es sobre el padrón, no
   * sobre lo contabilizado: son mesas detenidas, no un porcentaje del resultado.
   */
  const kpis: Array<{
    etiqueta: string;
    valor: string;
    /** Sufijo pequeño junto a la cifra (`%`). */
    unidad?: string;
    pie: string;
    /** Línea extra para un dato que no cabe en `pie` (p. ej. ausentismo). */
    detalle?: string;
    /** 0–100 para el medidor. */
    medidor: number;
    tono: string;
    onClick?: () => void;
  }> = [
    {
      etiqueta: "Contabilizadas",
      valor: t.avance_actas.toFixed(1),
      unidad: "%",
      pie: `${fmt(t.contabilizadas)} de ${fmt(t.padron)} mesas`,
      detalle: `${fmt(t.pendientes)} sin digitar`,
      medidor: t.avance_actas,
      tono: "#1D1D1F",
    },
    {
      /* Sin electores hábiles en las actas no hay denominador: la cifra se
       * muestra en blanco en vez de un 0 % que parecería una caída real. */
      etiqueta: "Participación",
      valor: t.electores_habiles ? t.participacion.toFixed(1) : "—",
      unidad: t.electores_habiles ? "%" : undefined,
      pie: `${fmt(t.votantes)} asistieron`,
      detalle: t.electores_habiles
        ? `${t.ausentismo.toFixed(1)} % de ausentismo`
        : "Sin electores hábiles en el acta",
      medidor: t.participacion,
      tono: "#1D1D1F",
    },
    {
      etiqueta: "Votos válidos",
      valor: fmt(t.votos_validos),
      pie: `${pct((100 * t.votos_validos) / (t.emitidos || 1))} de emitidos`,
      medidor: (100 * t.votos_validos) / (t.emitidos || 1),
      tono: "#1D1D1F",
    },
    {
      etiqueta: "En blanco",
      valor: t.pct_blancos.toFixed(1),
      unidad: "%",
      pie: `${fmt(t.blancos)} votos`,
      medidor: t.pct_blancos,
      tono: "#B26A00",
    },
    {
      etiqueta: "Observadas",
      valor: fmt(t.observadas),
      pie: "no suman al cómputo",
      medidor: (100 * t.observadas) / padron,
      tono: "#B26A00",
      onClick: () => onAbrirActas("OBSERVADA"),
    },
    {
      etiqueta: "Al JEE",
      valor: fmt(t.enviadas_jee),
      pie: `${fmt(t.anuladas)} anuladas`,
      medidor: (100 * t.enviadas_jee) / padron,
      tono: "#C21C16",
      onClick: () => onAbrirActas("ENVIADA_JEE"),
    },
  ];

  return (
    <div className="space-y-10">
      {/* --------------------------------------------------------------- */}
      {/* Cabecera: escenario blanco                                      */}
      {/* --------------------------------------------------------------- */}
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div className="min-w-0">
          <p className="fa-kicker">Balotaje regional · Arequipa 2026</p>
          <h1 className="fa-display mt-2.5 text-[28px] text-[#1D1D1F] sm:text-[34px]">
            Segunda vuelta regional
          </h1>
          <p className="mt-2 max-w-2xl text-[13.5px] leading-[1.5] text-[#6E6E73]">
            Dos fórmulas, una sola columna en la cédula.{" "}
            <span className="text-[#1D1D1F]">
              {fmt(t.contabilizadas)} de {fmt(t.padron)} mesas contabilizadas
            </span>
            <span className="mx-2 text-[#C7C7CC]">·</span>
            {t.avance_actas.toFixed(1)} % del padrón.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span
            aria-live="polite"
            className="inline-flex h-8 items-center gap-2 rounded-full border border-[#D6D6D6] px-3 text-[12px] text-[#6E6E73]"
          >
            <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-[#0E7A4A]" />
            <span className="tabular-nums">Corte {hora}</span>
          </span>
          <span className="inline-flex h-8 items-center rounded-full border border-[#D6D6D6] px-3 text-[12px] text-[#6E6E73]">
            Mayoría simple
          </span>
          <button
            type="button"
            onClick={() => setPantalla(true)}
            aria-label="Abrir el modo pantalla"
            title="Ver el cómputo a pantalla completa para proyectar"
            className="inline-flex h-8 items-center gap-1.5 rounded-full bg-[#1D1D1F] px-3.5 text-[12px] font-medium text-white transition-colors hover:bg-[#333336]"
          >
            <MonitorPlay size={13} aria-hidden="true" />
            <span className="hidden sm:inline">Modo pantalla</span>
          </button>
        </div>
      </header>

      {/* --------------------------------------------------------------- */}
      {/* Marcador del duelo: la pieza central de la sala                  */}
      {/* --------------------------------------------------------------- */}
      <section
        aria-label="Duelo por la gobernación regional"
        className="overflow-hidden rounded-2xl border border-[#E4E4E8] bg-white"
      >
        {/* Cabecera del marcador */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EDEDF0] px-5 py-3 sm:px-6">
          <div className="flex items-center gap-2">
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#EC2D25] opacity-60" />
              <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-[#EC2D25]" />
            </span>
            <p className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-[#48484A]">
              Escrutinio en vivo
            </p>
            <span className="hidden text-[10.5px] uppercase tracking-[0.08em] text-[#A1A1A6] sm:inline">
              · sólo votos válidos
            </span>
          </div>
          <p className="font-mono text-[11px] tabular-nums text-[#86868B]">
            {sinDatos
              ? "Sin actas contabilizadas"
              : `${fmt(totalDuelo)} votos · ${t.avance_actas.toFixed(1)} % actas`}
          </p>
        </div>

        {/* Dos lados + medallón central. El duelo sólo se abre en tres columnas
            a partir de xl: por debajo, cada lado necesita todo el ancho para
            que el nombre no se parta en cuatro líneas. */}
        <div className="relative grid gap-2 px-2 pb-2 pt-2 sm:px-3 xl:grid-cols-[minmax(0,1fr)_188px_minmax(0,1fr)] xl:gap-0 2xl:grid-cols-[minmax(0,1fr)_204px_minmax(0,1fr)]">
          {enCedula.map((c, i) => {
            /* Sin votos propios no hay variación que mostrar: un «-24.6 pp»
             * con cero actas lee como derrota cuando sólo es ausencia de datos. */
            const dif =
              c.pct_primera_vuelta != null && c.votos > 0
                ? c.pct_validos - c.pct_primera_vuelta
                : null;
            const lidera =
              !resumen.empate && !!lider && c.candidato_id === lider.candidato_id && c.votos > 0;
            return (
              <button
                key={c.candidato_id}
                type="button"
                onClick={() => setFichaId(c.candidato_id)}
                aria-label={`Abrir ficha pública de ${c.nombre}`}
                title={`Ver la ficha pública de ${c.nombre}`}
                className={`group relative flex min-w-0 items-start gap-4 rounded-xl px-3 py-4 text-left transition-colors hover:bg-[#FAFAFB] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/25 sm:gap-5 sm:px-4 xl:row-start-1 ${
                  i === 1
                    ? "xl:col-start-3 xl:flex-row-reverse xl:text-right"
                    : "xl:col-start-1"
                }`}
              >
                {/* Igual que la portada: el partido identifica, sin retrato. */}
                <SimboloPartido
                  c={c}
                  className="h-16 w-16 shrink-0 self-center rounded-xl p-2 ring-1 ring-[#E8E8ED] sm:h-20 sm:w-20"
                />

                <div className="min-w-0 flex-1">
                  <p
                    className={`flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-[#86868B] ${
                      i === 1 ? "xl:flex-row-reverse xl:justify-end" : ""
                    }`}
                  >
                    <span
                      aria-hidden
                      className="h-1.5 w-1.5 shrink-0 rounded-full"
                      style={{ background: c.color }}
                    />
                    Casilla {c.orden_cedula}
                    {lidera && (
                      <span
                        className="rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.06em] text-white"
                        style={{ background: tintaCandidato(c.color) }}
                      >
                        Lidera
                      </span>
                    )}
                  </p>

                  <p
                    className="mt-1.5 truncate text-[10.5px] font-semibold uppercase tracking-[0.08em]"
                    style={{ color: tintaCandidato(c.color) }}
                  >
                    {orgCorta(c.organizacion)}
                  </p>
                  {/* Dos líneas reservadas: si un nombre ocupa una sola línea, el
                      porcentaje de esa columna subiría y los dos números dejarían
                      de compararse de un vistazo. */}
                  <h2 className="fa-display mt-1 line-clamp-2 min-h-[2.2em] text-[19px] leading-[1.1] text-[#1D1D1F] sm:text-[22px] xl:text-[20px] 2xl:text-[23px]">
                    {c.nombre}
                  </h2>
                  <p className="mt-1 truncate text-[11px] text-[#86868B]">
                    {c.vice_nombre
                      ? `Vicegobernador: ${c.vice_nombre}`
                      : "Fórmula regional · gobernador y vicegobernador"}
                  </p>

                  <div
                    className={`mt-3 flex items-baseline gap-1 ${
                      i === 1 ? "xl:justify-end" : ""
                    }`}
                  >
                    <span
                      className="text-[42px] font-semibold leading-[0.85] tracking-[-0.045em] tabular-nums sm:text-[48px] xl:text-[46px] 2xl:text-[52px]"
                      style={{ color: i === 0 ? "#1D1D1F" : "#6E6E73" }}
                    >
                      {c.pct_validos.toFixed(1)}
                    </span>
                    <span className="text-[14px] font-medium text-[#86868B]">%</span>
                    <span className="ml-1.5 text-[10px] uppercase tracking-[0.08em] text-[#A1A1A6]">
                      válidos
                    </span>
                  </div>

                  <p className="mt-1.5 font-mono text-[12px] tabular-nums text-[#48484A]">
                    {fmt(c.votos)} votos
                    {dif != null && (
                      <span className="ml-2 font-sans text-[10.5px] font-medium text-[#86868B]">
                        1.ª vuelta {c.pct_primera_vuelta?.toFixed(1)} % ·{" "}
                        {dif >= 0 ? "+" : ""}
                        {dif.toFixed(1)} pp
                      </span>
                    )}
                  </p>

                </div>
              </button>
            );
          })}

          {/* Medallón: la diferencia, en el centro del marcador. */}
          <div className="order-first flex items-center justify-center gap-6 border-y border-[#EDEDF0] py-4 xl:order-none xl:col-start-2 xl:row-start-1 xl:flex-col xl:gap-0 xl:border-x xl:border-y-0 xl:px-4 xl:py-5">
            {/* Sin actas el medallón no finge una cifra: dice el estado en
              * palabras, sin guion gigante ni píldora vacía. */}
            {sinDatos ? (
              <div className="text-center">
                <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#86868B]">
                  Diferencia
                </p>
                <p className="mx-auto mt-2.5 max-w-[15ch] text-[12.5px] leading-snug text-[#48484A]">
                  Sin actas contabilizadas
                </p>
                <p className="mt-2 text-[10px] uppercase tracking-[0.12em] text-[#A1A1A6]">
                  50 % + 1 voto
                </p>
              </div>
            ) : (
              <>
                <div className="text-center">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#86868B]">
                    {resumen.empate ? "Empate técnico" : "Diferencia"}
                  </p>
                  <p className="mt-2 text-[36px] font-semibold leading-none tabular-nums tracking-[-0.04em] text-[#1D1D1F] xl:text-[34px] 2xl:text-[38px]">
                    {resumen.empate ? "0" : fmt(Math.abs(resumen.diferencia.votos))}
                  </p>
                  <p className="mt-1 text-[10px] uppercase tracking-[0.12em] text-[#A1A1A6]">
                    votos
                  </p>
                </div>
                <div className="text-center xl:mt-5">
                  <span className="inline-block rounded-md bg-[#1D1D1F] px-2.5 py-1 font-mono text-[12px] font-semibold tabular-nums text-white">
                    {resumen.empate ? "—" : `${resumen.diferencia.pp.toFixed(2)} pp`}
                  </span>
                  <p className="mx-auto mt-3 max-w-[16ch] text-[10.5px] leading-snug text-[#86868B]">
                    {resumen.empate || !lider
                      ? "Sin definición al corte"
                      : `A favor de ${orgCorta(lider.organizacion)}`}
                  </p>
                </div>
              </>
            )}
          </div>
        </div>

        {/* Reparto: una sola lectura, al pie del marcador. */}
        <div className="border-t border-[#EDEDF0] px-5 py-3.5 sm:px-6">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-[10px] font-semibold uppercase tracking-[0.1em] text-[#48484A]">
            <span className="flex min-w-0 items-center gap-1.5">
              <span
                aria-hidden
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ background: c1?.color ?? "#86868B" }}
              />
              <span className="max-w-[24ch] truncate">
                {c1 ? orgCorta(c1.organizacion) : "—"}
              </span>
            </span>
            <span className="hidden text-[#A1A1A6] sm:inline">Reparto de votos válidos</span>
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="max-w-[24ch] truncate">
                {c2 ? orgCorta(c2.organizacion) : "—"}
              </span>
              <span
                aria-hidden
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ background: c2?.color ?? "#C7C7CC" }}
              />
            </span>
          </div>
          <div
            className={`relative mt-2 flex h-2 w-full overflow-hidden rounded-full ${
              sinDatos ? "bg-[#EDEDF0] ring-1 ring-inset ring-[#E0E0E4]" : "bg-[#F0F0F2]"
            }`}
            role="img"
            aria-label={
              sinDatos
                ? "Reparto de votos válidos: sin actas contabilizadas"
                : `Reparto de votos válidos: ${shareC1.toFixed(1)} % y ${(100 - shareC1).toFixed(1)} %`
            }
          >
            {sinDatos ? null : (
              <>
                <div
                  className="transition-all duration-700"
                  style={{ width: `${shareC1}%`, background: c1?.color ?? "#86868B" }}
                />
                <div
                  className="flex-1 transition-all duration-700"
                  style={{ background: c2?.color ?? "#C7C7CC" }}
                />
                <span
                  aria-hidden
                  className="absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-white"
                />
              </>
            )}
          </div>
          {sinDatos ? (
            <p className="mt-1.5 text-[11px] text-[#707070]">
              El reparto se dibuja con la primera acta contabilizada.
            </p>
          ) : (
            <div className="mt-1.5 flex items-center justify-between font-mono text-[11px] tabular-nums text-[#48484A]">
              <span>{shareC1.toFixed(1)} %</span>
              <span className="font-sans text-[10px] uppercase tracking-[0.08em] text-[#A1A1A6]">
                50 % + 1 voto
              </span>
              <span>{(100 - shareC1).toFixed(1)} %</span>
            </div>
          )}
        </div>
      </section>

      {/* Indicadores                                                     */}
      {/* --------------------------------------------------------------- */}
      <section aria-label="Indicadores del cómputo" className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="fa-display text-[17px] text-[#1D1D1F]">Indicadores del cómputo</h2>
            <p className="mt-1 text-[12.5px] text-[#707070]">
              Participación, validez y estado de las actas al corte de las {hora}
            </p>
          </div>
          <button
            type="button"
            onClick={() => onIrA("actas")}
            className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[#D6D6D6] px-3 py-1.5 text-[12px] font-medium text-[#1D1D1F] transition-colors hover:border-[#C7C7CC] hover:bg-[#FAFAFC]"
          >
            Ver actas <ArrowUpRight size={12} aria-hidden="true" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {kpis.map((k) => {
            const contenido = (
              <>
                <div className="flex items-center gap-1.5">
                  <span
                    aria-hidden
                    className="h-1.5 w-1.5 shrink-0 rounded-full"
                    style={{ background: k.tono }}
                  />
                  <span className="truncate text-[11px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]">
                    {k.etiqueta}
                  </span>
                </div>
                <p className="mt-3 flex items-baseline gap-1">
                  <span className="text-[28px] font-semibold leading-none tracking-[-0.04em] tabular-nums text-[#1D1D1F]">
                    {k.valor}
                  </span>
                  {k.unidad && (
                    <span className="text-[12px] font-medium text-[#86868B]">{k.unidad}</span>
                  )}
                </p>
                <div
                  aria-hidden
                  className="mt-3 h-1 w-full overflow-hidden rounded-full bg-[#EDEDF0]"
                >
                  <div
                    className="h-full rounded-full transition-[width] duration-700"
                    style={{
                      /* Un medidor en cero se dibuja vacío: un punto del 2 %
                       * parecía una marca suelta bajo la cifra. */
                      width: `${Math.min(100, Math.max(0, k.medidor))}%`,
                      background: k.tono,
                    }}
                  />
                </div>
                <p className="mt-2 flex items-center justify-between gap-1">
                  <span className="truncate text-[11.5px] text-[#707070]">{k.pie}</span>
                  {k.onClick && (
                    <ArrowUpRight
                      size={12}
                      aria-hidden="true"
                      className="shrink-0 text-[#C7C7CC] transition-colors group-hover:text-[#1D1D1F]"
                    />
                  )}
                </p>
                {k.detalle && (
                  <p
                    className="mt-0.5 truncate text-[11px] font-medium"
                    style={{ color: k.tono }}
                  >
                    {k.detalle}
                  </p>
                )}
              </>
            );
            const claseBase =
              "rounded-2xl border border-[#E4E4E8] bg-white p-4 text-left transition-colors";
            return k.onClick ? (
              <button
                key={k.etiqueta}
                type="button"
                onClick={k.onClick}
                title={`${k.etiqueta}: abrir las actas en ese estado`}
                className={`group ${claseBase} hover:border-[#D2D2D6] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/25`}
              >
                {contenido}
              </button>
            ) : (
              <div key={k.etiqueta} className={claseBase}>
                {contenido}
              </div>
            );
          })}
        </div>
      </section>

      {/* --------------------------------------------------------------- */}
      {/* Territorio, mapa y proyección                                   */}
      {/* --------------------------------------------------------------- */}
      <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-5">
          <section className="overflow-hidden rounded-2xl bg-white border border-[#E4E4E8]">
            <div className="flex flex-wrap items-end justify-between gap-2 px-6 pb-4 pt-6">
              <div>
                <h2 className="fa-display text-[17px] text-[#1D1D1F]">
                  Resultado por provincia
                </h2>
                <p className="mt-1 text-[12.5px] text-[#707070]">
                  {provincias.length} provincias · {distritos.length} distritos
                </p>
              </div>
              <span className="text-[12px] text-[#707070]">
                Clic en una provincia para ver sus distritos
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead>
                  <tr className="border-y border-[#E8E8ED] text-[11px] font-medium text-[#707070]">
                    <th scope="col" className="px-6 py-2.5 font-medium">Provincia</th>
                    <th scope="col" className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Avance</th>
                    <th scope="col" className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Votos</th>
                    <th scope="col" className="px-6 py-2.5 text-right font-medium">Ganador · ventaja</th>
                  </tr>
                </thead>
                <tbody>
                  {provincias.map((p) => {
                    const total = p.votos_validos || 1;
                    const abierta = provAbierta === p.ubigeo;
                    const hijos = abierta
                      ? distritos
                          .filter((d) => d.ubigeo.startsWith(p.ubigeo.slice(0, 4)))
                          .sort((a, b) => b.votos_validos - a.votos_validos)
                      : [];
                    return (
                      <Fragment key={p.ubigeo}>
                        <tr className="relative border-b border-[#F0F0F2] transition-colors hover:bg-[#FAFAFC]">
                          <td className="px-6 py-3 pr-3">
                            <button
                              type="button"
                              onClick={() => setProvAbierta(abierta ? null : p.ubigeo)}
                              aria-expanded={abierta}
                              title={`Ver los distritos de ${p.provincia}`}
                              className="flex w-full items-center gap-1.5 rounded text-left text-[13.5px] font-medium text-[#1D1D1F] after:absolute after:inset-0 after:content-[''] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/25"
                            >
                              {abierta ? (
                                <ChevronDown size={13} aria-hidden="true" className="shrink-0 text-[#6E6E73]" />
                              ) : (
                                <ChevronRight size={13} aria-hidden="true" className="shrink-0 text-[#C7C7CC]" />
                              )}
                              {p.provincia}
                            </button>
                            <div aria-hidden className="mt-1.5 flex h-1 w-full max-w-36 overflow-hidden rounded-full bg-[#F0F0F2]">
                              {p.ranking.map((r) => (
                                <div
                                  key={r.candidato_id}
                                  style={{ width: `${(100 * r.votos) / total}%`, background: r.color }}
                                />
                              ))}
                            </div>
                          </td>
                          <td className="hidden whitespace-nowrap px-3 py-3 text-right text-[12px] tabular-nums text-[#6E6E73] sm:table-cell">
                            {p.avance.toFixed(1)} %
                          </td>
                          <td className="hidden whitespace-nowrap px-3 py-3 text-right text-[12px] tabular-nums text-[#48484A] sm:table-cell">
                            {fmt(p.votos_validos)}
                          </td>
                          <td className="px-6 py-3 text-right">
                            {p.ganador ? (
                              <div className="flex flex-col items-end">
                                <span
                                  title={p.ganador.organizacion}
                                  className="whitespace-nowrap text-[12.5px] font-medium leading-tight text-[#1D1D1F]"
                                >
                                  {orgCorta(p.ganador.organizacion)}
                                </span>
                                <span className="mt-0.5 text-[11px] tabular-nums text-[#707070]">
                                  {p.ganador.pct.toFixed(1)} % · +{fmt(p.diferencia)}
                                </span>
                              </div>
                            ) : (
                              <span className="text-[12px] text-[#C7C7CC]">—</span>
                            )}
                          </td>
                        </tr>
                        {abierta &&
                          hijos.map((d) => (
                            <tr key={d.ubigeo} className="border-b border-[#F0F0F2] bg-[#FAFAFC]">
                              <td className="py-2.5 pl-10 pr-3">
                                <p className="text-[12.5px] text-[#48484A]">{d.distrito}</p>
                                <p className="text-[11px] text-[#707070]">
                                  {d.contabilizadas}/{d.mesas} mesas
                                </p>
                              </td>
                              <td className="hidden px-3 py-2.5 text-right text-[11px] tabular-nums text-[#707070] sm:table-cell">
                                {d.avance.toFixed(0)} %
                              </td>
                              <td className="hidden px-3 py-2.5 text-right text-[11px] tabular-nums text-[#6E6E73] sm:table-cell">
                                {fmt(d.votos_validos)}
                              </td>
                              <td className="py-2.5 pl-3 pr-6 text-right">
                                {d.ganador ? (
                                  <span className="inline-flex items-center gap-1.5">
                                    <span
                                      className="h-1.5 w-1.5 rounded-full"
                                      style={{ background: d.ganador.color }}
                                    />
                                    <span className="text-[11px] font-medium tabular-nums text-[#6E6E73]">
                                      {d.ganador.pct.toFixed(1)} %
                                    </span>
                                  </span>
                                ) : (
                                  <span className="text-[11px] text-[#C7C7CC]">—</span>
                                )}
                              </td>
                            </tr>
                          ))}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Distritos donde una sola acta puede cambiar el ganador. */}
          <section className="rounded-2xl bg-white border border-[#E4E4E8]">
            <div className="flex items-start justify-between gap-2 px-6 pb-3 pt-6">
              <div>
                <h2 className="fa-display text-[17px] text-[#1D1D1F]">Distritos más reñidos</h2>
                <p className="mt-1 text-[12.5px] text-[#707070]">
                  Donde cada acta que falta puede cambiar el ganador
                </p>
              </div>
              <button
                onClick={() => onIrA("mapa")}
                className="flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[#D6D6D6] px-3 py-1.5 text-[12px] font-medium text-[#1D1D1F] transition-colors hover:border-[#C7C7CC] hover:bg-[#FAFAFC]"
              >
                Ver mapa <ArrowUpRight size={12} aria-hidden="true" />
              </button>
            </div>
            <div className="grid gap-x-6 border-t border-[#F0F0F2] px-3 py-2 sm:grid-cols-2">
              {renidos.map((d) => (
                <button
                  key={d.ubigeo}
                  onClick={() => onUbigeo(d.ubigeo)}
                  className="flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-left transition-colors hover:bg-[#FAFAFC]"
                >
                  <span
                    className="h-1.5 w-1.5 shrink-0 rounded-full"
                    style={{ background: d.ganador?.color }}
                  />
                  <span className="min-w-0 flex-1 truncate text-[12.5px] text-[#424245]">
                    {d.distrito}
                  </span>
                  <span className="shrink-0 text-[11px] tabular-nums text-[#707070]">
                    {d.margen.toFixed(1)} pp
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>

        <div className="min-w-0 space-y-5">
          {/* Mapa compacto */}
          <section className="overflow-hidden rounded-2xl bg-white border border-[#E4E4E8]">
            <div className="flex items-start justify-between gap-2 px-6 pb-3 pt-6">
              <div>
                <h2 className="fa-display text-[17px] text-[#1D1D1F]">Mapa de ganadores</h2>
                <p className="mt-1 text-[12.5px] text-[#707070]">Ganador por distrito al corte</p>
              </div>
              <button
                onClick={() => onIrA("mapa")}
                className="flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[#D6D6D6] px-3 py-1.5 text-[12px] font-medium text-[#1D1D1F] transition-colors hover:border-[#C7C7CC] hover:bg-[#FAFAFC]"
              >
                Abrir mapa <ArrowUpRight size={12} aria-hidden="true" />
              </button>
            </div>
            <div className="h-[17rem] border-y border-[#F0F0F2]">
              <MapaGanadores
                datos={mapa}
                candidatos={candidatos}
                seleccion={ubigeo}
                onSeleccion={onUbigeo}
              />
            </div>
            <div className="px-6 py-3.5">
              {distritoSel ? (
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{ background: distritoSel.ganador?.color ?? "#C7C7CC" }}
                  />
                  <p className="text-[12.5px] font-medium text-[#1D1D1F]">{distritoSel.distrito}</p>
                  <span className="text-[12px] text-[#707070]">
                    {distritoSel.provincia} · {distritoSel.contabilizadas}/{distritoSel.mesas} actas
                  </span>
                  {distritoSel.ganador && (
                    <span
                      className="text-[12px] font-medium tabular-nums"
                      style={{ color: tintaCandidato(distritoSel.ganador.color) }}
                    >
                      {distritoSel.ganador.pct.toFixed(1)} %
                    </span>
                  )}
                  <button
                    onClick={() => onIrA("mapa")}
                    className="ml-auto text-[12px] font-medium text-[#C21C16] hover:underline"
                  >
                    Ver ficha
                  </button>
                </div>
              ) : (
                <p className="text-[12px] text-[#707070]">
                  Clic en un distrito para ver su ganador y su avance.
                </p>
              )}
            </div>
          </section>

          {/* Proyección */}
          <section className="rounded-2xl bg-white p-6 border border-[#E4E4E8]">
            <h2 className="fa-display flex items-center gap-2 text-[17px] text-[#1D1D1F]">
              <TrendingUp size={17} aria-hidden="true" className="text-[#707070]" />
              ¿Se puede remontar?
            </h2>
            <p className="mt-2 text-[13.5px] leading-relaxed text-[#48484A]">{proy.mensaje}</p>
            <div className="mt-5 grid grid-cols-3 gap-2">
              <div className="rounded-[14px] bg-[#F5F5F7] px-3 py-3">
                <p className="text-[19px] font-semibold tabular-nums tracking-[-0.02em] text-[#1D1D1F]">
                  {fmt(proy.mesas_restantes)}
                </p>
                <p className="mt-1 text-[10.5px] text-[#707070]">por contar</p>
              </div>
              <div className="rounded-[14px] bg-[#F5F5F7] px-3 py-3">
                <p className="text-[19px] font-semibold tabular-nums tracking-[-0.02em] text-[#1D1D1F]">
                  {fmt(proy.mesas_para_empatar ?? 0)}
                </p>
                <p className="mt-1 text-[10.5px] text-[#707070]">para empatar</p>
              </div>
              <div className="rounded-[14px] bg-[#F5F5F7] px-3 py-3">
                <p className="text-[19px] font-semibold tabular-nums tracking-[-0.02em] text-[#1D1D1F]">
                  {proy.diferencia_neta_por_mesa?.toFixed(1) ?? "—"}
                </p>
                <p className="mt-1 text-[10.5px] text-[#707070]">neto por mesa</p>
              </div>
            </div>
            {proyRows.length > 0 && (
              <div className="mt-5 space-y-3">
                <p className="text-[11px] text-[#707070]">Proyección al 100 % de actas</p>
                {proyRows.map((p) => (
                  <div key={p.candidato_id}>
                    <div className="flex items-center justify-between gap-2 text-[12px]">
                      <span className="truncate text-[#48484A]">{p.nombre}</span>
                      <span className="shrink-0 font-semibold tabular-nums text-[#1D1D1F]">
                        {fmt(p.votos_proyectados)}
                      </span>
                    </div>
                    <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-[#F0F0F2]">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${(100 * p.votos_proyectados) / maxProy}%`,
                          background: colorDe(p.candidato_id),
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Estado de las actas */}
          <section className="rounded-2xl bg-white p-6 border border-[#E4E4E8]">
            <div className="flex items-start justify-between gap-2">
              <h2 className="fa-display flex items-center gap-2 text-[17px] text-[#1D1D1F]">
                <BarChart3 size={17} aria-hidden="true" className="text-[#707070]" />
                Estado de las actas
              </h2>
              <button
                onClick={() => onIrA("actas")}
                className="text-[12px] font-medium text-[#C21C16] hover:underline"
              >
                Ver actas
              </button>
            </div>
            <div className="mt-4 flex h-1.5 w-full overflow-hidden rounded-full bg-[#F0F0F2]">
              {segmentos.map((s) => (
                <div
                  key={s.etiqueta}
                  title={`${s.etiqueta}: ${fmt(s.n)}`}
                  style={{
                    width: `${(100 * Math.max(0, s.n)) / padron}%`,
                    background: s.color,
                  }}
                />
              ))}
            </div>
            <div className="mt-4 space-y-2">
              {segmentos.map((e) => (
                <div key={e.etiqueta} className="flex items-center justify-between text-[12px]">
                  <span className="flex items-center gap-2 text-[#48484A]">
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{ background: e.color }}
                    />
                    {e.etiqueta}
                  </span>
                  <span className="tabular-nums text-[#707070]">
                    {fmt(e.n)} · {((100 * Math.max(0, e.n)) / padron).toFixed(1)} %
                  </span>
                </div>
              ))}
            </div>
            <p className="mt-4 text-[11.5px] leading-relaxed text-[#707070]">
              Sólo las actas contabilizadas suman al resultado. Las observadas y las enviadas al
              JEE se resuelven antes de la proclamación.
            </p>
          </section>
        </div>
      </div>

      {pantalla && (
        <PantallaSala
          resumen={resumen}
          actualizado={actualizado}
          onCerrar={() => setPantalla(false)}
        />
      )}

      {ficha && (
        <FichaCandidato
          candidato={ficha}
          distritosGanados={
            mapa.filter((d) => d.ganador?.candidato_id === ficha.candidato_id).length
          }
          distritosTotal={mapa.length}
          onCerrar={cerrarFicha}
        />
      )}
    </div>
  );
}
