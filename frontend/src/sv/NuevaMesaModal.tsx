/* Alta administrativa de una mesa que no está en el padrón.
 *
 * El padrón ONPE descargado no siempre trae todas las mesas: puede faltar una
 * mesa nueva del local, una reasignada o una que la relación oficial omitió.
 * Sin esta pantalla, el digitador queda bloqueado con un 404 al cargar el
 * acta, aunque el papel exista.
 *
 * Reglas del alta:
 * - Sólo roles globales (el backend lo vuelve a verificar).
 * - El número se normaliza a 6 dígitos (5 175 → 005175) y no puede repetirse.
 * - La mesa entra al padrón como PENDIENTE, así aparece en «Por cargar» y
 *   cuenta en el avance del cómputo.
 * - Si el local no existe en el distrito, se crea heredando las coordenadas de
 *   un local vecino para que el mapa la ubique en su territorio.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Plus } from "lucide-react";
import { svApi } from "./api";
import type { SvCatalogoDistrito } from "./types";

const CAMPO =
  "h-10 w-full rounded-lg border border-[#D6D6D6] bg-white px-3 text-[13px] font-medium text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5";
const ETIQUETA =
  "mb-1.5 block text-[10px] font-semibold uppercase tracking-[0.06em] text-[#6E6E73]";

interface Props {
  onCerrar: () => void;
  onCreada: (numeroMesa: string) => void;
  /** Distrito que ya está filtrado en la bandeja, para no volver a elegirlo. */
  ubigeoInicial?: string;
}

