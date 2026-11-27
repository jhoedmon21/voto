/* Modo pantalla: tablero 16:9 para proyectar en la sala de cómputo o prensa.
 *
 * La pieza es blanca y tipográfica, pero el color de cada fórmula **ocupa
 * superficie**: el retrato va dentro de un anillo del color de la fórmula —como
 * una moneda acuñada—, el arco mide el porcentaje real de votos válidos y la
 * cifra se escribe con la tinta de esa fórmula. Es la misma regla de las
 * piezas operativas de la app —candidato = círculo—: un anillo se reconoce a
 * cinco metros antes que cualquier etiqueta, y el arco le da al tablero la
 * lectura de «cuánto le falta para la mitad» que una barra esconde.
 *
 * Jerarquía, de arriba abajo:
 *
 *   1. Cabecera de estado: quién publica, en vivo, hora de corte y controles.
 *   2. Cinta de la diferencia: votos, puntos, a quién favorece y avance de
 *      actas. Es la única banda gris de la pieza.
 *   3. Las dos fichas: retrato circular con anillo de porcentaje, partido,
 *      nombre (capitalizado: los nombres del JNE vienen en mayúsculas y en
 *      pantalla gritan), porcentaje y votos.
 *   4. Pie: reparto de votos y cuatro indicadores.
 *
 * Decisiones de composición:
 * - El anillo es el dato: arco proporcional a los votos válidos, trazo grueso
 *   que se lee proyectado y retrato recortado en círculo con el ancla arriba
 *   (las fotos del JNE son carné 4:5 y lo que no puede perderse es la cara).
 * - El símbolo del partido se ancla sobre el borde del anillo, en la esquina
 *   inferior: identifica sin competir con el arco.
 * - Las dos fichas comparten retícula: rótulo, partido, retrato circular,
 *   nombre, cifra y votos. El nombre reserva dos líneas para que las dos cifras
 *   queden a la misma altura.
 * - El círculo nunca pasa de 380 px: los archivos del JNE miden ~427 px de
 *   ancho y ampliarlos más los vuelve borrosos en proyección.
 * - Sin actas contabilizadas no se inventa un 50/50: el anillo queda vacío, el
 *   reparto neutro y el estado se dice con palabras.
 */
import { useEffect, useRef, useState } from "react";
import { Maximize2, Minimize2, X } from "lucide-react";
import { SimboloPartido, tintaCandidato, veloCandidato } from "./CandidatoMedia";
import AnilloVoto from "./AnilloVoto";
import DueloSemicirculos from "./DueloSemicirculos";
import type { SvCandidatoResultado, SvResumen } from "./types";

const INK = "#1D1D1F";
const SLATE = "#6E6E73";
const HAIR = "#E8E8ED";
const MIST = "#F5F5F7";
const GRIS = "#C7C7CC";
const LIVE = "#C21C16";

const fmt = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString("es-PE");

const SIGLAS: Record<string, string> = {
  "FUERZA AREQUIPEÑA": "Fuerza Arequipeña",
  "AHORA NACIÓN": "Ahora Nación",
};

function orgCorta(nombre: string): string {
  const limpio = nombre.replace(/\s*[-·]\s*AN$/i, "").trim();
  return SIGLAS[limpio] ?? limpio;
}

/* Los nombres llegan del JNE en mayúsculas. En un tablero se leen, no se
 * gritan: se capitalizan conservando en minúscula las partículas del nombre. */
const PARTICULAS = new Set(["de", "del", "la", "las", "los", "y", "e", "da", "do"]);

function titulo(nombre: string): string {
  return nombre
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .map((palabra, i) =>
      i > 0 && PARTICULAS.has(palabra)
        ? palabra
        : palabra.charAt(0).toUpperCase() + palabra.slice(1),
    )
    .join(" ");
}

/* Una ficha del duelo, en horizontal: retrato enmarcado a un lado y el bloque
 * de texto al otro. La mitad derecha espeja el orden (texto junto al centro,
 * retrato al borde) para que las dos caras miren hacia adentro y las dos cifras
 * queden cerca, separadas sólo por el filete central. */
