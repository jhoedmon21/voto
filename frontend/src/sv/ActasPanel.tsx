/* Módulo de actas de la SEGUNDA VUELTA.
 *
 * Tiene dos bandejas y una entrada de carga directa:
 *
 * 1. **Por cargar**: mesas del padrón que todavía no tienen acta. Es la lista
 *    que usa el digitador para avanzar sin memorizar números de mesa.
 * 2. **Actas registradas**: la bandeja de consulta, rectificación y auditoría.
 * 3. **Carga directa**: se escribe el número de mesa y se abre el formulario
 *    con el local, los electores hábiles y las dos casillas de la cédula.
 *
 * La cédula del balotaje tiene una sola columna: por eso el formulario y la
 * tabla muestran únicamente las dos fórmulas que compiten.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Download,
  FileImage,
  FilePlus2,
  Loader2,
  Plus,
  Search,
  Smartphone,
  Upload,
  X,
} from "lucide-react";
import { ROLES_GLOBALES, sesionGuardada } from "../api";
import { svApi } from "./api";
import NuevaMesaModal from "./NuevaMesaModal";
import { SimboloPartido } from "./CandidatoMedia";
import ActaDetalle from "./ActaDetalle";
import ActaForm from "./ActaForm";
import type {
  SvActa,
  SvActaLista,
  SvCandidatoResultado,
  SvDistritoResultado,
  SvPendientesLista,
  SvProvincia,
  SvTotales,
} from "./types";
import EncabezadoPagina from "./EncabezadoPagina";

const ESTADO_LABEL: Record<string, string> = {
  CONTABILIZADA: "Contabilizada",
  OBSERVADA: "Observada",
  ENVIADA_JEE: "Enviada al JEE",
  ANULADA: "Anulada",
  DIGITADA: "Digitada",
  PENDIENTE: "Por cargar",
};

const CHIP: Record<string, string> = {
  CONTABILIZADA: "bg-[#F1F8F4] text-[#0E7A4A] ring-[#CFE0D6]",
  OBSERVADA: "bg-[#FFF8E9] text-[#8A5410] ring-[#EFE0C4]",
  ENVIADA_JEE: "bg-[#F6F6F7] text-[#48484A] ring-[#E4E4E8]",
  ANULADA: "bg-[#FDF3F2] text-[#A82B24] ring-[#F2D3D0]",
  DIGITADA: "bg-[#F6F6F7] text-[#48484A] ring-[#E4E4E8]",
  PENDIENTE: "bg-[#F5F5F7] text-[#48484A] ring-[#D6D6D6]",
};

const fmt = (n: number) => n.toLocaleString("es-PE");

/* Resumen de una carga masiva: lo que devolvió cada Excel, sumado por
 * distrito. `archivos` dice de qué archivo salió cada distrito, porque en una
 * misma tanda conviven plantillas de distritos y provincias distintas. */
interface ResumenCarga {
  archivos: number;
  registradas: number;
  contabilizadas: number;
  omitidas: number;
  errores: Array<{
    archivo: string;
    fila: number;
    mesa: string;
    distrito: string;
    error: string;
  }>;
  porDistrito: Array<{
    ubigeo: string;
    distrito: string;
    registradas: number;
    contabilizadas: number;
    omitidas: number;
    errores: number;
    archivos: string[];
  }>;
  /** Archivos que no se pudieron leer: el resto de la tanda sí se cargó. */
  fallidos: Array<{ archivo: string; error: string }>;
}

const CAMPO =
  "h-10 w-full rounded-lg border border-[#D6D6D6] bg-white px-3 text-[12px] font-medium text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5";
const ETIQUETA = "mb-1.5 block text-[10px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]";

interface Props {
  candidatos: SvCandidatoResultado[];
  provincias: SvProvincia[];
  distritos: SvDistritoResultado[];
  /** Totales del cómputo: alimentan los atajos de estado con su conteo. */
  totales?: SvTotales;
  /** Estado con el que se abre el panel (al pulsar un KPI de la sala). */
  estadoInicial?: string;
}

