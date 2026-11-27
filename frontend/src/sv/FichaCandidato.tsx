/* Ficha pública de una fórmula de la segunda vuelta.
 *
 * Se abre desde el duelo de la sala. Sigue el sistema de galería del tablero:
 * el retrato grande abre la ficha sobre blanco, una franja de resultados en
 * gris niebla y el cuerpo en dos columnas con la trayectoria y la fórmula
 * vicegobernador inscrita ante el JNE. No inventa datos: si el perfil
 * editorial no existe, la ficha sigue mostrando la información disponible.
 *
 * Accesibilidad: usa `useDialogo` (foco inicial, trampa de Tab, Escape y
 * devolución del foco al elemento que abrió la ficha).
 */
import { useRef } from "react";
import {
  ArrowUpRight,
  CalendarDays,
  Check,
  GraduationCap,
  Info,
  Landmark,
  MapPin,
  X,
  type LucideIcon,
} from "lucide-react";
import { FotoCandidato, SimboloPartido } from "./CandidatoMedia";
import { useDialogo } from "./hooks";
import { perfilDe, type PerfilCandidato } from "./perfiles";
import type { SvCandidatoResultado } from "./types";

const fmt = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString("es-PE");

interface Props {
  candidato: SvCandidatoResultado;
  distritosGanados: number;
  distritosTotal: number;
  onCerrar: () => void;
}

function TituloSeccion({
  children,
  icono: Icono,
}: {
  children: React.ReactNode;
  icono: LucideIcon;
}) {
  return (
    <h3 className="flex items-center gap-2 border-b border-[#E8E8ED] pb-2.5 text-[11px] font-medium text-[#707070]">
      <Icono size={13} aria-hidden="true" className="text-[#A1A1A6]" />
      {children}
    </h3>
  );
}

function TarjetaFormula({
  rol,
  nombre,
  detalle,
  candidato,
}: {
  rol: string;
  nombre: string;
  detalle: string;
  candidato: Parameters<typeof FotoCandidato>[0]["c"];
}) {
  return (
    <article className="flex items-start gap-3.5 rounded-xl bg-[#F5F5F7] p-3.5">
      <FotoCandidato
        c={candidato}
        className="h-12 w-12 shrink-0 rounded-full bg-[#E8E8ED]"
        style={{ boxShadow: `0 0 0 2px ${candidato.color}` }}
      />
      <div className="min-w-0">
        <p className="text-[11px] text-[#707070]">
          {rol}
        </p>
        <p className="mt-0.5 text-[13px] font-medium leading-snug text-[#1D1D1F]">
          {nombre}
        </p>
        <p className="mt-0.5 text-[11.5px] leading-snug text-[#707070]">{detalle}</p>
      </div>
    </article>
  );
}

