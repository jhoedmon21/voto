import { useState } from "react";
import { ArrowRight, Eye, EyeOff, LockKeyhole, ShieldCheck, X } from "lucide-react";
import { api, avisoSesion, login } from "./api";
import { SimboloPartido, type CandidatoMedia } from "./sv/CandidatoMedia";

/**
 * Portada de sesión: sin credenciales válidas no se ve el dashboard.
 * Si ya hay una sesión viva en localStorage (compartida con la PWA móvil),
 * renderiza los children directamente.
 *
 * Composición de galería: a la izquierda, el balotaje se presenta como una
 * portada blanca —titular grande, retratos y barra de color de cada fórmula—;
 * a la derecha, una tarjeta de 28 px sobre gris niebla con el formulario. Nada
 * de datos electorales aquí: la portada no filtra resultados antes de entrar.
 */

/* Material oficial servido por /storage (no depende del blob del JNE).
   Mismo orden que la cédula del balotaje: casilla 1 Huisa, casilla 2 Zegarra. */
const FINALISTAS: CandidatoMedia[] = [
  {
    nombre: "Jenry Huisa Calapuja",
    organizacion: "Ahora Nación",
    foto_url: "/storage/candidatos/candidato_72308954.jpg",
    symbol: "/storage/partidos/partido_ahora_nacion_an.png",
    color: "#C07A12",
  },
  {
    nombre: "Florentino Zegarra Tejada",
    organizacion: "Fuerza Arequipeña",
    foto_url: "/storage/candidatos/candidato_29276388.jpg",
    symbol: "/storage/partidos/partido_fuerza_arequipe_a.png",
    color: "#EC2D25",
  },
];

const apellidos = (nombre: string) =>
  nombre.trim().split(/\s+/).slice(-2).join(" ");
const primerApellido = (nombre: string) =>
  nombre.trim().split(/\s+/).slice(-2)[0] ?? nombre;

