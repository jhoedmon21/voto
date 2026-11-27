import { useCallback, useEffect, useMemo, useState } from "react";
import { Alerta, Boton, Cargando, Insignia, Vacio, CLASE_INPUT } from "./ui";
import { api } from "../api";
import type {
  DistritoOpt,
  NivelOnpe,
  OnpeActaDetalle,
  OnpeActaItem,
  OnpeActaLista,
  OnpeEstado,
  ProvinciaOpt,
} from "../types";
import OnpeValidacionModal from "./OnpeValidacionModal";

/* ==================================================================== *
 *  Vista "Actas ONPE" — el espejo oficial por MESA.
 *
 *  Lista paginada de actas importadas de resultadoelectoral.onpe.gob.pe
 *  (zona onpe_*, solo lectura) con ficha del acta igual que una acta del
 *  sistema: pie (electores/votantes/blancos/nulos/impugnados), votos por
 *  organización en orden de cédula, imagen escaneada si la ONPE ya la
 *  publicó, y el botón **Validar ONPE** (compara con nuestra acta; registro
 *  append-only en onpe_validaciones).
 * ==================================================================== */

const NIVELES: Array<{ value: NivelOnpe; etiqueta: string }> = [
  { value: "regional", etiqueta: "Gobernador regional" },
  { value: "consejero", etiqueta: "Consejero regional" },
  { value: "provincial", etiqueta: "Alcalde provincial" },
  { value: "distrital", etiqueta: "Alcalde distrital" },
];

const ESTADOS: Array<{ value: string; etiqueta: string; color: string }> = [
  { value: "CONTABILIZADA", etiqueta: "Contabilizada", color: "#15803d" },
  { value: "OBSERVADA", etiqueta: "Observada", color: "#b45309" },
  { value: "ANULADA", etiqueta: "Anulada", color: "#b91c1c" },
  { value: "ENVIADA_A_JEE", etiqueta: "Enviada a JEE", color: "#9a3412" },
];

const VALIDACIONES: Array<{ value: string; etiqueta: string }> = [
  { value: "COINCIDE", etiqueta: "Coincide" },
  { value: "DIFIERE", etiqueta: "Difiere" },
  { value: "ONPE_OBSERVADA", etiqueta: "ONPE observada" },
  { value: "ONPE_NO_DISPONIBLE", etiqueta: "Sin datos ONPE" },
  { value: "LOCAL_INCOMPLETA", etiqueta: "Local incompleta" },
  { value: "SIN_VALIDAR", etiqueta: "Sin validar" },
];

const RESULTADO_BADGE: Record<string, { etiqueta: string; color: string }> = {
  COINCIDE: { etiqueta: "Coincide", color: "#15803d" },
  DIFIERE: { etiqueta: "Difiere", color: "#b91c1c" },
  ONPE_NO_DISPONIBLE: { etiqueta: "Sin datos ONPE", color: "#475569" },
  ONPE_OBSERVADA: { etiqueta: "ONPE observada", color: "#b45309" },
  LOCAL_INCOMPLETA: { etiqueta: "Local incompleta", color: "#b45309" },
};

const fmt = (v: number | null | undefined) =>
  v == null ? "—" : v.toLocaleString("es-PE");

function estadoBadge(estado: string) {
  const e = ESTADOS.find((x) => x.value === estado);
  return <Insignia color={e?.color ?? "#475569"}>{e?.etiqueta ?? estado}</Insignia>;
}

function validacionBadge(resultado: string | null) {
  if (!resultado) return <span className="text-[11px] text-slate-400">sin validar</span>;
  const v = RESULTADO_BADGE[resultado];
  return <Insignia color={v?.color ?? "#475569"}>{v?.etiqueta ?? resultado}</Insignia>;
}

/* ------------------------------------------------------------------ *
 *  Modal ficha: el acta ONPE con las características de una acta local.
 * ------------------------------------------------------------------ */
