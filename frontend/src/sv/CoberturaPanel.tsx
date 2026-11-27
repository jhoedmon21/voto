/* Cobertura de actas por LOCAL DE VOTACIÓN (segunda vuelta).
 *
 * La sala dice cómo va el cómputo; esta pestaña dice **dónde falta trabajar**:
 * qué locales están en cero, cuáles ya cerraron y cuántas mesas quedan. Es la
 * vista que usa el coordinador de campo para mandar refuerzo de digitadores,
 * el equivalente a la cobertura de personeros de la primera vuelta pero
 * aplicada a las 4.194 mesas del padrón. */
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, MapPinned, Search } from "lucide-react";
import { svApi } from "./api";
import type { SvCobertura } from "./types";
import EncabezadoPagina from "./EncabezadoPagina";

const fmt = (n: number) => n.toLocaleString("es-PE");

type Filtro = "todos" | "pendientes" | "cero" | "completos";

export default function CoberturaPanel() {
  const [datos, setDatos] = useState<SvCobertura[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [provincia, setProvincia] = useState("");
  const [q, setQ] = useState("");
  const [filtro, setFiltro] = useState<Filtro>("pendientes");
  const [visibles, setVisibles] = useState(60);

  useEffect(() => {
    let vivo = true;
    setCargando(true);
    svApi
      .cobertura()
      .then((d) => vivo && setDatos(d))
      .catch((e: Error) => vivo && setError(e.message))
      .finally(() => vivo && setCargando(false));
    return () => {
      vivo = false;
    };
  }, []);

  const provincias = useMemo(
    () => Array.from(new Set(datos.map((d) => d.provincia))).sort(),
    [datos]
  );

  const resumen = useMemo(() => {
    const total = datos.length;
    const completos = datos.filter((d) => d.pendientes === 0).length;
    const cero = datos.filter((d) => d.contabilizadas === 0).length;
    const pendientes = datos.reduce((s, d) => s + d.pendientes, 0);
    return { total, completos, cero, pendientes };
  }, [datos]);

  const filas = useMemo(() => {
    const texto = q.trim().toLowerCase();
    return datos
      .filter((d) => (provincia ? d.provincia === provincia : true))
      .filter((d) => {
        if (filtro === "pendientes") return d.pendientes > 0;
        if (filtro === "cero") return d.contabilizadas === 0;
        if (filtro === "completos") return d.pendientes === 0;
        return true;
      })
      .filter((d) =>
        texto
          ? `${d.nombre} ${d.distrito} ${d.sector ?? ""}`.toLowerCase().includes(texto)
          : true
      )
      .sort((a, b) => b.pendientes - a.pendientes || a.nombre.localeCompare(b.nombre));
  }, [datos, provincia, q, filtro]);

  if (cargando) {
    return (
      <div className="rounded-2xl bg-white border border-[#E4E4E8] p-10 text-center text-[12px] text-[#6E6E73]">
        Cargando cobertura de los 491 locales…
      </div>
    );
  }
  if (error) {
    return (
      <div className="rounded-[14px] bg-[#FFF3F1] px-5 py-4 text-[12.5px] font-medium text-[#8A1611]">
        No se pudo cargar la cobertura: {error}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <EncabezadoPagina
        kicker="Territorio · Locales"
        titulo="Cobertura de locales"
        descripcion="Qué locales ya tienen acta y cuántas mesas faltan por contar, provincia por provincia."
      />
      {/* Resumen */}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi
          icono={<MapPinned size={13} />}
          etiqueta="Locales de votación"
          valor={fmt(resumen.total)}
          detalle={`${provincias.length} provincias · padrón de 4,194 mesas`}
        />
        <Kpi
          icono={<CheckCircle2 size={13} />}
          etiqueta="Locales completos"
          valor={fmt(resumen.completos)}
          detalle={`${((100 * resumen.completos) / (resumen.total || 1)).toFixed(1)} % del total`}
          tono="ok"
        />
        <Kpi
          icono={<AlertTriangle size={13} />}
          etiqueta="Locales en cero"
          valor={fmt(resumen.cero)}
          detalle="Sin ninguna acta contabilizada"
          tono="mal"
        />
        <Kpi
          icono={<MapPinned size={13} />}
          etiqueta="Mesas pendientes"
          valor={fmt(resumen.pendientes)}
          detalle="Priorizá los locales de la lista"
        />
      </div>

      {/* Filtros y bandeja */}
      <div className="rounded-2xl bg-white border border-[#E4E4E8]">
        <div className="flex flex-wrap items-end gap-3 border-b border-[#E8E8ED] px-6 py-5">
          <label className="block">
            <span className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]">
              Provincia
            </span>
            <select
              value={provincia}
              onChange={(e) => {
                setProvincia(e.target.value);
                setVisibles(60);
              }}
              className="h-10 rounded-lg border border-[#D6D6D6] bg-white px-3 text-[12px] font-medium text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
            >
              <option value="">Todas</option>
              {provincias.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]">
              Buscar local
            </span>
            <div className="relative">
              <Search
                size={14}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#707070]"
              />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="IE, colegio, sector…"
                className="h-10 w-56 rounded-lg border border-[#D6D6D6] bg-white py-2 pl-8 pr-3 text-[12px] font-medium text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
              />
            </div>
          </label>
          <div className="flex h-10 items-center gap-0.5 rounded-lg border border-[#D6D6D6] p-0.5">
            {(
              [
                ["pendientes", "Con pendientes"],
                ["cero", "En cero"],
                ["completos", "Completos"],
                ["todos", "Todos"],
              ] as Array<[Filtro, string]>
            ).map(([id, texto]) => (
              <button
                key={id}
                onClick={() => {
                  setFiltro(id);
                  setVisibles(60);
                }}
                className={`h-8 rounded-md px-2.5 text-[11px] font-medium transition ${
                  filtro === id
                    ? "bg-[#1D1D1F] text-white"
                    : "text-[#48484A] hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
                }`}
              >
                {texto}
              </button>
            ))}
          </div>
          <p className="ml-auto pb-2.5 text-[11px] text-[#707070]">
            {fmt(filas.length)} locales en la lista
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead>
              <tr className="border-b border-[#D6D6D6] bg-[#F5F5F7] text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
                <th className="px-4 py-2 font-medium">Local de votación</th>
                <th className="px-3 py-2 font-medium">Distrito</th>
                <th className="px-3 py-2 text-right font-medium">Mesas</th>
                <th className="px-3 py-2 text-right font-medium">Contab.</th>
                <th className="px-3 py-2 text-right font-medium">Pend.</th>
                <th className="px-4 py-2 font-medium">Avance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E8E8ED]">
              {filas.slice(0, visibles).map((d) => (
                <tr key={d.local_id} className="transition hover:bg-[#FAFAFC]">
                  <td className="max-w-[280px] px-4 py-2.5">
                    <p className="truncate text-[12px] font-medium text-[#424245]" title={d.nombre}>
                      {d.nombre}
                    </p>
                    <p className="truncate text-[11px] text-[#707070]">
                      {d.provincia}
                      {d.sector ? ` · ${d.sector}` : ""}
                    </p>
                  </td>
                  <td className="px-3 py-2.5 text-[12px] text-[#48484A]">{d.distrito}</td>
                  <td className="px-3 py-2.5 text-right font-mono text-[11px] tabular-nums text-[#6E6E73]">
                    {d.mesas}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[11px] font-medium tabular-nums text-[#1D1D1F]">
                    {d.contabilizadas}
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <span
                      className={`inline-flex min-w-7 justify-center rounded-md px-1.5 py-0.5 font-mono text-[10px] font-medium tabular-nums ring-1 ring-inset ${
                        d.pendientes === 0
                          ? "bg-[#F1F8F4] text-[#0E7A4A] ring-[#CFE0D6]"
                          : d.contabilizadas === 0
                            ? "bg-[#FDF3F2] text-[#A82B24] ring-[#F2D3D0]"
                            : "bg-[#FFF8E9] text-[#8A5410] ring-[#EFE0C4]"
                      }`}
                    >
                      {d.pendientes}
                    </span>
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <div className="h-1 w-24 overflow-hidden rounded-full bg-[#F0F0F2]">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(d.avance, 100)}%`,
                            background:
                              d.avance >= 100
                                ? "#059669"
                                : d.avance > 0
                                  ? "#1D1D1F"
                                  : "#C7C7CC",
                          }}
                        />
                      </div>
                      <span className="w-10 text-right font-mono text-[10px] tabular-nums text-[#6E6E73]">
                        {d.avance.toFixed(0)} %
                      </span>
                    </div>
                  </td>
                </tr>
              ))}
              {filas.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-[12px] text-[#707070]">
                    No hay locales con ese filtro.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {visibles < filas.length && (
          <div className="border-t border-[#D6D6D6] p-3 text-center">
            <button
              onClick={() => setVisibles((v) => v + 80)}
              className="h-8 rounded-md border border-[#D6D6D6] px-3 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
            >
              Mostrar más ({fmt(filas.length - visibles)} restantes)
            </button>
          </div>
        )}
      </div>

      <p className="px-1 text-[10px] leading-relaxed text-[#707070]">
        Un local «en cero» no tiene ninguna acta contabilizada: es el primero al que
        hay que mandar digitador. Los pendientes incluyen actas observadas y enviadas
        al JEE, que cuentan para el avance pero no para el resultado.
      </p>
    </div>
  );
}

function Kpi({
  icono,
  etiqueta,
  valor,
  detalle,
  tono = "neutro",
}: {
  icono: React.ReactNode;
  etiqueta: string;
  valor: string;
  detalle: string;
  tono?: "neutro" | "ok" | "mal";
}) {
  const color =
    tono === "ok" ? "text-[#0E7A4A]" : tono === "mal" ? "text-[#C21C16]" : "text-[#1D1D1F]";
  return (
    <div className="rounded-2xl border border-[#E4E4E8] bg-white p-4">
      <div className="flex items-center gap-1.5 text-[#86868B]">
        {icono}
        <p className="text-[10.5px] font-semibold uppercase tracking-[0.08em]">{etiqueta}</p>
      </div>
      <p className={`mt-3 text-[28px] font-semibold leading-none tracking-[-0.035em] tabular-nums ${color}`}>
        {valor}
      </p>
      <p className="mt-2 text-[11.5px] text-[#707070]">{detalle}</p>
    </div>
  );
}
