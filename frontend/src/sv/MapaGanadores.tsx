/* Mapa coroplético de la segunda vuelta: quién gana cada distrito y con
 * cuánto, o el avance de actas. Usa las capas vectoriales INEI que ya genera
 * `backend/tools/generar_geo_arequipa.py` (ubigeo en la propiedad `u`). */
import { useEffect, useMemo, useState } from "react";
import { GeoJSON, MapContainer } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { GeoJsonObject, Geometry } from "geojson";
import Enfoque from "./MapaEnfoque";
import type { SvCandidatoResultado, SvDistritoMapa } from "./types";
import { tintaCandidato } from "./CandidatoMedia";

interface FeatureGeo {
  u: string;
  n: string;
  pv?: string;
  pvn?: string;
  geo: Geometry;
}
interface DatosGeo {
  region: FeatureGeo | null;
  provincias: FeatureGeo[];
  distritos: FeatureGeo[];
}

type Modo = "ganador" | "avance";

const RAMPA_AVANCE = [
  { hasta: 0, color: "#F0F0F2", etiqueta: "0 %" },
  { hasta: 50, color: "#C7C7CC", etiqueta: "1–50 %" },
  { hasta: 80, color: "#86868B", etiqueta: "51–80 %" },
  { hasta: 99.9, color: "#48484A", etiqueta: "81–99 %" },
  { hasta: 100, color: "#1D1D1F", etiqueta: "100 %" },
];

function colorAvance(avance: number): string {
  for (const r of RAMPA_AVANCE) if (avance <= r.hasta) return r.color;
  return "#1D1D1F";
}

interface Props {
  datos: SvDistritoMapa[];
  candidatos: SvCandidatoResultado[];
  seleccion: string;
  onSeleccion: (ubigeo: string) => void;
  alto?: string;
}