function ActaOnpeDetalleModal({ item, onClose, onValidar }: {
  item: OnpeActaItem;
  onClose: () => void;
  onValidar: (nivel: NivelOnpe) => void;
}) {
  const [nivel, setNivel] = useState<NivelOnpe>(item.nivel as NivelOnpe);
  const [detalle, setDetalle] = useState<OnpeActaDetalle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    let vivo = true;
    setCargando(true);
    setError(null);
    api.onpeActaDetalle(item.numero_mesa, nivel)
      .then((d) => { if (vivo) setDetalle(d); })
      .catch((e: Error) => { if (vivo) { setDetalle(null); setError(e.message); } })
      .finally(() => { if (vivo) setCargando(false); });
    return () => { vivo = false; };
  }, [item.numero_mesa, nivel]);

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40 p-4">
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 p-4">
          <div>
            <h3 className="text-sm font-black uppercase tracking-wider text-[#E02020]">
              Acta ONPE — mesa {item.numero_mesa}
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Espejo oficial de solo lectura. {detalle?.fuente ?? ""}
            </p>
          </div>
          <button onClick={onClose} title="Cerrar"
            className="rounded-lg bg-slate-100 px-2.5 py-1.5 text-xs font-bold text-slate-600 hover:bg-slate-200">
            ✕
          </button>
        </div>

        {/* Selector de nivel (actas de la misma mesa) */}
        <div className="flex flex-wrap gap-1.5 border-b border-slate-100 px-4 py-3">
          {NIVELES.map((n) => (
            <button key={n.value}
              onClick={() => setNivel(n.value)}
              className={`rounded-lg px-3 py-1.5 text-[11px] font-black ${
                nivel === n.value ? "bg-[#E02020] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}>
              {n.etiqueta}
            </button>
          ))}
        </div>

        <div className="flex-1 space-y-3 overflow-auto p-4">
          {cargando ? (
            <Cargando texto="Cargando acta oficial…" />
          ) : error ? (
            <Alerta tono="error">{error}</Alerta>
          ) : detalle ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                {estadoBadge(detalle.estado_onpe)}
                {!detalle.en_padron && (
                  <Insignia color="#9a3412">sin mesa en el padrón local</Insignia>
                )}
                {detalle.imagen_url && (
                  <a href={detalle.imagen_url} target="_blank" rel="noopener noreferrer"
                    className="text-xs font-bold text-blue-700 underline">
                    Ver acta escaneada ↗
                  </a>
                )}
              </div>

              <div className="rounded-xl border border-slate-200">
                <table className="w-full text-sm">
                  <tbody>
                    {([
                      ["Local de votación", detalle.local ?? "—"],
                      ["Distrito", detalle.distrito ? `${detalle.distrito}${detalle.provincia ? ` · ${detalle.provincia}` : ""}` : (detalle.ubigeo ?? "—")],
                      ["Electores hábiles", fmt(detalle.electores_habiles)],
                      ["Votantes (emitidos)", fmt(detalle.total_votantes)],
                      ["Votos válidos", fmt(detalle.votos_validos)],
                      ["Blancos / Nulos / Impugnados",
                        `${fmt(detalle.blancos)} / ${fmt(detalle.nulos)} / ${fmt(detalle.impugnados)}`],
                      ["Participación", detalle.participacion != null ? `${detalle.participacion}%` : "—"],
                    ] as Array<[string, string]>).map(([k, v]) => (
                      <tr key={k} className="border-t border-slate-100 first:border-0">
                        <td className="px-3 py-1.5 text-xs font-bold text-slate-500">{k}</td>
                        <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-800">{v}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {detalle.votos.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-slate-50 text-left text-[10px] uppercase tracking-wider text-slate-500">
                        <th className="px-3 py-2">Organización política</th>
                        <th className="px-3 py-2">Candidato (cruce local)</th>
                        <th className="px-3 py-2 text-right">Votos ONPE</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...detalle.votos].sort((a, b) => b.votos - a.votos).map((v) => (
                        <tr key={v.organizacion} className="border-t border-slate-100">
                          <td className="px-3 py-1.5 text-xs font-bold text-slate-700">
                            {v.organizacion}
                            {v.candidato_id == null && (
                              <span className="ml-1.5 rounded-full bg-slate-100 px-1.5 py-0.5 text-[9px] font-black text-slate-500">
                                sin cruce
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-1.5 text-xs text-slate-600">
                            {v.candidato_nombre ?? "—"}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-800">
                            {fmt(v.votos)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {detalle.validaciones.length > 0 && (
                <div>
                  <p className="mb-1 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                    Validaciones registradas
                  </p>
                  <ul className="space-y-1">
                    {detalle.validaciones.map((v) => (
                      <li key={v.id} className="flex items-center gap-2 text-xs text-slate-600">
                        {validacionBadge(v.resultado)}
                        <span>{v.usuario_email ?? "—"}</span>
                        <span className="text-slate-400">
                          {v.created_at ? new Date(v.created_at).toLocaleString("es-PE") : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : null}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-slate-200 p-3">
          <p className="text-[11px] text-slate-400">
            Validar compara con nuestra acta digitada; nunca la modifica.
          </p>
          <div className="flex gap-2">
            <Boton variante="suave" onClick={onClose}>Cerrar</Boton>
            <Boton onClick={() => onValidar(nivel)} deshabilitado={cargando || !!error}>
              Validar ONPE
            </Boton>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 *  Vista principal
 * ------------------------------------------------------------------ */
export default function ActasOnpeOficial() {
  const [provincias, setProvincias] = useState<ProvinciaOpt[]>([]);
  const [distritos, setDistritos] = useState<DistritoOpt[]>([]);
  const [provincia, setProvincia] = useState("");
  const [distrito, setDistrito] = useState("");
  const [nivel, setNivel] = useState<NivelOnpe | "">("");
  const [estado, setEstado] = useState("");
  const [validacion, setValidacion] = useState("");
  const [mesa, setMesa] = useState("");
  const [mesaDeb, setMesaDeb] = useState("");
  const [soloImagen, setSoloImagen] = useState(false);
  const [pagina, setPagina] = useState(1);
  const pageSize = 30;

  const [lista, setLista] = useState<OnpeActaLista | null>(null);
  const [estadoZona, setEstadoZona] = useState<OnpeEstado | null>(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [detalleItem, setDetalleItem] = useState<OnpeActaItem | null>(null);
  const [validarMesa, setValidarMesa] = useState<{ mesa: string; nivel: NivelOnpe } | null>(null);

  /* Catálogos del filtro territorial */
  useEffect(() => {
    api.provincias().then(setProvincias).catch(() => setProvincias([]));
  }, []);
  useEffect(() => {
    setDistrito("");
    if (!provincia) { setDistritos([]); return; }
    api.distritos(provincia).then(setDistritos).catch(() => setDistritos([]));
  }, [provincia]);

  /* Debounce de la búsqueda por mesa. */
  useEffect(() => {
    const t = setTimeout(() => { setMesaDeb(mesa.trim()); setPagina(1); }, 350);
    return () => clearTimeout(t);
  }, [mesa]);

  const ubigeoFiltro = useMemo(() => {
    if (distrito) return distrito;                       // ubigeo completo del distrito
    if (!provincia) return "";
    // provincia seleccionada: prefijo INEI '0407' derivado de sus distritos
    if (distritos.length > 0) return distritos[0].ubigeo.slice(0, 4);
    return "";
  }, [provincia, distrito, distritos]);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [l, e] = await Promise.all([
        api.onpeActas({
          mesa: mesaDeb || undefined,
          ubigeo: ubigeoFiltro || undefined,
          nivel: nivel || undefined,
          estado: estado || undefined,
          con_imagen: soloImagen || undefined,
          validacion: validacion || undefined,
          pagina,
          page_size: pageSize,
        }),
        api.onpeEstado().catch(() => null),
      ]);
      setLista(l);
      if (e) setEstadoZona(e);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCargando(false);
    }
  }, [mesaDeb, ubigeoFiltro, nivel, estado, soloImagen, validacion, pagina]);

  useEffect(() => { void cargar(); }, [cargar]);

  const paginas = lista ? Math.max(1, Math.ceil(lista.total / pageSize)) : 1;

  return (
    <div className="space-y-4">
      <div className="rounded-xl border-4 border-dashed border-[#E02020] bg-[#FFF7F7] p-4">
        <p className="font-bold text-[#B01818]">Actas ONPE — espejo oficial, solo lectura</p>
        <p className="text-sm text-[#7A1414]">
          Cada fila es un acta publicada por la ONPE (zona <code>onpe_*</code>, no toca nuestra
          digitación). «Validar ONPE» compara con nuestra acta y deja el resultado en el
          historial append-only. La imagen escaneada aparece cuando la ONPE la publica.
        </p>
      </div>

      {/* KPIs de la zona */}
      {estadoZona && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {estadoZona.por_nivel.map((n) => (
            <div key={n.nivel} className="rounded-xl bg-white p-3 shadow-sm ring-1 ring-slate-100">
              <p className="text-[11px] uppercase tracking-wide text-slate-500">{n.nivel}</p>
              <p className="text-lg font-bold">{fmt(n.actas_onpe)}</p>
              <p className="text-[11px] text-slate-500">
                {n.con_validacion} validadas · {n.pct_coincidencia}% coinciden
              </p>
            </div>
          ))}
        </div>
      )}

      {/* Filtros */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <input
          value={mesa}
          onChange={(e) => setMesa(e.target.value)}
          placeholder="N° mesa (contiene)…"
          className={CLASE_INPUT}
        />
        <select value={provincia} onChange={(e) => { setProvincia(e.target.value); setPagina(1); }}
          className={CLASE_INPUT}>
          <option value="">Provincia (todas)</option>
          {provincias.map((p) => (
            <option key={p.provincia} value={p.provincia}>{p.nombre}</option>
          ))}
        </select>
        <select value={distrito} onChange={(e) => { setDistrito(e.target.value); setPagina(1); }}
          className={CLASE_INPUT} disabled={!provincia}>
          <option value="">Distrito (todos)</option>
          {distritos.map((d) => (
            <option key={d.ubigeo} value={d.ubigeo}>{d.distrito}</option>
          ))}
        </select>
        <select value={nivel} onChange={(e) => { setNivel(e.target.value as NivelOnpe | ""); setPagina(1); }}
          className={CLASE_INPUT}>
          <option value="">Nivel (todos)</option>
          {NIVELES.map((n) => <option key={n.value} value={n.value}>{n.etiqueta}</option>)}
        </select>
        <select value={estado} onChange={(e) => { setEstado(e.target.value); setPagina(1); }}
          className={CLASE_INPUT}>
          <option value="">Estado ONPE (todos)</option>
          {ESTADOS.map((x) => <option key={x.value} value={x.value}>{x.etiqueta}</option>)}
        </select>
        <select value={validacion} onChange={(e) => { setValidacion(e.target.value); setPagina(1); }}
          className={CLASE_INPUT}>
          <option value="">Validación (todas)</option>
          {VALIDACIONES.map((x) => <option key={x.value} value={x.value}>{x.etiqueta}</option>)}
        </select>
      </div>

      <label className="flex w-fit items-center gap-2 text-xs font-semibold text-slate-600">
        <input type="checkbox" checked={soloImagen}
          onChange={(e) => { setSoloImagen(e.target.checked); setPagina(1); }} />
        Solo con acta escaneada
      </label>

      {/* Lista */}
      {error && <Alerta tono="error">{error}</Alerta>}
      {cargando ? (
        <Cargando texto="Cargando actas ONPE…" />
      ) : !lista || lista.items.length === 0 ? (
        <Vacio titulo="Sin actas ONPE"
          bajada="Ninguna acta del espejo oficial coincide con los filtros." />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-slate-50 text-left text-[10px] uppercase tracking-wider text-slate-500">
                <th className="px-3 py-2">Mesa</th>
                <th className="px-3 py-2">Nivel</th>
                <th className="px-3 py-2">Distrito / Local</th>
                <th className="px-3 py-2">Estado ONPE</th>
                <th className="px-3 py-2 text-right">Votantes</th>
                <th className="px-3 py-2 text-right">B / N / I</th>
                <th className="px-3 py-2 text-center">Acta</th>
                <th className="px-3 py-2">Validación</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {lista.items.map((a) => (
                <tr key={`${a.numero_mesa}-${a.nivel}`} className="border-t border-slate-100">
                  <td className="px-3 py-1.5 font-mono text-xs font-bold text-slate-800">
                    {a.numero_mesa}
                  </td>
                  <td className="px-3 py-1.5 text-xs text-slate-600">
                    {NIVELES.find((n) => n.value === a.nivel)?.etiqueta ?? a.nivel}
                  </td>
                  <td className="max-w-[220px] px-3 py-1.5 text-xs text-slate-600">
                    <div className="truncate font-semibold">{a.distrito ?? a.ubigeo ?? "—"}</div>
                    <div className="truncate text-[10px] text-slate-400">{a.local ?? ""}</div>
                  </td>
                  <td className="px-3 py-1.5">{estadoBadge(a.estado_onpe)}</td>
                  <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums">
                    {fmt(a.total_votantes)}
                  </td>
                  <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-600">
                    {fmt(a.blancos)} / {fmt(a.nulos)} / {fmt(a.impugnados)}
                  </td>
                  <td className="px-3 py-1.5 text-center">
                    {a.tiene_imagen ? (
                      <span title="Acta escaneada publicada">🖼️</span>
                    ) : (
                      <span className="text-slate-300" title="La ONPE aún no publica el escaneo">—</span>
                    )}
                  </td>
                  <td className="px-3 py-1.5">{validacionBadge(a.validacion)}</td>
                  <td className="px-3 py-1.5 text-right">
                    <button
                      onClick={() => setDetalleItem(a)}
                      className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-bold text-slate-700 hover:bg-slate-200">
                      Ver acta
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Paginación */}
      {lista && lista.total > pageSize && (
        <div className="flex items-center justify-between text-xs text-slate-600">
          <span>
            {fmt(lista.total)} actas · página {lista.pagina} de {paginas}
          </span>
          <div className="flex gap-2">
            <Boton variante="suave" deshabilitado={pagina <= 1}
              onClick={() => setPagina((p) => Math.max(1, p - 1))}>
              ← Anterior
            </Boton>
            <Boton variante="suave" deshabilitado={pagina >= paginas}
              onClick={() => setPagina((p) => Math.min(paginas, p + 1))}>
              Siguiente →
            </Boton>
          </div>
        </div>
      )}

      {/* Ficha del acta ONPE */}
      {detalleItem && !validarMesa && (
        <ActaOnpeDetalleModal
          item={detalleItem}
          onClose={() => setDetalleItem(null)}
          onValidar={(nivelSel) => {
            setValidarMesa({ mesa: detalleItem.numero_mesa, nivel: nivelSel });
          }}
        />
      )}

      {/* Validación contra nuestra acta (append-only) */}
      {validarMesa && (
        <OnpeValidacionModal
          numeroMesa={validarMesa.mesa}
          nivelInicial={validarMesa.nivel}
          onClose={() => setValidarMesa(null)}
          onValidado={() => { void cargar(); }}
        />
      )}
    </div>
  );
}