function CuerpoPerfil({
  perfil,
  candidato,
}: {
  perfil: PerfilCandidato;
  candidato: SvCandidatoResultado;
}) {
  const viceMedia = {
    nombre: perfil.vice.nombre,
    organizacion: candidato.organizacion,
    foto_url: null,
    symbol: null,
    color: candidato.color,
    iniciales: perfil.vice.nombre
      .split(/\s+/)
      .filter((_, i, xs) => i === 0 || i === xs.length - 2)
      .map((p) => p.charAt(0))
      .join("")
      .toUpperCase(),
  };

  return (
    <div className="space-y-7">
      <p className="max-w-3xl text-[15px] leading-[1.6] text-[#424245]">{perfil.resumen}</p>

      <div className="grid gap-7 lg:grid-cols-[1.02fr_0.98fr] lg:gap-8">
        <div className="space-y-7">
          <section aria-labelledby="ficha-trayectoria">
            <div id="ficha-trayectoria">
              <TituloSeccion icono={ArrowUpRight}>Trayectoria pública</TituloSeccion>
            </div>
            <ol className="relative mt-5 space-y-5 border-l border-[#E8E8ED] pl-5">
              {perfil.trayectoria.map((hito) => (
                <li key={`${hito.periodo}-${hito.cargo}`} className="relative">
                  <span
                    aria-hidden
                    className="absolute -left-[26px] top-1 h-2.5 w-2.5 rounded-full border-2 border-white"
                    style={{ background: candidato.color }}
                  />
                  <p className="font-mono text-[10px] font-medium tabular-nums text-[#707070]">
                    {hito.periodo}
                  </p>
                  <p className="text-[13px] font-medium leading-snug text-[#1D1D1F]">
                    {hito.cargo}
                  </p>
                  <p className="mt-1 text-[12px] leading-relaxed text-[#6E6E73]">
                    {hito.detalle}
                  </p>
                </li>
              ))}
            </ol>
          </section>

          <section aria-labelledby="ficha-formacion">
            <div id="ficha-formacion">
              <TituloSeccion icono={GraduationCap}>Formación</TituloSeccion>
            </div>
            <ul className="mt-3 space-y-2">
              {perfil.formacion.map((estudio) => (
                <li
                  key={estudio}
                  className="flex items-start gap-2.5 text-[12.5px] leading-relaxed text-[#48484A]"
                >
                  <span aria-hidden className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[#C7C7CC]" />
                  {estudio}
                </li>
              ))}
            </ul>
          </section>
        </div>

        <div className="space-y-7">
          <section aria-labelledby="ficha-formula">
            <div id="ficha-formula">
              <TituloSeccion icono={Landmark}>Fórmula regional</TituloSeccion>
            </div>
            <div className="mt-3 grid gap-2">
              <TarjetaFormula
                rol="Gobernador regional"
                nombre={candidato.nombre}
                detalle={`${perfil.profesion} · ${perfil.edad} años`}
                candidato={candidato}
              />
              <TarjetaFormula
                rol="Vicegobernadora regional"
                nombre={perfil.vice.nombre}
                detalle={`${perfil.vice.profesion} · ${perfil.vice.edad} años`}
                candidato={viceMedia}
              />
            </div>
            <div className="mt-2.5 rounded-[14px] bg-[#F5F5F7] px-4 py-3">
              <p className="text-[11px] text-[#707070]">Vicegobernadora</p>
              <p className="mt-1.5 text-[12px] leading-relaxed text-[#48484A]">
                {perfil.vice.formacion}
              </p>
              <p className="mt-1 text-[12px] leading-relaxed text-[#707070]">
                {perfil.vice.experiencia}
              </p>
            </div>
            <p className="mt-2.5 text-[11px] leading-relaxed text-[#707070]">
              Fórmula inscrita ante el Jurado Nacional de Elecciones para el periodo 2027–2030.
            </p>
          </section>

          <section aria-labelledby="ficha-propuestas">
            <div id="ficha-propuestas">
              <TituloSeccion icono={Check}>Ejes de propuesta</TituloSeccion>
            </div>
            <ul className="mt-3 space-y-1.5">
              {perfil.propuestas.map((propuesta) => (
                <li
                  key={propuesta}
                  className="flex items-start gap-2.5 border-b border-[#F0F0F2] pb-2 text-[12.5px] leading-relaxed text-[#48484A] last:border-0"
                >
                  <Check size={13} aria-hidden="true" className="mt-0.5 shrink-0 text-[#0E7A4A]" />
                  {propuesta}
                </li>
              ))}
            </ul>
          </section>

          <section className="rounded-xl bg-[#F5F5F7] p-4">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-[#6E6E73]">
              <Info size={13} aria-hidden="true" className="text-[#A1A1A6]" />
              Fuente de la información
            </p>
            <p className="mt-2 text-[11.5px] leading-relaxed text-[#6E6E73]">
              {perfil.fuente} Los datos electorales corresponden al cómputo propio al corte y no
              sustituyen la publicación oficial de la ONPE.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}

export default function FichaCandidato({
  candidato,
  distritosGanados,
  distritosTotal,
  onCerrar,
}: Props) {
  const panelRef = useRef<HTMLDivElement>(null);
  const cerrarRef = useRef<HTMLButtonElement>(null);
  const perfil = perfilDe(candidato.organizacion);

  useDialogo({ contenedor: panelRef, inicial: cerrarRef, onCerrar });

  const datos = [
    {
      etiqueta: "Al corte",
      valor: `${candidato.pct_validos.toFixed(1)} %`,
      pie: `${candidato.pct_emitidos.toFixed(1)} % de emitidos`,
    },
    {
      etiqueta: "Votos al corte",
      valor: fmt(candidato.votos),
      pie: "sólo actas contabilizadas",
    },
    {
      etiqueta: "Primera vuelta",
      valor:
        candidato.pct_primera_vuelta != null
          ? `${candidato.pct_primera_vuelta.toFixed(1)} %`
          : "—",
      pie:
        candidato.votos_primera_vuelta != null
          ? `${fmt(candidato.votos_primera_vuelta)} votos`
          : "sin dato",
    },
    {
      etiqueta: "Distritos ganados",
      valor: `${distritosGanados}`,
      pie: `de ${distritosTotal} al corte`,
    },
  ];

  return (
    <div
      className="fixed inset-0 z-[2000] flex items-end justify-center bg-[#1D1D1F]/30 backdrop-blur-md sm:items-center sm:p-6"
      onClick={onCerrar}
      role="presentation"
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="ficha-candidato-titulo"
        tabIndex={-1}
        className="max-h-[94vh] w-full max-w-4xl overflow-y-auto overscroll-contain rounded-t-[28px] bg-white focus:outline-none sm:max-h-[90vh] sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 z-30 flex h-12 items-center justify-between gap-3 border-b border-[#E8E8ED] bg-white/90 px-6 backdrop-blur-xl sm:px-8">
          <p className="flex items-center gap-1.5 text-[12px] font-medium text-[#707070]">
            Ficha pública
            <span aria-hidden className="text-[#C7C7CC]">/</span>
            <span className="text-[#6E6E73]">Segunda vuelta</span>
          </p>
          <button
            ref={cerrarRef}
            type="button"
            onClick={onCerrar}
            aria-label="Cerrar ficha del candidato"
            className="rounded-full p-2 text-[#6E6E73] transition-colors hover:bg-black/[0.05] hover:text-[#1D1D1F]"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <header className="px-6 pb-8 pt-7 sm:px-8 sm:pt-9">
          <div className="flex flex-col gap-6 sm:flex-row sm:items-start sm:gap-8">
            <div className="relative w-full shrink-0 sm:w-[196px]">
              <FotoCandidato
                c={candidato}
                prioridad
                className="aspect-[4/5] w-full overflow-hidden rounded-2xl bg-[#F5F5F7]"
              />
              <SimboloPartido
                c={candidato}
                className="absolute -bottom-2 -right-2 h-10 w-10 rounded-full bg-white p-1 ring-1 ring-black/[0.06]"
              />
            </div>

            <div className="min-w-0 flex-1 sm:pt-1">
              <p className="flex items-center gap-2 text-[12px] font-medium text-[#6E6E73]">
                <span
                  aria-hidden
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ background: candidato.color }}
                />
                Casilla {candidato.orden_cedula} · {candidato.organizacion}
              </p>
              <h2
                id="ficha-candidato-titulo"
                className="fa-display mt-3 text-[34px] leading-[1.04] text-[#1D1D1F] sm:text-[44px]"
              >
                {candidato.nombre}
              </h2>
              <p className="mt-3 text-[15px] leading-relaxed text-[#6E6E73]">
                Candidato a gobernador regional · Arequipa 2027–2030
              </p>

              {perfil && (
                <ul className="mt-5 flex flex-wrap gap-2">
                  <li className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F5F7] px-3 py-1.5 text-[12px] text-[#48484A]">
                    <MapPin size={12} aria-hidden="true" className="text-[#707070]" />
                    {perfil.lugarNacimiento}
                  </li>
                  <li className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F5F7] px-3 py-1.5 text-[12px] text-[#48484A]">
                    <CalendarDays size={12} aria-hidden="true" className="text-[#707070]" />
                    {perfil.edad} años
                  </li>
                  <li className="inline-flex items-center rounded-full bg-[#F5F5F7] px-3 py-1.5 text-[12px] text-[#48484A]">
                    {perfil.profesion}
                  </li>
                </ul>
              )}
            </div>
          </div>
        </header>

        <dl className="grid grid-cols-2 border-y border-[#E8E8ED] bg-[#FAFAFC] sm:grid-cols-4 sm:divide-x sm:divide-[#E8E8ED]">
          {datos.map((dato) => (
            <div key={dato.etiqueta} className="px-6 py-4">
              <dt className="text-[11px] text-[#707070]">
                {dato.etiqueta}
              </dt>
              <dd className="mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] tabular-nums text-[#1D1D1F]">
                {dato.valor}
              </dd>
              <dd className="mt-2 truncate text-[11px] text-[#707070]">{dato.pie}</dd>
            </div>
          ))}
        </dl>

        <div className="px-6 py-7 sm:px-8">
          {perfil ? (
            <CuerpoPerfil perfil={perfil} candidato={candidato} />
          ) : (
            <p className="rounded-[14px] bg-[#FFF8E6] px-4 py-3 text-[12.5px] text-[#7A5410]">
              La ficha biográfica de esta fórmula está en actualización. Los datos electorales
              mostrados arriba sí corresponden al cómputo al corte.
            </p>
          )}
        </div>

        <footer className="sticky bottom-0 flex flex-wrap items-center justify-between gap-3 border-t border-[#E8E8ED] bg-white/90 px-6 py-3 backdrop-blur-xl sm:px-8">
          <p className="max-w-md text-[11px] leading-relaxed text-[#707070]">
            Resultados del cómputo propio al corte. No reemplazan la publicación oficial de la
            ONPE.
          </p>
          <button
            type="button"
            onClick={onCerrar}
            className="ml-auto h-9 rounded-full bg-[#1D1D1F] px-4 text-[12.5px] font-medium text-white transition-colors hover:bg-[#333336] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/25"
          >
            Cerrar ficha
          </button>
        </footer>
      </div>
    </div>
  );
}
