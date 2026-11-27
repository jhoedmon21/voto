/* Cabecera de pantalla.
 *
 * Todas las pestañas se anuncian igual: antetítulo, titular, una línea de
 * contexto y, a la derecha, las acciones de la pantalla. Sin esto cada pestaña
 * empezaba en un punto distinto —unas con titular, otras directamente con una
 * tarjeta— y la aplicación se leía como cinco productos pegados.
 */
import type { ReactNode } from "react";

interface Props {
  kicker: string;
  titulo: string;
  descripcion: ReactNode;
  acciones?: ReactNode;
}

export default function EncabezadoPagina({ kicker, titulo, descripcion, acciones }: Props) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <p className="fa-kicker">{kicker}</p>
        <h1 className="fa-display mt-2.5 text-[28px] text-[#1D1D1F] sm:text-[34px]">{titulo}</h1>
        <p className="mt-2 max-w-2xl text-[13.5px] leading-[1.5] text-[#6E6E73]">{descripcion}</p>
      </div>
      {acciones ? (
        <div className="flex flex-wrap items-center gap-2">{acciones}</div>
      ) : null}
    </header>
  );
}
