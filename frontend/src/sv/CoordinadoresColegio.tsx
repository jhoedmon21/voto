/* Coordinadores de colegio — el padrón de locales, no el de cuentas.
 *
 * La pestaña responde la pregunta que la lista de personeros no responde:
 * *¿qué colegio quedó sin coordinador?*. Por eso parte del local y no de la
 * persona: cada fila es una IE con su coordinador, sus personeros activos y su
 * cobertura. El alta y la ficha siguen viviendo en las otras dos pestañas;
 * aquí sólo se asigna o se cambia al responsable del colegio.
 *
 * Asignar es un acto del local, no del personero: se elige una vez y lo heredan
 * todos los de esa IE (`venues.coordinador_id`). El desplegable trae las
 * cuentas de coordinación del distrito y, además, sus personeros activos.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  Loader2,
  School,
  Search,
  UserRound,
  X,
} from "lucide-react";
import { ROLES_REGISTRAN_PERSONEROS, sesionGuardada } from "../api";
import { svApi } from "./api";
import { etiquetaCandidato } from "./coordinador";
import type {
  SvColegioCoordinador,
  SvCoordinador,
  SvColegiosCoordinadores,
} from "./types";

const fmt = (n: number) => n.toLocaleString("es-PE");
const mensaje = (e: unknown) => (e instanceof Error ? e.message : String(e));

/* Cifra pequeña de la fila: el número manda y la etiqueta explica. */
function Dato({
  etiqueta,
  valor,
  tono = "text-[#1D1D1F]",
}: {
  etiqueta: string;
  valor: string | number;
  tono?: string;
}) {
  return (
    <div className="text-right">
      <dd className={`font-mono text-[12px] font-semibold tabular-nums ${tono}`}>
        {valor}
      </dd>
      <dt className="text-[9.5px] uppercase tracking-[0.06em] text-[#A1A1A6]">
        {etiqueta}
      </dt>
    </div>
  );
}

