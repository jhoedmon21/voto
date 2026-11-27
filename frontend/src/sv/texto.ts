/* Normalización de texto para comparar topónimos.
 *
 * Las capas INEI traen los nombres sin tildes («CAMANA», «LA UNION») y la base
 * de datos los trae acentuados («Camaná», «La Unión»). Comparar las cadenas
 * tal cual falla en silencio: el filtro por provincia no encuentra la capa y
 * el mapa termina atenuando todo. Se comparan siempre normalizados.
 */
export const normalizar = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
