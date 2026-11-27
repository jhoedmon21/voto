/* Reparto del duelo en dos semicírculos enfrentados.
 *
 * Cada mitad es su propio medidor de 0 a 100 %: arranca en las seis en punto y
 * sube por su costado, de modo que la línea horizontal es exactamente el 50 %.
 * Así «pasó la mitad» —la mayoría simple del balotaje— se ve sin leer la cifra,
 * y las dos mitades quedan mirando hacia adentro, como los dos platos de una
 * balanza. La mitad izquierda llena por la izquierda y la derecha por la
 * derecha: nunca se cruzan.
 *
 * No se usa un solo anillo partido porque un anillo normal reparte la
 * circunferencia y obliga a leer dónde acaba un color y empieza el otro; acá
 * cada candidato tiene su propia escala completa y la comparación es de
 * alturas, no de longitudes.
 *
 * Sin votos las dos pistas quedan vacías: no se inventa un 50/50.
 */
const RADIO = 44;

function punto(grados: number): [number, number] {
  const rad = (grados * Math.PI) / 180;
  return [50 + RADIO * Math.cos(rad), 50 + RADIO * Math.sin(rad)];
}

/* Arco desde las seis en punto (90°) hasta la fracción pedida de su mitad.
 * Izquierda: el ángulo crece (90 → 270) y barre por el costado izquierdo.
 * Derecha: decrece (90 → -90) y barre por el derecho. */
function arco(lado: "izquierda" | "derecha", fraccion: number): string {
  const f = Math.max(0, Math.min(1, fraccion));
  const [x0, y0] = punto(90);
  const [x1, y1] = punto(lado === "izquierda" ? 90 + 180 * f : 90 - 180 * f);
  const sweep = lado === "izquierda" ? 1 : 0;
  return `M ${x0.toFixed(2)} ${y0.toFixed(2)} A ${RADIO} ${RADIO} 0 0 ${sweep} ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

/** Marca del 50 %: un trazo corto dentro del aro, en el eje horizontal.
 * Va hacia adentro para no confundirse con la pista, y cae justo donde
 * terminan los dos arcos cuando el reparto está empatado. */
function marcaMedio(lado: "izquierda" | "derecha"): [number, number][] {
  const grados = lado === "izquierda" ? 180 : 0;
  const [x, y] = punto(grados);
  const dx = (x - 50) / RADIO;
  const dy = (y - 50) / RADIO;
  const interior = RADIO - 9;
  const exterior = RADIO - 2.5;
  return [
    [50 + dx * interior, 50 + dy * interior],
    [50 + dx * exterior, 50 + dy * exterior],
  ];
}

interface Props {
  izquierda: { pct: number; color: string };
  derecha: { pct: number; color: string };
  className?: string;
  track?: string;
  /** Grosor del trazo, en unidades del viewBox (100 = diámetro). */
  stroke?: number;
  /** Dibuja el nivel del 50 % sobre las dos mitades. */
  marca50?: boolean;
}

export default function DueloSemicirculos({
  izquierda,
  derecha,
  className = "w-20",
  track = "#E8E8ED",
  stroke = 8,
  marca50 = true,
}: Props) {
  const lados = [
    { lado: "izquierda" as const, ...izquierda },
    { lado: "derecha" as const, ...derecha },
  ];

  return (
    <div
      className={`relative aspect-square shrink-0 ${className}`}
      role="img"
      aria-label={`Reparto de votos válidos: ${izquierda.pct.toFixed(1)} % y ${derecha.pct.toFixed(1)} %`}
    >
      <svg viewBox="0 0 100 100" className="h-full w-full" aria-hidden="true">
        {lados.map(({ lado, pct, color }) => (
          <g key={lado}>
            <path
              d={arco(lado, 1)}
              fill="none"
              stroke={track}
              strokeWidth={stroke}
              strokeLinecap="round"
            />
            {pct > 0 && (
              <path
                d={arco(lado, pct / 100)}
                fill="none"
                stroke={color}
                strokeWidth={stroke}
                strokeLinecap="round"
                style={{ transition: "d 700ms cubic-bezier(0.22, 1, 0.36, 1)" }}
              />
            )}
          </g>
        ))}

        {marca50 && (
          <>
            {/* Nivel del 50 %: la línea donde terminan los dos arcos cuando el
                duelo está empatado. Se dibuja dentro del aro, en gris de
                referencia, para no leerse como un dato. */}
            <line
              x1={18}
              y1={50}
              x2={82}
              y2={50}
              stroke="#D0D0D5"
              strokeWidth={1.4}
              strokeDasharray="2 3"
            />
            {lados.map(({ lado }) => {
              const [a, b] = marcaMedio(lado);
              return (
                <line
                  key={`marca-${lado}`}
                  x1={a[0]}
                  y1={a[1]}
                  x2={b[0]}
                  y2={b[1]}
                  stroke="#9A9AA0"
                  strokeWidth={2.2}
                  strokeLinecap="round"
                />
              );
            })}
          </>
        )}
      </svg>
    </div>
  );
}
