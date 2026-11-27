import { useCallback, useEffect, useState } from "react";
import { Alerta, Boton, Cargando, Insignia } from "./ui";
import { api } from "../api";
import type { NivelOnpe, OnpeComparacion, ResultadoOnpe } from "../types";

/* ==================================================================== *
 *  Modal "Validar acta ONPE" — compara nuestra acta con la oficial.
 *
 *  Solo lectura de nuestra acta (la validación NUNCA la modifica; las
 *  correcciones van por el flujo normal con su auditoría). Cada POST queda
 *  en onpe_validaciones (append-only). Tabla lado a lado por candidato y
 *  por pie; diferencias en rojo; badge del resultado; enlace a la imagen.
 * ==================================================================== */

const NIVELES: Array<{ value: NivelOnpe; etiqueta: string }> = [
  { value: "distrital", etiqueta: "Alcalde distrital" },
  { value: "provincial", etiqueta: "Alcalde provincial" },
  { value: "regional", etiqueta: "Gobernador regional" },
  { value: "consejero", etiqueta: "Consejero regional" },
];

const ETIQUETA_PIE: Record<string, string> = {
  total_votantes: "Votantes (cabecera)",
  blancos: "Blancos",
  nulos: "Nulos",
  impugnados: "Impugnados",
  electores_habiles: "Electores hábiles (solo reporte)",
};

const RESULTADO_UI: Record<ResultadoOnpe, { etiqueta: string; color: string }> = {
  COINCIDE: { etiqueta: "Coincide con la ONPE", color: "#15803d" },
  DIFIERE: { etiqueta: "Difiere de la ONPE", color: "#b91c1c" },
  ONPE_NO_DISPONIBLE: { etiqueta: "Sin datos ONPE", color: "#475569" },
  ONPE_OBSERVADA: { etiqueta: "Acta ONPE observada", color: "#92400e" },
  LOCAL_INCOMPLETA: { etiqueta: "Acta local incompleta", color: "#92400e" },
};

function valor(n: number | null): string {
  return n == null ? "—" : n.toLocaleString("es-PE");
}

function difClase(d: number | null): string {
  if (d == null) return "text-slate-400";
  return d === 0 ? "text-emerald-700" : "font-black text-red-600";
}

