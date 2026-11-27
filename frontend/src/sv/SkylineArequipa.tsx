/* Line-art de la Basílica Catedral de Arequipa para el modo pantalla.
 *
 * Es un telón de fondo, no un dato: se dibuja con trazos y se coloca a muy
 * baja opacidad para dar identidad sin competir con las cifras. Cualquier
 * detalle ornamental (arcos, columnas, torres) es una estilización, no un
 * plano arquitectónico.
 */
export default function SkylineArequipa({ className = "" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 1600 520"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
      preserveAspectRatio="xMidYMax slice"
    >
      <path d="M0 505H1600" />

      {/* Alas laterales */}
      <path d="M110 505V365H390V505" />
      <path d="M1210 505V365H1490V505" />
      <path d="M110 365H390" />
      <path d="M1210 365H1490" />
      <path d="M140 505V430a24 24 0 0 1 48 0v75" />
      <path d="M230 505V430a24 24 0 0 1 48 0v75" />
      <path d="M320 505V430a24 24 0 0 1 48 0v75" />
      <path d="M1240 505V430a24 24 0 0 1 48 0v75" />
      <path d="M1330 505V430a24 24 0 0 1 48 0v75" />
      <path d="M1420 505V430a24 24 0 0 1 48 0v75" />

      {/* Torres campanario */}
      <path d="M390 505V250H540V505" />
      <path d="M1060 505V250H1210V505" />
      <path d="M376 250H554" />
      <path d="M1046 250H1224" />
      <path d="M390 274H540" />
      <path d="M1060 274H1210" />
      <path d="M420 505V350a25 25 0 0 1 50 0v155" />
      <path d="M470 505V350a25 25 0 0 1 50 0v155" />
      <path d="M1090 505V350a25 25 0 0 1 50 0v155" />
      <path d="M1140 505V350a25 25 0 0 1 50 0v155" />
      <path d="M465 250V210M450 225H480" />
      <path d="M1135 250V210M1120 225H1150" />

      {/* Cuerpo central */}
      <path d="M540 505V285H1060V505" />
      <path d="M540 285L800 175L1060 285" />
      <path d="M580 285L800 198L1020 285" />
      <path d="M540 305H1060" />
      <path d="M800 175V135M786 150H814" />

      {/* Pilastras y arcos */}
      <path d="M560 305V505M650 305V505M740 305V505M860 305V505M950 305V505M1040 305V505" />
      <path d="M575 505V445a25 25 0 0 1 50 0v60" />
      <path d="M665 505V445a25 25 0 0 1 50 0v60" />
      <path d="M885 505V445a25 25 0 0 1 50 0v60" />
      <path d="M975 505V445a25 25 0 0 1 50 0v60" />
      <path d="M760 505V430a40 40 0 0 1 80 0v75" />
      <path d="M784 505V444a16 16 0 0 1 32 0v61" />
    </svg>
  );
}