export default function CoordinadoresColegio({
  onResumen,
}: {
  /* El total lo pinta la pestaña del padre; el endpoint ya viene acotado al
   * alcance, así que no se puede reutilizar el padrón público de la región. */
  onResumen?: (r: { locales: number; sin_coordinador: number }) => void;
}) {
  const puedeAsignar = ROLES_REGISTRAN_PERSONEROS.includes(
    sesionGuardada()?.usuario.rol ?? ""
  );

  const [datos, setDatos] = useState<SvColegiosCoordinadores | null>(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [texto, setTexto] = useState("");
  const [debounced, setDebounced] = useState("");
  const [sinCoord, setSinCoord] = useState(false);
  const [page, setPage] = useState(1);
  const [aviso, setAviso] = useState<string | null>(null);

  /* Asignación: `asignando` es el colegio abierto en el cajón lateral. Los
   * candidatos se piden al abrirlo y no antes (son pocos y cambian poco). */
  const [asignando, setAsignando] = useState<SvColegioCoordinador | null>(null);
  const [candidatos, setCandidatos] = useState<SvCoordinador[]>([]);
  const [elegido, setElegido] = useState("");
  const [cargandoCand, setCargandoCand] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [errorCoord, setErrorCoord] = useState<string | null>(null);

  const r = datos?.resumen;

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const res = await svApi.colegiosCoordinadores({
        q: debounced || undefined,
        sinCoordinador: sinCoord,
        page,
      });
      setDatos(res);
      onResumen?.({
        locales: res.resumen.locales,
        sin_coordinador: res.resumen.sin_coordinador,
      });
    } catch (e) {
      setError(mensaje(e));
    } finally {
      setCargando(false);
    }
  }, [debounced, sinCoord, page, onResumen]);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  /* La búsqueda espera a que se deje de escribir: una petición por pulsación
   * castigaría al servidor sin mejorar la respuesta. */
  useEffect(() => {
    const t = setTimeout(() => {
      setDebounced(texto.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [texto]);

  useEffect(() => {
    setPage(1);
  }, [sinCoord]);

  /* El aviso de guardado se va solo: no es un error que haya que cerrar. */
  useEffect(() => {
    if (!aviso) return;
    const t = setTimeout(() => setAviso(null), 5000);
    return () => clearTimeout(t);
  }, [aviso]);

  /* Escape cierra el cajón, igual que en el resto de la app. */
  useEffect(() => {
    if (!asignando) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !guardando) setAsignando(null);
    };
    window.addEventListener("keydown", cerrar);
    return () => window.removeEventListener("keydown", cerrar);
  }, [asignando, guardando]);

  const abrir = async (local: SvColegioCoordinador) => {
    setAsignando(local);
    setElegido(local.coordinador ? String(local.coordinador.usuario_id) : "");
    setErrorCoord(null);
    setCandidatos([]);
    setCargandoCand(true);
    try {
      const res = await svApi.coordinadoresLocal(local.ubigeo, local.venue_id);
      setCandidatos(res.coordinadores);
    } catch (e) {
      setErrorCoord(mensaje(e));
    } finally {
      setCargandoCand(false);
    }
  };

  const guardar = async () => {
    if (!asignando) return;
    setGuardando(true);
    setErrorCoord(null);
    try {
      const res = await svApi.asignarCoordinadorLocal(
        asignando.venue_id,
        elegido ? Number(elegido) : null
      );
      setAsignando(null);
      setAviso(
        res.coordinador
          ? `${res.local}: coordinador ${res.coordinador.nombre}.`
          : `${res.local}: quedó sin coordinador de colegio.`
      );
      await cargar();
    } catch (e) {
      setErrorCoord(mensaje(e));
    } finally {
      setGuardando(false);
    }
  };

  const opciones = useMemo(() => {
    const coordinacion = candidatos.filter((c) => c.rol !== "PERSONERO");
    const personeros = candidatos.filter((c) => c.rol === "PERSONERO");
    return { coordinacion, personeros };
  }, [candidatos]);

  const locales = datos?.locales ?? [];
  const sinCoordN = r?.sin_coordinador ?? 0;

  return (
    <div id="panel-colegios" role="tabpanel" aria-labelledby="tab-colegios">
      <section
        aria-label="Coordinadores de colegio"
        className="overflow-hidden rounded-2xl border border-[#E4E4E8] bg-white"
      >
        <div className="flex flex-col gap-3 border-b border-[#E4E4E8] px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-[14px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
              <School size={15} className="text-[#86868B]" aria-hidden="true" />
              Coordinadores de colegio
            </h2>
            <p className="mt-0.5 text-[11.5px] text-[#6E6E73]">
              {cargando && !r
                ? "Leyendo el padrón de locales…"
                : `${fmt(r?.locales ?? 0)} colegios · ${fmt(
                    r?.con_coordinador ?? 0
                  )} con coordinador · `}
              {!(cargando && !r) && (
                <span className={sinCoordN > 0 ? "font-semibold text-[#C21C16]" : "text-[#0E7A4A]"}>
                  {fmt(sinCoordN)} sin coordinador
                </span>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="relative block">
              <Search
                size={12}
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#707070]"
                aria-hidden="true"
              />
              <input
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
                placeholder="Buscar colegio, distrito o coordinador"
                aria-label="Buscar colegio, distrito o coordinador"
                className="h-8 w-full rounded-lg border border-[#D6D6D6] bg-white pl-7 pr-2 text-[11px] font-medium text-[#1D1D1F] placeholder:text-[#707070] focus:border-[#1D1D1F] focus:outline-none sm:w-72"
              />
            </label>

            <button
              type="button"
              onClick={() => setSinCoord((v) => !v)}
              aria-pressed={sinCoord}
              className={`h-8 rounded-lg border px-2.5 text-[11px] transition ${
                sinCoord
                  ? "border-[#C21C16] bg-[#FDF3F2] font-semibold text-[#C21C16]"
                  : "border-[#D6D6D6] bg-white font-medium text-[#48484A] hover:border-[#C7C7CC]"
              }`}
            >
              Solo sin coordinador
              <span className="ml-1 font-mono text-[10px] tabular-nums opacity-70">
                {fmt(sinCoordN)}
              </span>
            </button>
          </div>
        </div>

        {aviso && (
          <div className="flex items-start gap-2 border-b border-[#CFE0D6] bg-[#F1F8F4] px-4 py-2.5">
            <Check size={14} className="mt-px shrink-0 text-[#0E7A4A]" aria-hidden="true" />
            <p className="text-[11.5px] font-medium text-[#0B5F39]">{aviso}</p>
          </div>
        )}

        {error ? (
          <div className="flex items-start gap-3 px-5 py-10">
            <AlertTriangle size={16} className="mt-0.5 shrink-0 text-[#C21C16]" aria-hidden="true" />
            <div>
              <p className="text-[12.5px] font-medium text-[#1D1D1F]">
                No se pudo leer el padrón de colegios.
              </p>
              <p className="mt-0.5 text-[11.5px] text-[#6E6E73]">{error}</p>
              <button
                type="button"
                onClick={() => void cargar()}
                className="mt-2 rounded-md border border-[#D6D6D6] bg-white px-2.5 py-1 text-[11px] font-medium text-[#1D1D1F] transition hover:border-[#1D1D1F]"
              >
                Reintentar
              </button>
            </div>
          </div>
        ) : cargando && locales.length === 0 ? (
          <p className="flex items-center gap-2 px-5 py-10 text-[12px] text-[#6E6E73]">
            <Loader2 size={14} className="animate-spin" aria-hidden="true" /> Leyendo el padrón de locales…
          </p>
        ) : locales.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <p className="text-[12.5px] font-medium text-[#48484A]">
              {sinCoord
                ? "Todos los colegios de tu alcance tienen coordinador."
                : "Ningún colegio coincide con la búsqueda."}
            </p>
            <p className="mt-1 text-[11.5px] text-[#707070]">
              {sinCoord
                ? "Podés quitar el filtro para ver el padrón completo."
                : "Probá con otro colegio, distrito o nombre."}
            </p>
          </div>
        ) : (
          <ul className={`divide-y divide-[#EDEDF0] ${cargando ? "opacity-60" : ""}`}>
            {locales.map((l) => (
              <li key={l.venue_id} className="px-4 py-3 sm:px-5">
                <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:gap-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <p className="truncate text-[12.5px] font-semibold text-[#1D1D1F]">
                        {l.local}
                      </p>
                      {l.sector ? (
                        <span className="rounded border border-[#E4E4E8] bg-[#F6F6F7] px-1.5 py-px text-[9.5px] font-medium text-[#6E6E73]">
                          {l.sector}
                        </span>
                      ) : null}
                    </div>

                    <p className="mt-0.5 truncate text-[11px] text-[#6E6E73]">
                      {l.distrito}
                      {l.provincia ? ` · ${l.provincia}` : ""}
                      {l.direccion ? ` · ${l.direccion}` : ""}
                    </p>

                    <p className="mt-1 flex items-center gap-1.5 text-[11px] leading-snug">
                      <UserRound
                        size={11}
                        className={`shrink-0 ${
                          l.coordinador ? "text-[#2E4A78]" : "text-[#C21C16]"
                        }`}
                        aria-hidden="true"
                      />
                      {l.coordinador ? (
                        <>
                          <span className="min-w-0 truncate text-[#6E6E73]">
                            Coordina:{" "}
                            <span className="font-medium text-[#1D1D1F]">
                              {l.coordinador.nombre}
                            </span>
                          </span>
                          {l.coordinador.telefono ? (
                            <span className="shrink-0 font-mono text-[10.5px] tabular-nums text-[#86868B]">
                              {l.coordinador.telefono}
                            </span>
                          ) : null}
                        </>
                      ) : (
                        <span className="font-medium text-[#C21C16]">
                          Sin coordinador del colegio
                        </span>
                      )}
                    </p>
                  </div>

                  <div className="flex shrink-0 items-center justify-between gap-4 sm:justify-end">
                    <Dato etiqueta="Personeros" valor={fmt(l.personeros)} />
                    <Dato
                      etiqueta="Cobertura"
                      valor={`${fmt(l.cubiertas)}/${fmt(l.mesas)}`}
                      tono={l.faltan > 0 ? "text-[#C21C16]" : "text-[#0E7A4A]"}
                    />
                    {puedeAsignar ? (
                      <button
                        type="button"
                        onClick={() => void abrir(l)}
                        className={`h-8 shrink-0 rounded-lg border px-2.5 text-[11px] font-semibold transition ${
                          l.coordinador
                            ? "border-[#D6D6D6] bg-white text-[#1D1D1F] hover:border-[#1D1D1F]"
                            : "border-[#1D1D1F] bg-[#1D1D1F] text-white hover:bg-[#333336]"
                        }`}
                      >
                        {l.coordinador ? "Cambiar" : "Asignar"}
                      </button>
                    ) : null}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}

        <div className="flex flex-col gap-2 border-t border-[#E4E4E8] bg-[#FAFAFC] px-4 py-2.5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[11px] leading-relaxed text-[#707070]">
            El coordinador es del colegio: lo heredan todas sus mesas. Sin
            coordinador propio responde el responsable del distrito.
          </p>
          {(datos?.paginas ?? 1) > 1 ? (
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1 || cargando}
                aria-label="Página anterior"
                className="flex h-7 w-7 items-center justify-center rounded-md border border-[#D6D6D6] bg-white text-[#48484A] transition hover:border-[#1D1D1F] disabled:opacity-40"
              >
                <ChevronLeft size={13} />
              </button>
              <span className="font-mono text-[11px] tabular-nums text-[#6E6E73]">
                {page} / {datos?.paginas ?? 1}
              </span>
              <button
                type="button"
                onClick={() =>
                  setPage((p) => Math.min(datos?.paginas ?? 1, p + 1))
                }
                disabled={page >= (datos?.paginas ?? 1) || cargando}
                aria-label="Página siguiente"
                className="flex h-7 w-7 items-center justify-center rounded-md border border-[#D6D6D6] bg-white text-[#48484A] transition hover:border-[#1D1D1F] disabled:opacity-40"
              >
                <ChevronRight size={13} />
              </button>
            </div>
          ) : null}
        </div>
      </section>

      {/* Cajón de asignación: mismo patrón que el alta y la ficha. */}
      {asignando && (
        <div className="fixed inset-0 z-[70]">
          <div
            className="absolute inset-0 bg-[#1D1D1F]/35 backdrop-blur-[1.5px]"
            aria-hidden="true"
            onClick={() => {
              if (!guardando) setAsignando(null);
            }}
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label={`Coordinador de ${asignando.local}`}
            className="absolute inset-y-0 right-0 flex w-full max-w-[480px] flex-col bg-white shadow-[-18px_0_50px_rgba(0,0,0,0.14)]"
          >
            <header className="shrink-0 border-b border-[#E4E4E8] px-5 py-3.5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="fa-label">Coordinador del colegio</p>
                  <h2 className="mt-0.5 truncate text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                    {asignando.local}
                  </h2>
                  <p className="mt-0.5 truncate text-[11.5px] text-[#6E6E73]">
                    {asignando.distrito}
                    {asignando.provincia ? ` · ${asignando.provincia}` : ""}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setAsignando(null)}
                  disabled={guardando}
                  aria-label="Cerrar"
                  className="rounded-md p-1.5 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F] disabled:opacity-40"
                >
                  <X size={16} />
                </button>
              </div>
            </header>

            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
              <div className="rounded-xl border border-[#E4E4E8] bg-[#FAFAFC] px-3 py-2.5">
                <p className="text-[10px] uppercase tracking-[0.06em] text-[#86868B]">
                  Responsable actual
                </p>
                {asignando.coordinador ? (
                  <p className="mt-0.5 text-[12px] font-medium text-[#1D1D1F]">
                    {asignando.coordinador.nombre}
                    {asignando.coordinador.telefono
                      ? ` · ${asignando.coordinador.telefono}`
                      : ""}
                  </p>
                ) : (
                  <p className="mt-0.5 text-[12px] font-medium text-[#C21C16]">
                    Sin coordinador del colegio
                  </p>
                )}
              </div>

              {cargandoCand ? (
                <p className="flex items-center gap-2 py-4 text-[12px] text-[#6E6E73]">
                  <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                  Leyendo coordinadores del distrito…
                </p>
              ) : (
                <>
                  <label className="block">
                    <span className="fa-label mb-1.5 block">
                      Quién responde por este colegio
                    </span>
                    <select
                      value={elegido}
                      onChange={(e) => setElegido(e.target.value)}
                      autoFocus
                      className="h-10 w-full rounded-lg border border-[#D6D6D6] bg-white px-3 text-[12px] font-medium text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
                    >
                      <option value="">— sin coordinador del colegio —</option>
                      {opciones.coordinacion.length > 0 ? (
                        <optgroup label="Coordinación">
                          {opciones.coordinacion.map((c) => (
                            <option key={c.usuario_id} value={c.usuario_id}>
                              {etiquetaCandidato(c)}
                            </option>
                          ))}
                        </optgroup>
                      ) : null}
                      {opciones.personeros.length > 0 ? (
                        <optgroup label="Personeros del distrito">
                          {opciones.personeros.map((c) => (
                            <option key={c.usuario_id} value={c.usuario_id}>
                              {etiquetaCandidato(c)}
                            </option>
                          ))}
                        </optgroup>
                      ) : null}
                    </select>
                  </label>

                  {candidatos.length === 0 ? (
                    <p className="rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-3 py-2 text-[11px] leading-relaxed text-[#8A5410]">
                      No hay cuentas de coordinación ni personeros activos en
                      este distrito. Acreditá primero al equipo en la pestaña
                      «Equipo».
                    </p>
                  ) : null}

                  <p className="text-[11px] leading-relaxed text-[#707070]">
                    Se guarda en el colegio, no en la persona: todos los
                    personeros de esta IE lo heredan y es a quien se llama si
                    alguno no aparece.
                  </p>
                </>
              )}

              {errorCoord ? (
                <p className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[11px] leading-relaxed text-[#C21C16]">
                  {errorCoord}
                </p>
              ) : null}
            </div>

            <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-[#E4E4E8] px-5 py-3">
              <button
                type="button"
                onClick={() => setAsignando(null)}
                disabled={guardando}
                className="h-9 rounded-lg border border-[#D6D6D6] bg-white px-3 text-[12px] font-medium text-[#48484A] transition hover:border-[#1D1D1F] disabled:opacity-40"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => void guardar()}
                disabled={guardando || cargandoCand}
                className="flex h-9 items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3.5 text-[12px] font-semibold text-white transition hover:bg-[#333336] disabled:opacity-50"
              >
                {guardando ? <Loader2 size={13} className="animate-spin" /> : null}
                {guardando ? "Guardando…" : "Guardar"}
              </button>
            </footer>
          </aside>
        </div>
      )}
    </div>
  );
}