export default function OnpeValidacionModal({ numeroMesa, nivelInicial, onClose, onValidado }: {
  numeroMesa: string;
  /** Nivel preseleccionado (p. ej. al abrirse desde la ficha del acta ONPE). */
  nivelInicial?: NivelOnpe;
  onClose: () => void;
  /** Aviso al padre tras registrar una validación (para refrescar indicadores). */
  onValidado?: () => void;
}) {
  const [nivel, setNivel] = useState<NivelOnpe>(nivelInicial ?? "distrital");
  const [comp, setComp] = useState<OnpeComparacion | null>(null);
  const [cargando, setCargando] = useState(true);
  const [validando, setValidando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      setComp(await api.onpeComparar(numeroMesa, nivel));
    } catch (e) {
      setComp(null);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCargando(false);
    }
  }, [numeroMesa, nivel]);

  useEffect(() => { void cargar(); }, [cargar]);

  const validar = async () => {
    setValidando(true);
    setError(null);
    setMensaje(null);
    try {
      const r = await api.onpeValidar(numeroMesa, nivel,
        "validación contra resultados oficiales ONPE desde el panel");
      setComp(r);
      setMensaje("Validación registrada en el historial (append-only).");
      onValidado?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setValidando(false);
    }
  };

  const ui = comp ? RESULTADO_UI[comp.resultado] : null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 p-4">
          <div>
            <h3 className="text-sm font-black uppercase tracking-wider text-[#E02020]">
              Validar acta ONPE — mesa {numeroMesa}
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Compara nuestra acta con la del acta publicada por la ONPE. Solo lectura: no modifica el acta.
            </p>
          </div>
          <button onClick={onClose} title="Cerrar"
            className="rounded-lg bg-slate-100 px-2.5 py-1.5 text-xs font-bold text-slate-600 hover:bg-slate-200">
            ✕
          </button>
        </div>

        {/* Selector de nivel */}
        <div className="flex flex-wrap gap-1.5 border-b border-slate-100 px-4 py-3">
          {NIVELES.map((n) => (
            <button key={n.value}
              onClick={() => setNivel(n.value)}
              className={`rounded-lg px-3 py-1.5 text-[11px] font-black ${
                nivel === n.value ? "bg-[#E02020] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {n.etiqueta}
            </button>
          ))}
        </div>

        <div className="flex-1 space-y-3 overflow-auto p-4">
          {cargando ? (
            <Cargando texto="Comparando con la ONPE…" />
          ) : error ? (
            <Alerta tono="error">{error}</Alerta>
          ) : comp && ui ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Insignia color={ui.color}>{ui.etiqueta}</Insignia>
                {comp.imagen_onpe && (
                  <a href={comp.imagen_onpe} target="_blank" rel="noopener noreferrer"
                    className="text-xs font-bold text-blue-700 underline">
                    Ver imagen del acta ONPE ↗
                  </a>
                )}
              </div>

              {mensaje && <Alerta tono="exito">{mensaje}</Alerta>}

              {comp.votos.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-slate-50 text-left text-[10px] uppercase tracking-wider text-slate-500">
                        <th className="px-3 py-2">Candidato / Organización</th>
                        <th className="px-3 py-2 text-right">Nuestro</th>
                        <th className="px-3 py-2 text-right">ONPE</th>
                        <th className="px-3 py-2 text-right">Dif.</th>
                      </tr>
                    </thead>
                    <tbody>
                      {comp.votos.map((v) => (
                        <tr key={v.organizacion} className="border-t border-slate-100">
                          <td className="px-3 py-1.5 text-xs font-bold text-slate-700">
                            {v.organizacion}
                            {v.candidato_id == null && (
                              <span className="ml-1.5 rounded-full bg-slate-100 px-1.5 py-0.5 text-[9px] font-black text-slate-500">
                                sin cruce
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-700">
                            {valor(v.local)}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-700">
                            {valor(v.onpe)}
                          </td>
                          <td className={`px-3 py-1.5 text-right font-mono text-xs tabular-nums ${difClase(v.diferencia)}`}>
                            {v.diferencia == null ? "—" : v.diferencia > 0 ? `+${v.diferencia}` : String(v.diferencia)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {comp.pie.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-slate-50 text-left text-[10px] uppercase tracking-wider text-slate-500">
                        <th className="px-3 py-2">Pie del acta</th>
                        <th className="px-3 py-2 text-right">Nuestro</th>
                        <th className="px-3 py-2 text-right">ONPE</th>
                        <th className="px-3 py-2 text-right">Dif.</th>
                      </tr>
                    </thead>
                    <tbody>
                      {comp.pie.map((p) => (
                        <tr key={p.concepto} className="border-t border-slate-100">
                          <td className="px-3 py-1.5 text-xs font-bold text-slate-700">
                            {ETIQUETA_PIE[p.concepto] ?? p.concepto}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-700">
                            {valor(p.local)}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono text-xs tabular-nums text-slate-700">
                            {valor(p.onpe)}
                          </td>
                          <td className={`px-3 py-1.5 text-right font-mono text-xs tabular-nums ${difClase(p.diferencia)}`}>
                            {p.diferencia == null ? "—" : p.diferencia > 0 ? `+${p.diferencia}` : String(p.diferencia)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-slate-200 p-3">
          <p className="text-[11px] text-slate-400">
            Las correcciones se hacen con Editar (flujo normal, con auditoría propia).
          </p>
          <div className="flex gap-2">
            <Boton variante="suave" onClick={onClose}>Cerrar</Boton>
            <Boton onClick={() => void validar()} deshabilitado={validando || cargando || !!error}>
              {validando ? "Validando…" : "Validar y registrar"}
            </Boton>
          </div>
        </div>
      </div>
    </div>
  );
}
