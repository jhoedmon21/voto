/* Armazón de la aplicación de SEGUNDA VUELTA.
 *
 * Galería: lienzo blanco, navegación en gris niebla separada por un filete de
 * un píxel y una cabecera translúcida que flota sobre el contenido. No hay
 * sombras ni degradados; la jerarquía la dan el aire y el tamaño del texto.
 *
 * La navegación vive en el hash (#sala, #actas…) para compartir enlaces y
 * conservar la pestaña al recargar.
 *
 * Criterio de distribución: el marco ocupa lo mínimo (260 px de riel y 56 px
 * de cabecera) y no repite a los candidatos; ellos son protagonistas dentro de
 * la sala de cómputo, no en la navegación.
 */
import { useEffect, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  ClipboardList,
  Download,
  FilePlus2,
  LayoutDashboard,
  LogOut,
  Map,
  MapPinned,
  Menu,
  Radio,
  RefreshCw,
  Scale,
  Smartphone,
  UserCheck,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import {
  logout,
  ROLES_GESTIONAN_USUARIOS,
  ROLES_VER_PERSONEROS,
  sesionGuardada,
} from "../api";
import type { SvAlcance, SvProcesoOut, SvTab, SvTotales } from "./types";

const fmt = (n: number) => n.toLocaleString("es-PE");

const NAV: Array<{
  id: SvTab;
  etiqueta: string;
  icono: LucideIcon;
}> = [
  { id: "sala", etiqueta: "Sala de cómputo", icono: LayoutDashboard },
  { id: "actas", etiqueta: "Actas", icono: ClipboardList },
  { id: "cobertura", etiqueta: "Cobertura", icono: MapPinned },
  { id: "personeros", etiqueta: "Personeros", icono: UserCheck },
  { id: "mapa", etiqueta: "Mapa", icono: Map },
  { id: "normas", etiqueta: "Normas ONPE", icono: Scale },
  { id: "usuarios", etiqueta: "Usuarios", icono: Users },
];

const GRUPOS: Array<{ etiqueta: string; ids: SvTab[] }> = [
  { etiqueta: "Cómputo", ids: ["sala", "actas"] },
  { etiqueta: "Territorio", ids: ["cobertura", "personeros", "mapa"] },
  { etiqueta: "Sistema", ids: ["normas", "usuarios"] },
];

const TITULOS: Record<SvTab, [string, string]> = {
  sala: ["Sala de cómputo", "Resultado de la segunda elección regional · sólo votos válidos"],
  actas: ["Actas de la segunda vuelta", "Digitación, rectificación y evidencia fotográfica"],
  cobertura: ["Cobertura de actas", "Locales en cero y mesas que faltan contar"],
  personeros: ["Personeros", "Cobertura, equipo y coordinadores de colegio"],
  mapa: ["Mapa de ganadores", "Quién gana cada distrito y por cuánto"],
  normas: ["Normas ONPE", "Base legal, reglas del acta y checklist de la jornada"],
  usuarios: ["Usuarios y accesos", "Alta de usuarios, roles y alcance territorial"],
};

const FECHA_CORTA = new Intl.DateTimeFormat("es-PE", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

const ROL_CORTO: Record<string, string> = {
  SUPER_ADMIN: "Super Admin",
  DIGITADOR_GLOBAL: "Digitador Global",
  COORD_PROVINCIAL: "Coord. Provincial",
  RESPONSABLE_DISTRITAL: "Coord. Distrital",
  COORD_LOCAL: "Coord. Local",
  DELEGADO_MESA: "Delegado",
  PERSONERO: "Personero",
};

interface Props {
  tab: SvTab;
  onTab: (tab: SvTab) => void;
  proceso: SvProcesoOut;
  totales: SvTotales;
  /* Ámbito que aplicó el servidor: el coordinador debe ver sobre qué
     territorio está mirando, porque sus totales no son los de la región. */
  alcance?: SvAlcance | null;
  auto: boolean;
  onAuto: (valor: boolean) => void;
  onCargarActa: () => void;
  onRefresh: () => void;
  refrescando: boolean;
  children: ReactNode;
}

export default function SvShell({
  tab,
  onTab,
  proceso,
  totales,
  alcance,
  auto,
  onAuto,
  onCargarActa,
  onRefresh,
  refrescando,
  children,
}: Props) {
  const [abierto, setAbierto] = useState(false);
  const usuario = sesionGuardada()?.usuario;
  const puedeUsuarios = ROLES_GESTIONAN_USUARIOS.includes(usuario?.rol ?? "");
  const puedePersoneros = ROLES_VER_PERSONEROS.includes(usuario?.rol ?? "");
  const nav = NAV.filter(
    (item) =>
      (item.id !== "usuarios" || puedeUsuarios) &&
      (item.id !== "personeros" || puedePersoneros)
  );
  const [titulo] = TITULOS[tab];
  const p = proceso.proceso;
  const pctActas = Math.min(100, Math.max(0, totales.avance_actas));

  useEffect(() => {
    if (!abierto) return;
    const cerrar = (e: KeyboardEvent) => {
      if (e.key === "Escape") setAbierto(false);
    };
    window.addEventListener("keydown", cerrar);
    return () => window.removeEventListener("keydown", cerrar);
  }, [abierto]);

  const salir = () => {
    void logout().finally(() => window.location.reload());
  };

  return (
    <div className="min-h-screen bg-[#F6F6F7] font-sans text-[#1D1D1F] antialiased">
      <a
        href="#contenido"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-full focus:bg-[#1D1D1F] focus:px-5 focus:py-2.5 focus:text-[12px] focus:font-medium focus:text-white"
      >
        Saltar al contenido
      </a>

      {abierto && (
        <button
          type="button"
          aria-label="Cerrar menú"
          onClick={() => setAbierto(false)}
          className="fixed inset-0 z-40 bg-[#1D1D1F]/25 backdrop-blur-[2px] lg:hidden"
        />
      )}

      {/* ---------------------------------------------------------------- */}
      {/* Navegación: gris niebla, selección en blanco                      */}
      {/* ---------------------------------------------------------------- */}
      <aside
        aria-label="Navegación principal"
        className={`fixed inset-y-0 left-0 z-50 flex w-[252px] flex-col border-r border-[#E4E4E8] bg-white transition-transform duration-200 lg:translate-x-0 ${
          abierto ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-16 shrink-0 items-center gap-2.5 px-4">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-[9px] bg-white p-1">
            <img
              src="/logo-fuerza-arequipena.png"
              alt="Fuerza Arequipeña"
              width={32}
              height={32}
              className="h-full w-full object-contain"
            />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[13.5px] font-semibold leading-tight tracking-[-0.01em] text-[#1D1D1F]">
              Fuerza Arequipeña
            </p>
            <p className="mt-0.5 truncate text-[11px] leading-tight text-[#707070]">
              Cómputo 2026
            </p>
          </div>
          <button
            type="button"
            onClick={() => setAbierto(false)}
            aria-label="Cerrar menú"
            className="rounded-full p-2 text-[#707070] transition-colors hover:bg-black/[0.05] hover:text-[#1D1D1F] lg:hidden"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 pb-4 pt-2" aria-label="Principal">
          {GRUPOS.map((grupo) => {
            const items = nav.filter((item) => grupo.ids.includes(item.id));
            if (!items.length) return null;
            return (
              <div key={grupo.etiqueta} className="mb-7">
                <p className="mb-1.5 px-3 text-[11px] font-semibold text-[#707070]">
                  {grupo.etiqueta}
                </p>
                <div className="space-y-0.5">
                  {items.map((item) => {
                    const activo = tab === item.id;
                    const Icono = item.icono;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          onTab(item.id);
                          setAbierto(false);
                        }}
                        aria-current={activo ? "page" : undefined}
                        className={`flex h-[34px] w-full items-center gap-2.5 rounded-[10px] px-3 text-left text-[13px] transition-colors ${
                          activo
                            ? "bg-[#F1F1F3] font-semibold text-[#1D1D1F]"
                            : "font-normal text-[#48484A] hover:bg-black/[0.04] hover:text-[#1D1D1F]"
                        }`}
                      >
                        <Icono
                          size={16}
                          strokeWidth={activo ? 2 : 1.7}
                          aria-hidden="true"
                          className={activo ? "text-[#1D1D1F]" : "text-[#707070]"}
                        />
                        <span className="min-w-0 flex-1 truncate">{item.etiqueta}</span>
                        {item.id === "actas" && totales.pendientes > 0 && (
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${
                              activo
                                ? "bg-[#EC2D25] text-white"
                                : "bg-[#E8E8ED] text-[#6E6E73]"
                            }`}
                          >
                            {fmt(totales.pendientes)}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        <div className="border-t border-[#E8E8ED] p-3">
          <a
            href="/actas-sv.html"
            target="_blank"
            rel="noreferrer"
            className="flex h-9 items-center gap-2.5 rounded-[10px] px-3 text-[12.5px] font-medium text-[#C21C16] transition-colors hover:bg-white"
            title="Digitación del acta desde el celular, en el local de votación"
          >
            <Smartphone size={15} aria-hidden="true" />
            Acta móvil
            <ArrowUpRight size={13} aria-hidden="true" className="ml-auto" />
          </a>

          <div className="mt-1 rounded-[14px] bg-white p-2.5 ring-1 ring-black/[0.04]">
            <div className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#E8E8ED] text-[11px] font-semibold text-[#48484A]">
                {(usuario?.nombre_completo || "?").charAt(0).toUpperCase()}
              </span>
              <div className="min-w-0 flex-1">
                <p
                  className="truncate text-[12px] font-medium leading-tight text-[#1D1D1F]"
                  title={usuario?.nombre_completo ?? undefined}
                >
                  {usuario?.nombre_completo ?? "Sesión no iniciada"}
                </p>
                <p className="mt-0.5 truncate text-[11px] leading-tight text-[#707070]">
                  {ROL_CORTO[usuario?.rol ?? ""] ?? usuario?.rol ?? "—"}
                </p>
              </div>
              <button
                type="button"
                onClick={salir}
                title="Cerrar sesión"
                aria-label="Cerrar sesión"
                className="rounded-full p-1.5 text-[#707070] transition-colors hover:bg-[#FFF3F1] hover:text-[#C21C16]"
              >
                <LogOut size={15} aria-hidden="true" />
              </button>
            </div>
          </div>
          <p className="mt-2.5 px-1 text-[10px] leading-relaxed text-[#A1A1A6]">
            {p.fecha_jornada
              ? `${FECHA_CORTA.format(new Date(`${p.fecha_jornada}T12:00:00`))} · Ley N.º 27683`
              : "Ley N.º 27683 · mayoría simple"}
          </p>
        </div>
      </aside>

      {/* ---------------------------------------------------------------- */}
      {/* Columna principal                                                 */}
      {/* ---------------------------------------------------------------- */}
      <div className="lg:pl-[252px]">
        <header className="sticky top-0 z-30 border-b border-[#E4E4E8] bg-white/85 backdrop-blur-xl">
          <div className="mx-auto flex h-14 max-w-[1320px] items-center gap-3 px-4 sm:px-6 lg:px-10">
            <button
              type="button"
              onClick={() => setAbierto(true)}
              aria-label="Abrir menú"
              className="rounded-full p-2 text-[#48484A] transition-colors hover:bg-black/[0.05] lg:hidden"
            >
              <Menu size={19} aria-hidden="true" />
            </button>

            <div className="min-w-0 flex-1">
              {/* Sólo la ruta: el titular y la bajada los pone la propia
                  pantalla, para no decir lo mismo dos veces. */}
              <p className="flex items-center gap-1.5 text-[12px] text-[#86868B]">
                Cómputo
                <span aria-hidden className="text-[#C7C7CC]">/</span>
                <span className="truncate font-semibold text-[#1D1D1F]">{titulo}</span>
              </p>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <div className="hidden items-center gap-2.5 md:flex">
                <svg viewBox="0 0 36 36" className="h-7 w-7 -rotate-90" aria-hidden="true">
                  <circle cx="18" cy="18" r="15.9155" fill="none" stroke="#E8E8ED" strokeWidth="2.5" />
                  <circle
                    cx="18"
                    cy="18"
                    r="15.9155"
                    fill="none"
                    stroke="#EC2D25"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    pathLength={100}
                    strokeDasharray={`${pctActas} 100`}
                  />
                </svg>
                <div className="leading-none">
                  <p className="text-[11px] font-medium text-[#707070]">Actas</p>
                  <p className="mt-1 text-[12px] font-semibold tabular-nums text-[#1D1D1F]">
                    {pctActas.toFixed(1)} %
                    <span className="ml-1.5 font-normal text-[#707070]">
                      {fmt(totales.contabilizadas)}/{fmt(totales.padron)}
                    </span>
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => onAuto(!auto)}
                aria-pressed={auto}
                aria-label={auto ? "Desactivar actualización automática" : "Activar actualización automática"}
                title="Actualización automática cada 60 s"
                className={`flex h-8 items-center gap-1.5 rounded-full border px-3 text-[12px] font-medium transition-colors ${
                  auto
                    ? "border-[#0E7A4A]/25 bg-[#F0FAF4] text-[#0E7A4A]"
                    : "border-[#D6D6D6] text-[#6E6E73] hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
                }`}
              >
                <Radio size={13} aria-hidden="true" className={auto ? "animate-pulse" : ""} />
                <span className="hidden sm:inline">{auto ? "En vivo" : "Manual"}</span>
              </button>

              <button
                type="button"
                onClick={onRefresh}
                disabled={refrescando}
                aria-busy={refrescando}
                aria-label="Actualizar datos"
                title="Actualizar ahora"
                className="flex h-8 w-8 items-center justify-center rounded-full border border-[#D6D6D6] text-[#48484A] transition-colors hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
              >
                <RefreshCw size={14} aria-hidden="true" className={refrescando ? "animate-spin" : ""} />
              </button>

              <button
                type="button"
                onClick={onCargarActa}
                title="Cargar el acta de una mesa"
                aria-label="Cargar el acta de una mesa"
                className="flex h-8 items-center gap-1.5 rounded-full bg-[#D0201A] px-3.5 text-[12px] font-medium text-white transition-colors hover:bg-[#B31A14] active:bg-[#9E1410]"
              >
                <FilePlus2 size={14} aria-hidden="true" />
                <span className="hidden md:inline">Cargar acta</span>
              </button>

              <a
                href="/api/sv/export/actas.csv"
                title="Descargar todas las actas en CSV (acta de cómputo y JEE)"
                aria-label="Descargar actas en CSV"
                className="hidden h-8 w-8 items-center justify-center rounded-full border border-[#D6D6D6] text-[#48484A] transition-colors hover:border-[#C7C7CC] hover:text-[#1D1D1F] sm:flex"
              >
                <Download size={14} aria-hidden="true" />
              </a>
            </div>
          </div>

          <div className="h-px w-full bg-[#F0F0F2] md:hidden">
            <div
              className="h-full bg-[#EC2D25] transition-all duration-700"
              style={{ width: `${pctActas}%` }}
            />
          </div>
        </header>

        {alcance && alcance.alcance !== "TOTAL" && (
          <div
            className={`border-b ${
              alcance.alcance === "SIN_LOCAL" || alcance.alcance === "SIN_ALCANCE"
                ? "border-[#F2D3D0] bg-[#FDF3F2]"
                : "border-[#E4E4E8] bg-[#F4F4F6]"
            }`}
          >
            {/* El coordinador ve cifras distintas de las de la sala general:
                se le dice arriba, con su territorio, en vez de dejarlo
                comparando con un total que no le corresponde. */}
            <div
              className={`mx-auto flex max-w-[1320px] items-start gap-2 px-4 py-2 text-[11.5px] leading-snug sm:px-6 lg:px-10 ${
                alcance.alcance === "SIN_LOCAL" || alcance.alcance === "SIN_ALCANCE"
                  ? "text-[#A82B24]"
                  : "text-[#48484A]"
              }`}
            >
              <MapPinned size={13} aria-hidden="true" className="mt-[1px] shrink-0" />
              <span>
                <b className="font-semibold">Ves sólo tu ámbito:</b>{" "}
                {alcance.etiqueta}.
                {alcance.alcance === "SIN_LOCAL" || alcance.alcance === "SIN_ALCANCE"
                  ? " Tu cuenta todavía no tiene territorio asignado, así que el tablero no muestra datos. Pedile al administrador que te asigne tu distrito o tu colegio."
                  : " Los totales de la región no están a tu alcance."}
              </span>
            </div>
          </div>
        )}

        {p.modo === "DEMO" && (
          <div className="border-b border-[#F0E3C0] bg-[#FFF8E6]">
            <div className="mx-auto flex max-w-[1320px] items-center gap-2 px-4 py-2.5 text-[12px] text-[#7A5410] sm:px-6 lg:px-10">
              <AlertTriangle size={13} aria-hidden="true" className="shrink-0" />
              <span>
                Modo demo · votos simulados sobre el padrón real de Arequipa. No son resultados
                oficiales de la ONPE.
              </span>
            </div>
          </div>
        )}

        <main
          id="contenido"
          tabIndex={-1}
          className="mx-auto max-w-[1320px] px-4 py-7 sm:px-6 lg:px-10 lg:py-9"
        >
          {children}
        </main>
      </div>
    </div>
  );
}
