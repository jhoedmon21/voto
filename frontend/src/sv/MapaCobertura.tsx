/* Coroplético de cobertura de personeros por distrito.
 *
 * Misma base que el mapa de ganadores (capas INEI de `arequipa_geo.json`,
 * ubigeo en la propiedad `u`), pero el color no mide votos: mide gente. Dos
 * lecturas del mismo corte, porque son dos preguntas distintas:
 *
 * - **Faltan**: cuántas mesas no tienen personero (rojo = urgencia absoluta).
 * - **Cobertura**: qué porcentaje de las mesas del distrito está cubierto
 *   (0 % en rojo, 100 % en tinta), que es la lectura comparable entre un
 *   distrito de 506 mesas y uno de 12.
 */
import { useEffect, useMemo, useState } from "react";
import { GeoJSON, MapContainer } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { GeoJsonObject, Geometry } from "geojson";
import Enfoque from "./MapaEnfoque";
import { normalizar } from "./texto";
import type { SvPersoneroDistrito } from "./types";

interface FeatureGeo {
  u: string;
  n: string;
  pvn?: string;
  geo: Geometry;
}
interface DatosGeo {
  region: FeatureGeo | null;
  provincias: FeatureGeo[];
  distritos: FeatureGeo[];
}

type Modo = "faltan" | "cobertura";

const fmt = (n: number) => n.toLocaleString("es-PE");

const RAMPA_FALTAN = [
  { hasta: 0, color: "#F0F0F2", etiqueta: "0 · completo" },
  { hasta: 50, color: "#E9A9A3", etiqueta: "1–50" },
  { hasta: 150, color: "#D05B50", etiqueta: "51–150" },
  { hasta: 300, color: "#C21C16", etiqueta: "151–300" },
  { hasta: Infinity, color: "#8F1511", etiqueta: "más de 300" },
];

const RAMPA_COBERTURA = [
  { hasta: 0, color: "#C21C16", etiqueta: "0 %" },
  { hasta: 25, color: "#E9A9A3", etiqueta: "1–25 %" },
  { hasta: 50, color: "#B4B4B9", etiqueta: "26–50 %" },
  { hasta: 75, color: "#6E6E73", etiqueta: "51–75 %" },
  { hasta: 99.9, color: "#333336", etiqueta: "76–99 %" },
  { hasta: 100, color: "#1D1D1F", etiqueta: "100 %" },
];

function colorDe(valor: number, rampa: typeof RAMPA_FALTAN): string {
  for (const r of rampa) if (valor <= r.hasta) return r.color;
  return rampa[rampa.length - 1].color;
}

interface Props {
  distritos: SvPersoneroDistrito[];
  /** Nombre de provincia para encuadrar; vacío = toda la región. */
  provincia: string;
  /** Ubigeos que cumplen los filtros; el resto se atenúa. `null` = todos. */
  resaltados?: Set<string> | null;
  seleccion: string;
  onSeleccion: (ubigeo: string) => void;
  alto?: string;
}

