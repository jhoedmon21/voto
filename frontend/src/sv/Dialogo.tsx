/* Diálogo modal reutilizable para la gestión de usuarios.
 *
 * Reemplaza a `window.prompt`: mantiene el foco dentro del diálogo, se puede
 * cerrar con Escape y con el botón de cerrar, y devuelve el foco al botón que
 * lo abrió. El pie permite agrupar las acciones sin que cada pantalla repita
 * la estructura.
 */
import { useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { useDialogo } from "./hooks";

interface Props {
  titulo: string;
  descripcion?: string;
  onCerrar: () => void;
  children: ReactNode;
  pie?: ReactNode;
}

export default function Dialogo({
  titulo,
  descripcion,
  onCerrar,
  children,
  pie,
}: Props) {
  const idTitulo = useId();
  const idBajada = useId();
  const raizRef = useRef<HTMLDivElement>(null);
  const cerrarRef = useRef<HTMLButtonElement>(null);

  useDialogo({ contenedor: raizRef, inicial: cerrarRef, onCerrar });

  return (
    <div
      className="fixed inset-0 z-[2100] flex items-end justify-center bg-[#1D1D1F]/40 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onClick={onCerrar}
      role="presentation"
    >
      <div
        ref={raizRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={idTitulo}
        aria-describedby={descripcion ? idBajada : undefined}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="max-h-[92vh] w-full max-w-md overflow-y-auto overscroll-contain rounded-t-2xl bg-white shadow-2xl outline-none sm:rounded-2xl"
      >
        <header className="flex items-start justify-between gap-3 border-b border-[#D6D6D6] px-5 py-3.5">
          <div className="min-w-0">
            <h2
              id={idTitulo}
              className="text-[15px] font-semibold tracking-[-0.01em] text-[#1D1D1F]"
            >
              {titulo}
            </h2>
            {descripcion && (
              <p id={idBajada} className="mt-1 text-[11px] leading-relaxed text-[#6E6E73]">
                {descripcion}
              </p>
            )}
          </div>
          <button
            ref={cerrarRef}
            type="button"
            onClick={onCerrar}
            aria-label="Cerrar"
            className="rounded-md p-1.5 text-[#6E6E73] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D1D1F]/20"
          >
            <X size={16} />
          </button>
        </header>

        <div className="px-5 py-4">{children}</div>

        {pie && (
          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-[#D6D6D6] bg-[#F5F5F7] px-5 py-3">
            {pie}
          </footer>
        )}
      </div>
    </div>
  );
}