export default function ActasPanel({
  candidatos,
  provincias,
  distritos,
  totales,
  estadoInicial = "",
}: Props) {
  const [lista, setLista] = useState<SvActaLista | null>(null);
  const [pendientes, setPendientes] = useState<SvPendientesLista | null>(null);
  const [estado, setEstado] = useState<string>(estadoInicial);
  const [provincia, setProvincia] = useState<string>("");
  const [distrito, setDistrito] = useState<string>("");
  const [q, setQ] = useState("");
  const [mesaNueva, setMesaNueva] = useState("");
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [mesa, setMesa] = useState<string | null>(null);
  const [acta, setActa] = useState<SvActa | null>(null);
  const [detalle, setDetalle] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [altaMesa, setAltaMesa] = useState(false);
  /* Excel de actas: plantilla del padrón para capturar fuera del sistema
   * (plan B de la jornada) y su carga de vuelta en lote. */
  const [plantillaEnCurso, setPlantillaEnCurso] = useState(false);
  const [importandoExcel, setImportandoExcel] = useState(false);
  /* Carga masiva: varios archivos en una sola tanda, con el resumen abierto
   * por distrito. Es lo que circula el día de la jornada (un Excel por
   * distrito o provincia) y hasta ahora se cargaba de a uno. */
  const [progresoExcel, setProgresoExcel] = useState<{
    hechos: number;
    total: number;
  } | null>(null);
  const [resumenExcel, setResumenExcel] = useState<ResumenCarga | null>(null);
  const excelRef = useRef<HTMLInputElement>(null);

  /* Dar de alta mesas que el padrón descargado no trae es una tarea de
   * administración: sólo roles globales. El backend lo vuelve a validar. */
  const puedeAgregarMesa = ROLES_GLOBALES.includes(sesionGuardada()?.usuario.rol ?? "");

  /* Columnas del acta en orden de cédula (casilla 1 a la izquierda). El
   * `resumen` llega ordenado por votos, que es el orden del marcador, no el
   * del papel. */
  const enCedula = useMemo(
    () => [...candidatos].sort((a, b) => a.orden_cedula - b.orden_cedula),
    [candidatos]
  );

  const esPendientes = estado === "PENDIENTE";

  useEffect(() => {
    setEstado(estadoInicial);
    setPage(1);
  }, [estadoInicial]);

  const cargar = useCallback(async () => {
    setCargando(true);
    try {
      const params = {
        provincia: provincia || undefined,
        distrito: distrito || undefined,
        q: q.trim() || undefined,
        page,
        page_size: 25,
      };
      if (esPendientes) {
        setPendientes(await svApi.pendientes(params));
        setLista(null);
      } else {
        setLista(await svApi.actas({ ...params, estado: estado || undefined }));
        setPendientes(null);
      }
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCargando(false);
    }
  }, [estado, esPendientes, provincia, distrito, q, page]);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  const distritosFiltrados = useMemo(
    () =>
      provincia
        ? distritos.filter((d) => d.ubigeo.startsWith(provincia.slice(0, 4)))
        : distritos,
    [distritos, provincia]
  );

  /* La plantilla sale recortada al filtro activo: el nombre del lugar se usa
   * tanto para el archivo como para el botón, así se ve para qué distrito es
   * antes de descargar. */
  const lugarPlantilla = useMemo(() => {
    if (distrito)
      return distritos.find((d) => d.ubigeo === distrito)?.distrito ?? distrito;
    if (provincia)
      return provincias.find((p) => p.ubigeo === provincia)?.provincia ?? provincia;
    return "Arequipa";
  }, [distrito, provincia, distritos, provincias]);

  const abrir = (mesaNumero: string, datos?: SvActa) => {
    setMesa(mesaNumero);
    setActa(datos ?? null);
    setAviso(null);
  };

  const cerrar = () => {
    setMesa(null);
    setActa(null);
  };

  const guardado = (mensaje: string) => {
    cerrar();
    setAviso(mensaje);
    void cargar();
  };

  /* Plantilla del padrón (una fila por mesa, recortada al filtro activo):
   * la descarga es lo primero del plan B — sin sistema, se captura ahí. */
  const bajarPlantilla = async () => {
    setError(null);
    setPlantillaEnCurso(true);
    try {
      const blob = await svApi.plantillaActas({
        provincia: provincia || undefined,
        distrito: distrito || undefined,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      // El nombre dice para qué distrito se generó: son varios archivos los que
      // circulan el día de la jornada y se cargan todos en el mismo sistema.
      const slug = lugarPlantilla
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/[^a-zA-Z0-9]+/g, "_")
        .toLowerCase();
      a.href = url;
      a.download = `actas_${slug}_${new Date().toISOString().slice(0, 10)}.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
      setAviso(
        `Plantilla de ${lugarPlantilla} descargada: una fila por mesa, con las dos casillas de la cédula. Llená sólo lo contado y cargala con «Cargar Excel».`
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPlantillaEnCurso(false);
    }
  };

  /* Carga masiva de Excel: cada fila pasa por el mismo núcleo que la
   * digitación manual (validación ONPE + auditoría). Se sube un archivo por
   * vez para que un Excel roto no tumbe la tanda, y el resumen se consolida
   * por distrito juntando lo que trajo cada archivo. */
  const importarExcel = async (archivos: File[]) => {
    if (archivos.length === 0) return;
    setError(null);
    setAviso(null);
    setResumenExcel(null);
    setImportandoExcel(true);
    setProgresoExcel({ hechos: 0, total: archivos.length });

    const distritos = new Map<string, ResumenCarga["porDistrito"][number]>();
    const errores: ResumenCarga["errores"] = [];
    const fallidos: ResumenCarga["fallidos"] = [];
    let cargados = 0;
    let registradas = 0;
    let contabilizadas = 0;
    let omitidas = 0;

    for (let i = 0; i < archivos.length; i += 1) {
      const archivo = archivos[i];
      try {
        const r = await svApi.importarActas(archivo);
        cargados += 1;
        registradas += r.registradas;
        contabilizadas += r.contabilizadas;
        omitidas += r.omitidas;
        for (const d of r.por_distrito ?? []) {
          const fila = distritos.get(d.ubigeo);
          if (fila) {
            fila.registradas += d.registradas;
            fila.contabilizadas += d.contabilizadas;
            fila.omitidas += d.omitidas;
            fila.errores += d.errores;
            if (!fila.archivos.includes(archivo.name)) fila.archivos.push(archivo.name);
          } else {
            distritos.set(d.ubigeo, { ...d, archivos: [archivo.name] });
          }
        }
        for (const e of r.errores) errores.push({ ...e, archivo: archivo.name });
      } catch (e) {
        // Un archivo ilegible no detiene la tanda: se informa y sigue.
        fallidos.push({
          archivo: archivo.name,
          error: e instanceof Error ? e.message : String(e),
        });
      }
      setProgresoExcel({ hechos: i + 1, total: archivos.length });
    }

    setResumenExcel({
      archivos: cargados,
      registradas,
      contabilizadas,
      omitidas,
      errores,
      fallidos,
      porDistrito: [...distritos.values()].sort((a, b) =>
        a.distrito.localeCompare(b.distrito, "es")
      ),
    });
    setPage(1);
    await cargar();
    setImportandoExcel(false);
    setProgresoExcel(null);
    if (excelRef.current) excelRef.current.value = "";
  };

  const chips: Array<{ id: string; etiqueta: string; n?: number }> = [
    { id: "", etiqueta: "Todas", n: totales?.con_acta },
    { id: "PENDIENTE", etiqueta: "Por cargar", n: totales?.pendientes },
    { id: "CONTABILIZADA", etiqueta: "Contabilizadas", n: totales?.contabilizadas },
    { id: "OBSERVADA", etiqueta: "Observadas", n: totales?.observadas },
    { id: "ENVIADA_JEE", etiqueta: "Enviadas al JEE", n: totales?.enviadas_jee },
    { id: "ANULADA", etiqueta: "Anuladas", n: totales?.anuladas },
    { id: "DIGITADA", etiqueta: "Digitadas", n: totales?.digitadas },
  ];

  const total = esPendientes ? pendientes?.total : lista?.total;
  const paginas = esPendientes ? pendientes?.paginas : lista?.paginas;

  return (
    <div className="space-y-4">
      <EncabezadoPagina
        kicker="Cómputo · Digitación"
        titulo="Actas"
        descripcion="Digitación, rectificación y evidencia fotográfica de cada mesa. Sólo las contabilizadas suman al resultado."
      />
      {/* --------------------------------------------------------------- */}
      {/* Entrada de carga: el módulo debe verse desde que se abre Actas   */}
      {/* --------------------------------------------------------------- */}
      <section
        id="carga-actas"
        className="overflow-hidden rounded-2xl bg-white border border-[#E4E4E8]"
      >
        <div className="grid gap-5 p-6 lg:grid-cols-[1fr_auto] lg:items-center">
          <div>
            <h2 className="text-[17px] font-semibold tracking-[-0.02em] text-[#1D1D1F]">
              Registrar el acta de una mesa
            </h2>
            <p className="mt-1.5 max-w-2xl text-[12.5px] leading-relaxed text-[#6E6E73]">
              Escribí el número de mesa del padrón o elegí una mesa en{" "}
              <b className="font-semibold text-[#424245]">Por cargar</b>. Se abre la ficha con el
              local, los electores hábiles y las dos casillas de la cédula.
            </p>
          </div>

          <div className="flex w-full flex-col gap-2 sm:w-auto">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (mesaNueva) abrir(mesaNueva);
            }}
            className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row"
          >
            <label className="block">
              <span className="sr-only">Número de mesa</span>
              <input
                value={mesaNueva}
                onChange={(e) =>
                  setMesaNueva(e.target.value.replace(/\D/g, "").slice(0, 6))
                }
                placeholder="N.º de mesa · 005175"
                inputMode="numeric"
                className="h-10 w-full rounded-full border border-[#D6D6D6] bg-white px-4 text-[13px] font-medium tabular-nums text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5 sm:w-52"
              />
            </label>
            <button
              type="submit"
              disabled={!mesaNueva}
              className="flex h-10 items-center justify-center gap-1.5 rounded-full bg-[#1D1D1F] px-5 text-[12.5px] font-medium text-white transition hover:bg-[#333336] disabled:cursor-not-allowed disabled:bg-[#E8E8ED] disabled:text-[#A1A1A6] disabled:opacity-100"
            >
              <FilePlus2 size={14} /> Cargar acta
            </button>
          </form>

          {puedeAgregarMesa && (
            <button
              type="button"
              onClick={() => setAltaMesa(true)}
              className="flex h-9 items-center justify-center gap-1.5 rounded-full border border-dashed border-[#C7C7CC] px-4 text-[11.5px] font-medium text-[#48484A] transition hover:border-[#1D1D1F] hover:text-[#1D1D1F]"
            >
              <Plus size={13} aria-hidden="true" />
              ¿La mesa no está en el padrón? Agregarla
            </button>
          )}

          {/* Plan B: captura en Excel si la app o la red fallan, y su carga
              de vuelta en lote (mismas reglas que la digitación). */}
          <div className="flex w-full items-center gap-2 sm:justify-end">
            <input
              ref={excelRef}
              type="file"
              accept=".xlsx"
              multiple
              className="hidden"
              aria-label="Cargar uno o varios Excel de actas"
              onChange={(e) => {
                const archivos = [...(e.target.files ?? [])];
                if (archivos.length) void importarExcel(archivos);
              }}
            />
            <button
              type="button"
              onClick={() => void bajarPlantilla()}
              disabled={plantillaEnCurso}
              title={`Descarga el padrón en Excel de ${lugarPlantilla}: una fila por mesa. Elegí un distrito o provincia en los filtros para generar sólo ese territorio.`}
              className="flex h-9 items-center justify-center gap-1.5 rounded-full border border-[#D6D6D6] px-4 text-[11.5px] font-medium text-[#48484A] transition hover:border-[#1D1D1F] hover:text-[#1D1D1F] disabled:opacity-40"
            >
              {plantillaEnCurso ? (
                <Loader2 size={13} className="animate-spin" aria-hidden="true" />
              ) : (
                <Download size={13} aria-hidden="true" />
              )}
              Plantilla Excel
              {distrito || provincia ? (
                <span className="max-w-[11rem] truncate font-normal text-[#707070]">
                  · {lugarPlantilla}
                </span>
              ) : null}
            </button>
            <button
              type="button"
              onClick={() => excelRef.current?.click()}
              disabled={importandoExcel}
              title="Registra en lote uno o varios Excel: mismas reglas que la digitación, reporte por fila y resumen consolidado por distrito"
              className="flex h-9 items-center justify-center gap-1.5 rounded-full border border-[#D6D6D6] px-4 text-[11.5px] font-medium text-[#48484A] transition hover:border-[#1D1D1F] hover:text-[#1D1D1F] disabled:opacity-40"
            >
              {importandoExcel ? (
                <Loader2 size={13} className="animate-spin" aria-hidden="true" />
              ) : (
                <Upload size={13} aria-hidden="true" />
              )}
              {importandoExcel
                ? progresoExcel
                  ? `Cargando ${Math.min(progresoExcel.hechos + 1, progresoExcel.total)}/${progresoExcel.total}…`
                  : "Cargando…"
                : "Cargar Excel"}
            </button>
          </div>
          <p className="w-full text-[10.5px] leading-snug text-[#707070] sm:text-right">
            La plantilla sale con el distrito o la provincia elegidos en el filtro. Al
            cargar, se pueden elegir <b className="font-semibold">varios Excel a la vez</b> y
            cada uno entra completo: el resumen se consolida por distrito.
          </p>
          </div>
        </div>

        <div className="grid gap-4 border-t border-[#E4E4E8] bg-[#F6F6F7] px-5 py-4 sm:grid-cols-3 sm:gap-0 sm:divide-x sm:divide-[#E4E4E8]">
          {[
            ["1", "Mesa y padrón", "Local, distrito y electores hábiles"],
            ["2", "Dos fórmulas", "Votos de la cédula y total de votantes"],
            ["3", "Foto y validación", "Se contabiliza si cumple las reglas S0–S8"],
          ].map(([n, titulo, bajada]) => (
            <div key={n} className="flex items-start gap-2.5 sm:px-4">
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-[#D6D6D6] bg-white font-mono text-[10px] font-semibold text-[#48484A]">
                {n}
              </span>
              <p className="min-w-0">
                <span className="block text-[11px] font-semibold text-[#424245]">{titulo}</span>
                <span className="block text-[10px] leading-snug text-[#707070]">{bajada}</span>
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* --------------------------------------------------------------- */}
      {/* Atajos por estado                                                */}
      {/* --------------------------------------------------------------- */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-2xl bg-white border border-[#E4E4E8] px-3 py-2">
        <span className="mr-1 text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
          Filtrar
        </span>
        {chips.map((chip) => {
          const activo = estado === chip.id;
          return (
            <button
              key={chip.id || "todas"}
              onClick={() => {
                setEstado(chip.id);
                setPage(1);
              }}
              aria-pressed={activo}
              className={`flex h-8 items-center gap-1.5 rounded-md px-2.5 text-[11px] font-medium transition ${
                activo
                  ? "bg-[#1D1D1F] text-white"
                  : "text-[#48484A] hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              }`}
            >
              {chip.etiqueta}
              {chip.n != null && (
                <span
                  className={`font-mono text-[10px] tabular-nums ${
                    activo ? "text-white/60" : "text-[#707070]"
                  }`}
                >
                  {fmt(chip.n)}
                </span>
              )}
            </button>
          );
        })}
        <a
          href={svApi.exportarCsv()}
          className="ml-auto flex h-8 items-center gap-1.5 rounded-md border border-[#D6D6D6] px-2.5 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
          title="Descargar todas las actas en CSV"
        >
          <Download size={12} /> CSV
        </a>
      </div>

      {/* --------------------------------------------------------------- */}
      {/* Filtros territoriales                                            */}
      {/* --------------------------------------------------------------- */}
      {/* El estado no repite aquí un `<select>`: los atajos de arriba ya lo
          eligen, con su conteo. Dos controles para la misma decisión obligaban
          a adivinar cuál manda. */}
      <div className="flex flex-wrap items-end gap-3 rounded-2xl bg-white border border-[#E4E4E8] p-4">
        <label className="block">
          <span className={ETIQUETA}>Provincia</span>
          <select
            value={provincia}
            onChange={(e) => {
              setProvincia(e.target.value);
              setDistrito("");
              setPage(1);
            }}
            className={`${CAMPO} w-44`}
          >
            <option value="">Todas</option>
            {provincias.map((p) => (
              <option key={p.ubigeo} value={p.ubigeo}>
                {p.provincia}
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className={ETIQUETA}>Distrito</span>
          <select
            value={distrito}
            onChange={(e) => {
              setDistrito(e.target.value);
              setPage(1);
            }}
            className={`${CAMPO} w-48`}
          >
            <option value="">Todos</option>
            {distritosFiltrados.map((d) => (
              <option key={d.ubigeo} value={d.ubigeo}>
                {d.distrito}
              </option>
            ))}
          </select>
        </label>

        <label className="block min-w-52 flex-1">
          <span className={ETIQUETA}>Buscar mesa o local</span>
          <div className="relative">
            <Search
              size={14}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#707070]"
            />
            <input
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              placeholder="005175 o IE…"
              className={`${CAMPO} pl-9 placeholder:text-[#707070]`}
            />
          </div>
        </label>
      </div>

      {resumenExcel && (
        <section
          className={`rounded-xl border p-4 ${
            resumenExcel.errores.length || resumenExcel.fallidos.length
              ? "border-[#EFE0C4] bg-[#FFF8E9]"
              : "border-[#CFE0D6] bg-[#F1F8F4]"
          }`}
        >
          <div className="flex items-start gap-3">
            <span
              className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white ${
                resumenExcel.errores.length || resumenExcel.fallidos.length
                  ? "bg-[#B26A00]"
                  : "bg-[#0E7A4A]"
              }`}
            >
              {resumenExcel.errores.length || resumenExcel.fallidos.length ? (
                <AlertTriangle size={16} />
              ) : (
                <Check size={16} />
              )}
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold text-[#1D1D1F]">
                {resumenExcel.archivos === 1
                  ? "1 Excel cargado"
                  : `${resumenExcel.archivos} Excel cargados`}
                : {resumenExcel.registradas} actas registradas,{" "}
                {resumenExcel.contabilizadas} contabilizadas
                {resumenExcel.omitidas > 0 &&
                  `, ${resumenExcel.omitidas} mesas sin contar`}
                {resumenExcel.errores.length > 0 &&
                  `, ${resumenExcel.errores.length} con error`}
                {resumenExcel.fallidos.length > 0 &&
                  `, ${resumenExcel.fallidos.length} archivo(s) ilegible(s)`}
              </p>
              {resumenExcel.archivos === 0 && resumenExcel.fallidos.length > 0 && (
                <p className="mt-1 text-[11px] leading-snug text-[#8A5410]">
                  No se registró nada: revisá que sean .xlsx de menos de 5 MB generados
                  con «Plantilla Excel».
                </p>
              )}
              {resumenExcel.fallidos.length > 0 && (
                <ul className="mt-2 space-y-1">
                  {resumenExcel.fallidos.map((f) => (
                    <li
                      key={f.archivo}
                      className="text-[11px] leading-snug text-[#8A5410]"
                    >
                      <b className="font-semibold">{f.archivo}</b>: {f.error}
                    </li>
                  ))}
                </ul>
              )}

              {resumenExcel.porDistrito.length > 0 && (
                <div className="mt-3 overflow-x-auto rounded-lg border border-[#1D1D1F]/8 bg-white/70">
                  <table className="w-full min-w-[430px] border-collapse text-[11px]">
                    <thead className="text-[9.5px] uppercase tracking-[0.05em] text-[#707070]">
                      <tr className="border-b border-[#1D1D1F]/8">
                        <th className="px-3 py-1.5 text-left font-medium">Distrito</th>
                        <th className="px-2 py-1.5 text-right font-medium">Registradas</th>
                        <th className="px-2 py-1.5 text-right font-medium">Contabilizadas</th>
                        <th className="px-2 py-1.5 text-right font-medium">Sin contar</th>
                        <th className="px-3 py-1.5 text-right font-medium">Errores</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1D1D1F]/6">
                      {resumenExcel.porDistrito.map((d) => (
                        <tr key={d.ubigeo}>
                          <td className="px-3 py-1.5">
                            <span className="block truncate font-medium text-[#1D1D1F]">
                              {d.distrito}
                            </span>
                            <span
                              className="block truncate text-[9.5px] text-[#707070]"
                              title={d.archivos.join(" · ")}
                            >
                              {d.ubigeo} · {d.archivos.length} archivo
                              {d.archivos.length === 1 ? "" : "s"}
                            </span>
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono tabular-nums text-[#1D1D1F]">
                            {fmt(d.registradas)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono tabular-nums text-[#0E7A4A]">
                            {fmt(d.contabilizadas)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono tabular-nums text-[#707070]">
                            {d.omitidas ? fmt(d.omitidas) : "—"}
                          </td>
                          <td
                            className={`px-3 py-1.5 text-right font-mono tabular-nums ${
                              d.errores ? "font-semibold text-[#A82B24]" : "text-[#707070]"
                            }`}
                          >
                            {d.errores ? fmt(d.errores) : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    {resumenExcel.porDistrito.length > 1 && (
                      <tfoot className="border-t border-[#1D1D1F]/12 bg-white">
                        <tr className="font-semibold text-[#1D1D1F]">
                          <td className="px-3 py-1.5 text-left">
                            Total · {resumenExcel.porDistrito.length} distritos
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono tabular-nums">
                            {fmt(resumenExcel.registradas)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono tabular-nums text-[#0E7A4A]">
                            {fmt(resumenExcel.contabilizadas)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono tabular-nums">
                            {fmt(resumenExcel.omitidas)}
                          </td>
                          <td className="px-3 py-1.5 text-right font-mono tabular-nums text-[#A82B24]">
                            {fmt(resumenExcel.errores.length)}
                          </td>
                        </tr>
                      </tfoot>
                    )}
                  </table>
                </div>
              )}

              {resumenExcel.errores.length > 0 && (
                <ul className="mt-2 space-y-1">
                  {resumenExcel.errores.slice(0, 8).map((e) => (
                    <li
                      key={`${e.archivo}-${e.fila}`}
                      className="text-[11px] leading-snug text-[#8A5410]"
                    >
                      <b className="font-semibold">Fila {e.fila}</b>
                      {e.mesa ? ` · mesa ${e.mesa}` : ""}
                      {e.distrito ? ` · ${e.distrito}` : ""}: {e.error}
                      <span className="text-[#8A5410]/70"> ({e.archivo})</span>
                    </li>
                  ))}
                  {resumenExcel.errores.length > 8 && (
                    <li className="text-[11px] text-[#8A5410]">
                      …y {resumenExcel.errores.length - 8} errores más.
                    </li>
                  )}
                </ul>
              )}
            </div>
            <button
              onClick={() => setResumenExcel(null)}
              aria-label="Cerrar resultado"
              className="rounded-md p-1.5 text-[#8A5410] transition hover:bg-[#F5E9D2]"
            >
              <X size={15} />
            </button>
          </div>
        </section>
      )}

      {aviso && (
        <p className="rounded-lg border border-[#CFE0D6] bg-[#F1F8F4] px-4 py-2.5 text-[12px] font-medium text-[#0E7A4A]">
          {aviso}
        </p>
      )}
      {error && (
        <p className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-4 py-2.5 text-[12px] font-medium text-[#A82B24]">
          {error}
        </p>
      )}

      {/* --------------------------------------------------------------- */}
      {/* Bandeja                                                          */}
      {/* --------------------------------------------------------------- */}
      <div className="overflow-hidden rounded-2xl bg-white border border-[#E4E4E8]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D6D6D6] px-4 py-2.5">
          <p className="text-[12px] font-semibold text-[#1D1D1F]">
            {total == null
              ? "Cargando…"
              : esPendientes
                ? `${fmt(total)} mesas por cargar`
                : `${fmt(total)} actas registradas`}
          </p>
          <p className="text-[11px] text-[#707070]">
            {cargando
              ? "Actualizando…"
              : `Página ${page} de ${paginas ?? 1}`}
          </p>
        </div>

        <div className="overflow-x-auto">
          {esPendientes ? (
            <table className="w-full text-left">
              <thead className="border-b border-[#D6D6D6] bg-[#F5F5F7] text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
                <tr>
                  <th className="px-4 py-2 font-medium">Mesa</th>
                  <th className="px-3 py-2 font-medium">Local / distrito</th>
                  <th
                    className="px-3 py-2 text-right font-medium"
                    title="Electores hábiles que declara el acta. Mientras la mesa no tenga acta queda en blanco: el padrón descargado no publica el dato por mesa (viene un 250 de relleno que no sirve como padrón)."
                  >
                    Electores (acta)
                  </th>
                  <th className="px-3 py-2 text-center font-medium">Estado</th>
                  <th className="px-4 py-2 text-right font-medium">Acción</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E8E8ED]">
                {pendientes?.items.map((p) => (
                  <tr key={p.numero_mesa} className="transition hover:bg-[#FAFAFC]">
                    <td className="px-4 py-2.5 font-mono text-[12px] font-medium tabular-nums text-[#1D1D1F]">
                      {p.numero_mesa}
                    </td>
                    <td className="px-3 py-2.5">
                      <p className="truncate text-[12px] font-medium text-[#424245]">{p.local}</p>
                      <p className="text-[11px] text-[#707070]">
                        {p.distrito} · {p.provincia}
                        {p.sector ? ` · ${p.sector}` : ""}
                      </p>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono text-[11px] tabular-nums text-[#6E6E73]">
                      {p.electores_habiles ? fmt(p.electores_habiles) : "—"}
                    </td>
                    <td className="px-3 py-2.5 text-center">
                      <span className="inline-block whitespace-nowrap rounded-md px-2 py-0.5 text-[10px] font-medium ring-1 ring-inset ring-[#D6D6D6] text-[#48484A]">
                        Por cargar
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <div className="flex justify-end gap-1.5">
                        <button
                          onClick={() => setDetalle(p.numero_mesa)}
                          className="h-7 rounded-md border border-[#D6D6D6] px-2 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
                        >
                          Ver
                        </button>
                        <button
                          onClick={() => abrir(p.numero_mesa)}
                          className="flex h-7 items-center gap-1 rounded-md bg-[#1D1D1F] px-2 text-[11px] font-semibold text-white transition hover:bg-[#333336]"
                        >
                          <FilePlus2 size={11} /> Cargar acta
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {pendientes && pendientes.items.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-10 text-center text-[12px] text-[#707070]">
                      No quedan mesas pendientes con esos filtros.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-left">
              <thead className="border-b border-[#D6D6D6] bg-[#F5F5F7] text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
                <tr>
                  <th className="px-4 py-2 font-medium">Mesa</th>
                  <th className="px-3 py-2 font-medium">Local / distrito</th>
                  {enCedula.map((c) => (
                    <th key={c.candidato_id} className="px-2 py-2 text-right font-medium">
                      <span className="inline-flex items-center gap-1.5">
                        <SimboloPartido
                          c={c}
                          className="h-4 w-4 rounded-sm"
                          style={{ boxShadow: `0 0 0 1px ${c.color}` }}
                        />
                        {c.organizacion.split(" ")[0]}
                      </span>
                    </th>
                  ))}
                  <th
                    title="Ciudadanos que asistieron a votar según el acta"
                    className="hidden px-2 py-2 text-right font-medium 2xl:table-cell"
                  >
                    Asistieron
                  </th>
                  <th className="px-2 py-2 text-center font-medium">Estado</th>
                  <th className="px-2 py-2 text-right font-medium">Dif.</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E8E8ED]">
                {lista?.items.map((a) => (
                  <tr key={a.id} className="transition hover:bg-[#FAFAFC]">
                    <td className="px-4 py-2.5 font-mono text-[12px] font-medium tabular-nums text-[#1D1D1F]">
                      <span className="flex items-center gap-1.5">
                        {a.numero_mesa}
                        {a.imagen_url && (
                          <span title="Acta con foto adjunta">
                            <FileImage
                              size={12}
                              className="text-[#0E7A4A]"
                              aria-label="Con foto"
                            />
                          </span>
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <p className="max-w-xs truncate text-[12px] font-medium text-[#424245]">
                        {a.local}
                      </p>
                      <p className="text-[11px] text-[#707070]">
                        {a.distrito} · {a.provincia}
                      </p>
                    </td>
                    {enCedula.map((c) => {
                      const v = a.votos.find((x) => x.candidato_id === c.candidato_id);
                      return (
                        <td
                          key={c.candidato_id}
                          className="whitespace-nowrap px-2 py-2.5 text-right tabular-nums"
                        >
                          <span className="text-[12px] font-semibold text-[#1D1D1F]">
                            {fmt(v?.votos ?? 0)}
                          </span>
                          <span className="ml-1 hidden text-[10px] text-[#707070] 2xl:inline">
                            {v?.pct.toFixed(1)}%
                          </span>
                        </td>
                      );
                    })}
                    <td className="hidden whitespace-nowrap px-2 py-2.5 text-right font-mono text-[11px] tabular-nums text-[#6E6E73] 2xl:table-cell">
                      {fmt(a.total_votantes)}
                    </td>
                    <td className="px-2 py-2.5 text-center">
                      <span
                        className={`inline-block whitespace-nowrap rounded-md px-2 py-0.5 text-[10px] font-medium ring-1 ring-inset ${
                          CHIP[a.estado] ?? CHIP.PENDIENTE
                        }`}
                      >
                        {ESTADO_LABEL[a.estado] ?? a.estado}
                      </span>
                    </td>
                    <td
                      className={`px-2 py-2.5 text-right font-mono text-[11px] font-medium tabular-nums ${
                        a.diferencia === 0 ? "text-[#707070]" : "text-[#8A5410]"
                      }`}
                    >
                      {a.diferencia === 0
                        ? "—"
                        : `${a.diferencia > 0 ? "+" : ""}${a.diferencia}`}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="flex justify-end gap-1.5">
                        <button
                          onClick={() => setDetalle(a.numero_mesa)}
                          className="h-7 rounded-md border border-[#D6D6D6] px-2 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F]"
                        >
                          Ver
                        </button>
                        <button
                          onClick={() => abrir(a.numero_mesa, a)}
                          className="h-7 rounded-md border border-[#D6D6D6] px-2 text-[11px] font-medium text-[#424245] transition hover:border-[#1D1D1F] hover:text-[#1D1D1F]"
                        >
                          {a.estado === "CONTABILIZADA" ? "Rectificar" : "Digitar"}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {lista && lista.items.length === 0 && (
                  <tr>
                    <td
                      colSpan={6 + candidatos.length}
                      className="px-4 py-10 text-center text-[12px] text-[#707070]"
                    >
                      No hay actas con esos filtros.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#D6D6D6] px-4 py-2.5">
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
            className="h-8 rounded-md border border-[#D6D6D6] px-3 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
          >
            ← Anterior
          </button>
          <p className="text-[10px] text-[#707070]">
            {esPendientes
              ? "Las mesas pendientes aún no tienen acta registrada. Los electores hábiles son la referencia del padrón: el acta puede traer otro número."
              : "Sólo las contabilizadas suman al resultado."}
          </p>
          <button
            onClick={() => setPage((p) => p + 1)}
            disabled={!paginas || page >= paginas}
            className="h-8 rounded-md border border-[#D6D6D6] px-3 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
          >
            Siguiente →
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[10px] text-[#707070]">
        <p>
          El acta se guarda tal como está en el papel. La foto es opcional: suma
          como evidencia y se puede adjuntar después sin frenar el cómputo.
        </p>
        <a
          href="/actas-sv.html"
          target="_blank"
          rel="noreferrer"
          className="flex items-center gap-1.5 font-medium text-[#48484A] transition hover:text-[#1D1D1F]"
        >
          <Smartphone size={12} /> Digitación desde el celular
        </a>
      </div>

      {detalle && (
        <ActaDetalle
          mesa={detalle}
          candidatos={candidatos}
          onCerrar={() => setDetalle(null)}
          onEditar={(m, datos) => {
            setDetalle(null);
            abrir(m, datos);
          }}
        />
      )}

      {altaMesa && (
        <NuevaMesaModal
          ubigeoInicial={distrito}
          onCerrar={() => setAltaMesa(false)}
          onCreada={(m) => {
            setAltaMesa(false);
            // `abrir` limpia el aviso: se escribe después para que quede visible.
            abrir(m);
            setAviso(`Mesa ${m} agregada al padrón. Cargá su acta para contabilizarla.`);
            void cargar();
          }}
        />
      )}

      {mesa && (
        <ActaForm
          candidatos={candidatos}
          numeroMesa={mesa}
          acta={acta}
          onCerrar={cerrar}
          onGuardado={guardado}
        />
      )}
    </div>
  );
}
