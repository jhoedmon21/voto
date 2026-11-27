/* Mesas concretas de un distrito: el último escalón del embudo.
 *
 * El mapa dice en qué distrito falta gente y la lista de prioridad dice por
 * dónde empezar; esta ficha dice **qué mesa**. Se agrupa por local porque así
 * se camina un colegio el día de la jornada: una vez en la puerta, el dato que
 * sirve es el número de mesa, no el distrito.
 *
 * El servidor manda los locales ya agrupados y **con sus totales del padrón**
 * (`mesas`, `faltan`), no los de la página: así los números de las cabeceras
 * suman el distrito y un colegio nunca queda partido entre dos páginas. Pide
 * `/personeros/mesas` para el distrito elegido, con búsqueda por número de mesa
 * o nombre del local. Abre con **todas las mesas** —entrar al distrito es
 * querer ver el padrón— y el conmutador «Todas / Sin personero» deja quedarse
 * sólo con lo que falta cubrir. «Copiar» arma el texto del grupo de
 * coordinación.
 */
import { useEffect, useState } from "react";
import { ArrowLeft, Copy, FileDown, Loader2, Search, UserRound } from "lucide-react";
import {
  api,
  ROLES_GESTORES_CAMPO,
  ROLES_REGISTRAN_PERSONEROS,
  sesionGuardada,
} from "../api";
import { svApi } from "./api";
import type { SvCoordinador, SvPersoneroLocal, SvPersoneroMesa } from "./types";
import { etiquetaCandidato } from "./coordinador";

const fmt = (n: number) => n.toLocaleString("es-PE");

interface Props {
  ubigeo: string;
  distrito: string;
  provincia: string;
  /** Mesas del distrito y cuántas siguen sin personero (del desglose). */
  mesas: number;
  faltan: number;
  onCerrar: () => void;
  /** Hoja imprimible del distrito, completa (mesas cubiertas y sin cubrir). */
  onDescargarPdf?: () => void;
  bajandoPdf?: boolean;
}

