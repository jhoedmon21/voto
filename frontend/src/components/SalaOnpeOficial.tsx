import { useEffect, useState } from "react";
import { api } from "../api";
import type { NivelOnpe } from "../types";

/* Vista de los RESULTADOS OFICIALES publicados por la ONPE.
 *
 * OJO, y es importante: esta pantalla NO son los resultados del sistema. Son
 * los que publico la ONPE, leidos de la zona espejo `onpe_*`. El conteo propio
 * (el de `records`/`acta_metadata`, que sale de la digitacion en campo) va en
 * la vista de Computo. Aqui no se escribe nada: es solo lectura.
 *
 * Se separa a proposito: si se mezclaran, el sistema estaria reportando como
 * propios unos numeros que no son suyos.
 */

type Sala = {
  nivel: NivelOnpe;
  actas: number;
  mesas: number;
  electorado: number;
  votos_emitidos: number;
  votos_validos: number;
  blancos: number;
  nulos: number;
  impugnados: number;
  participacion: number;
  candidatos: { organizacion: string; votos: number; porcentaje: number }[];
  por_distrito: {
    ubigeo: string;
    votos: number;
    porcentaje: number;
    organizacion: string | null;
  }[];
  fuente?: string;
  mensaje?: string;
  generado_at?: string;
};

const NIVELES: { id: NivelOnpe; nombre: string }[] = [
  { id: "regional", nombre: "Gobernador y Vicegobernador" },
  { id: "consejero", nombre: "Consejero Regional" },
  { id: "provincial", nombre: "Municipal Provincial" },
  { id: "distrital", nombre: "Municipal Distrital" },
];

const n = (v: number) => v.toLocaleString("es-PE");

export default function SalaOnpeOficial() {
  const [nivel, setNivel] = useState<NivelOnpe>("regional");
  const [sala, setSala] = useState<Sala | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    let vivo = true;
    setCargando(true);
    setError(null);
    api
      .onpeSala(nivel)
      .then((d: Sala) => {
        if (vivo) setSala(d);
      })
      .catch((e: Error) => {
        if (vivo) setError(e.message || "No se pudo cargar la información oficial");
      })
      .finally(() => {
        if (vivo) setCargando(false);
      });
    return () => {
      vivo = false;
    };
  }, [nivel]);

  if (error) {
    return (
      <div className="rounded-xl border border-red-300 bg-red-50 p-4 text-red-800">
        <p className="font-semibold">No se pudo consultar la zona oficial ONPE</p>
        <p className="text-sm">{error}</p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="rounded-xl border-4 border-dashed border-[#E02020] bg-[#FFF7F7] p-4">
        <p className="font-bold text-[#B01818]">
          Datos oficiales de la ONPE — espejo de solo lectura
        </p>
        <p className="text-sm text-[#7A1414]">
          Esto <strong>no</strong> son los resultados del sistema: son los que
          publicó la ONPE, cargados en la zona <code>onpe_*</code>. El conteo
          propio, que sale de la digitación en campo, está en la vista
          <strong> Computo</strong>. Aquí no se escribe nada.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {NIVELES.map((x) => (
          <button
            key={x.id}
            onClick={() => setNivel(x.id)}
            className={
              nivel === x.id
                ? "rounded-lg bg-[#E02020] px-4 py-2 text-sm font-semibold text-white"
                : "rounded-lg bg-white px-4 py-2 text-sm font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50"
            }
          >
            {x.nombre}
          </button>
        ))}
      </div>

      {cargando && <p className="text-sm text-slate-500">Consultando…</p>}

      {sala && !cargando && (
        <>
          {sala.mensaje ? (
            <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">
              {sala.mensaje}
            </p>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                <Kpi etiqueta="Actas" valor={n(sala.actas)} />
                <Kpi etiqueta="Mesas" valor={n(sala.mesas)} />
                <Kpi etiqueta="Electorado" valor={n(sala.electorado)} />
                <Kpi etiqueta="Votos emitidos" valor={n(sala.votos_emitidos)} />
                <Kpi etiqueta="Votos válidos" valor={n(sala.votos_validos)} />
                <Kpi etiqueta="Participación" valor={`${sala.participacion}%`} />
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                <section className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-100">
                  <h3 className="mb-3 font-semibold">Ranking oficial</h3>
                  <ul className="space-y-2">
                    {sala.candidatos.map((c, i) => (
                      <li key={c.organizacion} className="flex items-center gap-2">
                        <span className="w-6 shrink-0 text-right text-xs font-bold text-slate-400">
                          {i + 1}
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-baseline justify-between gap-2">
                            <span className="truncate text-sm">{c.organizacion}</span>
                            <span className="shrink-0 text-sm font-semibold">
                              {n(c.votos)}
                            </span>
                          </div>
                          <div className="h-1.5 w-full rounded bg-slate-100">
                            <div
                              className="h-1.5 rounded bg-[#E02020]"
                              style={{ width: `${Math.min(c.porcentaje, 100)}%` }}
                            />
                          </div>
                          <span className="text-[11px] text-slate-500">
                            {c.porcentaje.toFixed(2)}%
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>

                <section className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-100">
                  <h3 className="mb-3 font-semibold">Ganador por distrito</h3>
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b text-left text-xs uppercase text-slate-400">
                        <th className="py-1">Distrito</th>
                        <th className="py-1">Ganador</th>
                        <th className="py-1 text-right">Votos</th>
                      </tr>
                    </thead>
                    <tbody>
                      {sala.por_distrito.map((d) => (
                        <tr key={d.ubigeo} className="border-b last:border-0">
                          <td className="py-1 font-mono text-xs">{d.ubigeo}</td>
                          <td className="py-1">{d.organizacion ?? "—"}</td>
                          <td className="py-1 text-right font-semibold">
                            {n(d.votos)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="mt-3 text-xs text-slate-500">
                    Solo los distritos con actas ya descargadas de la ONPE.
                  </p>
                </section>
              </div>
            </>
          )}

          {sala.fuente && (
            <p className="text-xs text-slate-400">
              Fuente: {sala.fuente}
              {sala.generado_at ? ` · ${new Date(sala.generado_at).toLocaleString("es-PE")}` : ""}
            </p>
          )}
        </>
      )}
    </div>
  );
}

function Kpi({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="rounded-xl bg-white p-3 shadow-sm ring-1 ring-slate-100">
      <p className="text-[11px] uppercase tracking-wide text-slate-500">{etiqueta}</p>
      <p className="text-lg font-bold">{valor}</p>
    </div>
  );
}