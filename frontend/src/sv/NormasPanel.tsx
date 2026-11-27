/* Panel normativo: base legal del balotaje, reglas del acta y checklist de la
 * jornada. Es la referencia que usa el personal de la sala de cómputo. */
import { useEffect, useState } from "react";
import { CheckCircle2, FileText, Scale, Timer } from "lucide-react";
import { svApi } from "./api";
import EncabezadoPagina from "./EncabezadoPagina";
import type { SvNormas } from "./types";

const SEV: Record<string, string> = {
  BLOQUEANTE: "bg-[#FDF3F2] text-[#A82B24] ring-[#F2D3D0]",
  ADVERTENCIA: "bg-[#FFF8E9] text-[#8A5410] ring-[#EFE0C4]",
  INFO: "bg-[#F6F6F7] text-[#48484A] ring-[#E4E4E8]",
};

const TITULO = "flex items-center gap-1.5 text-[13px] font-semibold text-[#1D1D1F]";

export default function NormasPanel() {
  const [datos, setDatos] = useState<SvNormas | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    svApi.normas().then(setDatos).catch((e: Error) => setError(e.message));
  }, []);

  /* Como el resto de las pestañas: antetítulo, titular y bajada. Antes esta
   * pantalla empezaba directamente en las tarjetas y se leía como un anexo. */
  const cabecera = (
    <EncabezadoPagina
      kicker="Sistema · Normativa"
      titulo="Normas ONPE"
      descripcion="Base legal del balotaje, las reglas que decide el acta (S0–S8) y la checklist de la jornada."
    />
  );

  if (error) {
    return (
      <div className="space-y-5">
        {cabecera}
        <p className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-4 py-3 text-[12px] font-medium text-[#A82B24]">
          {error}
        </p>
      </div>
    );
  }
  if (!datos) {
    return (
      <div className="space-y-5">
        {cabecera}
        <p className="rounded-2xl border border-[#E4E4E8] bg-white p-6 text-[12px] text-[#6E6E73]">
          Cargando normas…
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {cabecera}
      <div className="grid items-start gap-4 lg:grid-cols-2">
      <section className="rounded-2xl bg-white border border-[#E4E4E8] p-5">
        <h3 className={TITULO}>
          <Scale size={14} className="text-[#6E6E73]" />
          Base legal del balotaje
        </h3>
        <ul className="mt-3 divide-y divide-[#E8E8ED]">
          {datos.base_legal.map((b) => (
            <li key={b.norma} className="py-2.5 first:pt-0 last:pb-0">
              <p className="text-[12px] font-semibold text-[#1D1D1F]">{b.norma}</p>
              <p className="mt-0.5 text-[11px] leading-relaxed text-[#48484A]">{b.aporte}</p>
            </li>
          ))}
        </ul>
        {datos.proceso?.norma_ref && (
          <p className="mt-3 rounded-lg bg-[#F5F5F7] px-3 py-2 text-[10.5px] leading-relaxed text-[#6E6E73]">
            {datos.proceso.norma_ref}
          </p>
        )}
      </section>

      <section className="rounded-2xl bg-white border border-[#E4E4E8] p-5">
        <h3 className={TITULO}>
          <FileText size={14} className="text-[#6E6E73]" />
          Reglas del acta (S0–S8)
        </h3>
        <p className="mt-1 text-[11px] leading-relaxed text-[#707070]">
          El acta se guarda tal como está en el papel; sólo se contabiliza si cumple las reglas
          bloqueantes.
        </p>
        <div className="mt-2 divide-y divide-[#E8E8ED]">
          {datos.reglas_acta.map((r) => (
            <div key={r.codigo} className="flex items-start gap-2 py-2">
              <span className="mt-0.5 w-7 shrink-0 font-mono text-[10px] font-medium text-[#707070]">
                {r.codigo}
              </span>
              <p className="flex-1 text-[11.5px] leading-snug text-[#424245]">{r.regla}</p>
              <span
                className={`shrink-0 rounded-md px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-[0.04em] ring-1 ring-inset ${
                  SEV[r.severidad] ?? SEV.INFO
                }`}
              >
                {r.severidad === "BLOQUEANTE"
                  ? "Bloqueante"
                  : r.severidad === "ADVERTENCIA"
                    ? "Advertencia"
                    : "Info"}
              </span>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-2xl bg-white border border-[#E4E4E8] p-5">
        <h3 className={TITULO}>
          <CheckCircle2 size={14} className="text-[#6E6E73]" />
          Checklist de la jornada
        </h3>
        <ol className="mt-3 space-y-2.5">
          {datos.checklist_jornada.map((paso, i) => (
            <li
              key={paso}
              className="flex gap-2.5 text-[11.5px] leading-relaxed text-[#424245]"
            >
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-[#D6D6D6] bg-[#F5F5F7] font-mono text-[9px] font-semibold text-[#48484A]">
                {i + 1}
              </span>
              {paso}
            </li>
          ))}
        </ol>
      </section>

      <section className="rounded-2xl bg-white border border-[#E4E4E8] p-5">
        <h3 className={TITULO}>
          <Timer size={14} className="text-[#6E6E73]" />
          Plazos y proclamación
        </h3>
        <ul className="mt-3 space-y-2.5">
          {datos.plazos.map((p) => (
            <li
              key={p}
              className="flex gap-2.5 text-[11.5px] leading-relaxed text-[#424245]"
            >
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-[#86868B]" />
              {p}
            </li>
          ))}
        </ul>
        <div className="mt-4 rounded-lg bg-[#F5F5F7] px-3 py-2.5">
          <p className="text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
            Mayoría simple
          </p>
          <p className="mt-1 text-[11px] leading-relaxed text-[#48484A]">
            El balotaje se define por mayoría simple de votos válidos. No existe tercera vuelta
            ni umbral adicional.
          </p>
        </div>
      </section>
      </div>
    </div>
  );
}