export default function MesasDistrito({
  ubigeo,
  distrito,
  provincia,
  mesas,
  faltan,
  onCerrar,
  onDescargarPdf,
  bajandoPdf = false,
}: Props) {
  const [texto, setTexto] = useState("");
  const [debounced, setDebounced] = useState("");
  const [soloFaltan, setSoloFaltan] = useState(false);
  const [locales, setLocales] = useState<SvPersoneroLocal[]>([]);
  const [totalLocales, setTotalLocales] = useState(0);
  const [paginas, setPaginas] = useState(1);
  const [page, setPage] = useState(1);
  const [faltanAmbito, setFaltanAmbito] = useState(0);
  const [cargando, setCargando] = useState(true);
  const [masCargando, setMasCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiado, setCopiado] = useState(false);

  /* Coordinador del colegio: se elige aquí, en el local, porque es del local.
   * `editandoCoord` es el venue abierto; la lista de candidatos se pide al
   * abrirlo y no antes (son pocos y cambian poco). */
  const miRol = sesionGuardada()?.usuario.rol ?? "";
  const puedeAsignarCoord = ROLES_REGISTRAN_PERSONEROS.includes(miRol);
  const [editandoCoord, setEditandoCoord] = useState<number | null>(null);
  const [candidatos, setCandidatos] = useState<SvCoordinador[]>([]);
  const [elegidoCoord, setElegidoCoord] = useState<string>("");
  const [cargandoCand, setCargandoCand] = useState(false);
  const [guardandoCoord, setGuardandoCoord] = useState(false);
  const [errorCoord, setErrorCoord] = useState<string | null>(null);

  const abrirCoordinador = async (local: SvPersoneroLocal) => {
    setEditandoCoord(local.venue_id);
    setElegidoCoord(local.coordinador ? String(local.coordinador.usuario_id) : "");
    setErrorCoord(null);
    setCargandoCand(true);
    try {
      const r = await svApi.coordinadoresLocal(local.ubigeo, local.venue_id);
      setCandidatos(r.coordinadores);
    } catch (e) {
      setCandidatos([]);
      setErrorCoord(e instanceof Error ? e.message : "No se pudo leer la lista");
    } finally {
      setCargandoCand(false);
    }
  };

  const guardarCoordinador = async (venueId: number) => {
    setGuardandoCoord(true);
    setErrorCoord(null);
    try {
      const r = await svApi.asignarCoordinadorLocal(
        venueId,
        elegidoCoord ? Number(elegidoCoord) : null
      );
      /* Se repinta la fila con lo que devolvió el servidor: es la misma forma
       * que trae la lista, así que no hay que recargar el distrito entero. */
      setLocales((prev) =>
        prev.map((l) =>
          l.venue_id === venueId ? { ...l, coordinador: r.coordinador } : l
        )
      );
      setEditandoCoord(null);
    } catch (e) {
      setErrorCoord(e instanceof Error ? e.message : "No se pudo asignar");
    } finally {
      setGuardandoCoord(false);
    }
  };

  /* Personero por mesa: se asigna desde la propia fila («Asignar» bajo la
   * mesa), con los personeros del distrito que ya lista el servidor. El
   * endpoint es el mismo que usa el Equipo (POST /v1/campo/asignar), así que
   * la regla —idempotente por usuario/mesa/tipo— es la de siempre. */
  const puedeAsignarMesa = ROLES_GESTORES_CAMPO.includes(miRol);
  const [mesaEditando, setMesaEditando] = useState<{
    mesaId: number;
    venueId: number;
    numero: string;
  } | null>(null);
  const [personeros, setPersoneros] = useState<SvCoordinador[]>([]);
  const [elegidoMesa, setElegidoMesa] = useState("");
  const [tipoMesa, setTipoMesa] = useState<"TITULAR" | "SUPLENTE">("TITULAR");
  const [cargandoPers, setCargandoPers] = useState(false);
  const [guardandoMesa, setGuardandoMesa] = useState(false);
  const [errorMesa, setErrorMesa] = useState<string | null>(null);

  const abrirPersonero = async (l: SvPersoneroLocal, m: SvPersoneroMesa) => {
    setMesaEditando({ mesaId: m.mesa_id, venueId: l.venue_id, numero: m.numero_mesa });
    setElegidoMesa("");
    setTipoMesa("TITULAR");
    setErrorMesa(null);
    setCargandoPers(true);
    try {
      const r = await svApi.coordinadoresLocal(l.ubigeo, l.venue_id);
      /* Para cubrir una mesa el backend sólo acepta PERSONERO/DELEGADO:
       * los coordinadores van en el picker de arriba, no en este. */
      setPersoneros(r.coordinadores.filter((c) => c.rol === "PERSONERO"));
    } catch (e) {
      setPersoneros([]);
      setErrorMesa(e instanceof Error ? e.message : "No se pudo leer la lista");
    } finally {
      setCargandoPers(false);
    }
  };

  /* Repinta la fila de la mesa y los totales de su local tras asignar. */
  const marcarCubierta = (
    venueId: number,
    mesaId: number,
    nombre: string,
    asignacionId: number
  ) => {
    setLocales((prev) =>
      prev.map((l) => {
        if (l.venue_id !== venueId) return l;
        const antes = l.items.find((m) => m.mesa_id === mesaId);
        const suma = antes && !antes.cubierta ? 1 : 0;
        return {
          ...l,
          cubiertas: l.cubiertas + suma,
          faltan: Math.max(l.faltan - suma, 0),
          items: l.items.map((m) =>
            m.mesa_id === mesaId
              ? { ...m, cubierta: true, personero: nombre, asignacion_id: asignacionId }
              : m
          ),
        };
      })
    );
  };

  const marcarLibre = (venueId: number, mesaId: number) => {
    setLocales((prev) =>
      prev.map((l) => {
        if (l.venue_id !== venueId) return l;
        const antes = l.items.find((m) => m.mesa_id === mesaId);
        const resta = antes && antes.cubierta ? 1 : 0;
        return {
          ...l,
          cubiertas: Math.max(l.cubiertas - resta, 0),
          faltan: l.faltan + resta,
          items: l.items.map((m) =>
            m.mesa_id === mesaId
              ? { ...m, cubierta: false, personero: null, asignacion_id: null }
              : m
          ),
        };
      })
    );
  };

  const guardarPersonero = async () => {
    if (!mesaEditando || !elegidoMesa) return;
    setGuardandoMesa(true);
    setErrorMesa(null);
    try {
      const r = await api.asignar({
        usuario_id: Number(elegidoMesa),
        numero_mesa: mesaEditando.numero,
        tipo: tipoMesa,
      });
      const nombre =
        personeros.find((c) => String(c.usuario_id) === elegidoMesa)?.nombre ??
        "con personero";
      marcarCubierta(mesaEditando.venueId, mesaEditando.mesaId, nombre, r.id);
      setMesaEditando(null);
    } catch (e) {
      setErrorMesa(e instanceof Error ? e.message : "No se pudo asignar");
    } finally {
      setGuardandoMesa(false);
    }
  };

  const quitarPersonero = async (l: SvPersoneroLocal, m: SvPersoneroMesa) => {
    if (!m.asignacion_id) return;
    setErrorMesa(null);
    try {
      await api.desasignar(m.asignacion_id);
      marcarLibre(l.venue_id, m.mesa_id);
    } catch (e) {
      setErrorMesa(e instanceof Error ? e.message : "No se pudo quitar");
    }
  };

  // La búsqueda espera a que se deje de escribir: una petición por pulsación
  // castigaría al servidor sin mejorar la respuesta.
  useEffect(() => {
    const t = setTimeout(() => setDebounced(texto.trim()), 300);
    return () => clearTimeout(t);
  }, [texto]);

  useEffect(() => {
    let vivo = true;
    setCargando(true);
    setError(null);
    svApi
      .personerosMesas({ ubigeo, soloFaltan, q: debounced, page: 1 })
      .then((r) => {
        if (!vivo) return;
        setLocales(r.locales);
        setTotalLocales(r.total);
        setPaginas(r.paginas);
        setPage(1);
        setFaltanAmbito(r.faltan);
      })
      .catch((e: unknown) => {
        if (vivo) setError(e instanceof Error ? e.message : "No se pudo cargar la lista");
      })
      .finally(() => {
        if (vivo) setCargando(false);
      });
    return () => {
      vivo = false;
    };
  }, [ubigeo, debounced, soloFaltan]);

  /** Cambiar de filtro es otra consulta: se vacía la lista para no mezclar
   *  filas de «sin personero» con las de «todas» mientras llega la respuesta. */
  const cambiarFiltro = (valor: boolean) => {
    if (valor === soloFaltan) return;
    setSoloFaltan(valor);
    setLocales([]);
    setTotalLocales(0);
    setPage(1);
  };

  const verMas = async () => {
    const siguiente = page + 1;
    setMasCargando(true);
    try {
      const r = await svApi.personerosMesas({
        ubigeo,
        soloFaltan,
        q: debounced,
        page: siguiente,
      });
      setLocales((prev) => [...prev, ...r.locales]);
      setTotalLocales(r.total);
      setPaginas(r.paginas);
      setPage(siguiente);
      setFaltanAmbito(r.faltan);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo cargar la lista");
    } finally {
      setMasCargando(false);
    }
  };

  const copiar = async () => {
    const lineas = [
      soloFaltan
        ? `${distrito} · mesas sin personero (${fmt(faltanAmbito)})`
        : `${distrito} · todas las mesas (${fmt(faltanAmbito)} sin personero)`,
    ];
    for (const l of locales) {
      lineas.push(`${l.local}${l.direccion ? ` — ${l.direccion}` : ""}`);
      lineas.push("  " + l.items.map((m) => m.numero_mesa).join(", "));
    }
    if (totalLocales > locales.length) {
      lineas.push(`(primeros ${fmt(locales.length)} de ${fmt(totalLocales)} locales)`);
    }
    try {
      await navigator.clipboard.writeText(lineas.join("\n"));
      setCopiado(true);
      setTimeout(() => setCopiado(false), 1800);
    } catch {
      /* sin permiso de portapapeles: no se rompe la pantalla */
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 items-start justify-between gap-2 px-4 pb-1.5 pt-3">
        <div className="min-w-0">
          <button
            type="button"
            onClick={onCerrar}
            className="-ml-1 mb-0.5 flex items-center gap-1 rounded px-1 py-0.5 text-[10.5px] font-medium text-[#86868B] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
          >
            <ArrowLeft size={11} aria-hidden="true" />
            Todos los distritos
          </button>
          <h3 className="truncate text-[12.5px] font-semibold text-[#1D1D1F]" title={distrito}>
            {distrito}
          </h3>
          <p className="mt-0.5 text-[10.5px] leading-tight text-[#86868B]">
            {provincia} · {fmt(faltan)} de {fmt(mesas)} mesas sin personero
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={copiar}
            disabled={!locales.length}
            className="flex shrink-0 items-center gap-1 rounded-lg border border-[#D6D6D6] px-1.5 py-1 text-[10.5px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] disabled:opacity-40"
            title="Copiar la lista de mesas"
          >
            <Copy size={11} aria-hidden="true" />
            {copiado ? "Copiado" : "Copiar"}
          </button>
          {onDescargarPdf && (
            <button
              type="button"
              onClick={() => onDescargarPdf()}
              disabled={bajandoPdf}
              title="PDF del distrito, con todos sus locales" 
              className="flex shrink-0 items-center gap-1 rounded-lg border border-[#D6D6D6] px-1.5 py-1 text-[10.5px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] disabled:opacity-40"
            >
              {bajandoPdf ? (
                <Loader2 size={11} className="animate-spin" aria-hidden="true" />
              ) : (
                <FileDown size={11} aria-hidden="true" />
              )}
              PDF
            </button>
          )}
        </div>
      </div>

      <div className="shrink-0 px-4 pb-2">
        <label className="relative block">
          <span className="sr-only">Buscar mesa o local</span>
          <Search
            size={12}
            aria-hidden="true"
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#A1A1A6]"
          />
          <input
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            placeholder="Mesa o local…"
            className="h-8 w-full rounded-lg border border-[#D6D6D6] bg-white pl-7 pr-2 text-[11.5px] text-[#1D1D1F] transition placeholder:text-[#A1A1A6] focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
          />
        </label>

        {/* El distrito entero, con quién cubre cada mesa; «Sin personero»
            deja sólo lo que falta cubrir. Las cifras son del distrito, no de
            la página. */}
        <div
          role="group"
          aria-label="Qué mesas mostrar"
          className="mt-1.5 flex w-fit items-center gap-0.5 rounded-lg border border-[#E4E4E8] bg-white p-0.5"
        >
          {[
            { id: false, texto: "Todas", n: mesas },
            { id: true, texto: "Sin personero", n: faltan },
          ].map((t) => {
            const activo = soloFaltan === t.id;
            return (
              <button
                key={String(t.id)}
                type="button"
                onClick={() => cambiarFiltro(t.id)}
                aria-pressed={activo}
                className={`flex h-6 items-center gap-1 rounded-md px-1.5 text-[10.5px] transition ${
                  activo
                    ? "bg-[#1D1D1F] font-semibold text-white"
                    : "font-medium text-[#6E6E73] hover:bg-[#F5F5F7] hover:text-[#1D1D1F]"
                }`}
              >
                {t.texto}
                <span
                  className={`font-mono tabular-nums ${
                    activo ? "text-white/65" : "text-[#A1A1A6]"
                  }`}
                >
                  {fmt(t.n)}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="relative max-h-[300px] min-h-0 flex-1 lg:max-h-none">
        {error ? (
          <p className="px-4 py-3 text-[11.5px] font-medium text-[#A82B24]">{error}</p>
        ) : cargando && !locales.length ? (
          <p className="flex items-center gap-1.5 px-4 py-3 text-[11.5px] text-[#707070]">
            <Loader2 size={12} className="animate-spin" aria-hidden="true" />
            Buscando mesas…
          </p>
        ) : !locales.length ? (
          <p className="px-4 py-3 text-[11.5px] text-[#707070]">
            {debounced
              ? "Ninguna mesa coincide con la búsqueda."
              : soloFaltan
                ? "Todas las mesas de este distrito tienen personero. Pasá a «Todas» para verlas."
                : "Este distrito no tiene mesas en el padrón."}
          </p>
        ) : (
          <ul className="h-full overflow-y-auto pb-1">
            {locales.map((l) => (
              <li key={l.venue_id} className="px-4 pt-2">
                {/* La cabecera se queda pegada al desplazar: con 30 mesas por
                    colegio, sin ella se pierde de qué local es cada fila. */}
                <div className="sticky top-0 z-[1] -mx-1 flex items-baseline justify-between gap-2 bg-white px-1 pb-0.5 pt-1">
                  <p
                    className="min-w-0 truncate text-[11px] font-semibold text-[#1D1D1F]"
                    title={`${l.local}${l.direccion ? ` — ${l.direccion}` : ""}`}
                  >
                    {l.local}
                  </p>
                  {/* Total del local, no de la página: si faltan todos se lee
                      una sola cifra; si faltan algunos, «faltan de total».
                      Con «Todas» el par es cubiertas/mesas, que es lo que se
                      está mirando. */}
                  <span
                    className={`shrink-0 font-mono text-[10px] font-medium tabular-nums ${
                      l.faltan === 0 ? "text-[#0E7A4A]" : "text-[#C21C16]"
                    }`}
                    title={
                      l.faltan === 0
                        ? `${fmt(l.mesas)} mesas con personero`
                        : soloFaltan
                          ? `${fmt(l.faltan)} de ${fmt(l.mesas)} mesas sin personero`
                          : `${fmt(l.cubiertas)} de ${fmt(l.mesas)} mesas con personero`
                    }
                  >
                    {l.faltan === 0
                      ? "completo"
                      : soloFaltan
                        ? l.faltan === l.mesas
                          ? fmt(l.mesas)
                          : `${fmt(l.faltan)}/${fmt(l.mesas)}`
                        : `${fmt(l.cubiertas)}/${fmt(l.mesas)}`}
                  </span>
                </div>
                {l.direccion ? (
                  <p className="truncate text-[10px] leading-tight text-[#A1A1A6]">{l.direccion}</p>
                ) : null}

                {/* Coordinador del colegio: es del local, no del personero, así
                    que se asigna acá y lo heredan todas sus mesas. */}
                {editandoCoord === l.venue_id ? (
                  <div className="mt-1 rounded-lg border border-[#E4E4E8] bg-[#FAFAFC] p-1.5">
                    {cargandoCand ? (
                      <p className="flex items-center gap-1.5 px-1 py-1 text-[10.5px] text-[#707070]">
                        <Loader2 size={11} className="animate-spin" aria-hidden="true" />
                        Leyendo coordinadores…
                      </p>
                    ) : (
                      <>
                        <select
                          value={elegidoCoord}
                          onChange={(e) => setElegidoCoord(e.target.value)}
                          aria-label={`Coordinador de ${l.local}`}
                          className="h-7 w-full rounded-md border border-[#D6D6D6] bg-white px-1.5 text-[11px] text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-2 focus:ring-[#1D1D1F]/5"
                        >
                          <option value="">— sin coordinador del local —</option>
                          {candidatos.some((c) => c.rol !== "PERSONERO") ? (
                            <optgroup label="Coordinación">
                              {candidatos
                                .filter((c) => c.rol !== "PERSONERO")
                                .map((c) => (
                                  <option key={c.usuario_id} value={c.usuario_id}>
                                    {etiquetaCandidato(c)}
                                  </option>
                                ))}
                            </optgroup>
                          ) : null}
                          {candidatos.some((c) => c.rol === "PERSONERO") ? (
                            <optgroup label="Personeros del distrito">
                              {candidatos
                                .filter((c) => c.rol === "PERSONERO")
                                .map((c) => (
                                  <option key={c.usuario_id} value={c.usuario_id}>
                                    {etiquetaCandidato(c)}
                                  </option>
                                ))}
                            </optgroup>
                          ) : null}
                        </select>
                        <div className="mt-1 flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => setEditandoCoord(null)}
                            className="rounded px-1.5 py-0.5 text-[10px] font-medium text-[#6E6E73] hover:bg-white hover:text-[#1D1D1F]"
                          >
                            Cancelar
                          </button>
                          <button
                            type="button"
                            onClick={() => void guardarCoordinador(l.venue_id)}
                            disabled={guardandoCoord}
                            className="flex items-center gap-1 rounded bg-[#1D1D1F] px-1.5 py-0.5 text-[10px] font-semibold text-white transition hover:bg-[#333336] disabled:opacity-50"
                          >
                            {guardandoCoord && <Loader2 size={9} className="animate-spin" />}
                            {guardandoCoord ? "Guardando…" : "Guardar"}
                          </button>
                        </div>
                      </>
                    )}
                    {errorCoord ? (
                      <p className="mt-1 px-1 text-[10px] leading-snug text-[#C21C16]">
                        {errorCoord}
                      </p>
                    ) : null}
                  </div>
                ) : (
                  <p className="mt-0.5 flex items-center gap-1 text-[10px] leading-tight">
                    <UserRound
                      size={10}
                      className="shrink-0 text-[#A1A1A6]"
                      aria-hidden="true"
                    />
                    {l.coordinador ? (
                      <>
                        <span className="min-w-0 truncate text-[#6E6E73]">
                          Coord. del local:{" "}
                          <span className="font-medium text-[#1D1D1F]">
                            {l.coordinador.nombre}
                          </span>
                        </span>
                        {/* El teléfono no se recorta: es el dato por el que se
                            abre esta lista el día de la jornada. */}
                        {l.coordinador.telefono ? (
                          <span className="shrink-0 font-mono text-[9.5px] tabular-nums text-[#86868B]">
                            {l.coordinador.telefono}
                          </span>
                        ) : null}
                      </>
                    ) : (
                      <span className="min-w-0 truncate text-[#A1A1A6]">
                        Sin coordinador del local
                      </span>
                    )}
                    {puedeAsignarCoord ? (
                      <button
                        type="button"
                        onClick={() => void abrirCoordinador(l)}
                        className="ml-auto shrink-0 rounded px-1 text-[10px] font-medium text-[#0B6E99] transition hover:bg-[#EAF4FA]"
                      >
                        {l.coordinador ? "Cambiar" : "Asignar"}
                      </button>
                    ) : null}
                  </p>
                )}
                <ul className="mt-1">
                  {l.items.map((m) => (
                    <li
                      key={m.mesa_id}
                      className="border-b border-[#F4F4F6] py-1 last:border-0"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11.5px] font-semibold tabular-nums text-[#1D1D1F]">
                          {m.numero_mesa}
                        </span>
                        <span
                          className="shrink-0 font-mono text-[10px] tabular-nums text-[#A1A1A6]"
                          title="Electores hábiles"
                        >
                          {m.electores_habiles ? fmt(m.electores_habiles) : "—"}
                        </span>
                        <span
                          className={`ml-auto min-w-0 truncate text-right text-[10.5px] font-medium ${
                            m.cubierta ? "text-[#0E7A4A]" : "text-[#C21C16]"
                          }`}
                          title={
                            m.cubierta
                              ? `Cubierta por ${m.personero ?? "un personero"}`
                              : "Sin personero asignado"
                          }
                        >
                          {m.cubierta ? (m.personero ?? "con personero") : "sin personero"}
                        </span>
                        {puedeAsignarMesa && mesaEditando?.mesaId !== m.mesa_id ? (
                          m.cubierta ? (
                            <>
                              <button
                                type="button"
                                onClick={() => void abrirPersonero(l, m)}
                                disabled={!l.ubigeo}
                                title="Asignar otro personero a esta mesa"
                                className="shrink-0 rounded px-1 text-[10px] font-medium text-[#0B6E99] transition hover:bg-[#EAF4FA] disabled:opacity-40"
                              >
                                Cambiar
                              </button>
                              {m.asignacion_id ? (
                                <button
                                  type="button"
                                  onClick={() => void quitarPersonero(l, m)}
                                  title="Dejar la mesa sin personero"
                                  className="shrink-0 rounded px-1 text-[10px] font-medium text-[#A82B24] transition hover:bg-[#FDF1F0]"
                                >
                                  Quitar
                                </button>
                              ) : null}
                            </>
                          ) : (
                            <button
                              type="button"
                              onClick={() => void abrirPersonero(l, m)}
                              disabled={!l.ubigeo}
                              title="Asignar un personero a esta mesa"
                              className="shrink-0 rounded px-1 text-[10px] font-medium text-[#0B6E99] transition hover:bg-[#EAF4FA] disabled:opacity-40"
                            >
                              Asignar
                            </button>
                          )
                        ) : null}
                      </div>
                      {mesaEditando?.mesaId === m.mesa_id ? (
                        <div className="mt-1 rounded-lg border border-[#E4E4E8] bg-[#FAFAFC] p-1.5">
                          {cargandoPers ? (
                            <p className="flex items-center gap-1.5 px-1 py-1 text-[10.5px] text-[#707070]">
                              <Loader2 size={11} className="animate-spin" aria-hidden="true" />
                              Leyendo personeros…
                            </p>
                          ) : (
                            <>
                              <div className="flex gap-1">
                                <select
                                  value={elegidoMesa}
                                  onChange={(e) => setElegidoMesa(e.target.value)}
                                  aria-label={`Personero de la mesa ${m.numero_mesa}`}
                                  className="h-7 min-w-0 flex-1 rounded-md border border-[#D6D6D6] bg-white px-1.5 text-[11px] text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-2 focus:ring-[#1D1D1F]/5"
                                >
                                  <option value="">— elegir personero —</option>
                                  {personeros.some((c) => c.local === l.local) ? (
                                    <optgroup label="Del propio local">
                                      {personeros
                                        .filter((c) => c.local === l.local)
                                        .map((c) => (
                                          <option key={c.usuario_id} value={c.usuario_id}>
                                            {etiquetaCandidato(c)}
                                          </option>
                                        ))}
                                    </optgroup>
                                  ) : null}
                                  {personeros.some((c) => c.local !== l.local) ? (
                                    <optgroup label="Otros del distrito">
                                      {personeros
                                        .filter((c) => c.local !== l.local)
                                        .map((c) => (
                                          <option key={c.usuario_id} value={c.usuario_id}>
                                            {etiquetaCandidato(c)}
                                          </option>
                                        ))}
                                    </optgroup>
                                  ) : null}
                                </select>
                                <select
                                  value={tipoMesa}
                                  onChange={(e) =>
                                    setTipoMesa(e.target.value as "TITULAR" | "SUPLENTE")
                                  }
                                  aria-label="Tipo de asignación"
                                  className="h-7 w-[88px] shrink-0 rounded-md border border-[#D6D6D6] bg-white px-1.5 text-[11px] text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-2 focus:ring-[#1D1D1F]/5"
                                >
                                  <option value="TITULAR">Titular</option>
                                  <option value="SUPLENTE">Suplente</option>
                                </select>
                              </div>
                              <div className="mt-1 flex items-center justify-end gap-1">
                                <button
                                  type="button"
                                  onClick={() => setMesaEditando(null)}
                                  className="rounded px-1.5 py-0.5 text-[10px] font-medium text-[#6E6E73] hover:bg-white hover:text-[#1D1D1F]"
                                >
                                  Cancelar
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void guardarPersonero()}
                                  disabled={!elegidoMesa || guardandoMesa}
                                  className="flex items-center gap-1 rounded bg-[#1D1D1F] px-1.5 py-0.5 text-[10px] font-semibold text-white transition hover:bg-[#333336] disabled:opacity-50"
                                >
                                  {guardandoMesa && (
                                    <Loader2 size={9} className="animate-spin" />
                                  )}
                                  {guardandoMesa ? "Guardando…" : "Guardar"}
                                </button>
                              </div>
                            </>
                          )}
                          {errorMesa ? (
                            <p className="mt-1 px-1 text-[10px] leading-snug text-[#C21C16]">
                              {errorMesa}
                            </p>
                          ) : null}
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
        {locales.length > 0 && !error ? (
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-0 bottom-0 h-6 bg-gradient-to-t from-white to-transparent"
          />
        ) : null}
      </div>

      {page < paginas ? (
        <div className="shrink-0 border-t border-[#EDEDF0] px-4 py-2">
          <button
            type="button"
            onClick={verMas}
            disabled={masCargando}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#D6D6D6] py-1.5 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] disabled:opacity-50"
          >
            {masCargando ? <Loader2 size={11} className="animate-spin" aria-hidden="true" /> : null}
            Ver más locales · quedan {fmt(totalLocales - locales.length)}
          </button>
        </div>
      ) : null}
    </div>
  );
}