export default function MapaCobertura({
  distritos,
  provincia,
  resaltados = null,
  seleccion,
  onSeleccion,
  alto = "420px",
}: Props) {
  const [geo, setGeo] = useState<DatosGeo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [modo, setModo] = useState<Modo>("faltan");

  useEffect(() => {
    fetch("/data/geo/arequipa_geo.json")
      .then((r) => {
        if (!r.ok) throw new Error(`capas geográficas (${r.status})`);
        return r.json() as Promise<DatosGeo>;
      })
      .then(setGeo)
      .catch((e: Error) => setError(e.message));
  }, []);

  const porUbigeo = useMemo(() => {
    const m = new Map<string, SvPersoneroDistrito>();
    for (const d of distritos) m.set(d.ubigeo, d);
    return m;
  }, [distritos]);

  if (error) {
    return (
      <div className="flex h-[240px] items-center justify-center p-6 text-center text-[12px] font-medium text-[#A82B24]">
        No se pudo cargar el mapa: {error}
      </div>
    );
  }
  if (!geo) {
    return (
      <div className="flex h-[240px] items-center justify-center p-6 text-[12px] text-[#6E6E73]">
        Cargando capas geográficas…
      </div>
    );
  }

  const provNorm = normalizar(provincia);
  const provinciaGeo = provNorm
    ? geo.provincias.find((p) => normalizar(p.n) === provNorm) ?? null
    : null;
  const distritoSelGeo = geo.distritos.find((d) => d.u === seleccion) ?? null;
  const objetivo = distritoSelGeo?.geo ?? provinciaGeo?.geo ?? geo.region?.geo ?? null;

  const features = geo.distritos.map((d) => ({
    type: "Feature" as const,
    properties: d,
    geometry: d.geo,
  }));
  const coleccion = { type: "FeatureCollection", features } as unknown as GeoJsonObject;

  const rampa = modo === "faltan" ? RAMPA_FALTAN : RAMPA_COBERTURA;
  const valorDe = (s?: SvPersoneroDistrito) =>
    modo === "faltan" ? s?.faltan ?? 0 : s?.cobertura ?? 0;

  const estilo = (d: FeatureGeo): L.PathOptions => {
    const s = porUbigeo.get(d.u);
    const fueraProvincia = provNorm !== "" && normalizar(d.pvn ?? "") !== provNorm;
    const fueraFiltro = resaltados ? !resaltados.has(d.u) : false;
    const sel = d.u === seleccion;
    const relleno = s ? colorDe(valorDe(s), rampa) : "#F0F0F2";
    return {
      fillColor: relleno,
      fillOpacity: fueraProvincia || fueraFiltro ? 0.12 : sel ? 0.95 : 0.85,
      color: sel ? "#1D1D1F" : "#FFFFFF",
      weight: sel ? 2.5 : 0.8,
    };
  };

  const tooltip = (d: FeatureGeo): string => {
    const s = porUbigeo.get(d.u);
    if (!s) return `<b>${d.n}</b><br/><i>Sin mesas en el padrón</i>`;
    const falta =
      s.faltan > 0
        ? `<span style="color:#C21C16;font-weight:600">faltan ${fmt(s.faltan)}</span>`
        : `<span style="color:#0E7A4A;font-weight:600">completo</span>`;
    return (
      `<b>${d.n}</b> <span style="color:#6E6E73">(${s.provincia})</span>` +
      `<br/>Mesas con personero: ${fmt(s.cubiertas)}/${fmt(s.mesas)}` +
      `<br/>${falta} · ${s.cobertura.toFixed(1)} % cubierto`
    );
  };

  const sel = seleccion ? porUbigeo.get(seleccion) : undefined;

  return (
    <div className="relative w-full overflow-hidden">
      <MapContainer
        center={[-16.2, -71.7]}
        zoom={8}
        zoomSnap={0.25}
        zoomDelta={0.5}
        style={{ height: alto, width: "100%", background: "#F5F5F7" }}
        scrollWheelZoom={false}
        attributionControl={false}
      >
        <Enfoque
          objetivo={objetivo}
          llave={`${provNorm}-${modo}-${seleccion}`}
          /* Un distrito elegido necesita aire alrededor para no perder el contexto. */
          padding={distritoSelGeo ? [64, 64] : [16, 16]}
        />
        <GeoJSON
          key={`cobertura-${modo}-${provNorm}-${seleccion}-${resaltados ? resaltados.size : "all"}`}
          data={coleccion}
          style={(f) => estilo((f?.properties ?? {}) as FeatureGeo)}
          onEachFeature={(feature, layer) => {
            const p = feature.properties as FeatureGeo;
            layer.bindTooltip(tooltip(p), { sticky: true });
            layer.on({
              click: () => onSeleccion(p.u === seleccion ? "" : p.u),
              mouseover: (e) => (e.target as L.Path).setStyle({ weight: 2, color: "#1D1D1F" }),
              mouseout: (e) =>
                (e.target as L.Path).setStyle({
                  weight: p.u === seleccion ? 2.5 : 0.8,
                  color: p.u === seleccion ? "#1D1D1F" : "#FFFFFF",
                }),
            });
          }}
        />
      </MapContainer>

      {/* Conmutador: las dos preguntas del mismo dato. */}
      <div className="absolute right-2 top-2 z-[400] flex overflow-hidden rounded-lg border border-[#D6D6D6] bg-white/95 shadow-sm">
        {(["faltan", "cobertura"] as Modo[]).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setModo(m)}
            className={`px-2.5 py-1.5 text-[11px] font-medium transition ${
              modo === m ? "bg-[#1D1D1F] text-white" : "text-[#48484A] hover:bg-[#F0F0F2]"
            }`}
          >
            {m === "faltan" ? "Faltan" : "Cobertura"}
          </button>
        ))}
      </div>

      {/* Leyenda de la rampa activa. */}
      <div className="absolute bottom-3 left-2 z-[400] rounded-lg border border-[#D6D6D6] bg-white/95 px-2.5 py-2 shadow-sm">
        <div className="mb-1 text-[10px] font-medium text-[#6E6E73]">
          {modo === "faltan" ? "Mesas sin personero" : "% de mesas cubiertas"}
        </div>
        {rampa.map((r) => (
          <div
            key={r.etiqueta}
            className="flex items-center gap-1.5 text-[10px] font-medium text-[#48484A]"
          >
            <span className="h-2.5 w-4 rounded-sm" style={{ background: r.color }} />
            {r.etiqueta}
          </div>
        ))}
      </div>

      {/* Ficha del distrito elegido: el mismo dato del tooltip, pero fijo. */}
      {sel ? (
        <div className="absolute bottom-3 right-2 z-[400] w-[190px] rounded-lg border border-[#D6D6D6] bg-white/95 px-3 py-2 shadow-sm">
          <div className="flex items-start justify-between gap-2">
            <p className="min-w-0 truncate text-[11.5px] font-semibold text-[#1D1D1F]">
              {sel.distrito}
            </p>
            <button
              type="button"
              onClick={() => onSeleccion("")}
              className="-mr-1 -mt-0.5 shrink-0 rounded p-0.5 text-[#86868B] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              aria-label="Cerrar la ficha del distrito"
            >
              ×
            </button>
          </div>
          <p className="mt-0.5 text-[10px] text-[#86868B]">{sel.provincia}</p>
          <p className="mt-1.5 font-mono text-[11px] tabular-nums text-[#6E6E73]">
            <b className="font-semibold text-[#1D1D1F]">{fmt(sel.cubiertas)}</b>/
            {fmt(sel.mesas)} mesas
          </p>
          <p
            className={`font-mono text-[11px] font-semibold tabular-nums ${
              sel.faltan > 0 ? "text-[#C21C16]" : "text-[#0E7A4A]"
            }`}
          >
            {sel.faltan > 0 ? `faltan ${fmt(sel.faltan)}` : "completo"}
            <span className="ml-1.5 font-normal text-[#86868B]">
              {sel.cobertura.toFixed(1)} %
            </span>
          </p>
        </div>
      ) : null}
    </div>
  );
}