function Ficha({
  c,
  etiqueta,
  esLider,
  conDatos,
  lado,
}: {
  c: SvCandidatoResultado;
  /** Puesto en el duelo. `null` mientras no hay votos: nadie lidera todavía. */
  etiqueta: "Lidera" | "Segundo" | null;
  esLider: boolean;
  conDatos: boolean;
  lado: "izquierda" | "derecha";
}) {
  const delta =
    c.pct_primera_vuelta != null && c.votos > 0
      ? c.pct_validos - c.pct_primera_vuelta
      : null;
  const derecha = lado === "derecha";
  const ordenFoto = derecha ? "order-2" : "order-1";
  const ordenTexto = derecha
    ? "order-1 items-end text-right"
    : "order-2 items-start text-left";
  const tinta = tintaCandidato(c.color);
  /* El arco va en la tinta del partido, no en el color crudo: una superficie
     plana y saturada vibra junto al blanco de la sala. */
  const arco = tinta;

  return (
    <section
      aria-label={`${orgCorta(c.organizacion)}: ${c.pct_validos.toFixed(1)} % de votos válidos`}
      className="flex min-h-0 min-w-0 flex-1 items-center justify-center p-[clamp(8px,1vw,20px)]"
    >
      {/* La tarjeta se ajusta a su contenido: estirada a todo el alto dejaba
          media tarjeta vacía en pantallas grandes. */}
      <div className="flex h-auto w-full items-center justify-center gap-[clamp(14px,2vw,36px)] overflow-hidden rounded-[20px] bg-white px-[clamp(12px,2vw,36px)] py-[clamp(14px,2.4vh,32px)] ring-1 ring-[#E9E9EE]">
        {/* Retrato circular con el anillo del porcentaje: el anillo es el dato
            y el círculo la identidad. El arco toca la foto (inset 6 con trazo
            6), así el retrato y su porcentaje se leen como una sola pieza. */}
        <div className={`relative shrink-0 ${ordenFoto}`}>
          <AnilloVoto
            pct={c.pct_validos}
            color={arco}
            stroke={6}
            track={HAIR}
            inset={6}
            className="w-[clamp(150px,min(50vh,23vw),400px)]"
          >
            <div className="flex h-full w-full items-center justify-center overflow-hidden rounded-full bg-white p-[14%] ring-1 ring-black/5">
              <SimboloPartido c={c} className="h-full w-full" />
            </div>
          </AnilloVoto>
          <SimboloPartido
            c={c}
            className="absolute bottom-[3%] right-[2%] h-[clamp(28px,3.4vh,44px)] w-[clamp(28px,3.4vh,44px)] rounded-full bg-white p-1 shadow-[0_1px_2px_rgba(0,0,0,0.12)] ring-1 ring-[#E4E4E8]"
          />
        </div>

        <div className={`flex min-w-0 flex-col ${ordenTexto}`}>
          {/* Rótulo: puesto en el duelo y casilla en la cédula. El orden de
              lectura no se espeja aunque el bloque esté alineado a la derecha. */}
          <div
            className={`flex w-full items-center gap-2 ${derecha ? "justify-end" : "justify-start"}`}
          >
            {etiqueta ? (
              <span
                className="rounded-full px-[9px] py-[3px] text-[clamp(9px,0.9vw,11.5px)] font-semibold uppercase tracking-[0.14em]"
                style={{
                  background: esLider ? veloCandidato(c.color, 0.14) : MIST,
                  color: esLider ? tinta : SLATE,
                  boxShadow: `inset 0 0 0 1px ${esLider ? veloCandidato(c.color, 0.3) : HAIR}`,
                }}
              >
                {etiqueta}
              </span>
            ) : null}
            <span className="whitespace-nowrap text-[clamp(9px,0.88vw,11px)] font-medium uppercase tracking-[0.16em] text-[#86868B]">
              Casilla {c.orden_cedula}
            </span>
          </div>

          <p
            className={`mt-[0.9vh] w-full truncate text-[clamp(9.5px,1vw,12.5px)] font-semibold uppercase tracking-[0.15em] ${
              derecha ? "text-right" : ""
            }`}
            style={{ color: tinta }}
          >
            {orgCorta(c.organizacion)}
          </p>

          <h2
            className="fa-display mt-1.5 line-clamp-2 min-h-[2.24em] w-full max-w-[24ch] text-[clamp(20px,2.1vw,40px)] leading-[1.12] tracking-[-0.018em] text-[#1D1D1F]"
          >
            {titulo(c.nombre)}
          </h2>

          {/* Cifra: la tinta del partido, es el dato que se busca de lejos. */}
          <p
            className="mt-[1.3vh] flex items-baseline whitespace-nowrap font-sans font-semibold leading-none tracking-[-0.045em] tabular-nums"
            style={{
              color: tinta,
              fontSize: "clamp(44px, min(9vh, 6vw), 112px)",
            }}
          >
            {c.pct_validos.toFixed(1)}
            <span className="ml-1.5 text-[0.3em] font-medium tracking-normal">%</span>
          </p>
          <p
            className={`mt-1 text-[clamp(8.5px,0.82vw,10px)] uppercase tracking-[0.18em] text-[#86868B] ${
              derecha ? "text-right" : ""
            }`}
          >
            de votos válidos
          </p>

          <p
            className={`mt-[1.3vh] flex flex-wrap items-baseline gap-x-2 font-sans text-[clamp(13px,1.35vw,19px)] font-medium tabular-nums text-[#424245] ${
              derecha ? "justify-end" : ""
            }`}
          >
            {fmt(c.votos)}
            <span className="font-sans text-[0.6em] uppercase tracking-[0.12em] text-[#A1A1A6]">
              votos
            </span>
          </p>
          {delta != null && conDatos ? (
            <p
              className={`mt-1 font-sans text-[clamp(8.5px,0.85vw,10.5px)] tracking-[0.01em] text-[#A1A1A6] ${
                derecha ? "text-right" : ""
              }`}
            >
              1.ª vuelta {c.pct_primera_vuelta?.toFixed(1)} %
              <span className="ml-1.5 font-mono tabular-nums" style={{ color: tinta }}>
                {delta >= 0 ? "+" : ""}
                {delta.toFixed(1)} pp
              </span>
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

interface Props {
  resumen: SvResumen;
  actualizado: Date | null;
  onCerrar: () => void;
}

export default function PantallaSala({ resumen, actualizado, onCerrar }: Props) {
  const raizRef = useRef<HTMLDivElement>(null);
  const cerrarRef = useRef<HTMLButtonElement>(null);
  const [pantallaCompleta, setPantallaCompleta] = useState(false);

  const t = resumen.totales;
  const candidatos = resumen.candidatos;
  /* Quién lidera se resuelve por votos, nunca por la posición en la lista: la
   * lista se pinta en orden de cédula. */
  const porVotos = [...candidatos].sort((a, b) => b.votos - a.votos);
  const lider = porVotos[0];
  const segundo = porVotos[1];
  const totalDuelo = (lider?.votos ?? 0) + (segundo?.votos ?? 0);
  const conDatos = totalDuelo > 0;
  /* La posición es la de la cédula: casilla 1 a la izquierda y casilla 2 a la
   * derecha. El puesto («Lidera» / «Segundo») se resuelve por votos, así la
   * pantalla no cambia de lados cuando cambia el conteo. */
  const enCedula = [...candidatos].sort((a, b) => a.orden_cedula - b.orden_cedula);
  const c1 = enCedula[0];
  const c2 = enCedula[1];
  const shareC1 = totalDuelo ? (100 * (c1?.votos ?? 0)) / totalDuelo : 50;
  const puesto = (c?: (typeof candidatos)[number]): "Lidera" | "Segundo" | null =>
    !conDatos || !lider || resumen.empate || !c
      ? null
      : c.candidato_id === lider.candidato_id
        ? "Lidera"
        : "Segundo";
  const pctActas = Math.min(100, Math.max(0, t.avance_actas));

  const hora = actualizado
    ? actualizado.toLocaleTimeString("es-PE", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      })
    : "—";

  const alternarPantallaCompleta = async () => {
    try {
      if (!document.fullscreenElement) {
        await raizRef.current?.requestFullscreen();
      } else {
        await document.exitFullscreen();
      }
    } catch {
      // Si el navegador bloquea la API, el modo sigue ocupando la ventana.
    }
  };

  useEffect(() => {
    const overflowPrevio = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    cerrarRef.current?.focus();

    const alPresionar = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (document.fullscreenElement) {
          e.preventDefault();
          void document.exitFullscreen().catch(() => undefined);
          return;
        }
        onCerrar();
        return;
      }
      if (e.key.toLowerCase() === "f" && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        void alternarPantallaCompleta();
      }
    };
    window.addEventListener("keydown", alPresionar);

    return () => {
      document.body.style.overflow = overflowPrevio;
      window.removeEventListener("keydown", alPresionar);
      if (document.fullscreenElement) {
        void document.exitFullscreen().catch(() => undefined);
      }
    };
    // alternarPantallaCompleta se reconstruye por render; la referencia estable
    // al DOM y la API de fullscreen no cambian entre renders.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onCerrar]);

  useEffect(() => {
    const sincronizar = () => setPantallaCompleta(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", sincronizar);
    return () => document.removeEventListener("fullscreenchange", sincronizar);
  }, []);

  /* Cuatro lecturas, siempre en el mismo orden: cuánto está contado, cuánto
   * falta, quién votó y cuánto vale el voto. */
  const metricas = [
    {
      etiqueta: "Actas contabilizadas",
      valor: fmt(t.contabilizadas),
      pie: `de ${fmt(t.padron)} · ${t.avance_actas.toFixed(1)} %`,
    },
    {
      etiqueta: "Mesas por contar",
      valor: fmt(t.pendientes),
      pie: `${fmt(t.observadas)} observadas · ${fmt(t.enviadas_jee)} al JEE`,
    },
    {
      etiqueta: "Participación",
      valor: `${t.participacion.toFixed(1)} %`,
      pie: `${t.ausentismo.toFixed(1)} % de ausentismo`,
    },
    {
      etiqueta: "Votos válidos",
      valor: fmt(t.votos_validos),
      pie: `${t.pct_blancos.toFixed(1)} % en blanco`,
    },
  ];

  return (
    <div
      ref={raizRef}
      role="dialog"
      aria-modal="true"
      aria-label="Modo pantalla del cómputo"
      className="fixed inset-0 z-[3000] flex h-[100dvh] flex-col overflow-hidden bg-white text-[#1D1D1F]"
    >
      {/* Filete superior: el reparto, antes de leer una sola cifra. */}
      <div aria-hidden className="relative flex h-1 shrink-0">
        {conDatos ? (
          <>
            <div
              className="h-full transition-all duration-700"
              style={{ width: `${shareC1}%`, background: c1?.color ?? LIVE }}
            />
            <div
              className="h-full flex-1 transition-all duration-700"
              style={{ background: c2?.color ?? GRIS }}
            />
          </>
        ) : (
          <div className="h-full w-full" style={{ background: HAIR }} />
        )}
      </div>

      {/* ------------------------------------------------------------------ */}
      {/* Cabecera de estado                                                  */}
      {/* ------------------------------------------------------------------ */}
      <header className="flex shrink-0 items-center gap-3 border-b border-[#EDEDF0] bg-white px-5 py-2.5 sm:px-7">
        <img
          src="/logo-fuerza-arequipena.png"
          alt="Fuerza Arequipeña"
          width={44}
          height={44}
          className="h-10 w-10 shrink-0 object-contain sm:h-11 sm:w-11"
        />
        <div className="min-w-0">
          <p className="fa-display truncate text-[clamp(15px,1.65vw,21px)] leading-tight text-[#1D1D1F]">
            Cómputo Arequipa 2026
          </p>
          <p className="mt-1 truncate text-[clamp(8px,0.78vw,10px)] font-medium uppercase tracking-[0.18em] text-[#86868B]">
            Segunda vuelta regional · conteo propio
          </p>
        </div>

        <div className="ml-auto flex items-center gap-2 sm:gap-4">
          <span className="flex items-center gap-2 text-[clamp(8.5px,0.85vw,10.5px)] font-semibold uppercase tracking-[0.18em] text-[#C21C16]">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#EC2D25] opacity-60" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-[#EC2D25]" />
            </span>
            En vivo
          </span>

          <div className="hidden border-l border-[#D6D6D6] pl-4 leading-none sm:block">
            <p className="font-mono text-[clamp(12px,1.05vw,15px)] font-semibold tabular-nums text-[#1D1D1F]">
              {hora}
            </p>
            <p className="mt-1 text-[8px] uppercase tracking-[0.16em] text-[#86868B]">
              corte
            </p>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void alternarPantallaCompleta()}
              aria-label={pantallaCompleta ? "Salir de pantalla completa" : "Pantalla completa"}
              aria-pressed={pantallaCompleta}
              title="Pantalla completa (F)"
              className="flex h-8 items-center gap-1.5 rounded-full border border-[#D6D6D6] px-3 text-[10.5px] font-medium text-[#48484A] transition-colors hover:border-[#86868B] hover:bg-[#F5F5F7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/20 sm:h-9"
            >
              {pantallaCompleta ? (
                <Minimize2 size={13} aria-hidden="true" />
              ) : (
                <Maximize2 size={13} aria-hidden="true" />
              )}
              <span className="hidden sm:inline">
                {pantallaCompleta ? "Ventana" : "Pantalla completa"}
              </span>
              <kbd className="hidden font-mono text-[9px] text-[#A1A1A6] xl:inline">F</kbd>
            </button>
            <button
              ref={cerrarRef}
              type="button"
              onClick={onCerrar}
              aria-label="Salir del modo pantalla"
              aria-keyshortcuts="Escape"
              title="Salir del modo pantalla (Esc)"
              className="flex h-8 items-center gap-1.5 rounded-full border border-[#D6D6D6] px-3 text-[10.5px] font-medium text-[#48484A] transition-colors hover:border-[#1D1D1F] hover:text-[#1D1D1F] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/20 sm:h-9"
            >
              <X size={14} aria-hidden="true" />
              <span className="hidden sm:inline">Salir</span>
              <kbd className="hidden font-mono text-[9px] text-[#A1A1A6] xl:inline">Esc</kbd>
            </button>
          </div>
        </div>
      </header>

      {/* ------------------------------------------------------------------ */}
      {/* Cinta de la diferencia                                              */}
      {/* ------------------------------------------------------------------ */}
      <section
        aria-label="Diferencia entre las dos fórmulas"
        className="shrink-0 bg-[#F5F5F7]"
      >
        <div className="mx-auto flex w-full max-w-[1760px] flex-wrap items-end gap-x-[clamp(14px,2vw,34px)] gap-y-2 px-5 py-2.5 sm:px-7">
          {conDatos ? (
            <>
              <div className="leading-none">
                <span className="block text-[clamp(8px,0.8vw,9.5px)] font-semibold uppercase tracking-[0.22em] text-[#86868B]">
                  Diferencia
                </span>
                <span className="mt-1 flex items-baseline gap-2">
                  <span className="font-sans text-[clamp(22px,3.2vh,38px)] font-semibold leading-none tracking-[-0.03em] tabular-nums text-[#1D1D1F]">
                    {resumen.empate ? "0" : fmt(Math.abs(resumen.diferencia.votos))}
                  </span>
                  <span className="text-[clamp(8.5px,0.85vw,10.5px)] uppercase tracking-[0.16em] text-[#86868B]">
                    votos
                  </span>
                </span>
              </div>

              <span aria-hidden className="hidden h-8 w-px bg-[#D6D6D6] sm:block" />

              <span className="mb-0.5 rounded-full border border-[#D6D6D6] bg-white px-2.5 py-1 font-mono text-[clamp(11px,1.1vw,13.5px)] font-semibold tabular-nums text-[#1D1D1F]">
                {resumen.empate ? "—" : `${Math.abs(resumen.diferencia.pp).toFixed(2)} pp`}
              </span>

              <div className="mb-0.5 flex min-w-0 items-center gap-2">
                <span
                  aria-hidden
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ background: resumen.empate ? GRIS : lider?.color ?? LIVE }}
                />
                <span className="text-[clamp(10px,1.02vw,13px)] text-[#6E6E73]">
                  {resumen.empate ? "Empate técnico al corte" : "A favor de"}
                </span>
                {!resumen.empate && lider ? (
                  <span className="truncate text-[clamp(11px,1.1vw,14px)] font-semibold text-[#1D1D1F]">
                    {orgCorta(lider.organizacion)}
                  </span>
                ) : null}
              </div>
            </>
          ) : (
            <div className="leading-none">
              <span className="block text-[clamp(8px,0.8vw,9.5px)] font-semibold uppercase tracking-[0.22em] text-[#86868B]">
                Diferencia
              </span>
              <p className="mt-1 text-[clamp(10.5px,1.05vw,13.5px)] text-[#6E6E73]">
                Sin actas contabilizadas · el duelo se abre con la primera acta
              </p>
            </div>
          )}

          {/* Avance de actas: el dato que dice cuánto vale el resultado. */}
          <div className="ml-auto flex items-center gap-3">
            <div className="h-1.5 w-[clamp(96px,15vw,300px)] overflow-hidden rounded-full bg-[#E4E4E8]">
              <div
                className="h-full rounded-full bg-[#1D1D1F] transition-[width] duration-700"
                style={{ width: `${pctActas}%` }}
              />
            </div>
            <p className="font-mono text-[clamp(11px,1.15vw,14px)] font-semibold tabular-nums text-[#1D1D1F]">
              {pctActas.toFixed(1)} %
            </p>
            <p className="hidden text-[clamp(8.5px,0.82vw,10px)] uppercase tracking-[0.14em] text-[#86868B] md:block">
              actas · {fmt(t.contabilizadas)} de {fmt(t.padron)}
            </p>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------------------------ */}
      {/* Duelo: dos fichas                                                   */}
      {/* ------------------------------------------------------------------ */}
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-[#F5F5F7] md:flex-row md:overflow-hidden">
        {c1 ? (
          <Ficha
            c={c1}
            etiqueta={puesto(c1)}
            esLider={puesto(c1) === "Lidera"}
            conDatos={conDatos}
            lado="izquierda"
          />
        ) : null}

        <div aria-hidden className="h-px w-full shrink-0 bg-transparent md:h-auto md:w-px" />

        {c2 ? (
          <Ficha
            c={c2}
            etiqueta={puesto(c2)}
            esLider={puesto(c2) === "Lidera"}
            conDatos={conDatos}
            lado="derecha"
          />
        ) : null}
      </main>

      {/* ------------------------------------------------------------------ */}
      {/* Pie: reparto + indicadores                                          */}
      {/* ------------------------------------------------------------------ */}
      <footer className="shrink-0 border-t border-[#E4E4E8] bg-white">
        <div className="mx-auto w-full max-w-[1760px] px-5 pb-2.5 pt-2.5 sm:px-7">
          {/* Reparto: dos semicírculos enfrentados con el nombre y la cifra de
              cada fórmula a su lado. El eje horizontal es el 50 %, así que
              «pasó la mitad» se ve en el arco, sin leer el número. */}
          <div className="flex items-center justify-between gap-[clamp(8px,1.4vw,22px)]">
            <div className="min-w-0 text-left">
              <p className="flex items-center gap-2 text-[clamp(8.5px,0.85vw,10.5px)] font-semibold uppercase tracking-[0.14em] text-[#48484A]">
                <span
                  aria-hidden
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ background: c1?.color ?? LIVE }}
                />
                <span className="truncate">
                  {c1 ? orgCorta(c1.organizacion) : "—"}
                </span>
              </p>
              <p
                className="mt-1 font-mono text-[clamp(13px,1.45vw,19px)] font-semibold leading-none tabular-nums"
                style={{ color: c1 ? tintaCandidato(c1.color) : INK }}
              >
                {conDatos ? `${shareC1.toFixed(1)} %` : "—"}
              </p>
            </div>

            <DueloSemicirculos
              izquierda={{
                pct: conDatos ? shareC1 : 0,
                color: c1 ? tintaCandidato(c1.color) : GRIS,
              }}
              derecha={{
                pct: conDatos ? 100 - shareC1 : 0,
                color: c2 ? tintaCandidato(c2.color) : GRIS,
              }}
              className="w-[clamp(88px,15vh,150px)]"
            />

            <div className="min-w-0 text-right">
              <p className="flex items-center justify-end gap-2 text-[clamp(8.5px,0.85vw,10.5px)] font-semibold uppercase tracking-[0.14em] text-[#48484A]">
                <span className="truncate">
                  {c2 ? orgCorta(c2.organizacion) : "—"}
                </span>
                <span
                  aria-hidden
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ background: c2?.color ?? GRIS }}
                />
              </p>
              <p
                className="mt-1 font-mono text-[clamp(13px,1.45vw,19px)] font-semibold leading-none tabular-nums"
                style={{ color: c2 ? tintaCandidato(c2.color) : INK }}
              >
                {conDatos ? `${(100 - shareC1).toFixed(1)} %` : "—"}
              </p>
            </div>
          </div>

          <p className="mt-1 text-center text-[clamp(8px,0.78vw,9.5px)] font-medium uppercase tracking-[0.16em] text-[#A1A1A6]">
            {conDatos
              ? "Reparto de votos válidos · mayoría simple 50 % + 1 voto"
              : "Sin actas contabilizadas · el reparto aparece con la primera acta"}
          </p>

          <div className="mt-2 flex flex-wrap items-end justify-between gap-x-6 gap-y-2 border-t border-[#EDEDF0] pt-2">
            <div className="grid w-full grid-cols-2 gap-x-4 gap-y-2 sm:flex sm:w-auto sm:flex-wrap sm:items-end sm:gap-x-0">
              {metricas.map((s) => (
                <div
                  key={s.etiqueta}
                  className="sm:border-l sm:border-[#D6D6D6] sm:px-[clamp(10px,1.4vw,22px)] sm:first:border-l-0 sm:first:pl-0"
                >
                  <p className="text-[clamp(7.5px,0.78vw,9.5px)] font-medium uppercase tracking-[0.14em] text-[#86868B]">
                    {s.etiqueta}
                  </p>
                  <p className="mt-1 flex flex-col gap-0.5 sm:flex-row sm:items-baseline sm:gap-2">
                    <span className="font-sans text-[clamp(14px,1.55vw,20px)] font-medium tabular-nums leading-none text-[#1D1D1F]">
                      {s.valor}
                    </span>
                    <span className="text-[clamp(7.5px,0.82vw,10px)] leading-tight text-[#6E6E73]">
                      {s.pie}
                    </span>
                  </p>
                </div>
              ))}
            </div>

            <p className="max-w-[54ch] text-[clamp(7.5px,0.78vw,9.5px)] leading-snug text-[#A1A1A6]">
              <span className="hidden sm:inline">
                Cómputo propio al corte · no reemplaza la publicación oficial de la ONPE.
              </span>
              <span className="sm:hidden">Cómputo propio · no reemplaza a la ONPE.</span>
            </p>
          </div>
        </div>
      </footer>

      <p className="sr-only" aria-live="polite">
        {lider
          ? `${titulo(lider.nombre)}: ${lider.pct_validos.toFixed(1)} por ciento, ${fmt(lider.votos)} votos.`
          : ""}{" "}
        {segundo
          ? `${titulo(segundo.nombre)}: ${segundo.pct_validos.toFixed(1)} por ciento, ${fmt(segundo.votos)} votos.`
          : ""}{" "}
        Actas contabilizadas: {fmt(t.contabilizadas)} de {fmt(t.padron)}.
      </p>
    </div>
  );
}
