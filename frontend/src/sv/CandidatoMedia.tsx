/* Retrato y símbolo oficial de una fórmula de la segunda vuelta.
 *
 * La foto y el logo vienen de `/storage` (material descargado del JNE), así
 * que la interfaz no depende de la red externa el día de la jornada. Ambos
 * componentes degradan a un monograma legible si el archivo no está: el
 * tablero nunca queda con imágenes rotas.
 *
 * Regla visual del balotaje: **el partido identifica, el retrato reconoce**.
 * - En las **actas** no va retrato: la fila lleva el símbolo del partido, que es
 *   lo que está impreso en la cédula.
 * - En la **portada de sesión y en la sala de cómputo** el retrato va pequeño y
 *   rectangular, con el símbolo del partido como cuño en la esquina.
 * - El **modo pantalla** es la excepción circular: ahí el aro del porcentaje es
 *   el dato y el retrato puede ser grande.
 * En todos los casos el recorte ancla arriba (`object-top`): las fotos del JNE
 * son carné 4:5 y lo que no puede perderse es la cara.
 */
import { useState, type CSSProperties } from "react";

export interface CandidatoMedia {
  nombre: string;
  organizacion: string;
  foto_url: string | null;
  symbol: string | null;
  color: string;
  /** Monograma alternativo para el retrato cuando no hay foto. */
  iniciales?: string;
}

function iniciales(nombre: string): string {
  return nombre
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p.charAt(0))
    .join("")
    .toUpperCase();
}

function sigla(organizacion: string): string {
  return organizacion
    .replace(/\s*[-·]\s*AN$/i, "")
    .split(/\s+/)
    .map((p) => p.charAt(0))
    .slice(0, 2)
    .join("");
}

function rgb(hex: string): [number, number, number] | null {
  const limpio = hex.trim().replace("#", "");
  if (!/^[0-9a-f]{6}$/i.test(limpio)) return null;
  return [
    parseInt(limpio.slice(0, 2), 16),
    parseInt(limpio.slice(2, 4), 16),
    parseInt(limpio.slice(4, 6), 16),
  ];
}

/** Mezcla un color hex con otro destino (0 = original, 1 = destino). */
export function mezclarColor(color: string, destino: string, peso: number): string {
  const a = rgb(color);
  const b = rgb(destino);
  if (!a || !b) return color;
  const p = Math.min(1, Math.max(0, peso));
  const canal = (i: number) =>
    Math.round(a[i] * (1 - p) + b[i] * p)
      .toString(16)
      .padStart(2, "0");
  return `#${canal(0)}${canal(1)}${canal(2)}`.toUpperCase();
}

/** Vuelve el color legible como texto sobre papel claro. */
export function tintaCandidato(color: string): string {
  return mezclarColor(color, "#1D1D1F", 0.28);
}

/** Vuelve el color legible como texto sobre el panel oscuro. */
export function brilloCandidato(color: string): string {
  return mezclarColor(color, "#FFFFFF", 0.3);
}

/** El color de la fórmula con transparencia, para halos y veladuras. */
export function veloCandidato(color: string, alfa = 0.14): string {
  const c = rgb(color);
  if (!c) return `rgba(134,134,139,${alfa})`;
  return `rgba(${c[0]},${c[1]},${c[2]},${alfa})`;
}

/** Anillo doble del retrato: color de la fórmula + halo neutro. */
export function anilloCandidato(color: string): CSSProperties {
  return {
    boxShadow: `0 0 0 3px ${color}, 0 0 0 6px rgba(255,255,255,0.08)`,
  };
}

export function FotoCandidato({
  c,
  className = "",
  imgClassName = "",
  style,
  prioridad = false,
}: {
  c: CandidatoMedia;
  className?: string;
  imgClassName?: string;
  style?: CSSProperties;
  /** El retrato del duelo está sobre el pliegue: no debe esperar al scroll. */
  prioridad?: boolean;
}) {
  const [falla, setFalla] = useState(false);

  if (!c.foto_url || falla) {
    return (
      <span
        className={`flex items-center justify-center bg-[#F0F0F2] font-serif text-2xl font-semibold text-[#6E6E73] ${className}`}
        style={{ ...style, background: mezclarColor(c.color, "#F5F5F7", 0.9) }}
        aria-label={`Retrato de ${c.nombre}`}
        role="img"
      >
        {c.iniciales ?? iniciales(c.nombre)}
      </span>
    );
  }

  return (
    <span className={`block overflow-hidden bg-[#F0F0F2] ${className}`} style={style}>
      <img
        src={c.foto_url}
        alt={`Retrato de ${c.nombre}`}
        width={480}
        height={600}
        loading={prioridad ? "eager" : "lazy"}
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        {...({ fetchpriority: prioridad ? "high" : "auto" } as any)}
        onError={() => setFalla(true)}
        decoding="async"
        className={`h-full w-full object-cover object-top ${imgClassName}`}
      />
    </span>
  );
}

export function SimboloPartido({
  c,
  className = "",
  style,
}: {
  c: CandidatoMedia;
  className?: string;
  style?: CSSProperties;
}) {
  const [falla, setFalla] = useState(false);

  if (!c.symbol || falla) {
    return (
      <span
        className={`flex items-center justify-center text-[10px] font-semibold text-white ${className}`}
        style={{ ...style, background: c.color }}
        aria-label={c.organizacion}
        role="img"
      >
        {sigla(c.organizacion) || c.organizacion.charAt(0)}
      </span>
    );
  }

  return (
    <span
      className={`flex items-center justify-center bg-white ${className}`}
      style={style}
    >
      <img
        src={c.symbol}
        alt={`Símbolo de ${c.organizacion}`}
        width={96}
        height={96}
        loading="lazy"
        onError={() => setFalla(true)}
        className="h-full w-full object-contain"
      />
    </span>
  );
}
