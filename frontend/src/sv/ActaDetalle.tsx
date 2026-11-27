/* Ficha de solo lectura del acta de una mesa.
 *
 * Muestra lo que la ONPE publica en su portal acta por acta —votos por
 * organización, blancos, nulos, impugnados, total de votantes, foto— y añade
 * lo que el partido necesita para auditar: la diferencia de cuadre y el
 * historial de rectificaciones (`sv_auditoria`). No permite editar: para eso
 * está el formulario de digitación. */
import { useEffect, useState } from "react";
import { ExternalLink, FileImage, History, PencilLine, X } from "lucide-react";
import { svApi } from "./api";
import { SimboloPartido } from "./CandidatoMedia";
import type { SvActa, SvCandidatoResultado } from "./types";

const fmt = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString("es-PE");

interface Auditoria {
  accion: string;
  usuario_email: string;
  usuario_rol: string;
  motivo: string | null;
  created_at: string | null;
  anteriores: Record<string, unknown>;
  nuevos: Record<string, unknown>;
}

const ESTADO_ESTILO: Record<string, string> = {
  CONTABILIZADA: "bg-[#F1F8F4] text-[#0E7A4A] ring-[#CFE0D6]",
  DIGITADA: "bg-[#F6F6F7] text-[#48484A] ring-[#E4E4E8]",
  OBSERVADA: "bg-[#FDF3F2] text-[#A82B24] ring-[#F2D3D0]",
  ENVIADA_JEE: "bg-[#F6F6F7] text-[#48484A] ring-[#E4E4E8]",
  ANULADA: "bg-[#F0F0F2] text-[#6E6E73] ring-[#D6D6D6]",
  PENDIENTE: "bg-[#F5F5F7] text-[#48484A] ring-[#D6D6D6]",
};

const ESTADO_LABEL: Record<string, string> = {
  CONTABILIZADA: "Contabilizada",
  DIGITADA: "Digitada",
  OBSERVADA: "Observada",
  ENVIADA_JEE: "Enviada al JEE",
  ANULADA: "Anulada",
  PENDIENTE: "Por cargar",
};