export default function MapaGanadores({
  datos, candidatos, seleccion, onSeleccion, alto = "100%",
}: Props) {
  const [geo, setGeo] = useState<DatosGeo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [modo, setModo] = useState<Modo>("ganador");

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
    const m = new Map<string, SvDistritoMapa>();
    for (const d of datos) m.set(d.ubigeo, d);
    return m;
  }, [datos]);

  const colorPorCandidato = useMemo(() => {
    const m = new Map<number, string>();
    for (const c of candidatos) m.set(c.candidato_id, c.color);
    return m;
  }, [candidatos]);

  const conteoGanadores = useMemo(() => {
    const m = new Map<number, number>();
    for (const d of datos) {
      if (!d.ganador) continue;
      m.set(d.ganador.candidato_id, (m.get(d.ganador.candidato_id) ?? 0) + 1);
    }
    return m;
  }, [datos]);

  if (error) {
    return (
      <div className="flex h-full items-center justify-center p-6 text-center text-[12px] font-medium text-[#A82B24]">
        No se pudo cargar el mapa: {error}
      </div>
    );
  }
  if (!geo) {
    return (
      <div className="flex h-full items-center justify-center p-6 text-[12px] text-[#6E6E73]">
        Cargando capas geográficas…
      </div>
    );
  }

  const distritoSel = geo.distritos.find((d) => d.u === seleccion) ?? null;
  const objetivo = distritoSel?.geo ?? geo.region?.geo ?? null;
  const features = geo.distritos.map((d) => ({
    type: "Feature" as const,
    properties: d,
    geometry: d.geo,
  }));
  const coleccion = { type: "FeatureCollection", features } as unknown as GeoJsonObject;

  const estilo = (d: FeatureGeo): L.PathOptions => {
    const s = porUbigeo.get(d.u);
    const sel = d.u === seleccion;
    const relleno = modo === "ganador"
      ? (s?.ganador ? colorPorCandidato.get(s.ganador.candidato_id) ?? "#C7C7CC" : "#F0F0F2")
      : colorAvance(s?.avance ?? 0);
    return {
      fillColor: relleno,
      fillOpacity: s ? (sel ? 0.95 : 0.8) : 0.35,
      color: sel ? "#1D1D1F" : "#FFFFFF",
      weight: sel ? 2.5 : 0.8,
    };
  };

  const tooltip = (d: FeatureGeo): string => {
    const s = porUbigeo.get(d.u);
    if (!s) return `<b>${d.n}</b><br/><i>Sin mesas en el padrón</i>`;
    const gan = s.ganador
      ? `<br/><span style="color:${tintaCandidato(colorPorCandidato.get(s.ganador.candidato_id) ?? "#48484A")};font-weight:600">● ${s.ganador.nombre.split(" ").slice(-2).join(" ")}: ${s.ganador.pct.toFixed(1)} %</span>`
      : "<br/><i>Sin votos contabilizados</i>";
    return (
      `<b>${d.n}</b> <span style="color:#6E6E73">(${s.provincia})</span>` +
      `<br/>Actas: ${s.contabilizadas}/${s.mesas} · ${s.avance.toFixed(0)} %` +
      gan
    );
  };

  return (
    <div className="relative h-full w-full">
      <MapContainer
        center={[-16.2, -71.7]}
        zoom={8}
        /* Zoom fraccionario: con niveles enteros el encuadre de Arequipa
           salta de 387 a 775 px y deja media pantalla vacía. */
        zoomSnap={0.25}
        zoomDelta={0.5}
        style={{ height: alto, width: "100%", background: "#F5F5F7" }}
        scrollWheelZoom={false}
        attributionControl={false}
      >
        <Enfoque objetivo={objetivo} llave={seleccion || "region"} />
        <GeoJSON
          key={`sv-${modo}-${seleccion}`}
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

      {/* Controles superpuestos al mapa: el conmutador arriba a la derecha y el
          avance de actas abajo a la derecha, para que no se pisen entre sí ni
          tapen la silueta de la región. */}
      <div className="absolute right-2 top-2 z-[400] flex overflow-hidden rounded-lg border border-[#D6D6D6] bg-white/95 shadow-sm">
        {(["ganador", "avance"] as Modo[]).map((m) => (
          <button
            key={m}
            onClick={() => setModo(m)}
            className={`px-2.5 py-1.5 text-[11px] font-medium transition ${
              modo === m ? "bg-[#1D1D1F] text-white" : "text-[#48484A] hover:bg-[#F0F0F2]"
            }`}
          >
            {m === "ganador" ? "Ganador" : "Avance"}
          </button>
        ))}
      </div>

      <span className="absolute bottom-3 right-2 z-[400] rounded-lg border border-[#D6D6D6] bg-white/95 px-2.5 py-1 font-mono text-[10px] tabular-nums text-[#6E6E73] shadow-sm">
        {datos.reduce((s, d) => s + d.contabilizadas, 0)}/
        {datos.reduce((s, d) => s + d.mesas, 0)} actas
      </span>

      <div className="absolute bottom-3 left-2 z-[400] rounded-lg border border-[#D6D6D6] bg-white/95 px-2.5 py-2 shadow-sm">
        {modo === "ganador" ? (
          <>
            <div className="mb-1 text-[10px] font-medium text-[#6E6E73]">
              Distritos ganados
            </div>
            {candidatos.map((c) => (
              <div key={c.candidato_id} className="flex items-center gap-1.5 text-[11px] font-medium text-[#424245]">
                <span className="h-2 w-2 rounded-full" style={{ background: c.color }} />
                {c.organizacion}
                <span className="ml-auto pl-2 font-mono text-[10px] tabular-nums text-[#6E6E73]">
                  {conteoGanadores.get(c.candidato_id) ?? 0}
                </span>
              </div>
            ))}
            <div className="mt-1 border-t border-[#D6D6D6] pt-1 text-[9px] text-[#707070]">
              109 distritos · clic para filtrar
            </div>
          </>
        ) : (
          <>
            <div className="mb-1 text-[10px] font-medium text-[#6E6E73]">
              Avance de actas
            </div>
            {RAMPA_AVANCE.map((r) => (
              <div key={r.etiqueta} className="flex items-center gap-1.5 text-[10px] font-medium text-[#48484A]">
                <span className="h-2.5 w-4 rounded-sm" style={{ background: r.color }} />
                {r.etiqueta}
              </div>
            ))}
          </>
        )}
      </div>

    </div>
  );
}
