/* Ficha lateral de un personero: todo lo que hay de una persona en un panel.
 *
 * La lista del equipo responde «quién está acreditado»; esta ficha responde
 * «¿y esta persona?». Sin ella, la única acción por fila era mirar el DNI y no
 * había dónde ver el correo, el teléfono, el local ni las mesas juntas, ni
 * volver a subir una foto que falló el día del alta.
 *
 * No edita aquí mismo: los cambios de nombre, teléfono o estado los abre el
 * panel en su propio formulario, y el borrado pide confirmación aparte. Así la
 * ficha sigue siendo de sólo lectura y el gesto destructivo nunca está a un
 * clic de distancia de «Copiar datos».
 */
import { useEffect, useState } from "react";
import type { SvCargoCampo, SvCoordinador } from "./types";
import {
  Camera,
  Check,
  Copy,
  CreditCard,
  ImageOff,
  Loader2,
  MapPin,
  Pencil,
  Trash2,
  UserRound,
  X,
} from "lucide-react";

const fmt = (n: number) => n.toLocaleString("es-PE");

const fechaCorta = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleDateString("es-PE", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
    : "—";

/* Lo que la ficha necesita de la fila: la firma del alta más las presencias. */
export interface PersoneroFicha {
  usuario_id: number;
  nombre: string;
  nombres: string | null;
  apellidos: string | null;
  dni: string;
  email: string | null;
  telefono: string | null;
  activo: boolean;
  distrito: string | null;
  provincia: string | null;
  local: string | null;
  /* Coordinador del colegio, heredado del local donde están sus mesas. */
  coordinador_local?: SvCoordinador | null;
  /* Cargo en la jornada: cubre mesas o queda a cargo de un colegio. */
  cargo?: SvCargoCampo;
  /* Colegios que tiene a cargo (sólo el coordinador de local). */
  coordina_locales?: string[];
  mesas: number;
  mesas_numeros: string[];
  asignaciones: number;
  presencias: number;
  debe_cambiar_clave: boolean;
  foto_dni_url: string | null;
  foto_dni_reverso_url: string | null;
  dni_foto_registrada_at: string | null;
  creado_at: string | null;
}

interface Props {
  personero: PersoneroFicha;
  subiendo: string | null;
  onCerrar: () => void;
  onVerDni: () => void;
  onSubir: (cara: "anverso" | "reverso", archivo: File) => void;
  onEditar: () => void;
  onEliminar: () => void;
}

/* Una cara del DNI: la foto si existe, la zona de carga si falta. */
function CaraDni({
  titulo,
  url,
  subiendo,
  onVer,
  onArchivo,
}: {
  titulo: string;
  url: string | null;
  subiendo: boolean;
  onVer: () => void;
  onArchivo: (archivo: File) => void;
}) {
  if (url) {
    return (
      <figure className="min-w-0">
        <figcaption className="fa-label mb-1 block">{titulo}</figcaption>
        <div className="group relative overflow-hidden rounded-lg border border-[#E4E4E8] bg-[#F6F6F7]">
          <img
            src={url}
            alt={`DNI · ${titulo}`}
            className="h-[92px] w-full cursor-zoom-in object-cover"
            onClick={onVer}
          />
          <label className="absolute inset-x-1 bottom-1 flex h-6 cursor-pointer items-center justify-center gap-1 rounded-md bg-[#1D1D1F]/80 text-[10px] font-medium text-white opacity-0 transition group-hover:opacity-100 focus-within:opacity-100">
            <input
              type="file"
              accept="image/*"
              capture="environment"
              className="sr-only"
              disabled={subiendo}
              onChange={(e) => {
                const archivo = e.target.files?.[0];
                if (archivo) onArchivo(archivo);
                e.currentTarget.value = "";
              }}
            />
            {subiendo ? (
              <Loader2 size={11} className="animate-spin" />
            ) : (
              <Camera size={11} />
            )}
            Reemplazar
          </label>
        </div>
      </figure>
    );
  }
  return (
    <figure className="min-w-0">
      <figcaption className="fa-label mb-1 block">{titulo}</figcaption>
      <label
        className="flex h-[92px] cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-[#C7C7CC] bg-white text-[#707070] transition hover:border-[#1D1D1F] hover:text-[#1D1D1F]"
        title={`Subir ${titulo.toLowerCase()}`}
      >
        <input
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          disabled={subiendo}
          onChange={(e) => {
            const archivo = e.target.files?.[0];
            if (archivo) onArchivo(archivo);
            e.currentTarget.value = "";
          }}
        />
        {subiendo ? (
          <Loader2 size={15} className="animate-spin" />
        ) : (
          <>
            <ImageOff size={15} className="text-[#A1A1A6]" aria-hidden="true" />
            <span className="text-[10.5px] font-medium">Falta · subir</span>
          </>
        )}
      </label>
    </figure>
  );
}

export default function FichaPersonero({
  personero: p,
  subiendo,
  onCerrar,
  onVerDni,
  onSubir,
  onEditar,
  onEliminar,
}: Props) {
  const [copiado, setCopiado] = useState(false);
  const sinDni = !p.foto_dni_url && !p.foto_dni_reverso_url;

  useEffect(() => {
    if (!copiado) return;
    const t = setTimeout(() => setCopiado(false), 2000);
    return () => clearTimeout(t);
  }, [copiado]);

  const copiar = async () => {
    const lineas = [
      `${p.nombre} — DNI ${p.dni}`,
      p.email ? `Correo: ${p.email}` : null,
      p.telefono ? `Teléfono: ${p.telefono}` : null,
      `${p.distrito ?? p.provincia ?? "Sin distrito"}${p.local ? ` · ${p.local}` : ""}`,
      p.mesas_numeros.length
        ? `Mesas: ${p.mesas_numeros.join(", ")}`
        : "Sin mesas asignadas",
    ].filter(Boolean);
    try {
      await navigator.clipboard.writeText(lineas.join("\n"));
      setCopiado(true);
    } catch {
      /* sin portapapeles no se rompe la ficha */
    }
  };

  return (
    <div className="fixed inset-0 z-[70]">
      <div
        className="absolute inset-0 bg-[#1D1D1F]/35 backdrop-blur-[1.5px]"
        aria-hidden="true"
        onClick={onCerrar}
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Ficha de ${p.nombre}`}
        className="absolute inset-y-0 right-0 flex w-full max-w-[440px] flex-col bg-white shadow-[-18px_0_50px_rgba(0,0,0,0.14)]"
      >
        <header className="shrink-0 border-b border-[#E4E4E8] px-5 py-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="fa-label">
                {p.cargo === "COORDINADOR_LOCAL"
                  ? "Coordinador de local"
                  : "Personero"}
              </p>
              <h2 className="mt-0.5 truncate text-[16px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                {p.nombre}
              </h2>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-[11px] tabular-nums text-[#6E6E73]">
                  DNI {p.dni}
                </span>
                <span
                  className={`rounded border px-1.5 py-px text-[9.5px] font-medium ${
                    p.activo
                      ? "border-[#CFE0D6] bg-[#F1F8F4] text-[#0E7A4A]"
                      : "border-[#E4E4E8] bg-[#F6F6F7] text-[#6E6E73]"
                  }`}
                >
                  {p.activo ? "Activo" : "Inactivo"}
                </span>
                {p.debe_cambiar_clave && (
                  <span className="rounded border border-[#EFE0C4] bg-[#FFF8E9] px-1.5 py-px text-[9.5px] font-medium text-[#B26A00]">
                    Clave inicial
                  </span>
                )}
                {p.cargo === "COORDINADOR_LOCAL" && (
                  <span className="rounded border border-[#D6DCE8] bg-[#F2F5FA] px-1.5 py-px text-[9.5px] font-medium text-[#2E4A78]">
                    Coord. de local
                  </span>
                )}
              </div>
            </div>
            <button
              onClick={onCerrar}
              aria-label="Cerrar ficha"
              className="rounded-md p-1.5 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
            >
              <X size={16} />
            </button>
          </div>
        </header>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {/* Contacto y territorio: los dos bloques que se dictan por teléfono. */}
          <section aria-label="Contacto">
            <h3 className="fa-label">Contacto</h3>
            <dl className="mt-1.5 divide-y divide-[#F0F0F2]">
              <div className="flex items-baseline justify-between gap-3 py-1.5">
                <dt className="text-[11px] text-[#86868B]">Acceso</dt>
                <dd className="min-w-0 truncate text-right text-[11.5px] font-medium text-[#1D1D1F]">
                  {p.email || (
                    <span className="font-normal text-[#86868B]">
                      Sin cuenta (sólo registro)
                    </span>
                  )}
                </dd>
              </div>
              <div className="flex items-baseline justify-between gap-3 py-1.5">
                <dt className="text-[11px] text-[#86868B]">Cargo</dt>
                <dd className="text-right text-[11.5px] font-medium text-[#1D1D1F]">
                  {p.cargo === "COORDINADOR_LOCAL"
                    ? "Coordinador de local"
                    : "Personero de mesa"}
                </dd>
              </div>
              <div className="flex items-baseline justify-between gap-3 py-1.5">
                <dt className="text-[11px] text-[#86868B]">Teléfono</dt>
                <dd className="text-right text-[11.5px] font-medium tabular-nums text-[#1D1D1F]">
                  {p.telefono || "—"}
                </dd>
              </div>
              <div className="flex items-baseline justify-between gap-3 py-1.5">
                <dt className="text-[11px] text-[#86868B]">Alta</dt>
                <dd className="text-right text-[11.5px] font-medium text-[#1D1D1F]">
                  {fechaCorta(p.creado_at)}
                </dd>
              </div>
            </dl>
          </section>

          <section aria-label="Territorio asignado">
            <h3 className="fa-label">Territorio</h3>
            <div className="mt-1.5 rounded-xl border border-[#E4E4E8] bg-[#FAFAFC] px-3 py-2.5">
              <p className="flex items-center gap-1.5 text-[12px] font-semibold text-[#1D1D1F]">
                <MapPin size={12} className="text-[#86868B]" aria-hidden="true" />
                {p.distrito ?? p.provincia ?? "Sin distrito"}
              </p>
              <p className="mt-0.5 truncate text-[11px] text-[#6E6E73]">
                {p.local ?? "Sin local asignado"}
                {p.provincia && p.distrito ? ` · ${p.provincia}` : ""}
              </p>

              {/* Colegios que tiene a cargo: es lo que distingue a un
                  coordinador de local de un personero de mesa. */}
              {(p.coordina_locales?.length ?? 0) > 0 && (
                <p className="mt-1 flex items-start gap-1 text-[10.5px] leading-snug">
                  <UserRound
                    size={11}
                    className="mt-px shrink-0 text-[#2E4A78]"
                    aria-hidden="true"
                  />
                  <span className="min-w-0 text-[#6E6E73]">
                    Coordina:{" "}
                    <span className="font-medium text-[#1D1D1F]">
                      {p.coordina_locales!.join(", ")}
                    </span>
                  </span>
                </p>
              )}

              {/* El coordinador del colegio no lo elige el personero: lo
                  hereda del local, y es a quien se llama si no aparece. */}
              {p.local ? (
                <p className="mt-1 flex items-start gap-1 text-[10.5px] leading-snug">
                  <UserRound
                    size={11}
                    className="mt-px shrink-0 text-[#86868B]"
                    aria-hidden="true"
                  />
                  {p.coordinador_local ? (
                    <span className="min-w-0 text-[#6E6E73]">
                      Coord. del local:{" "}
                      <span className="font-medium text-[#1D1D1F]">
                        {p.coordinador_local.nombre}
                      </span>
                      {p.coordinador_local.telefono
                        ? ` · ${p.coordinador_local.telefono}`
                        : ""}
                    </span>
                  ) : (
                    <span className="text-[#A1A1A6]">
                      Sin coordinador del local
                    </span>
                  )}
                </p>
              ) : null}

              {p.mesas_numeros.length > 0 ? (
                <>
                  <p className="mt-2 text-[10.5px] text-[#86868B]">
                    {fmt(p.mesas)} mesa(s) asignada(s)
                  </p>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {p.mesas_numeros.slice(0, 24).map((n) => (
                      <span
                        key={n}
                        className="rounded border border-[#E4E4E8] bg-white px-1.5 py-px font-mono text-[10px] tabular-nums text-[#48484A]"
                      >
                        {n}
                      </span>
                    ))}
                    {p.mesas_numeros.length > 24 && (
                      <span className="px-1 py-px font-mono text-[10px] text-[#86868B]">
                        +{p.mesas_numeros.length - 24}
                      </span>
                    )}
                  </div>
                </>
              ) : (
                <p className="mt-2 text-[10.5px] text-[#B26A00]">
                  Sin mesas: la ficha existe pero no tiene territorio.
                </p>
              )}
            </div>
          </section>

          <section aria-label="Presencias">
            <h3 className="fa-label">Cobertura</h3>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              <div className="rounded-xl border border-[#E4E4E8] px-3 py-2">
                <p className="text-[19px] font-semibold leading-none tabular-nums text-[#1D1D1F]">
                  {fmt(p.presencias)}
                  <span className="text-[11px] font-normal text-[#A1A1A6]">
                    /{fmt(p.asignaciones)}
                  </span>
                </p>
                <p className="mt-1 text-[10.5px] text-[#707070]">
                  presencias / asignaciones
                </p>
              </div>
              <div className="rounded-xl border border-[#E4E4E8] px-3 py-2">
                <p className="text-[19px] font-semibold leading-none tabular-nums text-[#1D1D1F]">
                  {fmt(p.mesas)}
                </p>
                <p className="mt-1 text-[10.5px] text-[#707070]">mesas a cargo</p>
              </div>
            </div>
          </section>

          <section aria-label="DNI">
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="fa-label">DNI</h3>
              <span className="text-[10px] text-[#86868B]">
                {p.dni_foto_registrada_at
                  ? `Archivado ${fechaCorta(p.dni_foto_registrada_at)}`
                  : "Sin archivar"}
              </span>
            </div>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              <CaraDni
                titulo="Anverso"
                url={p.foto_dni_url}
                subiendo={subiendo === `${p.usuario_id}-anverso`}
                onVer={onVerDni}
                onArchivo={(f) => onSubir("anverso", f)}
              />
              <CaraDni
                titulo="Reverso"
                url={p.foto_dni_reverso_url}
                subiendo={subiendo === `${p.usuario_id}-reverso`}
                onVer={onVerDni}
                onArchivo={(f) => onSubir("reverso", f)}
              />
            </div>
            <p className="mt-1.5 flex items-start gap-1 text-[10px] leading-relaxed text-[#86868B]">
              <CreditCard size={10} className="mt-0.5 shrink-0" aria-hidden="true" />
              La evidencia se archiva con la ficha; si una foto falló en el alta,
              se reintenta aquí sin reescribir nada.
            </p>
          </section>
        </div>

        <footer className="shrink-0 border-t border-[#E4E4E8] bg-[#FAFAFC] px-5 py-3">
          {/* Las dos acciones de gestión van separadas del par principal: una
              corrige y la otra borra, y no conviene que «Eliminar» quede al
              lado de «Copiar datos», que se pulsa a diario. */}
          <div className="mb-2 flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={onEditar}
              className="flex items-center gap-1.5 rounded-md px-1.5 py-1 text-[11px] font-medium text-[#48484A] transition hover:bg-white hover:text-[#1D1D1F]"
            >
              <Pencil size={11.5} aria-hidden="true" />
              Editar datos
            </button>
            <button
              type="button"
              onClick={onEliminar}
              className="flex items-center gap-1.5 rounded-md px-1.5 py-1 text-[11px] font-medium text-[#C21C16] transition hover:bg-[#FDF1F0]"
            >
              <Trash2 size={11.5} aria-hidden="true" />
              Eliminar
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void copiar()}
              className="flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#D6D6D6] bg-white px-3 text-[11.5px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
            >
              {copiado ? <Check size={13} /> : <Copy size={13} />}
              {copiado ? "Copiado" : "Copiar datos"}
            </button>
            <button
              type="button"
              onClick={onVerDni}
              disabled={sinDni}
              className="flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3 text-[11.5px] font-semibold text-white transition hover:bg-[#333336] disabled:cursor-not-allowed disabled:opacity-30"
            >
              Ver DNI completo
            </button>
          </div>
        </footer>
      </aside>
    </div>
  );
}
