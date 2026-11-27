/* Formulario de digitación de un acta de segunda vuelta.
 *
 * Reproduce el acta física: dos casillas (una por organización), blancos,
 * nulos, impugnados y el total de votantes. Mientras se digita se calcula el
 * cuadre en local (respuesta inmediata) y se consulta al validador del backend
 * (autoridad de la regla S1/S2) con un pequeño retardo. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Camera, Loader2, Trash2 } from "lucide-react";
import { SimboloPartido } from "./CandidatoMedia";
import type { SvActa, SvActaIn, SvCandidatoResultado, SvValidacion } from "./types";
import { svApi } from "./api";

interface Props {
  candidatos: SvCandidatoResultado[];
  numeroMesa: string;
  acta?: SvActa | null;
  onCerrar: () => void;
  onGuardado: (mensaje: string) => void;
}

const fmt = (n: number) => n.toLocaleString("es-PE");

const ESTADO_LABEL: Record<string, string> = {
  CONTABILIZADA: "Contabilizada",
  OBSERVADA: "Observada",
  ENVIADA_JEE: "Enviada al JEE",
  ANULADA: "Anulada",
  DIGITADA: "Digitada",
  PENDIENTE: "Por cargar",
};

/* El estado del acta decide qué se puede hacer en el formulario, así que se
 * anuncia como etiqueta con color y no como una frase más del subtítulo. */
const ESTADO_CHIP: Record<string, string> = {
  CONTABILIZADA: "bg-[#E7F4EC] text-[#0E7A4A]",
  OBSERVADA: "bg-[#FFF1DE] text-[#8A5410]",
  ENVIADA_JEE: "bg-[#FFF1DE] text-[#8A5410]",
  ANULADA: "bg-[#FDE8E7] text-[#A82B24]",
  DIGITADA: "bg-[#EDEDF0] text-[#48484A]",
  PENDIENTE: "bg-[#EDEDF0] text-[#48484A]",
};