export default function LoginGate({ children }: { children: React.ReactNode }) {
  const [sesion, setSesion] = useState(() => api.sesionGuardada());
  const [email, setEmail] = useState("");
  const [clave, setClave] = useState("");
  const [verClave, setVerClave] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /* «Tu sesión venció…»: lo deja el cliente HTTP cuando recibe un 401. Se lee
   * una vez, para no repetirlo en cada recarga. */
  const [aviso, setAviso] = useState<string | null>(avisoSesion);
  const [cargando, setCargando] = useState(false);

  if (sesion) {
    return <>{children}</>;
  }

  const enviar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setAviso(null);
    setCargando(true);
    try {
      const s = await login(email, clave);
      setSesion(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo iniciar sesión");
    } finally {
      setCargando(false);
    }
  };

  return (
    <div className="min-h-screen bg-white font-sans text-[#1D1D1F] antialiased lg:grid lg:grid-cols-[1.06fr_0.94fr]">
      {/* ------------------------------------------------------------ */}
      {/* Portada institucional                                        */}
      {/* ------------------------------------------------------------ */}
      <section className="relative flex flex-col justify-between overflow-hidden bg-white px-5 pb-6 pt-5 sm:px-10 sm:pb-10 sm:pt-6 lg:border-r lg:border-[#E8E8ED] lg:px-14 lg:pb-12 lg:pt-9">
        <header className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-[10px] bg-[#F5F5F7] p-1.5">
              <img
                src="/logo-fuerza-arequipena.png"
                alt="Fuerza Arequipeña"
                width={40}
                height={40}
                className="h-full w-full object-contain"
              />
            </span>
            <div>
              <p className="text-[14px] font-semibold leading-tight tracking-[-0.01em] text-[#1D1D1F]">
                Fuerza Arequipeña
              </p>
              <p className="mt-0.5 text-[11.5px] leading-tight text-[#707070]">
                Cómputo electoral · Arequipa 2026
              </p>
            </div>
          </div>

          <span className="hidden items-center gap-1.5 rounded-full border border-[#D6D6D6] px-3 py-1.5 text-[11.5px] text-[#6E6E73] sm:flex">
            <ShieldCheck size={12} aria-hidden="true" className="text-[#A1A1A6]" />
            Acceso institucional
          </span>
        </header>

        <div className="relative mt-8 sm:mt-12 lg:mt-16">
          <p className="fa-kicker">Segunda elección regional</p>
          <h1 className="fa-display mt-3 max-w-[13ch] text-[38px] text-[#1D1D1F] sm:mt-4 sm:text-[52px] lg:text-[68px]">
            Dos fórmulas.
            <br />
            <span className="text-[#D0201A]">Una decisión.</span>
          </h1>
          <p className="mt-4 hidden max-w-[42ch] text-[15px] leading-[1.6] text-[#6E6E73] lg:block">
            Sala de cómputo del balotaje de Arequipa: digitación de actas,
            validación S0–S8 y resultados territoriales en un solo lugar.
          </p>

          <ul className="mt-6 grid grid-cols-2 gap-2.5 sm:mt-10 sm:block sm:divide-y sm:divide-[#E8E8ED] sm:border-y sm:border-[#E8E8ED]">
            {FINALISTAS.map((c, i) => (
              <li
                key={c.nombre}
                className="flex items-center gap-2 rounded-xl bg-[#F5F5F7] p-2.5 sm:gap-4 sm:rounded-none sm:bg-white sm:px-0 sm:py-4"
              >
                {/* El partido identifica: la portada no muestra retratos. */}
                <SimboloPartido
                  c={c}
                  className="h-12 w-12 shrink-0 rounded-[10px] p-1.5 ring-1 ring-[#E8E8ED] sm:h-16 sm:w-16 sm:rounded-[12px]"
                />
                <div className="min-w-0 flex-1">
                  <p className="hidden text-[11px] text-[#707070] sm:block">
                    Casilla {i + 1} · {c.organizacion}
                  </p>
                  <p className="mt-1 truncate text-[15px] font-semibold leading-tight text-[#1D1D1F] sm:hidden">
                    {primerApellido(c.nombre)}
                  </p>
                  <p className="mt-1 hidden truncate text-[22px] font-semibold leading-tight tracking-[-0.02em] text-[#1D1D1F] sm:block">
                    {apellidos(c.nombre)}
                  </p>
                  <p className="mt-0.5 hidden text-[12px] text-[#6E6E73] sm:block">
                    Gobernador regional
                  </p>
                </div>
                <span
                  aria-hidden
                  className="hidden h-10 w-1 shrink-0 rounded-full sm:block"
                  style={{ background: c.color }}
                />
              </li>
            ))}
          </ul>
        </div>

        <footer className="relative mt-8 hidden border-t border-[#E8E8ED] pt-4 sm:block lg:mt-12">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-[#707070]">
            <span className="flex items-center gap-1.5 text-[#48484A]">
              <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-[#EC2D25]" />
              Proceso en curso
            </span>
            <span>06 · dic · 2026</span>
            <span>109 distritos</span>
            <span>Ley 27683</span>
          </div>
        </footer>
      </section>

      {/* ------------------------------------------------------------ */}
      {/* Formulario de acceso                                         */}
      {/* ------------------------------------------------------------ */}
      <section className="flex items-center justify-center bg-[#F5F5F7] px-5 py-10 sm:px-8 sm:py-12 lg:px-10 lg:py-16">
        <div className="w-full max-w-[420px]">
          <div className="rounded-2xl bg-white px-6 pb-7 pt-7 sm:px-8 sm:pb-9 sm:pt-8">
            <p className="fa-kicker">Acceso restringido</p>
            <h2 className="fa-display mt-3 text-[32px] text-[#1D1D1F]">
              Iniciar sesión
            </h2>
            <p className="mt-2.5 text-[13.5px] leading-relaxed text-[#6E6E73]">
              Ingresá con las credenciales asignadas por el administrador de tu
              ámbito territorial.
            </p>

            {aviso && (
              <p
                role="status"
                className="mt-4 flex items-start gap-2 rounded-[12px] border border-[#EFE0C4] bg-[#FFF8E9] px-3.5 py-2.5 text-[12px] leading-relaxed text-[#8A5410]"
              >
                <span className="min-w-0 flex-1">{aviso}</span>
                <button
                  type="button"
                  onClick={() => setAviso(null)}
                  aria-label="Descartar aviso"
                  className="shrink-0 rounded p-0.5 text-[#8A5410] transition hover:bg-[#F5E9D2]"
                >
                  <X size={13} aria-hidden="true" />
                </button>
              </p>
            )}

            <form onSubmit={enviar} className="mt-7 space-y-4">
              <div>
                <label
                  className="mb-1.5 block text-[11.5px] font-medium text-[#6E6E73]"
                  htmlFor="login-email"
                >
                  Correo institucional
                </label>
                <input
                  id="login-email"
                  name="email"
                  type="email"
                  required
                  autoComplete="username"
                  spellCheck={false}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="usuario@computoarequipa.gob.pe"
                  className="h-11 w-full rounded-full border border-[#D6D6D6] bg-white px-4 text-[13.5px] text-[#1D1D1F] transition-colors placeholder:text-[#AEAEB2] hover:border-[#C7C7CC] focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
                />
              </div>
              <div>
                <label
                  className="mb-1.5 block text-[11.5px] font-medium text-[#6E6E73]"
                  htmlFor="login-clave"
                >
                  Contraseña
                </label>
                <div className="relative">
                  <input
                    id="login-clave"
                    name="password"
                    type={verClave ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={clave}
                    onChange={(e) => setClave(e.target.value)}
                    placeholder="••••••••"
                    className="h-11 w-full rounded-full border border-[#D6D6D6] bg-white pl-4 pr-12 text-[13.5px] tracking-wide text-[#1D1D1F] transition-colors placeholder:text-[#AEAEB2] hover:border-[#C7C7CC] focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
                  />
                  <button
                    type="button"
                    onClick={() => setVerClave((v) => !v)}
                    aria-label={verClave ? "Ocultar contraseña" : "Mostrar contraseña"}
                    aria-pressed={verClave}
                    className="absolute right-1 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-full text-[#707070] transition-colors hover:bg-black/[0.05] hover:text-[#1D1D1F]"
                  >
                    {verClave ? (
                      <EyeOff size={16} aria-hidden="true" />
                    ) : (
                      <Eye size={16} aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              {error && (
                <p
                  role="alert"
                  className="rounded-[12px] bg-[#FFF3F1] px-3.5 py-2.5 text-[12.5px] font-medium text-[#8A1611]"
                >
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={cargando}
                className="group flex h-11 w-full items-center justify-center gap-2 rounded-full bg-[#D0201A] text-[13.5px] font-medium text-white transition-colors hover:bg-[#B31A14] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F] focus-visible:ring-offset-2 active:bg-[#9E1410] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {cargando ? (
                  <>
                    <span
                      aria-hidden
                      className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white"
                    />
                    Ingresando…
                  </>
                ) : (
                  <>
                    Entrar al cómputo
                    <ArrowRight
                      size={15}
                      aria-hidden="true"
                      className="transition-transform group-hover:translate-x-0.5"
                    />
                  </>
                )}
              </button>
            </form>

            <div className="mt-6 flex gap-2.5 border-t border-[#E8E8ED] pt-5">
              <LockKeyhole
                size={14}
                aria-hidden="true"
                className="mt-0.5 shrink-0 text-[#AEAEB2]"
              />
              <p className="text-[11.5px] leading-relaxed text-[#6E6E73]">
                <span className="font-medium text-[#424245]">Acceso controlado.</span>{" "}
                No existe registro público. La sesión dura 12 horas y se cierra
                automáticamente al expirar.
              </p>
            </div>
          </div>

          <p className="mt-5 flex items-start justify-between gap-3 text-[11px] text-[#707070]">
            <span>Cómputo propio · no oficial ONPE</span>
            <span aria-hidden>FA · 2026</span>
          </p>
        </div>
      </section>
    </div>
  );
}