export default function NuevaMesaModal({ onCerrar, onCreada, ubigeoInicial = "" }: Props) {
  const [catalogo, setCatalogo] = useState<SvCatalogoDistrito[] | null>(null);
  const [numero, setNumero] = useState("");
  const [ubigeo, setUbigeo] = useState(ubigeoInicial);
  const [local, setLocal] = useState("");
  const [electores, setElectores] = useState("");
  const [sector, setSector] = useState("");
  const [direccion, setDireccion] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const primerCampo = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let vivo = true;
    svApi
      .catalogoDistritos()
      .then((d) => {
        if (!vivo) return;
        setCatalogo(d);
        setUbigeo((prev) => prev || "040112");
      })
      .catch((e: Error) => {
        if (vivo) setError(e.message);
      });
    return () => {
      vivo = false;
    };
  }, []);

  useEffect(() => {
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCerrar();
    };
    window.addEventListener("keydown", cerrar);
    primerCampo.current?.focus();
    return () => window.removeEventListener("keydown", cerrar);
  }, [onCerrar]);

  const provincias = useMemo(() => {
    const mapa = new Map<string, SvCatalogoDistrito[]>();
    for (const d of catalogo ?? []) {
      const lista = mapa.get(d.provincia) ?? [];
      lista.push(d);
      mapa.set(d.provincia, lista);
    }
    return [...mapa.entries()].sort(([a], [b]) => a.localeCompare(b, "es"));
  }, [catalogo]);

  const distritoSel = (catalogo ?? []).find((d) => d.ubigeo === ubigeo) ?? null;

  const guardar = async () => {
    setError(null);
    const habiles = Number.parseInt(electores, 10);
    if (!numero.trim()) return setError("Escribí el número de mesa.");
    if (!ubigeo) return setError("Elegí el distrito de la mesa.");
    if (!local.trim()) return setError("Escribí el local de votación.");

    setCargando(true);
    try {
      const r = await svApi.crearMesa({
        numero_mesa: numero,
        ubigeo,
        local: local.trim(),
        electores_habiles: Number.isFinite(habiles) && habiles > 0 ? habiles : null,
        sector: sector.trim() || null,
        direccion: direccion.trim() || null,
      });
      onCreada(r.numero_mesa);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCargando(false);
    }
  };

  return (
    <div
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onCerrar();
      }}
      className="fixed inset-0 z-[2100] flex items-end justify-center bg-[#1D1D1F]/45 p-0 backdrop-blur-sm sm:items-center sm:p-4"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="titulo-nueva-mesa"
        className="max-h-[94vh] w-full max-w-xl overflow-y-auto overscroll-contain rounded-t-2xl bg-white shadow-2xl sm:max-h-[90vh] sm:rounded-2xl"
      >
        <div className="sticky top-0 z-10 border-b border-[#D6D6D6] bg-white/95 px-5 py-3.5 backdrop-blur-md">
          <p className="text-[10px] font-semibold uppercase tracking-[0.06em] text-[#A81A15]">
            Administración del padrón
          </p>
          <h2
            id="titulo-nueva-mesa"
            className="mt-0.5 text-[17px] font-semibold tracking-[-0.01em] text-[#1D1D1F]"
          >
            Agregar una mesa que no está en el sistema
          </h2>
          <p className="mt-1 text-[11px] leading-relaxed text-[#6E6E73]">
            La mesa entra al padrón como <b className="font-semibold">por cargar</b> y podés
            digitar su acta enseguida. Queda registrada para el avance del cómputo.
          </p>
        </div>

        <div className="space-y-3.5 px-5 py-4">
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
            <label className="block">
              <span className={ETIQUETA}>Número de mesa</span>
              <input
                ref={primerCampo}
                value={numero}
                onChange={(e) => setNumero(e.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="005175"
                inputMode="numeric"
                autoComplete="off"
                className={`${CAMPO} font-mono tabular-nums`}
              />
              <span className="mt-1 block text-[10px] text-[#707070]">
                Se completa a 6 dígitos.
              </span>
            </label>

            <label className="block">
              <span className={ETIQUETA}>Distrito</span>
              <select
                value={ubigeo}
                onChange={(e) => setUbigeo(e.target.value)}
                className={CAMPO}
                disabled={!catalogo}
              >
                <option value="">
                  {catalogo ? "Elegir distrito…" : "Cargando distritos…"}
                </option>
                {provincias.map(([provincia, distritos]) => (
                  <optgroup key={provincia} label={provincia}>
                    {distritos.map((d) => (
                      <option key={d.ubigeo} value={d.ubigeo}>
                        {d.distrito}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
          </div>

          <label className="block">
            <span className={ETIQUETA}>Local de votación</span>
            <input
              value={local}
              onChange={(e) => setLocal(e.target.value)}
              placeholder="IE 40025 SANTA DOROTEA"
              autoComplete="off"
              className={CAMPO}
            />
            <span className="mt-1 block text-[10px] text-[#707070]">
              Si el nombre ya existe en el distrito, la mesa se suma a ese local.
            </span>
          </label>

          <div className="grid gap-3 sm:grid-cols-3">
            <label className="block">
              <span className={ETIQUETA}>Electores hábiles (opcional)</span>
              <input
                value={electores}
                onChange={(e) => setElectores(e.target.value.replace(/\D/g, "").slice(0, 4))}
                placeholder="—"
                inputMode="numeric"
                className={`${CAMPO} font-mono tabular-nums`}
              />
            </label>
            <label className="block">
              <span className={ETIQUETA}>Sector</span>
              <input
                value={sector}
                onChange={(e) => setSector(e.target.value)}
                placeholder="Opcional"
                className={CAMPO}
              />
            </label>
            <label className="block">
              <span className={ETIQUETA}>Dirección</span>
              <input
                value={direccion}
                onChange={(e) => setDireccion(e.target.value)}
                placeholder="Opcional"
                className={CAMPO}
              />
            </label>
          </div>

          <p className="rounded-lg border border-[#E4E4E8] bg-[#FAFAFC] px-3 py-2 text-[11px] leading-relaxed text-[#6E6E73]">
            Los electores hábiles se dejan en blanco: el padrón descargado no publica
            ese dato por mesa y el acta lo declara al digitarse.
            {distritoSel ? ` Distrito: ${distritoSel.distrito} (${distritoSel.provincia}).` : ""}
          </p>

          {error && (
            <p
              role="alert"
              className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-3 py-2 text-[11px] font-medium text-[#A82B24]"
            >
              {error}
            </p>
          )}
        </div>

        <div className="sticky bottom-0 flex items-center justify-end gap-2 border-t border-[#D6D6D6] bg-white/95 px-5 py-3 backdrop-blur-md">
          <button
            type="button"
            onClick={onCerrar}
            className="h-9 rounded-md border border-[#D6D6D6] px-3 text-[12px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => void guardar()}
            disabled={cargando}
            className="flex h-9 items-center gap-1.5 rounded-md bg-[#1D1D1F] px-3.5 text-[12px] font-semibold text-white transition hover:bg-[#333336] disabled:opacity-50"
          >
            {cargando ? (
              <Loader2 size={13} className="animate-spin" aria-hidden="true" />
            ) : (
              <Plus size={13} aria-hidden="true" />
            )}
            {cargando ? "Agregando…" : "Agregar mesa"}
          </button>
        </div>
      </div>
    </div>
  );
}