export default function ActaForm({ candidatos, numeroMesa, acta, onCerrar, onGuardado }: Props) {
  /* El formulario copia el acta de papel: las filas van en orden de cédula
   * (casilla 1 arriba), no en el orden del ranking de votos. */
  const enCedula = useMemo(
    () => [...candidatos].sort((a, b) => a.orden_cedula - b.orden_cedula),
    [candidatos]
  );
  const [votos, setVotos] = useState<Record<number, string>>(() => {
    const base: Record<number, string> = {};
    for (const c of candidatos) {
      const v = acta?.votos.find((x) => x.candidato_id === c.candidato_id)?.votos;
      base[c.candidato_id] = v != null ? String(v) : "";
    }
    return base;
  });
  const [blancos, setBlancos] = useState(String(acta?.blancos ?? ""));
  const [nulos, setNulos] = useState(String(acta?.nulos ?? ""));
  const [impugnados, setImpugnados] = useState(String(acta?.impugnados ?? ""));
  const [total, setTotal] = useState(String(acta?.total_votantes ?? ""));
  /* Electores hábiles impresos en el acta. El padrón ONPE descargado no
   * publica el dato por mesa (trae 250 genéricos), así que NO se precarga:
   * se deja en blanco hasta que el acta física lo diga. Vacío = no declarado,
   * y el sistema no exige ese número para contabilizar. */
  const [habiles, setHabiles] = useState(
    acta?.electores_habiles ? String(acta.electores_habiles) : ""
  );
  const [imagen, setImagen] = useState(acta?.imagen_url ?? "");
  const [doble, setDoble] = useState(acta?.confirmada_doble ?? false);
  const [motivo, setMotivo] = useState("");
  const [validacion, setValidacion] = useState<SvValidacion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [subiendoFoto, setSubiendoFoto] = useState(false);
  const [fotoError, setFotoError] = useState<string | null>(null);
  const [ficha, setFicha] = useState<SvActa | null>(null);
  const [cargandoFicha, setCargandoFicha] = useState(!acta);
  const fotoInput = useRef<HTMLInputElement>(null);

  /* Cerrar con Escape: misma convención que el resto de modales. */
  useEffect(() => {
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCerrar();
    };
    window.addEventListener("keydown", cerrar);
    return () => window.removeEventListener("keydown", cerrar);
  }, [onCerrar]);

  /* Al abrir una mesa pendiente no hay acta que pasar como prop: la ficha
   * del padrón se lee aquí para mostrar local, distrito y electores hábiles
   * antes de digitar. */
  useEffect(() => {
    if (acta) {
      setFicha(null);
      setCargandoFicha(false);
      return;
    }
    let vivo = true;
    setCargandoFicha(true);
    svApi
      .acta(numeroMesa)
      .then((d) => {
        if (!vivo) return;
        setFicha(d);
        setError(null);
      })
      .catch((e: Error) => {
        if (vivo) setError(e.message);
      })
      .finally(() => {
        if (vivo) setCargandoFicha(false);
      });
    return () => {
      vivo = false;
    };
  }, [numeroMesa, acta]);

  const datos = acta ?? ficha;

  const num = (s: string) => {
    const n = Number.parseInt(s.replace(/\D/g, ""), 10);
    return Number.isFinite(n) ? n : 0;
  };

  const votosNum = useMemo(() => {
    const m: Record<string, number> = {};
    for (const c of candidatos) m[String(c.candidato_id)] = num(votos[c.candidato_id] ?? "");
    return m;
  }, [votos, candidatos]);

  const sumaVotos = Object.values(votosNum).reduce((a, b) => a + b, 0);
  const sumaTotal = sumaVotos + num(blancos) + num(nulos) + num(impugnados);
  const totalNum = num(total);
  const diferencia = totalNum - sumaTotal;
  const cuadra = totalNum > 0 && diferencia === 0;

  /* Sólo cuenta lo que declara el acta. No sabemos los electores hábiles de
   * cada mesa (el padrón descargado trae un 250 de relleno), así que la casilla
   * nace vacía y se queda vacía; usarla como tope inventaría un S2 ("imposible")
   * que el papel no dice. */
  const electores = num(habiles);
  const hayTotal = totalNum > 0;
  const excesoPadron = electores > 0 && totalNum > electores;
  const ausentes = electores > 0 ? Math.max(electores - totalNum, 0) : 0;
  const ausentismoPct = electores > 0 && !excesoPadron ? (100 * ausentes) / electores : 0;

  const payload: SvActaIn = {
    numero_mesa: numeroMesa,
    votos: votosNum,
    blancos: num(blancos),
    nulos: num(nulos),
    impugnados: num(impugnados),
    total_votantes: totalNum || null,
    electores_habiles: habiles.trim() === "" ? null : electores,
    imagen_url: imagen.trim() || null,
    confirmada_doble: doble,
    contabilizar: true,
    motivo: motivo.trim() || null,
  };

  // Validación del backend con retardo (la regla vive en un solo lugar).
  useEffect(() => {
    if (!numeroMesa) return;
    const id = setTimeout(() => {
      svApi.validar(payload)
        .then(setValidacion)
        .catch((e: Error) => setError(e.message));
    }, 700);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [numeroMesa, JSON.stringify(votosNum), blancos, nulos, impugnados, total, habiles, imagen, doble]);

  const usarSuma = () => setTotal(String(sumaTotal));

  const subirFoto = async (file: File | undefined) => {
    if (!file) return;
    setSubiendoFoto(true);
    setFotoError(null);
    try {
      const r = await svApi.subirFoto(numeroMesa, file);
      setImagen(r.imagen_url);
    } catch (e) {
      setFotoError((e as Error).message);
    } finally {
      setSubiendoFoto(false);
    }
  };

  const guardar = async () => {
    setGuardando(true);
    setError(null);
    try {
      const r = await svApi.registrar(payload);
      onGuardado(
        r.contabilizada
          ? `Acta ${numeroMesa} contabilizada.`
          : `Acta ${numeroMesa} guardada como ${r.acta.estado} (no suma al cómputo).`
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setGuardando(false);
    }
  };

  const bloqueantes = validacion?.hallazgos.filter((h) => h.severidad === "BLOQUEANTE") ?? [];
  const advertencias = validacion?.hallazgos.filter((h) => h.severidad === "ADVERTENCIA") ?? [];
  const infos = validacion?.hallazgos.filter((h) => h.severidad === "INFO") ?? [];

  /* Lo que se escribe y lo que se lee no comparten forma: los recuadros con
   * borde y fondo blanco son campos; los números sin caja (asistieron, no
   * asistieron, cuadre) los calcula el sistema. En una jornada a las 11 de la
   * noche, esa diferencia es la que evita teclear en el lugar equivocado. */
  const CAMPO_VOTO =
    "h-12 w-28 rounded-xl border-[1.5px] border-[#B9B9BF] bg-white px-3 text-right font-mono text-[20px] font-semibold tabular-nums text-[#1D1D1F] shadow-[inset_0_1px_2px_rgba(0,0,0,0.05)] transition placeholder:font-normal placeholder:text-[#C7C7CC] hover:border-[#8E8E93] focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/10";
  const CAMPO_CIFRA =
    "mt-1 h-11 w-full rounded-xl border-[1.5px] border-[#B9B9BF] bg-white px-3 text-right font-mono text-[18px] font-semibold tabular-nums text-[#1D1D1F] shadow-[inset_0_1px_2px_rgba(0,0,0,0.05)] transition placeholder:font-normal placeholder:text-[#C7C7CC] hover:border-[#8E8E93] focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/10";

  return (
    <div className="fixed inset-0 z-[2000] flex items-end justify-center bg-[#1D1D1F]/40 p-0 backdrop-blur-sm sm:items-center sm:p-4">
      <div className="max-h-[94vh] w-full max-w-3xl overflow-y-auto overscroll-contain rounded-t-2xl bg-white shadow-2xl sm:max-h-[90vh] sm:rounded-2xl">
        <div className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-[#D6D6D6] bg-white/95 px-5 py-3.5 backdrop-blur-md">
          <div className="min-w-0">
            <p className="text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
              Acta de sufragio · Segunda vuelta · Arequipa 2026
            </p>
            <h3 className="mt-0.5 flex flex-wrap items-baseline gap-x-2 text-[17px] font-semibold tracking-[-0.01em] text-[#1D1D1F]">
              <span className="font-mono tabular-nums">Mesa {numeroMesa}</span>
              {datos?.local ? (
                <span className="min-w-0 truncate text-[12px] font-normal text-[#6E6E73]">
                  {datos.local}
                </span>
              ) : null}
            </h3>
            {datos ? (
              <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-[#6E6E73]">
                <span>
                  {datos.distrito} · {datos.provincia}
                </span>
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold ${
                    ESTADO_CHIP[datos.estado] ?? "bg-[#EDEDF0] text-[#48484A]"
                  }`}
                >
                  {ESTADO_LABEL[datos.estado] ?? datos.estado}
                </span>
              </p>
            ) : (
              <p className={`text-[11px] font-medium ${cargandoFicha ? "text-[#8A5410]" : "text-[#A82B24]"}`}>
                {cargandoFicha ? "Cargando ficha del padrón…" : "No se pudo leer la ficha del padrón."}
              </p>
            )}
          </div>
          <button
            onClick={onCerrar}
            className="rounded-md px-2 py-1 text-[18px] leading-none text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
            aria-label="Cerrar"
          >
            ×
          </button>
        </div>

        <div className="space-y-4 px-5 py-4">
          {/* El padrón va primero: es el número contra el que se validan
              todos los cuadres (S1, S2, R2). Antes estaba debajo de las
              casillas y se corregía después de haber tecleado todo. Los
              electores hábiles son la pieza oscura del formulario —el dato
              que manda— y asistentes/ausentes se leen a su lado. */}
          <div className="overflow-hidden rounded-xl ring-1 ring-[#1D1D1F]/10">
            <div className="grid grid-cols-3 gap-px bg-[#D6D6D6]">
              <label htmlFor="electores-habiles-acta" className="col-span-1 bg-[#1D1D1F] px-3.5 py-2.5">
                <span className="block text-[9px] font-semibold uppercase tracking-[0.12em] text-white/60">
                  Electores hábiles · opcional
                </span>
                <input
                  id="electores-habiles-acta"
                  inputMode="numeric"
                  value={habiles}
                  onChange={(e) => setHabiles(e.target.value.replace(/\D/g, ""))}
                  placeholder="—"
                  aria-label="Electores hábiles según el acta física (opcional)"
                  className="mt-0.5 h-8 w-full min-w-0 border-b border-dashed border-white/25 bg-transparent font-mono text-[22px] font-semibold leading-none tabular-nums text-white transition focus:border-white focus:outline-none"
                />
                <span className="mt-1 block text-[9px] leading-tight text-white/55">
                  Sólo si el acta impresa lo trae · si no, en blanco
                </span>
              </label>
              <div className="bg-white px-3.5 py-2.5">
                <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-[#707070]">
                  Asistieron
                </p>
                <p className="mt-0.5 font-mono text-[22px] font-semibold leading-none tabular-nums text-[#1D1D1F]">
                  {fmt(totalNum)}
                </p>
                <p className="mt-1 text-[9px] leading-tight text-[#707070]">
                  {hayTotal && electores > 0
                    ? `${((100 * totalNum) / electores).toFixed(1)} % del acta`
                    : "Falta el total"}
                </p>
              </div>
              <div className={excesoPadron ? "bg-[#FFF3F1] px-3.5 py-2.5" : "bg-white px-3.5 py-2.5"}>
                <p className="text-[9px] font-semibold uppercase tracking-[0.12em] text-[#707070]">
                  No asistieron
                </p>
                <p
                  className={`mt-0.5 font-mono text-[22px] font-semibold leading-none tabular-nums ${
                    excesoPadron ? "text-[#A81A15]" : "text-[#1D1D1F]"
                  }`}
                >
                  {electores > 0 && hayTotal ? fmt(ausentes) : "—"}
                </p>
                <p className="mt-1 text-[9px] leading-tight text-[#707070]">
                  {electores > 0 && hayTotal && !excesoPadron
                    ? `${ausentismoPct.toFixed(1)} % de ausentismo`
                    : "—"}
                </p>
              </div>
            </div>
          </div>

          {excesoPadron && (
            <p
              role="alert"
              className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[11px] font-medium leading-relaxed text-[#A82B24]"
            >
              El total de votantes ({fmt(totalNum)}) supera los electores hábiles de la mesa (
              {fmt(electores)}). Revisá el acta: la regla R2 la guardará como OBSERVADA.
            </p>
          )}

          <p className="flex flex-wrap items-center gap-1.5 text-[10.5px] leading-snug text-[#707070]">
            <span className="rounded-md border-[1.5px] border-[#B9B9BF] bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#1D1D1F]">
              0
            </span>
            Sólo los recuadros con borde se escriben. Los números del padrón y del
            cuadre los calcula el sistema.
          </p>

          {enCedula.map((c) => (
            <div key={c.candidato_id} className="flex items-center gap-3">
              <div className="relative shrink-0">
                {/* El acta se reconoce por el símbolo del partido, no por la
                    cara del candidato: es lo que va impreso en la cédula. */}
                <SimboloPartido
                  c={c}
                  className="h-11 w-11 rounded-lg p-1"
                  style={{ boxShadow: `0 0 0 1.5px ${c.color}` }}
                />
                <span
                  className="absolute -left-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full text-[8px] font-semibold text-white ring-2 ring-white"
                  style={{ background: c.color }}
                >
                  {c.orden_cedula}
                </span>
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[12px] font-semibold text-[#1D1D1F]">{c.organizacion}</p>
                <p className="truncate text-[11px] text-[#6E6E73]">{c.nombre}</p>
              </div>
              <input
                inputMode="numeric"
                value={votos[c.candidato_id] ?? ""}
                onChange={(e) =>
                  setVotos((v) => ({ ...v, [c.candidato_id]: e.target.value.replace(/\D/g, "") }))
                }
                placeholder="0"
                aria-label={`Votos de ${c.organizacion}`}
                autoComplete="off"
                className={CAMPO_VOTO}
              />
            </div>
          ))}

          <div className="grid grid-cols-2 gap-3 border-t border-dashed border-[#D6D6D6] pt-3 sm:grid-cols-4">
            {[
              { etiqueta: "Blancos", valor: blancos, set: setBlancos },
              { etiqueta: "Nulos", valor: nulos, set: setNulos },
              { etiqueta: "Impugnados", valor: impugnados, set: setImpugnados },
              { etiqueta: "Votantes que asistieron", valor: total, set: setTotal },
            ].map((f) => (
              <label key={f.etiqueta} className="block">
                <span className="text-[10px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]">
                  {f.etiqueta}
                </span>
                <input
                  inputMode="numeric"
                  value={f.valor}
                  onChange={(e) => f.set(e.target.value.replace(/\D/g, ""))}
                  placeholder="0"
                  aria-label={f.etiqueta}
                  autoComplete="off"
                  className={CAMPO_CIFRA}
                />
              </label>
            ))}
          </div>

          <p className="text-[10px] leading-snug text-[#707070]">
            El padrón ONPE no publica los electores hábiles de cada mesa: el número que
            venga en el acta es el único válido. Si el acta no lo imprime, dejá la casilla
            vacía — el acta se contabiliza igual, sin tope de padrón ni participación.
          </p>

          <button
            type="button"
            onClick={usarSuma}
            className="text-[11px] font-medium text-[#48484A] underline decoration-dotted underline-offset-2 transition hover:text-[#1D1D1F]"
          >
            Usar la suma de casillas ({fmt(sumaTotal)}) como total de votantes
          </button>

          {/* Cuadre en vivo (regla S1) */}
          <div
            className={`rounded-lg border px-4 py-3 ${
              cuadra
                ? "border-[#CFE0D6] bg-[#F1F8F4]"
                : totalNum === 0
                  ? "border-[#D6D6D6] bg-[#F5F5F7]"
                  : "border-[#EFE0C4] bg-[#FFF8E9]"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px] font-medium text-[#48484A]">
                Σ casillas <b className="font-semibold tabular-nums">{fmt(sumaTotal)}</b> · Total del acta{" "}
                <b className="font-semibold tabular-nums">{fmt(totalNum)}</b>
              </p>
              <p
                className={`text-[12px] font-semibold tabular-nums ${
                  cuadra ? "text-[#0E7A4A]" : totalNum === 0 ? "text-[#707070]" : "text-[#8A5410]"
                }`}
              >
                {totalNum === 0
                  ? "Falta el total de votantes"
                  : cuadra
                    ? "Cuadra ✓"
                    : `Descuadre ${diferencia > 0 ? "+" : ""}${fmt(diferencia)}`}
              </p>
            </div>
            <p className="mt-1 text-[10px] text-[#6E6E73]">
              Votos válidos: <b className="font-semibold">{fmt(sumaVotos)}</b> · Blancos {num(blancos)} · Nulos {num(nulos)} ·
              Impugnados {num(impugnados)}
            </p>
          </div>

          {validacion && (
            <div className="space-y-1.5">
              {bloqueantes.map((h) => (
                <p key={h.regla} className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[12px] font-semibold text-[#A82B24]">
                  <b>{h.regla}</b> · {h.mensaje}
                </p>
              ))}
              {advertencias.map((h) => (
                <p key={h.regla} className="rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-3 py-2 text-[12px] font-semibold text-[#8A5410]">
                  <b>{h.regla}</b> · {h.mensaje}
                </p>
              ))}
              {infos.map((h) => (
                <p key={h.regla} className="rounded-lg border border-[#E4E4E8] bg-[#F6F6F7] px-3 py-2 text-[12px] font-semibold text-[#48484A]">
                  <b>{h.regla}</b> · {h.mensaje}
                </p>
              ))}
              {validacion.hallazgos.length === 0 && (
                <p className="rounded-lg border border-[#CFE0D6] bg-[#F1F8F4] px-3 py-2 text-[12px] font-semibold text-[#0E7A4A]">
                  Acta consistente: cumple las reglas de cuadre y de padrón.
                </p>
              )}
            </div>
          )}

          <div className="space-y-3 border-t border-[#D6D6D6] pt-4">
            <div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] font-medium text-[#48484A]">Foto del acta</span>
                <span className="rounded-md bg-[#F0F0F2] px-2 py-0.5 text-[10px] font-medium text-[#6E6E73]">
                  Opcional · recomendada como evidencia
                </span>
              </div>

              {imagen ? (
                <div className="mt-2 flex gap-3 rounded-lg border border-[#D6D6D6] bg-[#F5F5F7] p-2">
                  <img
                    src={imagen}
                    alt={`Acta de la mesa ${numeroMesa}`}
                    className="h-24 w-24 shrink-0 rounded-md border border-[#D6D6D6] bg-white object-contain"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px] font-semibold text-[#0E7A4A]">Foto adjunta</p>
                    <p className="truncate text-[10px] text-[#707070]" title={imagen}>
                      {imagen}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => fotoInput.current?.click()}
                        disabled={subiendoFoto}
                        className="h-7 rounded-md border border-[#D6D6D6] bg-white px-2.5 text-[10px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-50"
                      >
                        {subiendoFoto ? "Subiendo…" : "Cambiar foto"}
                      </button>
                      <a
                        href={imagen}
                        target="_blank"
                        rel="noreferrer"
                        className="flex h-7 items-center rounded-md border border-[#D6D6D6] bg-white px-2.5 text-[10px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
                      >
                        Ampliar
                      </a>
                      <button
                        type="button"
                        onClick={() => setImagen("")}
                        className="flex h-7 items-center gap-1 rounded-md border border-[#F2D3D0] bg-white px-2.5 text-[10px] font-medium text-[#A82B24] transition hover:bg-[#FDF3F2]"
                      >
                        <Trash2 size={11} /> Quitar
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => fotoInput.current?.click()}
                  disabled={subiendoFoto}
                  className="mt-2 flex min-h-24 w-full items-center justify-center gap-3 rounded-lg border border-dashed border-[#C7C7CC] bg-[#F5F5F7] px-4 py-4 text-left transition hover:border-[#1D1D1F] hover:bg-white disabled:opacity-60"
                >
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-[#D6D6D6] bg-white text-[#48484A]">
                    {subiendoFoto ? (
                      <Loader2 size={18} className="animate-spin" />
                    ) : (
                      <Camera size={18} />
                    )}
                  </span>
                  <span>
                    <span className="block text-[12px] font-semibold text-[#1D1D1F]">
                      {subiendoFoto ? "Subiendo foto…" : "Tomar o adjuntar foto"}
                    </span>
                    <span className="block text-[10px] text-[#6E6E73]">
                      JPG o PNG · se estandariza a 1600 px para el local de votación
                    </span>
                  </span>
                </button>
              )}

              <input
                ref={fotoInput}
                type="file"
                accept="image/*"
                capture="environment"
                className="hidden"
                onChange={(e) => {
                  void subirFoto(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />

              {fotoError && (
                <p className="mt-2 rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[11px] font-medium text-[#A82B24]">
                  {fotoError}
                </p>
              )}

              <details className="mt-2">
                <summary className="cursor-pointer text-[10px] font-medium text-[#707070] transition hover:text-[#424245]">
                  Usar una ruta o URL existente
                </summary>
                <input
                  value={imagen}
                  onChange={(e) => setImagen(e.target.value)}
                  placeholder="/storage/actas_sv/…"
                  className="mt-1 h-9 w-full rounded-lg border border-[#D6D6D6] px-3 text-[12px] text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
                />
              </details>
            </div>

            {datos?.estado === "CONTABILIZADA" && (
              <label className="block">
                <span className="mb-1.5 block text-[10px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]">
                  Motivo de la rectificación (obligatorio)
                </span>
                <input
                  value={motivo}
                  onChange={(e) => setMotivo(e.target.value)}
                  placeholder="Cotejo con el acta física…"
                  className="h-9 w-full rounded-lg border border-[#E4CFA6] bg-[#FFF8E9]/40 px-3 text-[12px] font-medium text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#B26A00] focus:outline-none focus:ring-4 focus:ring-[#B26A00]/10"
                />
              </label>
            )}
          </div>

          <label className="flex items-start gap-2 rounded-lg bg-[#F5F5F7] px-3 py-2.5 text-[11px] leading-relaxed text-[#48484A]">
            <input
              type="checkbox"
              checked={doble}
              onChange={(e) => setDoble(e.target.checked)}
              className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-[#1D1D1F]"
            />
            Confirmo doblemente los datos de esta acta (obligatorio si una organización supera el
            90 % de los votos válidos).
          </label>

          {error && (
            <p className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[12px] font-medium text-[#A82B24]">
              {error}
            </p>
          )}
        </div>

        <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-3 border-t border-[#D6D6D6] bg-white/95 px-5 py-3 backdrop-blur-md">
          <p className="text-[10px] leading-relaxed text-[#6E6E73]">
            {cargandoFicha
              ? "Cargando la ficha del padrón…"
              : validacion?.puede_contabilizar
                ? "Se guardará CONTABILIZADA y sumará al cómputo."
                : "Se guardará como OBSERVADA: no suma al cómputo hasta resolverse."}
          </p>
          <div className="ml-auto flex gap-2">
            <button
              onClick={onCerrar}
              className="h-9 rounded-lg border border-[#D6D6D6] px-3.5 text-[12px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
            >
              Cancelar
            </button>
            <button
              onClick={guardar}
              disabled={guardando || cargandoFicha || !datos || totalNum === 0}
              className="h-9 rounded-lg bg-[#1D1D1F] px-4 text-[12px] font-semibold text-white transition hover:bg-[#333336] disabled:cursor-not-allowed disabled:opacity-40"
            >
              {guardando ? "Guardando…" : "Guardar acta"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
