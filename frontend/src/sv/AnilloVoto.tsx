/* Anillo de porcentaje de una fórmula.
 *
 * El arco se llena con el porcentaje real de votos válidos, no con una mitad
 * decorativa: en el duelo y en la pantalla de proyección el anillo y la cifra
 * dicen exactamente lo mismo. El trazo se anima cuando cambia el dato y la
 * animación se desactiva con `prefers-reduced-motion`.
 */
import type { ReactNode } from "react";

interface Props {
  pct: number;
  color: string;
  /** Tamaño y forma se controlan desde el contenedor (ej. h-24 w-24). */
  className?: string;
  track?: string;
  stroke?: number;
  /** Marca en el aro (0–100): la mayoría, el umbral, la meta. */
  marca?: number;
  marcaColor?: string;
  /** Margen del contenido respecto al aro, en % del diámetro. */
  inset?: number;
  children?: ReactNode;
}

const RADIO = 47;
const CIRCUNFERENCIA = 2 * Math.PI * RADIO;

export default function AnilloVoto({
  pct,
  color,
  className = "h-24 w-24",
  track = "#E8E8ED",
  stroke = 3.5,
  marca,
  marcaColor = "rgba(255,255,255,0.55)",
  inset = 7,
  children,
}: Props) {
  const avance = Math.max(0, Math.min(100, pct)) / 100;
  /* La marca se dibuja en el mismo sistema girado del arco: el ángulo 0 cae a
   * las 3 en punto antes del -rotate-90, así que basta con el coseno/seno.
   * El extremo exterior se recorta a 49.5 para que el trazo grueso no salga del
   * viewBox y la marca no aparezca partida. */
  const anguloMarca = marca == null ? null : (2 * Math.PI * Math.max(0, Math.min(100, marca))) / 100;
  const rInterior = Math.max(40, RADIO - stroke / 2 - 2.5);
  const rExterior = Math.min(49.5, RADIO + stroke / 2 + 2.5);

  return (
    <div className={`relative aspect-square shrink-0 ${className}`}>
      <svg
        viewBox="0 0 100 100"
        className="absolute inset-0 h-full w-full -rotate-90"
        aria-hidden="true"
      >
        <circle
          cx="50"
          cy="50"
          r={RADIO}
          fill="none"
          stroke={track}
          strokeWidth={stroke}
        />
        <circle
          cx="50"
          cy="50"
          r={RADIO}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={CIRCUNFERENCIA}
          strokeDashoffset={CIRCUNFERENCIA * (1 - avance)}
          style={{ transition: "stroke-dashoffset 700ms cubic-bezier(0.22, 1, 0.36, 1)" }}
        />
        {anguloMarca != null && (
          <line
            x1={50 + rInterior * Math.cos(anguloMarca)}
            y1={50 + rInterior * Math.sin(anguloMarca)}
            x2={50 + rExterior * Math.cos(anguloMarca)}
            y2={50 + rExterior * Math.sin(anguloMarca)}
            stroke={marcaColor}
            strokeWidth={1.8}
            strokeLinecap="round"
          />
        )}
      </svg>
      {/* `inset` deja el contenido contra el aro (el retrato del modo pantalla
          usa 6 para que el anillo toque la foto). */}
      <div className="absolute" style={{ inset: `${inset}%` }}>
        {children}
      </div>
    </div>
  );
}