export default function ActaDetalle({
  mesa,
  candidatos = [],
  onCerrar,
  onEditar,
}: {
  mesa: string;
  candidatos?: SvCandidatoResultado[];
  onCerrar: () => void;
  onEditar?: (mesa: string, acta?: SvActa) => void;
}) {
  const [acta, setActa] = useState<(SvActa & { auditoria?: Auditoria[] }) | null>(null);
  const [error, setError] = useState<string | null>(null);

  /* Ausentismo del acta: electores del padrón menos quienes votaron. Se acota a
   * cero porque un acta con exceso de votantes ya queda OBSERVADA por R2. */
  const electoresActa = acta?.electores_habiles ?? 0;
  const ausentesActa = Math.max(electoresActa - (acta?.total_votantes ?? 0), 0);
  const ausentismoActa = electoresActa ? (100 * ausentesActa) / electoresActa : 0;

  useEffect(() => {
    let vivo = true;
    svApi
      .acta(mesa)
      .then((d) => vivo && setActa(d as SvActa & { auditoria?: Auditoria[] }))
      .catch((e: Error) => vivo && setError(e.message));
    return () => {
      vivo = false;
    };
  }, [mesa]);

  useEffect(() => {
    const alPresionar = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCerrar();
    };
    window.addEventListener("keydown", alPresionar);
    return () => window.removeEventListener("keydown", alPresionar);
  }, [onCerrar]);

  const mediaDe = (candidatoId: number, organizacion: string, color: string) =>
    candidatos.find((c) => c.candidato_id === candidatoId) ?? {
      nombre: organizacion,
      organizacion,
      foto_url: null,
      symbol: null,
      color,
    };

  return (
    <div
      className="fixed inset-0 z-[2000] flex items-end justify-center bg-[#1D1D1F]/40 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onClick={onCerrar}
      role="presentation"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="acta-detalle-titulo"
        className="flex max-h-[94vh] w-full max-w-2xl flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl sm:max-h-[90vh] sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex items-start justify-between gap-3 border-b border-[#D6D6D6] px-5 py-3.5">
          <div className="min-w-0">
            <p className="text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
              Acta de segunda vuelta
            </p>
            <h3
              id="acta-detalle-titulo"
              className="mt-0.5 truncate text-[17px] font-semibold tracking-[-0.01em] text-[#1D1D1F]"
            >
              Mesa {mesa}
              {acta?.local ? (
                <span className="ml-2 text-[12px] font-normal text-[#6E6E73]">{acta.local}</span>
              ) : null}
            </h3>
            {acta && (
              <p className="text-[11px] text-[#6E6E73]">
                {acta.distrito} · {acta.provincia}
              </p>
            )}
          </div>
          <button
            onClick={onCerrar}
            aria-label="Cerrar detalle del acta"
            className="rounded-md p-1.5 text-[#6E6E73] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/20"
          >
            <X size={18} />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
          {error && (
            <p className="m-5 rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[12px] font-medium text-[#A82B24]">
              {error}
            </p>
          )}

          {!acta && !error && (
            <p className="p-10 text-center text-[12px] text-[#6E6E73]">Cargando acta…</p>
          )}

          {acta && (
            <div className="space-y-4 px-5 py-4">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <span
                  className={`rounded-md px-2 py-0.5 text-[10px] font-medium ring-1 ring-inset ${
                    ESTADO_ESTILO[acta.estado] ?? ESTADO_ESTILO.PENDIENTE
                  }`}
                >
                  {ESTADO_LABEL[acta.estado] ?? acta.estado}
                </span>
                <span className="text-[11px] text-[#6E6E73]">
                  Electores hábiles:{" "}
                  <b className="font-medium text-[#424245]">{fmt(acta.electores_habiles)}</b>
                </span>
                {acta.estado !== "PENDIENTE" && (
                  <>
                    <span className="text-[11px] text-[#6E6E73]">
                      Participación:{" "}
                      <b className="font-medium text-[#424245]">
                        {electoresActa ? `${(acta.participacion_pct ?? 0).toFixed(1)} %` : "—"}
                      </b>
                    </span>
                    <span className="text-[11px] text-[#6E6E73]">
                      Ausentismo:{" "}
                      <b className="font-medium text-[#424245]">
                        {electoresActa ? `${ausentismoActa.toFixed(1)} %` : "—"}
                      </b>
                    </span>
                  </>
                )}
                {acta.estado !== "PENDIENTE" && (acta.diferencia ?? 0) !== 0 && (
                  <span className="rounded-md bg-[#FDF3F2] px-2 py-0.5 text-[10px] font-medium text-[#A82B24] ring-1 ring-inset ring-[#F2D3D0]">
                    Descuadre {(acta.diferencia ?? 0) > 0 ? "+" : ""}
                    {acta.diferencia}
                  </span>
                )}
                {acta.estado !== "PENDIENTE" && (acta.diferencia ?? 0) === 0 && (
                  <span className="rounded-md bg-[#F1F8F4] px-2 py-0.5 text-[10px] font-medium text-[#0E7A4A] ring-1 ring-inset ring-[#CFE0D6]">
                    Cuadre OK
                  </span>
                )}
              </div>

              {acta.estado === "PENDIENTE" ? (
                <div className="rounded-lg border border-dashed border-[#C7C7CC] bg-[#F5F5F7] p-6 text-center">
                  <p className="text-[13px] font-semibold text-[#1D1D1F]">
                    Esta mesa aún no tiene acta registrada
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-[#6E6E73]">
                    Usá «Cargar acta» para digitar los votos de la cédula del balotaje.
                  </p>
                </div>
              ) : (
                <>
                  <div className="overflow-hidden rounded-lg border border-[#D6D6D6]">
                    <table className="w-full text-left">
                      <thead>
                        <tr className="border-b border-[#D6D6D6] bg-[#F5F5F7] text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
                          <th className="px-3 py-2 font-medium">Organización</th>
                          <th className="px-3 py-2 text-right font-medium">Votos</th>
                          <th className="w-16 px-3 py-2 text-right font-medium">%</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E8E8ED]">
                        {(acta.votos ?? []).map((v) => (
                          <tr key={v.candidato_id}>
                            <td className="px-3 py-2">
                              <span className="flex items-center gap-2">
                                {/* Símbolo del partido: la ficha reproduce el
                                    acta de papel, que no lleva retratos. */}
                                <SimboloPartido
                                  c={mediaDe(v.candidato_id, v.organizacion, v.color)}
                                  className="h-7 w-7 shrink-0 rounded-md p-0.5"
                                  style={{ boxShadow: `0 0 0 1px ${v.color}` }}
                                />
                                <span className="truncate text-[12px] font-medium text-[#424245]">
                                  {v.organizacion}
                                </span>
                              </span>
                            </td>
                            <td className="px-3 py-2 text-right font-mono text-[12px] font-semibold tabular-nums text-[#1D1D1F]">
                              {fmt(v.votos)}
                            </td>
                            <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-[#6E6E73]">
                              {v.pct.toFixed(1)} %
                            </td>
                          </tr>
                        ))}
                        <tr className="bg-[#F5F5F7]">
                          <td className="px-3 py-2 text-[12px] text-[#48484A]">Votos en blanco</td>
                          <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums text-[#424245]">
                            {fmt(acta.blancos)}
                          </td>
                          <td />
                        </tr>
                        <tr>
                          <td className="px-3 py-2 text-[12px] text-[#48484A]">Votos nulos</td>
                          <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums text-[#424245]">
                            {fmt(acta.nulos)}
                          </td>
                          <td />
                        </tr>
                        <tr>
                          <td className="px-3 py-2 text-[12px] text-[#48484A]">Votos impugnados</td>
                          <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums text-[#424245]">
                            {fmt(acta.impugnados)}
                          </td>
                          <td />
                        </tr>
                        <tr className="border-t border-[#D6D6D6] bg-[#F5F5F7]">
                          <td className="px-3 py-2 text-[12px] font-semibold text-[#1D1D1F]">
                            Total de ciudadanos que votaron
                          </td>
                          <td className="px-3 py-2 text-right font-mono text-[13px] font-semibold tabular-nums text-[#1D1D1F]">
                            {fmt(acta.total_votantes)}
                          </td>
                          <td />
                        </tr>
                        <tr>
                          <td className="px-3 py-2 text-[12px] text-[#48484A]">
                            No asistieron a votar
                          </td>
                          <td className="px-3 py-2 text-right font-mono text-[12px] tabular-nums text-[#424245]">
                            {fmt(ausentesActa)}
                          </td>
                          <td className="px-3 py-2 text-right font-mono text-[11px] tabular-nums text-[#6E6E73]">
                            {electoresActa ? `${ausentismoActa.toFixed(1)} %` : "—"}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  {acta.observacion && (
                    <p className="rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-3 py-2 text-[11px] font-medium leading-relaxed text-[#8A5410]">
                      {acta.observacion}
                    </p>
                  )}

                  {acta.imagen_url ? (
                    <div className="overflow-hidden rounded-lg border border-[#D6D6D6]">
                      <img
                        src={acta.imagen_url}
                        alt={`Foto del acta de la mesa ${mesa}`}
                        className="max-h-72 w-full bg-[#F5F5F7] object-contain"
                      />
                      <a
                        href={acta.imagen_url}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center gap-2 border-t border-[#D6D6D6] px-3 py-2 text-[11px] font-medium text-[#48484A] transition hover:bg-[#F5F5F7] hover:text-[#1D1D1F]"
                      >
                        <FileImage size={13} className="text-[#6E6E73]" />
                        Ver la foto en tamaño completo
                        <ExternalLink size={11} className="ml-auto text-[#707070]" />
                      </a>
                    </div>
                  ) : (
                    <p className="rounded-lg bg-[#F5F5F7] px-3 py-2.5 text-[11px] leading-relaxed text-[#6E6E73]">
                      {acta.estado === "CONTABILIZADA"
                        ? "Sin foto adjunta en el registro. Una rectificación exigirá adjuntarla (regla S5)."
                        : "Sin foto adjunta: el acta no puede contabilizarse (regla S5)."}
                    </p>
                  )}

                  <div className="border-t border-[#D6D6D6] pt-3">
                    <p className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
                      <History size={12} /> Historial
                    </p>
                    {(acta.auditoria ?? []).length === 0 ? (
                      <p className="mt-1.5 text-[11px] leading-relaxed text-[#6E6E73]">
                        Sin rectificaciones registradas.
                        {acta.digitador_email
                          ? ` Digitada por ${acta.digitador_email}.`
                          : ""}
                      </p>
                    ) : (
                      <ul className="mt-2 space-y-1.5">
                        {(acta.auditoria ?? []).map((a, i) => (
                          <li
                            key={i}
                            className="rounded-lg bg-[#F5F5F7] px-3 py-2 text-[11px] leading-relaxed text-[#48484A]"
                          >
                            <b className="font-semibold text-[#424245]">{a.accion}</b> ·{" "}
                            {a.usuario_email} ({a.usuario_rol})
                            {a.created_at
                              ? ` · ${a.created_at.slice(0, 16).replace("T", " ")}`
                              : ""}
                            {a.motivo ? ` — ${a.motivo}` : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </div>
          )}
        </div>

        <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-[#D6D6D6] bg-white/95 px-5 py-3 backdrop-blur-md">
          <button
            onClick={onCerrar}
            className="h-9 rounded-lg border border-[#D6D6D6] px-3.5 text-[12px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
          >
            Cerrar
          </button>
          {onEditar && acta && (
            <button
              onClick={() => onEditar(acta.numero_mesa, acta)}
              className="flex h-9 items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-4 text-[12px] font-semibold text-white transition hover:bg-[#333336]"
            >
              <PencilLine size={13} />
              {acta.estado === "PENDIENTE" ? "Cargar acta" : "Rectificar acta"}
            </button>
          )}
        </footer>
      </div>
    </div>
  );
}
