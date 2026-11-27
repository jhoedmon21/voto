/* Estado de navegación en el hash.
 *
 * La pestaña y los filtros viven en la URL (`#actas?estado=PENDIENTE&page=2`)
 * para que recargar, compartir el enlace y Atrás/Adelante reproduzcan la misma
 * vista. Es el mismo contrato que ya usaba la navegación por pestañas.
 */
export interface HashApp {
  tab: string;
  params: URLSearchParams;
}

export function leerHash(): HashApp {
  const crudo = (window.location.hash || "").replace(/^#\/?/, "");
  const [tab, consulta = ""] = crudo.split("?");
  return {
    tab: tab.toLowerCase(),
    params: new URLSearchParams(consulta),
  };
}

export function escribirHash(
  tab: string,
  params?: URLSearchParams,
  reemplazar = true
): void {
  const consulta = params?.toString() ?? "";
  const destino = `#${tab}${consulta ? `?${consulta}` : ""}`;
  if (window.location.hash === destino) return;
  if (reemplazar) {
    window.history.replaceState(null, "", destino);
  } else {
    window.history.pushState(null, "", destino);
  }
}
