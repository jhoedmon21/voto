/* Encuadre de un mapa Leaflet sobre una silueta (región, provincia o distrito).
 *
 * Leaflet mide el contenedor al montar; si el panel aún no tiene tamaño (una
 * pestaña recién abierta, un acordeón cerrado) el mapa queda en 8x8 px y el
 * encuadre sale mal. Por eso se reintenta hasta que el contenedor tenga un
 * tamaño real. Vive aparte porque lo usan el mapa de ganadores y el de
 * cobertura de personeros.
 */
import { useEffect } from "react";
import { useMap } from "react-leaflet";
import L from "leaflet";
import type { GeoJsonObject, Geometry } from "geojson";

export default function Enfoque({
  objetivo,
  llave,
  padding = [16, 16],
}: {
  objetivo: Geometry | null;
  llave: string;
  /** Margen en px alrededor de la silueta; un distrito necesita más que la región. */
  padding?: [number, number];
}) {
  const map = useMap();
  const margen = padding.join(",");
  useEffect(() => {
    if (!objetivo) return;
    let cancelado = false;
    let intentos = 0;

    const aplicar = () => {
      if (cancelado) return;
      map.invalidateSize();
      const tam = map.getSize();
      if (tam.x > 60 && tam.y > 60) {
        const capa = L.geoJSON(
          { type: "Feature", geometry: objetivo, properties: {} } as unknown as GeoJsonObject
        );
        const b = capa.getBounds();
        if (b.isValid()) map.fitBounds(b, { padding, animate: false });
        return;
      }
      if (intentos++ < 25) setTimeout(aplicar, 80);
    };
    aplicar();
    return () => {
      cancelado = true;
    };
    // `margen` entra en las dependencias porque `padding` es un arreglo nuevo
    // en cada render: comparar el arreglo dispararía el encuadre sin fin.
  }, [llave, objetivo, map, margen]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
