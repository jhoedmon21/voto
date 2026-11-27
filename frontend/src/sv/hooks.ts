/* Hooks compartidos de la interfaz de la segunda vuelta.
 *
 * `useDialogo` concentra lo que todos los modales deben cumplir para ser
 * operables con teclado y lectores de pantalla: bloquear el scroll de fondo,
 * llevar el foco al diálogo, atrapar Tab/Shift+Tab y devolver el foco al
 * elemento que lo abrió. Así ningún modal nuevo repite (o olvida) la regla.
 */
import { useEffect, useRef, useState } from "react";

type RefElemento = { readonly current: HTMLElement | null };

const FOCALIZABLES = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "summary",
  '[tabindex]:not([tabindex="-1"])',
].join(",");

/** true en pantallas de escritorio (>= 1024 px, el mismo corte que Tailwind `lg`). */
export function useEsEscritorio(): boolean {
  const [es, setEs] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(min-width: 1024px)").matches
  );

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const alCambiar = () => setEs(mq.matches);
    alCambiar();
    mq.addEventListener("change", alCambiar);
    return () => mq.removeEventListener("change", alCambiar);
  }, []);

  return es;
}

export function useDialogo({
  activo = true,
  contenedor,
  inicial,
  onCerrar,
  manejarEscape = true,
}: {
  /** Permite reutilizar el hook en paneles que sólo son modales en móvil. */
  activo?: boolean;
  contenedor: RefElemento;
  /** Elemento que recibe el foco al abrir. Por defecto, el primero focalizable. */
  inicial?: RefElemento;
  onCerrar: () => void;
  /** Algunos diálogos (modo pantalla) gestionan Escape por su cuenta. */
  manejarEscape?: boolean;
}) {
  const cerrarRef = useRef(onCerrar);
  const escapeRef = useRef(manejarEscape);

  useEffect(() => {
    cerrarRef.current = onCerrar;
    escapeRef.current = manejarEscape;
  }, [onCerrar, manejarEscape]);

  useEffect(() => {
    if (!activo) return;

    const previo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const overflowPrevio = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const raiz = contenedor.current;
    const primerFoco =
      inicial?.current ?? raiz?.querySelector<HTMLElement>(FOCALIZABLES) ?? raiz;
    // Esperar al frame de montaje evita que el navegador devuelva el foco al body.
    const temporizador = window.setTimeout(() => primerFoco?.focus(), 0);

    const alTeclear = (e: KeyboardEvent) => {
      if (e.key === "Escape" && escapeRef.current) {
        e.preventDefault();
        e.stopPropagation();
        cerrarRef.current();
        return;
      }
      if (e.key !== "Tab" || !raiz) return;

      const lista = Array.from(raiz.querySelectorAll<HTMLElement>(FOCALIZABLES)).filter(
        (el) => !el.hasAttribute("disabled") && el.getClientRects().length > 0
      );

      if (lista.length === 0) {
        e.preventDefault();
        raiz.focus();
        return;
      }

      const primero = lista[0];
      const ultimo = lista[lista.length - 1];
      const foco = document.activeElement;

      if (e.shiftKey && (foco === primero || foco === raiz)) {
        e.preventDefault();
        ultimo.focus();
      } else if (!e.shiftKey && foco === ultimo) {
        e.preventDefault();
        primero.focus();
      }
    };

    document.addEventListener("keydown", alTeclear, true);

    return () => {
      window.clearTimeout(temporizador);
      document.removeEventListener("keydown", alTeclear, true);
      document.body.style.overflow = overflowPrevio;
      previo?.focus?.();
    };
  }, [activo, contenedor, inicial]);
}
