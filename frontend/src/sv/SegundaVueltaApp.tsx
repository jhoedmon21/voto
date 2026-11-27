/* Aplicación de la SEGUNDA VUELTA REGIONAL — Arequipa 2026.
 *
 * La cédula del balotaje tiene una sola columna y dos fórmulas. La app se
 * organiza alrededor de esa realidad: sala de cómputo (duelo), actas con
 * evidencia fotográfica, cobertura de locales, mapa de distritos y normas.
 * La navegación se refleja en el hash para compartir el enlace y conservar la
 * pestaña al recargar; es la misma mecánica del tablero de la primera vuelta.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ShieldCheck, X } from "lucide-react";
import {
  ROLES_GESTIONAN_USUARIOS,
  ROLES_VER_PERSONEROS,
  sesionGuardada,
} from "../api";
import { svApi } from "./api";
import { SimboloPartido, tintaCandidato } from "./CandidatoMedia";
import ActasPanel from "./ActasPanel";
import CoberturaPanel from "./CoberturaPanel";
import EncabezadoPagina from "./EncabezadoPagina";
import MapaGanadores from "./MapaGanadores";
import NormasPanel from "./NormasPanel";
import PersonerosPanel from "./PersonerosPanel";
import SalaComputo from "./SalaComputo";
import SvShell from "./SvShell";
import UsuariosPanel from "./UsuariosPanel";
import type {
  SvDistritoMapa,
  SvDistritoResultado,
  SvProcesoOut,
  SvProvincia,
  SvResumen,
  SvTab,
} from "./types";

const fmt = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString("es-PE");

const TABS: SvTab[] = [
  "sala",
  "actas",
  "cobertura",
  "personeros",
  "mapa",
  "normas",
  "usuarios",
];

function tabDeHash(): SvTab {
  const h = (window.location.hash || "").replace(/^#\/?/, "").toLowerCase();
  // «Registrar personero» era una pestaña aparte: el alta vive ahora dentro de
  // Personeros, así que los enlaces viejos (#registro) aterrizan ahí.
  if (h === "registro") return "personeros";
  return (TABS as string[]).includes(h) ? (h as SvTab) : "sala";
}

export default function SegundaVueltaApp() {
  const [tab, setTab] = useState<SvTab>(tabDeHash);
  const [proceso, setProceso] = useState<SvProcesoOut | null>(null);
  const [resumen, setResumen] = useState<SvResumen | null>(null);
  const [provincias, setProvincias] = useState<SvProvincia[]>([]);
  const [distritos, setDistritos] = useState<SvDistritoResultado[]>([]);
  const [mapa, setMapa] = useState<SvDistritoMapa[]>([]);
  const [ubigeo, setUbigeo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [auto, setAuto] = useState(true);
  const [refrescando, setRefrescando] = useState(false);
  const [actualizado, setActualizado] = useState<Date | null>(null);
  const [filtroActas, setFiltroActas] = useState("");

  const cargar = useCallback(async () => {
    setRefrescando(true);
    try {
      const [p, r, prov, m, dist] = await Promise.all([
        svApi.proceso(),
        svApi.resumen(),
        svApi.provincias(),
        svApi.mapa(),
        svApi.distritos(),
      ]);
      setProceso(p);
      setResumen(r);
      setProvincias(prov);
      setMapa(m);
      setDistritos(dist);
      setActualizado(new Date());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRefrescando(false);
    }
  }, []);

  useEffect(() => {
    void cargar();
  }, [cargar, tick]);

  useEffect(() => {
    if (!auto) return;
    const id = setInterval(() => setTick((t) => t + 1), 60_000);
    return () => clearInterval(id);
  }, [auto]);

  /* El hash manda: enlaces directos (#actas), atrás/adelante y recarga. */
  useEffect(() => {
    const sincronizar = () => setTab(tabDeHash());
    window.addEventListener("hashchange", sincronizar);
    window.addEventListener("popstate", sincronizar);
    return () => {
      window.removeEventListener("hashchange", sincronizar);
      window.removeEventListener("popstate", sincronizar);
    };
  }, []);

  const irA = useCallback((destino: SvTab) => {
    setTab(destino);
    // Al entrar por el menú, Actas abre sin filtros heredados de un atajo
    // anterior (los atajos de la sala usan `abrirActas` y sí fijan el suyo).
    if (destino === "actas") setFiltroActas("");
    if (window.location.hash !== `#${destino}`) {
      window.history.pushState(null, "", `#${destino}`);
    }
    window.scrollTo({ top: 0 });
  }, []);

  const abrirActas = useCallback((estado: string) => {
    setTab("actas");
    if (window.location.hash !== "#actas") {
      window.history.pushState(null, "", "#actas");
    }
    setFiltroActas(estado);
    window.scrollTo({ top: 0 });
  }, []);

  const abrirCargaActas = useCallback(
    () => abrirActas("PENDIENTE"),
    [abrirActas]
  );

  const miRol = sesionGuardada()?.usuario.rol ?? "";
  const puedeUsuarios = ROLES_GESTIONAN_USUARIOS.includes(miRol);
  const puedePersoneros = ROLES_VER_PERSONEROS.includes(miRol);
  const candidatos = resumen?.candidatos ?? [];
  const t = resumen?.totales;
  const distritoSel = useMemo(
    () => mapa.find((d) => d.ubigeo === ubigeo) ?? null,
    [mapa, ubigeo]
  );
  const mediaGanador = distritoSel?.ganador
    ? candidatos.find((c) => c.candidato_id === distritoSel.ganador?.candidato_id) ?? null
    : null;

  if (error && !resumen) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F5F5F7] p-6 font-sans">
        <div className="max-w-lg rounded-2xl bg-white border border-[#E4E4E8] p-6 text-center shadow-sm">
          <p className="text-[14px] font-semibold text-[#1D1D1F]">No se pudo cargar la sala de cómputo</p>
          <p className="mt-2 text-[12px] text-[#6E6E73]">{error}</p>
          <p className="mt-3 text-[11px] text-[#707070]">
            Verifique que el backend esté arriba y que la semilla esté cargada:
            <code className="ml-1 rounded bg-[#F0F0F2] px-1 py-0.5">python -m app.seed_sv --demo</code>
          </p>
          <button
            onClick={() => setTick((x) => x + 1)}
            className="mt-4 h-9 rounded-lg bg-[#1D1D1F] px-4 text-[12px] font-semibold text-white transition hover:bg-[#333336]"
          >
            Reintentar
          </button>
        </div>
      </div>
    );
  }

  if (!resumen || !proceso || !t) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F5F5F7] font-sans">
        <div className="flex items-center gap-3 text-[13px] font-medium text-[#6E6E73]">
          <span className="h-5 w-5 animate-spin rounded-full border-2 border-[#D6D6D6] border-t-[#1D1D1F]" />
          Cargando cómputo de la segunda vuelta…
        </div>
      </div>
    );
  }

  const distritosConVotos = mapa.filter((d) => d.ganador);
  const distritosGanados = candidatos.map((c) => ({
    ...c,
    n: distritosConVotos.filter((d) => d.ganador?.candidato_id === c.candidato_id).length,
  }));
  const renidos = distritosConVotos
    .map((d) => ({ ...d, margen: Math.abs(2 * (d.ganador?.pct ?? 50) - 100) }))
    .sort((a, b) => a.margen - b.margen)
    .slice(0, 6);

  return (
    <SvShell
      tab={tab}
      onTab={irA}
      proceso={proceso}
      totales={t}
      alcance={resumen.alcance}
      auto={auto}
      onAuto={setAuto}
      onCargarActa={abrirCargaActas}
      onRefresh={() => setTick((x) => x + 1)}
      refrescando={refrescando}
    >
      {error && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-[#E4CFA6] bg-[#FFF8E9] px-4 py-2.5 text-[12px] font-semibold text-[#8A5410]"
        >
          No se pudo actualizar el cómputo: {error}. Se muestran los últimos datos recibidos.
        </div>
      )}

      {tab === "sala" && (
        <SalaComputo
          resumen={resumen}
          provincias={provincias}
          distritos={distritos}
          mapa={mapa}
          ubigeo={ubigeo}
          onUbigeo={setUbigeo}
          onIrA={irA}
          onAbrirActas={abrirActas}
          actualizado={actualizado}
        />
      )}

      {tab === "actas" && (
        <ActasPanel
          key={filtroActas}
          estadoInicial={filtroActas}
          totales={t}
          candidatos={candidatos}
          provincias={provincias}
          distritos={distritos}
        />
      )}

      {tab === "cobertura" && <CoberturaPanel />}

      {tab === "mapa" && (
        <div className="space-y-4">
          <EncabezadoPagina
            kicker="Territorio · Distritos"
            titulo="Mapa de ganadores"
            descripcion={
              <>
                Quién gana cada distrito al corte
                <span className="mx-1.5 text-[#C7C7CC]">·</span>
                {distritosConVotos.length} de {mapa.length} distritos con votos
              </>
            }
            acciones={
              <button
                onClick={() => irA("sala")}
                className="flex h-9 items-center gap-1.5 rounded-lg border border-[#D6D6D6] bg-white px-3.5 text-[12px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
              >
                <ArrowLeft size={13} /> Volver a la sala
              </button>
            }
          />

          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <div className="h-[64vh] min-h-[26rem] overflow-hidden rounded-2xl bg-white border border-[#E4E4E8]">
              <MapaGanadores
                datos={mapa}
                candidatos={candidatos}
                seleccion={ubigeo}
                onSeleccion={setUbigeo}
              />
            </div>

            <div className="space-y-3">
              {distritoSel ? (
                <section className="rounded-2xl bg-white p-5 border border-[#E4E4E8]">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
                        Distrito seleccionado
                      </p>
                      <h3 className="mt-1 truncate text-[22px] font-semibold tracking-[-0.02em] text-[#1D1D1F]">
                        {distritoSel.distrito}
                      </h3>
                      <p className="text-[11px] text-[#6E6E73]">
                        {distritoSel.provincia} · {distritoSel.contabilizadas}/{distritoSel.mesas} actas
                        ({distritoSel.avance.toFixed(1)} %)
                      </p>
                    </div>
                    <button
                      onClick={() => setUbigeo("")}
                      className="shrink-0 rounded-md p-1 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
                      aria-label="Ver toda la región"
                      title="Ver toda la región"
                    >
                      <X size={14} />
                    </button>
                  </div>

                  {distritoSel.ganador ? (
                    <>
                      <div className="mt-3 flex items-center gap-3 rounded-lg bg-[#F5F5F7] p-3">
                        {mediaGanador && (
                          /* En el mapa manda el partido: el logo identifica al
                             ganador del distrito, no el retrato. */
                          <SimboloPartido
                            c={mediaGanador}
                            className="h-11 w-11 shrink-0 rounded-lg p-1"
                            style={{ boxShadow: `0 0 0 1.5px ${mediaGanador.color}` }}
                          />
                        )}
                        <div className="min-w-0 flex-1">
                          <p className="text-[10px] font-medium text-[#707070]">Gana en el distrito</p>
                          <p className="truncate text-[12px] font-semibold text-[#1D1D1F]">
                            {distritoSel.ganador.nombre}
                          </p>
                        </div>
                        <div className="text-right">
                          <p
                            className="text-[20px] font-semibold leading-none tabular-nums"
                            style={{ color: tintaCandidato(distritoSel.ganador.color) }}
                          >
                            {distritoSel.ganador.pct.toFixed(1)} %
                          </p>
                          <p className="mt-1 font-mono text-[10px] tabular-nums text-[#707070]">
                            {fmt(distritoSel.ganador.votos)} votos
                          </p>
                        </div>
                      </div>
                      <p className="mt-2 text-[11px] text-[#6E6E73]">
                        Diferencia:{" "}
                        <b className="font-mono font-medium text-[#424245]">
                          {fmt(distritoSel.diferencia)}
                        </b>{" "}
                        votos
                      </p>
                    </>
                  ) : (
                    <p className="mt-3 text-[11px] text-[#707070]">
                      Sin votos contabilizados aún.
                    </p>
                  )}
                  <button
                    onClick={() => setUbigeo("")}
                    className="mt-3 text-[11px] font-medium text-[#EC2D25] hover:underline"
                  >
                    Ver toda la región
                  </button>
                </section>
              ) : (
                <section className="rounded-2xl bg-[#F5F5F7] px-5 py-5">
                  <p className="text-[13px] font-medium text-[#1D1D1F]">
                    Seleccioná un distrito en el mapa
                  </p>
                  <p className="mt-1 text-[12px] leading-relaxed text-[#6E6E73]">
                    Verás su avance de actas y el ganador distrital.
                  </p>
                </section>
              )}

              <section className="rounded-2xl bg-white p-5 border border-[#E4E4E8]">
                <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  Distritos por candidato
                </h3>
                <div className="mt-2.5 space-y-2">
                  {distritosGanados.map((c) => (
                    <div key={c.candidato_id} className="flex items-center gap-2">
                      <SimboloPartido
                        c={c}
                        className="h-5 w-5 shrink-0 rounded-sm"
                        style={{ boxShadow: `0 0 0 1px ${c.color}` }}
                      />
                      <span className="flex-1 truncate text-[11px] font-medium text-[#48484A]">
                        {c.organizacion}
                      </span>
                      <span className="font-mono text-[12px] font-semibold tabular-nums text-[#1D1D1F]">
                        {c.n}
                      </span>
                    </div>
                  ))}
                </div>
                <p className="mt-2.5 text-[10px] text-[#707070]">
                  Sobre {distritosConVotos.length} distritos con votos contabilizados.
                </p>
              </section>

              <section className="rounded-2xl bg-white p-5 border border-[#E4E4E8]">
                <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  Distritos más reñidos
                </h3>
                <p className="mt-0.5 text-[10px] text-[#707070]">
                  Donde cada acta que falta puede cambiar el ganador distrital.
                </p>
                <div className="mt-2 divide-y divide-[#E8E8ED]">
                  {renidos.map((d) => (
                    <button
                      key={d.ubigeo}
                      onClick={() => setUbigeo(d.ubigeo)}
                      className="flex w-full items-center gap-2 py-1.5 text-left transition hover:bg-[#F5F5F7]"
                    >
                      <span
                        className="h-1.5 w-1.5 shrink-0 rounded-full"
                        style={{ background: d.ganador?.color }}
                      />
                      <span className="flex-1 truncate text-[11px] font-medium text-[#48484A]">
                        {d.distrito}
                      </span>
                      <span className="shrink-0 font-mono text-[10px] tabular-nums text-[#707070]">
                        {d.margen.toFixed(1)} pp
                      </span>
                    </button>
                  ))}
                </div>
              </section>
            </div>
          </div>
        </div>
      )}

      {tab === "personeros" &&
        (puedePersoneros ? (
          <PersonerosPanel distritos={distritos} />
        ) : (
          <div className="mx-auto max-w-lg rounded-2xl bg-white border border-[#E4E4E8] p-8 text-center">
            <ShieldCheck size={26} className="mx-auto text-[#707070]" />
            <h2 className="mt-3 text-[14px] font-semibold text-[#1D1D1F]">
              Acceso restringido
            </h2>
            <p className="mt-1 text-[12px] leading-relaxed text-[#6E6E73]">
              Tu rol ({miRol || "sin sesión"}) no puede ver a los personeros ni darlos
              de alta. Pedí acceso a un administrador.
            </p>
            <button
              onClick={() => irA("sala")}
              className="mt-4 h-9 rounded-lg bg-[#1D1D1F] px-4 text-[12px] font-semibold text-white transition hover:bg-[#333336]"
            >
              Volver a la sala
            </button>
          </div>
        ))}

      {tab === "normas" && <NormasPanel />}

      {tab === "usuarios" &&
        (puedeUsuarios ? (
          <UsuariosPanel provincias={provincias} distritos={distritos} />
        ) : (
          <div className="mx-auto max-w-lg rounded-2xl bg-white border border-[#E4E4E8] p-8 text-center">
            <ShieldCheck size={26} className="mx-auto text-[#707070]" />
            <h2 className="mt-3 text-[14px] font-semibold text-[#1D1D1F]">Acceso restringido</h2>
            <p className="mt-1 text-[12px] leading-relaxed text-[#6E6E73]">
              Tu rol ({miRol || "sin sesión"}) no puede gestionar usuarios. Pide el alta a un
              SUPER_ADMIN o a un coordinador de tu ámbito.
            </p>
            <button
              onClick={() => irA("sala")}
              className="mt-4 h-9 rounded-lg bg-[#1D1D1F] px-4 text-[12px] font-semibold text-white transition hover:bg-[#333336]"
            >
              Volver a la sala
            </button>
          </div>
        ))}

      <footer className="mt-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-[#D6D6D6] pt-4 text-[10px] text-[#707070]">
        <span className="flex items-center gap-1.5 font-medium text-[#6E6E73]">
          <ShieldCheck size={13} className="text-[#0E7A4A]" />
          Cómputo propio · no oficial ONPE
        </span>
        {/* El punto decía el estado real: antes era una clase inválida
            (`bg-[#F1F8F4]0`) y no se dibujaba. Si la última carga falló, se
            avisa en rojo en vez de seguir afirmando que la API responde. */}
        <span className="flex items-center gap-1.5">
          <span
            aria-hidden
            className={`h-1.5 w-1.5 rounded-full ${
              error ? "bg-[#C21C16]" : "animate-pulse bg-[#0E7A4A]"
            }`}
          />
          {error ? (
            "Sin conexión con la API"
          ) : actualizado ? (
            <>
              API operativa
              <span className="ml-1 tabular-nums text-[#A1A1A6]">
                · {actualizado.toLocaleTimeString("es-PE")}
              </span>
            </>
          ) : (
            "API operativa"
          )}
        </span>
        <span>{proceso.proceso.ambito_nombre} · 109 distritos · Ley N.º 27683</span>
        <span className="font-mono">Cómputo Arequipa 2026 · v2</span>
      </footer>
    </SvShell>
  );
}
