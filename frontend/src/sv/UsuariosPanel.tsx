/* Alta y gestión de usuarios de la SEGUNDA VUELTA.
 *
 * El alta es administrativa, no un registro público: el backend exige sesión y
 * aplica la jerarquía de roles. El SUPER_ADMIN crea cualquier rol; los
 * coordinadores crean hacia abajo y sólo dentro de su alcance territorial.
 *
 * La pantalla se apoya en los endpoints existentes de /api/auth/usuarios:
 * listar, crear, activar/desactivar, restablecer clave y editar alcance.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  KeyRound,
  Loader2,
  MessageCircle,
  Search,
  ShieldCheck,
  Upload,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import {
  api,
  ROLES_CREABLES,
  ROLES_GESTIONAN_USUARIOS,
  ROLES_GLOBALES,
  sesionGuardada,
  type UsuarioAdmin,
  type UsuarioCrear,
} from "../api";
import { svApi } from "./api";
import type { SvDistritoResultado, SvProvincia } from "./types";
import EncabezadoPagina from "./EncabezadoPagina";

const ROL_LABEL: Record<string, string> = {
  SUPER_ADMIN: "Super Admin",
  DIGITADOR_GLOBAL: "Digitador Global",
  COORD_PROVINCIAL: "Coordinador Provincial",
  RESPONSABLE_DISTRITAL: "Coordinador Distrital",
  COORD_LOCAL: "Coordinador Local",
  DELEGADO_MESA: "Delegado de Mesa",
  PERSONERO: "Personero",
};

const ROL_AYUDA: Record<string, string> = {
  SUPER_ADMIN: "Administra todo el sistema y puede crear cualquier rol.",
  DIGITADOR_GLOBAL:
    "Digita y rectifica actas de toda la región, con auditoría. No administra cuentas.",
  COORD_PROVINCIAL: "Gestiona su provincia y crea usuarios hacia abajo.",
  RESPONSABLE_DISTRITAL:
    "Sólo su distrito: resultados, actas y equipo. Crea cuentas hacia abajo.",
  COORD_LOCAL:
    "Sólo los colegios a su cargo: resultados, actas y su equipo de mesa.",
  DELEGADO_MESA: "Registra actas desde el local de votación.",
  PERSONERO: "Consulta y apoya la operación en las mesas asignadas.",
};

/* Los roles no son siete categorías de color: son dos alcances.
 * Oscuro = ve todo el ámbito (Super Admin, Digitador Global); claro = manda
 * sobre su territorio. El nombre del rol ya dice el resto. */
const ROL_ESTILO: Record<string, string> = {
  SUPER_ADMIN: "bg-[#1D1D1F] text-white border-[#1D1D1F]",
  DIGITADOR_GLOBAL: "bg-[#1D1D1F] text-white border-[#1D1D1F]",
  COORD_PROVINCIAL: "bg-white text-[#1D1D1F] border-[#B9B9BF]",
  RESPONSABLE_DISTRITAL: "bg-white text-[#48484A] border-[#D6D6D6]",
  COORD_LOCAL: "bg-white text-[#48484A] border-[#D6D6D6]",
  DELEGADO_MESA: "bg-[#F6F6F7] text-[#6E6E73] border-[#E4E4E8]",
  PERSONERO: "bg-[#F6F6F7] text-[#6E6E73] border-[#E4E4E8]",
};

const ORDEN_ROL = [
  "SUPER_ADMIN",
  "DIGITADOR_GLOBAL",
  "COORD_PROVINCIAL",
  "RESPONSABLE_DISTRITAL",
  "COORD_LOCAL",
  "DELEGADO_MESA",
  "PERSONERO",
];

const FORM_VACIO: UsuarioCrear = {
  email: "",
  dni: "",
  nombres: "",
  apellidos: "",
  telefono: "",
  rol: "",
  contrasena: "",
  alcance_ubigeos: [],
};

/* Cuentas por página: cabe en una pantalla de portátil sin desplazar la tabla
 * y deja la paginación a la vista junto con los filtros. */
const POR_PAGINA = 20;

const CAMPO =
  "h-10 w-full rounded-lg border border-[#D6D6D6] bg-white px-3 text-[12px] font-medium text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5 disabled:bg-[#F5F5F7] disabled:text-[#707070]";
const ETIQUETA =
  "mb-1.5 block text-[10px] font-medium uppercase tracking-[0.05em] text-[#6E6E73]";
const ACCION =
  "h-7 rounded-md border border-[#D6D6D6] px-2 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:cursor-not-allowed disabled:opacity-40";

/* Los filtros viven en la barra de la bandeja, no en una tarjeta aparte: con
 * la paginación el corte de 20 ya se ve, y dos cajas de filtros sumaban ruido. */
const FILTRO =
  "h-8 max-w-[13rem] rounded-md border border-[#D6D6D6] bg-white px-2 text-[11px] font-medium text-[#1D1D1F] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5";

interface CredencialesCreadas {
  email: string;
  rol: string;
  contrasena: string;
}

/* Resultado de «Cargar Excel»: el backend cuenta altas/bajas y detalla los
 * errores por fila (una fila mala no aborta las demás). */
interface ImportCredenciales {
  creados: number;
  actualizados: number;
  errores: Array<{ fila: number; usuario: string; error: string }>;
}

interface Props {
  provincias: SvProvincia[];
  distritos: SvDistritoResultado[];
}

const prefijo = (ubigeo: string) => ubigeo.replace(/0+$/, "") || ubigeo;

const ordenarUsuarios = (lista: UsuarioAdmin[]) =>
  [...lista].sort((a, b) => {
    const rol = ORDEN_ROL.indexOf(a.rol) - ORDEN_ROL.indexOf(b.rol);
    if (rol !== 0) return rol;
    return `${a.apellidos} ${a.nombres}`.localeCompare(`${b.apellidos} ${b.nombres}`);
  });

const fechaCorta = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString("es-PE", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "Nunca";

export default function UsuariosPanel({ provincias, distritos }: Props) {
  const sesion = sesionGuardada();
  const miRol = sesion?.usuario.rol ?? "";
  const miAlcance = sesion?.usuario.alcance_ubigeos ?? [];
  const puedeGestionar = ROLES_GESTIONAN_USUARIOS.includes(miRol);
  const rolesPermitidos = useMemo(() => ROLES_CREABLES[miRol] ?? [], [miRol]);

  const [usuarios, setUsuarios] = useState<UsuarioAdmin[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [mostrarForm, setMostrarForm] = useState(true);
  const [form, setForm] = useState<UsuarioCrear>(FORM_VACIO);
  const [alcance, setAlcance] = useState<string[]>([]);
  const [verClave, setVerClave] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [creado, setCreado] = useState<CredencialesCreadas | null>(null);
  const [copiado, setCopiado] = useState(false);
  /* La identidad se puede traer del DNI, igual que en el alta de personeros:
   * con los 8 dígitos se consulta RENIEC y se completan nombres y apellidos.
   * Si el operador ya los escribió, no se pisan. */
  const [consulta, setConsulta] = useState<
    "idle" | "buscando" | "ok" | "sin_servicio" | "no_encontrado"
  >("idle");
  const nombreEditado = useRef(false);
  /* Corrección y baja de una cuenta. Van en diálogos propios: la tabla ya
   * tiene tres botones por fila y un borrado ahí mismo se pulsa sin querer. */
  const [editando, setEditando] = useState<UsuarioAdmin | null>(null);
  const [eNombres, setENombres] = useState("");
  const [eApellidos, setEApellidos] = useState("");
  const [eTelefono, setETelefono] = useState("");
  const [borrando, setBorrando] = useState<UsuarioAdmin | null>(null);
  const [confirmacion, setConfirmacion] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [errorDialogo, setErrorDialogo] = useState<string | null>(null);
  /* WhatsApp y Excel de credenciales: sólo SUPER_ADMIN (el backend lo exige). */
  const esAdmin = miRol === "SUPER_ADMIN";
  const [waEnCurso, setWaEnCurso] = useState<number | null>(null);
  const [cargandoExcel, setCargandoExcel] = useState(false);
  const [importando, setImportando] = useState(false);
  const [resultadoImport, setResultadoImport] = useState<ImportCredenciales | null>(null);
  const archivoExcelRef = useRef<HTMLInputElement>(null);
  /* Con 70 cuentas la tabla mide 9 000 px: buscar a una persona era Ctrl+F del
   * navegador. El filtro cubre nombre, DNI, correo y rol, y la lista se pagina
   * por la misma razón: la pantalla es para trabajar, no para recorrer. */
  const [busqueda, setBusqueda] = useState("");
  const [pagina, setPagina] = useState(1);
  /* Filtros de la bandeja: el rol dice qué puede hacer la cuenta y el ámbito
   * dónde manda. Con 71 cuentas, buscar un rol suelto en la lista era manual. */
  const [rolFiltro, setRolFiltro] = useState("");
  const [ambitoFiltro, setAmbitoFiltro] = useState("");

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      setUsuarios(ordenarUsuarios(await api.usuarios()));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  const abrirEdicion = (u: UsuarioAdmin) => {
    setEditando(u);
    setErrorDialogo(null);
    setENombres(u.nombres);
    setEApellidos(u.apellidos);
    setETelefono(u.telefono ?? "");
  };

  const guardarEdicion = async () => {
    if (!editando) return;
    if (!eNombres.trim() || !eApellidos.trim()) {
      setErrorDialogo("Nombres y apellidos no pueden quedar vacíos.");
      return;
    }
    setOcupado(true);
    setErrorDialogo(null);
    try {
      const actualizado = await api.editarUsuario(editando.id, {
        nombres: eNombres.trim(),
        apellidos: eApellidos.trim(),
        telefono: eTelefono.trim(),
      });
      setUsuarios((lista) =>
        lista.map((x) => (x.id === actualizado.id ? actualizado : x))
      );
      setMensaje(`Datos de ${actualizado.email} actualizados.`);
      setEditando(null);
    } catch (e) {
      setErrorDialogo(e instanceof Error ? e.message : String(e));
    } finally {
      setOcupado(false);
    }
  };

  const abrirBorrado = (u: UsuarioAdmin) => {
    setBorrando(u);
    setErrorDialogo(null);
    setConfirmacion("");
  };

  const eliminar = async () => {
    if (!borrando) return;
    setOcupado(true);
    setErrorDialogo(null);
    try {
      const r = await api.eliminarUsuario(borrando.id);
      setUsuarios((lista) => lista.filter((x) => x.id !== borrando.id));
      setMensaje(`${r.eliminado} (${r.email}) eliminado.`);
      setBorrando(null);
    } catch (e) {
      setErrorDialogo(e instanceof Error ? e.message : String(e));
    } finally {
      setOcupado(false);
    }
  };

  const opciones = useMemo(() => {
    const enAlcance = (ubigeo: string) =>
      miRol === "SUPER_ADMIN" ||
      miAlcance.some((a) => ubigeo.startsWith(prefijo(a)));
    return {
      provincias: provincias
        .filter((p) => enAlcance(p.ubigeo))
        .map((p) => ({ ubigeo: p.ubigeo, texto: p.provincia }))
        .sort((a, b) => a.texto.localeCompare(b.texto)),
      distritos: distritos
        .filter((d) => enAlcance(d.ubigeo))
        .map((d) => ({ ubigeo: d.ubigeo, texto: `${d.distrito} · ${d.provincia}` }))
        .sort((a, b) => a.texto.localeCompare(b.texto)),
    };
  }, [provincias, distritos, miRol, miAlcance]);

  const etiquetaAlcance = useCallback(
    (ubigeo: string) => {
      const encontrado =
        opciones.provincias.find((o) => o.ubigeo === ubigeo) ??
        opciones.distritos.find((o) => o.ubigeo === ubigeo);
      return encontrado?.texto ?? ubigeo;
    },
    [opciones]
  );

  const esGlobal = ROLES_GLOBALES.includes(form.rol);

  const setCampo = (campo: keyof UsuarioCrear, valor: string) =>
    setForm((f) => ({ ...f, [campo]: valor }));

  /* El DNI es único en el sistema: si ya tiene cuenta, se avisa aquí y no al
   * enviar (el servidor igual responde 409, pero el operador se entera antes). */
  const dniDuplicado = useMemo(
    () =>
      form.dni.length === 8
        ? usuarios.find((u) => u.dni === form.dni) ?? null
        : null,
    [usuarios, form.dni]
  );

  /* Con 8 dígitos se le pide el nombre a RENIEC. Nunca bloquea el alta: si el
   * servicio no está, el operador escribe los nombres a mano como siempre. */
  useEffect(() => {
    if (form.dni.length !== 8 || dniDuplicado) {
      setConsulta("idle");
      return;
    }
    let vivo = true;
    setConsulta("buscando");
    const t = setTimeout(() => {
      svApi
        .consultaDni(form.dni)
        .then((r) => {
          if (!vivo) return;
          if (!r.disponible) {
            setConsulta(
              r.motivo === "no_encontrado" ? "no_encontrado" : "sin_servicio"
            );
            return;
          }
          setConsulta("ok");
          if (!nombreEditado.current) {
            setForm((f) => ({
              ...f,
              nombres: r.nombres || f.nombres,
              apellidos: r.apellidos || f.apellidos,
            }));
          }
        })
        .catch(() => {
          if (vivo) setConsulta("sin_servicio");
        });
    }, 350);
    return () => {
      vivo = false;
      clearTimeout(t);
    };
  }, [form.dni, dniDuplicado]);

  const limpiar = () => {
    setForm(FORM_VACIO);
    setAlcance([]);
    setVerClave(false);
    setError(null);
    nombreEditado.current = false;
    setConsulta("idle");
  };

  const agregarAlcance = (ubigeo: string) => {
    if (!ubigeo || alcance.includes(ubigeo)) return;
    setAlcance((a) => [...a, ubigeo].sort((x, y) => x.localeCompare(y)));
  };

  const quitarAlcance = (ubigeo: string) =>
    setAlcance((a) => a.filter((x) => x !== ubigeo));

  const crear = async () => {
    setError(null);
    setMensaje(null);
    if (!form.email.includes("@")) return setError("Ingrese un email válido.");
    if (!/^\d{8}$/.test(form.dni)) return setError("El DNI debe tener 8 dígitos.");
    if (dniDuplicado)
      return setError(
        `El DNI ${form.dni} ya tiene cuenta (${dniDuplicado.nombres} ${dniDuplicado.apellidos}).`
      );
    if (!form.nombres.trim() || !form.apellidos.trim())
      return setError("Nombres y apellidos son obligatorios.");
    if (!form.rol) return setError("Elija el rol del nuevo usuario.");
    if (!rolesPermitidos.includes(form.rol))
      return setError(`Tu rol (${miRol}) no puede crear el rol ${form.rol}.`);
    if (form.contrasena.length < 8)
      return setError("La contraseña inicial debe tener al menos 8 caracteres.");
    if (!esGlobal && alcance.length === 0)
      return setError("Asigne al menos una provincia o distrito a este rol territorial.");

    setGuardando(true);
    try {
      const nuevo = await api.crearUsuario({
        ...form,
        email: form.email.trim().toLowerCase(),
        nombres: form.nombres.trim(),
        apellidos: form.apellidos.trim(),
        telefono: form.telefono?.trim() || undefined,
        alcance_ubigeos: esGlobal ? [] : alcance,
      });
      setUsuarios((lista) => ordenarUsuarios([...lista, nuevo]));
      setCreado({
        email: nuevo.email,
        rol: nuevo.rol,
        contrasena: form.contrasena,
      });
      setMensaje(`Usuario ${nuevo.email} creado correctamente.`);
      setForm(FORM_VACIO);
      setAlcance([]);
      setVerClave(false);
      setMostrarForm(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setGuardando(false);
    }
  };

  const alternarActivo = async (u: UsuarioAdmin) => {
    setError(null);
    try {
      const actualizado = await api.editarUsuario(u.id, { activo: !u.activo });
      setUsuarios((lista) =>
        lista.map((x) => (x.id === u.id ? actualizado : x))
      );
      setMensaje(`${actualizado.email} ${actualizado.activo ? "activado" : "desactivado"}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const restablecerClave = async (u: UsuarioAdmin) => {
    const nueva = window.prompt(
      `Nueva clave para ${u.email} (mínimo 8 caracteres):`
    );
    if (nueva === null) return;
    if (nueva.length < 8) return setError("La contraseña mínima es 8 caracteres.");
    setError(null);
    try {
      const r = await api.resetClave(u.id, nueva);
      setUsuarios((lista) =>
        lista.map((x) => (x.id === u.id ? { ...x, debe_cambiar_clave: true } : x))
      );
      setMensaje(r.mensaje);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const editarAlcance = async (u: UsuarioAdmin) => {
    const texto = window.prompt(
      `Alcance de ${u.email} (ubigeos de 6 dígitos separados por coma; vacío = sin jurisdicción):`,
      u.alcance_ubigeos.join(", ")
    );
    if (texto === null) return;
    const nuevo = texto
      .split(/[,\s]+/)
      .map((s) => s.trim())
      .filter((s) => /^\d{6}$/.test(s));
    setError(null);
    try {
      const actualizado = await api.editarUsuario(u.id, { alcance_ubigeos: nuevo });
      setUsuarios((lista) =>
        lista.map((x) => (x.id === u.id ? actualizado : x))
      );
      setMensaje(`Alcance de ${actualizado.email} actualizado.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const copiarCredenciales = async () => {
    if (!creado) return;
    const texto =
      `Usuario: ${creado.email}\n` +
      `Clave inicial: ${creado.contrasena}\n` +
      `Acceso: ${window.location.origin}`;
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 2000);
    } catch {
      setError("No se pudo copiar automáticamente. Copie el email y la clave a mano.");
    }
  };

  /* Clave legible para el envío: prefijo del sistema + 4 dígitos aleatorios
   * (mínimo 8 caracteres exigido por el backend; corta de dictar por teléfono). */
  const generarClave = () =>
    `FA.Arequipa.${Math.floor(1000 + Math.random() * 9000)}`;

  const abrirWhatsApp = async (
    u: UsuarioAdmin,
    clave?: string
  ) => {
    if (!u.telefono) {
      setError(`${u.nombre_completo} no tiene teléfono registrado (botón Editar).`);
      return;
    }
    const digitos = u.telefono.replace(/\D/g, "");
    const destino =
      digitos.length === 9 && digitos.startsWith("9") ? `51${digitos}`
      : digitos.length === 11 && digitos.startsWith("51") ? digitos
      : null;
    if (!destino) {
      setError(
        `El teléfono de ${u.nombre_completo} no es un celular peruano válido (${u.telefono}).`
      );
      return;
    }
    setError(null);
    setWaEnCurso(u.id);
    try {
      /* La clave viene del respaldo; si la cuenta no tiene (sembrada o
       * anterior al respaldo), se ofrece generarle una nueva en el mismo
       * gesto: confirmar = restablecer y mandar el WhatsApp con ella. */
      let claveEnviar = clave;
      let email = u.email;
      if (!claveEnviar) {
        const cred = await api.credencialUsuario(u.id);
        if (!cred) {
          const acepta = window.confirm(
            `${u.nombre_completo} no tiene clave respaldada todavía.\n\n` +
              `¿Le genero una clave nueva y se la envío por WhatsApp? ` +
              `La actual deja de servir.`
          );
          if (!acepta) return;
          claveEnviar = generarClave();
          await api.resetClave(u.id, claveEnviar);
          setUsuarios((lista) =>
            lista.map((x) =>
              x.id === u.id ? { ...x, debe_cambiar_clave: true } : x
            )
          );
        } else {
          claveEnviar = cred.password_visible;
          email = cred.email;
        }
      }
      const rol = ROL_LABEL[u.rol] ?? u.rol;
      const texto =
        `Hola ${u.nombres}! Te creo como ${rol} en el Cómputo Rápido de ` +
        `Fuerza Arequipeña (Elecciones Arequipa 2026).\n\n` +
        `Entrá acá: ${window.location.origin}\n` +
        `Usuario: ${email}\n` +
        `Clave: ${claveEnviar}\n\n` +
        `Al primer ingreso el sistema pide cambiar la clave. Cualquier cosa me avisás.`;
      const win = window.open(
        `https://wa.me/${destino}?text=${encodeURIComponent(texto)}`,
        "_blank",
        "noopener"
      );
      if (!win) {
        setError(
          "El navegador bloqueó la ventana de WhatsApp: permití los pop-ups " +
            "de este sitio y volvé a intentar."
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setWaEnCurso(null);
    }
  };

  /* Excel de contingencia: todas las cuentas con sus claves respaldadas, con
   * las columnas exactas que lee «Cargar Excel». */
  const bajarExcel = async () => {
    setError(null);
    setCargandoExcel(true);
    try {
      const blob = await api.credencialesExcel();
      const nombre =
        `credenciales_computo_${new Date().toISOString().slice(0, 10)}.xlsx`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = nombre;
      a.click();
      URL.revokeObjectURL(url);
      setMensaje(
        "Excel de credenciales descargado. Las claves viajan en claro: guardalo bajo llave."
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setCargandoExcel(false);
    }
  };

  /* Cargar el Excel de vuelta: upsert de cuentas (crea las que falten,
   * actualiza las existentes). Los errores por fila no abortan la carga. */
  const importarExcel = async (archivo: File) => {
    setImportando(true);
    setError(null);
    setMensaje(null);
    setResultadoImport(null);
    try {
      setResultadoImport(await api.importarCredenciales(archivo));
      await cargar();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setImportando(false);
      if (archivoExcelRef.current) archivoExcelRef.current.value = "";
    }
  };

  if (!puedeGestionar) {
    return (
      <div className="rounded-2xl bg-white border border-[#E4E4E8] p-8 text-center">
        <ShieldCheck size={26} className="mx-auto text-[#707070]" />
        <p className="mt-3 text-[13px] font-semibold text-[#1D1D1F]">Acceso restringido</p>
        <p className="mt-1 text-[12px] text-[#6E6E73]">
          Tu rol ({miRol || "sin sesión"}) no puede gestionar usuarios.
        </p>
      </div>
    );
  }

  const activos = usuarios.filter((u) => u.activo).length;
  const conClaveInicial = usuarios.filter((u) => u.debe_cambiar_clave).length;
  const texto = busqueda.trim().toLowerCase();

  /* Roles presentes en la bandeja, en el orden jerárquico del sistema y con
   * su conteo: así el desplegable no ofrece roles que no existen. */
  const rolesEnLista = ORDEN_ROL.map((rol) => ({
    rol,
    n: usuarios.filter((u) => u.rol === rol).length,
  })).filter((r) => r.n > 0);

  /* Ámbito = el ubigeo elegido (provincia 4 o distrito 6). Un alcance cubre
   * al otro en los dos sentidos: un coordinador provincial «está» en cada uno
   * de sus distritos, y un responsable distrital está dentro de su provincia.
   * Los roles globales aparecen en cualquier territorio porque su competencia
   * alcanza a todo el país. */
  const visibles = usuarios.filter((u) => {
    if (rolFiltro && u.rol !== rolFiltro) return false;
    if (texto) {
      const campos = [u.nombre_completo, u.dni, u.email, ROL_LABEL[u.rol] ?? u.rol]
        .join(" ")
        .toLowerCase();
      if (!campos.includes(texto)) return false;
    }
    if (!ambitoFiltro) return true;
    const global = ROLES_GLOBALES.includes(u.rol);
    if (ambitoFiltro === "NACIONAL") return global;
    /* «Sin alcance» es una alerta de datos, no un territorio: busca la cuenta
     * territorial a la que le falta el ubigeo. Un rol global no tiene alcance
     * por diseño y no debe contarse como error. */
    if (ambitoFiltro === "SIN_ALCANCE") return !global && u.alcance_ubigeos.length === 0;
    if (global) return true;
    const elegido = prefijo(ambitoFiltro);
    return u.alcance_ubigeos.some(
      (a) => ambitoFiltro.startsWith(prefijo(a)) || a.startsWith(elegido)
    );
  });
  const hayFiltro = Boolean(texto || rolFiltro || ambitoFiltro);
  /* La lista llega ordenada por rol y apellido, así que el corte por página
   * respeta esa agrupación: cada rol queda junto dentro de su página. */
  const paginas = Math.max(1, Math.ceil(visibles.length / POR_PAGINA));
  const paginaSegura = Math.min(pagina, paginas);
  const desde = (paginaSegura - 1) * POR_PAGINA;
  const paginaVisible = visibles.slice(desde, desde + POR_PAGINA);

  return (
    <div className="space-y-4">
      <EncabezadoPagina
        kicker="Sistema · Accesos"
        titulo="Usuarios y accesos"
        descripcion="Quién puede entrar, con qué rol y sobre qué territorio. El alta es administrativa: el rol define qué se puede hacer y el alcance delimita provincia, distrito o local."
        acciones={
          <>
            {esAdmin && (
              <>
                <input
                  ref={archivoExcelRef}
                  type="file"
                  accept=".xlsx"
                  className="hidden"
                  aria-label="Cargar Excel de credenciales"
                  onChange={(e) => {
                    const archivo = e.target.files?.[0];
                    if (archivo) void importarExcel(archivo);
                  }}
                />
                <button
                  onClick={() => void bajarExcel()}
                  disabled={cargandoExcel}
                  title="Descarga todas las cuentas con sus claves: el respaldo para reconstruir el sistema si falla"
                  className="flex h-9 items-center gap-1.5 rounded-lg border border-[#D6D6D6] bg-white px-3.5 text-[12px] font-semibold text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
                >
                  {cargandoExcel ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Download size={13} />
                  )}
                  Excel
                </button>
                <button
                  onClick={() => archivoExcelRef.current?.click()}
                  disabled={importando}
                  title="Crea las cuentas que falten y actualiza las existentes desde el Excel de credenciales"
                  className="flex h-9 items-center gap-1.5 rounded-lg border border-[#D6D6D6] bg-white px-3.5 text-[12px] font-semibold text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
                >
                  {importando ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Upload size={13} />
                  )}
                  Cargar Excel
                </button>
              </>
            )}
            {rolesPermitidos.length > 0 && (
              <button
                onClick={() => setMostrarForm((v) => !v)}
                className="flex h-9 items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3.5 text-[12px] font-semibold text-white transition hover:bg-[#333336]"
              >
                {mostrarForm ? <X size={13} /> : <UserPlus size={13} />}
                {mostrarForm ? "Cerrar alta" : "Nuevo usuario"}
              </button>
            )}
          </>
        }
      />
      <section className="rounded-2xl border border-[#E4E4E8] bg-white p-4 sm:p-5">
        <div className="grid grid-cols-3 gap-2">
          {[
            ["Usuarios", usuarios.length, "en total"],
            ["Activos", activos, "pueden ingresar"],
            ["Clave inicial", conClaveInicial, "asignada por el alta"],
          ].map(([etiqueta, valor, bajada]) => (
            <div key={String(etiqueta)} className="rounded-lg bg-[#F6F6F7] px-3 py-2.5">
              <p className="text-[10px] font-semibold uppercase tracking-[0.07em] text-[#86868B]">
                {etiqueta}
              </p>
              <p className="mt-1.5 text-[22px] font-semibold leading-none tracking-[-0.03em] tabular-nums text-[#1D1D1F]">
                {String(valor)}
              </p>
              <p className="mt-1 text-[10px] text-[#707070]">{bajada}</p>
            </div>
          ))}
        </div>

        <div className="mt-3 flex items-start gap-2 rounded-lg bg-[#F5F5F7] px-3 py-2 text-[11px] leading-relaxed text-[#48484A]">
          <Users size={13} className="mt-0.5 shrink-0 text-[#707070]" />
          <span>
            Tu rol es <b className="font-semibold text-[#1D1D1F]">{ROL_LABEL[miRol] ?? miRol}</b>.{" "}
            {rolesPermitidos.length
              ? `Podés crear: ${rolesPermitidos.map((r) => ROL_LABEL[r] ?? r).join(", ")}.`
              : "Tu rol sólo puede consultar la lista."}
          </span>
        </div>
      </section>

      {creado && (
        <section className="rounded-xl border border-[#CFE0D6] bg-[#F1F8F4] p-4">
          <div className="flex items-start gap-3">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#0E7A4A] text-white">
              <Check size={16} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold text-[#0B5F39]">Usuario creado</p>
              <p className="mt-0.5 text-[11px] text-[#0E7A4A]">
                Entregá estas credenciales al usuario. La clave no se volverá a mostrar.
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <code className="rounded-md border border-[#CFE0D6] bg-white px-2 py-1 text-[11px] font-medium text-[#424245]">
                  {creado.email}
                </code>
                <code className="rounded-md border border-[#CFE0D6] bg-white px-2 py-1 text-[11px] font-medium text-[#424245]">
                  {creado.contrasena}
                </code>
                <span className="rounded-md bg-[#E7F2EC] px-2 py-0.5 text-[10px] font-medium text-[#0E7A4A]">
                  {ROL_LABEL[creado.rol] ?? creado.rol}
                </span>
                <button
                  onClick={() => void copiarCredenciales()}
                  className="flex h-7 items-center gap-1 rounded-md border border-[#B7D6C5] bg-white px-2 text-[10px] font-medium text-[#0E7A4A] transition hover:bg-[#E7F2EC]"
                >
                  {copiado ? <Check size={11} /> : <Copy size={11} />}
                  {copiado ? "Copiado" : "Copiar"}
                </button>
              </div>
            </div>
            <button
              onClick={() => setCreado(null)}
              aria-label="Cerrar credenciales"
              className="rounded-md p-1.5 text-[#0E7A4A] transition hover:bg-[#E7F2EC]"
            >
              <X size={15} />
            </button>
          </div>
        </section>
      )}

      {resultadoImport && (
        <section
          className={`rounded-xl border p-4 ${
            resultadoImport.errores.length
              ? "border-[#EFE0C4] bg-[#FFF8E9]"
              : "border-[#CFE0D6] bg-[#F1F8F4]"
          }`}
        >
          <div className="flex items-start gap-3">
            <span
              className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white ${
                resultadoImport.errores.length ? "bg-[#B26A00]" : "bg-[#0E7A4A]"
              }`}
            >
              {resultadoImport.errores.length ? (
                <AlertTriangle size={16} />
              ) : (
                <Check size={16} />
              )}
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold text-[#1D1D1F]">
                Excel cargado: {resultadoImport.creados} creados,{" "}
                {resultadoImport.actualizados} actualizados
                {resultadoImport.errores.length > 0 &&
                  `, ${resultadoImport.errores.length} con error`}
              </p>
              {resultadoImport.errores.length > 0 && (
                <ul className="mt-2 space-y-1">
                  {resultadoImport.errores.slice(0, 8).map((e) => (
                    <li
                      key={e.fila}
                      className="text-[11px] leading-snug text-[#8A5410]"
                    >
                      <b className="font-semibold">Fila {e.fila}</b>
                      {e.usuario ? ` (${e.usuario})` : ""}: {e.error}
                    </li>
                  ))}
                  {resultadoImport.errores.length > 8 && (
                    <li className="text-[11px] text-[#8A5410]">
                      …y {resultadoImport.errores.length - 8} errores más.
                    </li>
                  )}
                </ul>
              )}
            </div>
            <button
              onClick={() => setResultadoImport(null)}
              aria-label="Cerrar resultado"
              className="rounded-md p-1.5 text-[#8A5410] transition hover:bg-[#F5E9D2]"
            >
              <X size={15} />
            </button>
          </div>
        </section>
      )}

      {mensaje && !creado && (
        <p className="rounded-lg border border-[#CFE0D6] bg-[#F1F8F4] px-4 py-2.5 text-[12px] font-medium text-[#0E7A4A]">
          {mensaje}
        </p>
      )}
      {error && (
        <p className="rounded-lg border border-[#F2D3D0] bg-[#FDF3F2] px-4 py-2.5 text-[12px] font-medium text-[#A82B24]">
          {error}
        </p>
      )}

      {mostrarForm && rolesPermitidos.length > 0 && (
        <section className="rounded-2xl bg-white border border-[#E4E4E8] p-4 sm:p-5">
          <h3 className="text-[14px] font-semibold text-[#1D1D1F]">Alta de usuario</h3>
          <p className="mt-0.5 text-[11px] text-[#707070]">
            Completá los datos y asigná el alcance. El email y el DNI deben ser únicos.
          </p>

          <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            <label className="block">
              <span className={ETIQUETA}>Email institucional</span>
              <input
                type="email"
                value={form.email}
                onChange={(e) => setCampo("email", e.target.value)}
                placeholder="coord.mollendo@computoarequipa.gob.pe"
                className={CAMPO}
              />
            </label>

            <div className="block">
              <span className={ETIQUETA}>DNI (8 dígitos)</span>
              <input
                value={form.dni}
                onChange={(e) =>
                  setCampo("dni", e.target.value.replace(/\D/g, "").slice(0, 8))
                }
                inputMode="numeric"
                placeholder="40000009"
                className={`${CAMPO} tabular-nums`}
              />
              {/* El DNI trae los nombres; el aviso dice qué pasó para que nadie
                  espere un autocompletado que no va a llegar. */}
              {dniDuplicado ? (
                <p className="mt-1 text-[10px] font-medium leading-snug text-[#C21C16]">
                  Ya tiene cuenta: {dniDuplicado.nombres} {dniDuplicado.apellidos}{" "}
                  ({ROL_LABEL[dniDuplicado.rol] ?? dniDuplicado.rol}).
                </p>
              ) : consulta !== "idle" && consulta !== "sin_servicio" ? (
                <p
                  className={`mt-1 flex items-start gap-1 text-[10px] leading-snug ${
                    consulta === "ok" ? "text-[#0E7A4A]" : "text-[#B26A00]"
                  }`}
                >
                  {consulta === "buscando" ? (
                    <>
                      <Loader2 size={10} className="mt-px shrink-0 animate-spin" />
                      Buscando el nombre…
                    </>
                  ) : consulta === "ok" ? (
                    <>
                      <Check size={10} className="mt-px shrink-0" />
                      Nombres traídos del DNI
                    </>
                  ) : (
                    "Ese DNI no figura en RENIEC: escribí los nombres a mano."
                  )}
                </p>
              ) : null}
            </div>

            <label className="block">
              <span className={ETIQUETA}>Teléfono</span>
              <input
                value={form.telefono ?? ""}
                onChange={(e) => setCampo("telefono", e.target.value)}
                placeholder="959000009"
                className={CAMPO}
              />
            </label>

            <label className="block">
              <span className={ETIQUETA}>Nombres</span>
              <input
                value={form.nombres}
                onChange={(e) => {
                  nombreEditado.current = true;
                  setCampo("nombres", e.target.value);
                }}
                placeholder="Rosa"
                className={CAMPO}
              />
            </label>

            <label className="block">
              <span className={ETIQUETA}>Apellidos</span>
              <input
                value={form.apellidos}
                onChange={(e) => {
                  nombreEditado.current = true;
                  setCampo("apellidos", e.target.value);
                }}
                placeholder="Delgado Vela"
                className={CAMPO}
              />
            </label>

            <label className="block">
              <span className={ETIQUETA}>Rol</span>
              <select
                value={form.rol}
                onChange={(e) => {
                  const rol = e.target.value;
                  setCampo("rol", rol);
                  if (ROLES_GLOBALES.includes(rol)) setAlcance([]);
                }}
                className={CAMPO}
              >
                <option value="">— elegir —</option>
                {rolesPermitidos.map((r) => (
                  <option key={r} value={r}>
                    {ROL_LABEL[r] ?? r}
                  </option>
                ))}
              </select>
            </label>

            <label className="block md:col-span-2 xl:col-span-1">
              <span className={ETIQUETA}>Contraseña inicial (mín. 8)</span>
              <span className="relative block">
                <input
                  type={verClave ? "text" : "password"}
                  value={form.contrasena}
                  onChange={(e) => setCampo("contrasena", e.target.value)}
                  placeholder="••••••••"
                  autoComplete="new-password"
                  className={`${CAMPO} pr-16`}
                />
                <button
                  type="button"
                  onClick={() => setVerClave((v) => !v)}
                  className="absolute right-1.5 top-1/2 h-7 -translate-y-1/2 rounded-md px-2 text-[10px] font-medium text-[#48484A] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
                >
                  {verClave ? "Ocultar" : "Ver"}
                </button>
              </span>
            </label>

            <div className="md:col-span-2 xl:col-span-3">
              <span className={ETIQUETA}>Alcance territorial</span>
              {esGlobal ? (
                <div className="rounded-lg bg-[#F5F5F7] px-3 py-2.5 text-[11px] font-medium text-[#6E6E73]">
                  Este rol tiene alcance nacional; no requiere provincia ni distrito.
                </div>
              ) : (
                <>
                  {alcance.length > 0 && (
                    <div className="mb-2 flex flex-wrap gap-1.5">
                      {alcance.map((u) => (
                        <span
                          key={u}
                          className="inline-flex items-center gap-1 rounded-md bg-[#F5F5F7] px-2 py-1 text-[10px] font-medium text-[#424245] ring-1 ring-inset ring-[#D6D6D6]"
                        >
                          {etiquetaAlcance(u)}
                          <button
                            type="button"
                            onClick={() => quitarAlcance(u)}
                            aria-label={`Quitar ${etiquetaAlcance(u)}`}
                            className="rounded p-0.5 text-[#707070] transition hover:bg-[#D6D6D6] hover:text-[#424245]"
                          >
                            <X size={10} />
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                  <select
                    value=""
                    onChange={(e) => agregarAlcance(e.target.value)}
                    disabled={!form.rol}
                    className={CAMPO}
                  >
                    <option value="">
                      {form.rol ? "Agregar provincia o distrito…" : "Elija primero el rol…"}
                    </option>
                    {opciones.provincias.length > 0 && (
                      <optgroup label="Provincias">
                        {opciones.provincias.map((p) => (
                          <option key={p.ubigeo} value={p.ubigeo}>
                            {p.texto}
                          </option>
                        ))}
                      </optgroup>
                    )}
                    {opciones.distritos.length > 0 && (
                      <optgroup label="Distritos">
                        {opciones.distritos.map((d) => (
                          <option key={d.ubigeo} value={d.ubigeo}>
                            {d.texto}
                          </option>
                        ))}
                      </optgroup>
                    )}
                  </select>
                  <p className="mt-1 text-[10px] text-[#707070]">
                    Un coordinador provincial usa la provincia; un coordinador local
                    o responsable distrital, el distrito.
                  </p>
                </>
              )}
              {form.rol && (
                <p className="mt-1.5 rounded-md bg-[#F5F5F7] px-2.5 py-1.5 text-[10px] font-medium text-[#6E6E73]">
                  {ROL_AYUDA[form.rol] ?? ""}
                </p>
              )}
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#D6D6D6] pt-3">
            <p className="text-[10px] text-[#707070]">
              La clave se muestra una sola vez al crear el usuario.
            </p>
            <div className="flex gap-2">
              <button
                onClick={limpiar}
                disabled={guardando}
                className="h-9 rounded-lg border border-[#D6D6D6] px-3 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:opacity-40"
              >
                Limpiar
              </button>
              <button
                onClick={() => void crear()}
                disabled={guardando || Boolean(dniDuplicado)}
                className="flex h-9 items-center gap-1.5 rounded-lg bg-[#1D1D1F] px-3.5 text-[11px] font-semibold text-white transition hover:bg-[#333336] disabled:cursor-not-allowed disabled:opacity-40"
              >
                <UserPlus size={13} />
                {guardando ? "Creando…" : "Crear usuario"}
              </button>
            </div>
          </div>
        </section>
      )}

      <section className="overflow-hidden rounded-2xl bg-white border border-[#E4E4E8]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D6D6D6] px-4 py-2.5">
          <p className="text-[12px] font-semibold text-[#1D1D1F]">
            {cargando
              ? "Cargando usuarios…"
              : paginas > 1
                ? `${desde + 1}–${desde + paginaVisible.length} de ${visibles.length}`
                : hayFiltro
                  ? `${visibles.length} de ${usuarios.length} usuarios`
                  : `${usuarios.length} usuarios`}
            {!cargando && hayFiltro && (
              <span className="font-normal text-[#707070]"> · filtrados</span>
            )}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <label className="block">
              <span className="sr-only">Filtrar por rol</span>
              <select
                value={rolFiltro}
                onChange={(e) => {
                  setRolFiltro(e.target.value);
                  setPagina(1);
                }}
                className={FILTRO}
              >
                <option value="">Todos los roles</option>
                {rolesEnLista.map(({ rol, n }) => (
                  <option key={rol} value={rol}>
                    {ROL_LABEL[rol] ?? rol} ({n})
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="sr-only">Filtrar por alcance territorial</span>
              <select
                value={ambitoFiltro}
                onChange={(e) => {
                  setAmbitoFiltro(e.target.value);
                  setPagina(1);
                }}
                title="Los roles globales aparecen en cualquier territorio porque su competencia alcanza a todo el país"
                className={FILTRO}
              >
                <option value="">Todo el territorio</option>
                <option value="NACIONAL">Alcance nacional</option>
                <option value="SIN_ALCANCE">Sin alcance asignado</option>
                <optgroup label="Provincias">
                  {opciones.provincias.map((p) => (
                    <option key={p.ubigeo} value={p.ubigeo}>
                      {p.texto}
                    </option>
                  ))}
                </optgroup>
                {opciones.provincias.map((p) => {
                  /* La provincia llega como ubigeo de 6 (`040100`) y sus
                   * distritos como `040101`: el parentesco está en los cuatro
                   * primeros dígitos, no en el prefijo completo. */
                  const prov4 = p.ubigeo.slice(0, 4);
                  const hijos = opciones.distritos.filter(
                    (d) => d.ubigeo.slice(0, 4) === prov4
                  );
                  if (!hijos.length) return null;
                  return (
                    <optgroup key={p.ubigeo} label={`Distritos · ${p.texto}`}>
                      {hijos.map((d) => (
                        <option key={d.ubigeo} value={d.ubigeo}>
                          {d.texto.split(" · ")[0]}
                        </option>
                      ))}
                    </optgroup>
                  );
                })}
              </select>
            </label>

            <label className="relative block">
              <span className="sr-only">Buscar usuario</span>
              <Search
                size={13}
                aria-hidden="true"
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#707070]"
              />
              <input
                value={busqueda}
                onChange={(e) => {
                  setBusqueda(e.target.value);
                  setPagina(1);
                }}
                placeholder="Nombre, DNI, correo o rol"
                className="h-8 w-56 rounded-md border border-[#D6D6D6] bg-white pl-8 pr-7 text-[11px] font-medium text-[#1D1D1F] placeholder:text-[#707070] transition focus:border-[#1D1D1F] focus:outline-none focus:ring-4 focus:ring-[#1D1D1F]/5"
              />
              {busqueda && (
                <button
                  type="button"
                  onClick={() => {
                    setBusqueda("");
                    setPagina(1);
                  }}
                  aria-label="Limpiar búsqueda"
                  className="absolute right-1 top-1/2 rounded p-1 text-[#707070] transition -translate-y-1/2 hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
                >
                  <X size={11} aria-hidden="true" />
                </button>
              )}
            </label>
            {hayFiltro && (
              <button
                type="button"
                onClick={() => {
                  setBusqueda("");
                  setRolFiltro("");
                  setAmbitoFiltro("");
                  setPagina(1);
                }}
                className="h-8 rounded-md px-2 text-[11px] font-medium text-[#48484A] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              >
                Limpiar filtros
              </button>
            )}
            <p className="hidden text-[10px] text-[#707070] xl:block">
              Sólo se listan los usuarios de tu alcance.
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="border-b border-[#D6D6D6] bg-[#F5F5F7] text-[10px] font-medium uppercase tracking-[0.05em] text-[#707070]">
              <tr>
                <th className="px-4 py-2 font-medium">Usuario</th>
                <th className="px-4 py-2 font-medium">Rol</th>
                <th className="px-4 py-2 font-medium">Alcance</th>
                <th className="px-4 py-2 font-medium">Estado</th>
                <th className="px-4 py-2 text-right font-medium">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E8E8ED]">
              {paginaVisible.map((u) => {
                const esMismo = u.id === sesion?.usuario.id;
                return (
                  <tr key={u.id} className="transition hover:bg-[#FAFAFC]">
                    <td className="px-4 py-2.5">
                      <p className="text-[12px] font-medium text-[#1D1D1F]">
                        {u.nombre_completo}
                      </p>
                      <p className="text-[11px] text-[#707070]">
                        {u.email} · DNI {u.dni}
                      </p>
                      <p className="text-[10px] text-[#707070]">
                        Último acceso: {fechaCorta(u.ultimo_acceso)}
                      </p>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`inline-block whitespace-nowrap rounded-md border px-2 py-0.5 text-[10px] font-medium ${
                          ROL_ESTILO[u.rol] ?? "border-[#D6D6D6] bg-[#F6F6F7] text-[#48484A]"
                        }`}
                      >
                        {ROL_LABEL[u.rol] ?? u.rol}
                      </span>
                    </td>
                    <td className="max-w-[17rem] px-4 py-2.5">
                      {ROLES_GLOBALES.includes(u.rol) ? (
                        <span className="text-[11px] font-medium text-[#0E7A4A]">
                          Nacional
                        </span>
                      ) : u.alcance_ubigeos.length ? (
                        <div className="flex flex-wrap gap-1">
                          {u.alcance_ubigeos.slice(0, 4).map((a) => (
                            <span
                              key={a}
                              className="rounded bg-[#F0F0F2] px-1.5 py-0.5 text-[10px] font-medium text-[#48484A]"
                            >
                              {etiquetaAlcance(a)}
                            </span>
                          ))}
                          {u.alcance_ubigeos.length > 4 && (
                            <span className="px-1 py-0.5 text-[10px] font-medium text-[#707070]">
                              +{u.alcance_ubigeos.length - 4}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-[11px] font-medium text-[#8A5410]">
                          Sin alcance
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-col items-start gap-1">
                        <span
                          className={`rounded-md px-2 py-0.5 text-[10px] font-medium ring-1 ring-inset ${
                            u.activo
                              ? "bg-[#F1F8F4] text-[#0E7A4A] ring-[#CFE0D6]"
                              : "bg-[#F5F5F7] text-[#6E6E73] ring-[#D6D6D6]"
                          }`}
                        >
                          {u.activo ? "Activo" : "Inactivo"}
                        </span>
                        {u.debe_cambiar_clave && (
                          <span className="rounded-md bg-[#FFF8E9] px-2 py-0.5 text-[9px] font-medium text-[#8A5410] ring-1 ring-inset ring-[#EFE0C4]">
                            Clave inicial
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        {esAdmin && (
                          <button
                            onClick={() => void abrirWhatsApp(u)}
                            disabled={
                              !u.telefono || !u.activo || waEnCurso === u.id
                            }
                            title={
                              !u.telefono
                                ? "Sin teléfono registrado (botón Editar)"
                                : u.activo
                                  ? "Enviarle sus accesos por WhatsApp"
                                  : "La cuenta está inactiva"
                            }
                            className={`${ACCION} flex items-center gap-1`}
                          >
                            {waEnCurso === u.id ? (
                              <Loader2 size={11} className="animate-spin" />
                            ) : (
                              <MessageCircle size={11} />
                            )}
                            WhatsApp
                          </button>
                        )}
                        <button
                          onClick={() => void alternarActivo(u)}
                          disabled={esMismo}
                          title={esMismo ? "No puedes desactivarte a ti mismo" : undefined}
                          className={ACCION}
                        >
                          {u.activo ? "Desactivar" : "Activar"}
                        </button>
                        <button
                          onClick={() => void restablecerClave(u)}
                          className={`${ACCION} flex items-center gap-1`}
                        >
                          <KeyRound size={11} /> Clave
                        </button>
                        {!ROLES_GLOBALES.includes(u.rol) && (
                          <button
                            onClick={() => void editarAlcance(u)}
                            className={ACCION}
                          >
                            Alcance
                          </button>
                        )}
                        <button
                          onClick={() => abrirEdicion(u)}
                          className={ACCION}
                        >
                          Editar
                        </button>
                        <button
                          onClick={() => abrirBorrado(u)}
                          disabled={esMismo}
                          title={esMismo ? "No puedes eliminar tu propia cuenta" : undefined}
                          className="h-7 rounded-md border border-[#E9C9C6] px-2 text-[11px] font-medium text-[#C21C16] transition hover:border-[#C21C16] hover:bg-[#FDF1F0] disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          Eliminar
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
              {!cargando && paginaVisible.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-[12px] text-[#707070]">
                    {hayFiltro
                      ? texto
                        ? `Ningún usuario coincide con «${busqueda.trim()}»${
                            rolFiltro || ambitoFiltro ? " y los filtros elegidos" : ""
                          }.`
                        : "Ningún usuario coincide con los filtros elegidos."
                      : "Todavía no hay usuarios en tu alcance."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Paginación: la tabla dejaba de ser una tira de 9 000 px. El corte
            respeta el orden por rol, así que cada página sigue agrupada. */}
        {paginas > 1 && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#D6D6D6] px-4 py-2.5">
            <button
              type="button"
              onClick={() => setPagina(Math.max(1, paginaSegura - 1))}
              disabled={paginaSegura <= 1}
              className="h-8 rounded-md border border-[#D6D6D6] px-3 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:cursor-not-allowed disabled:opacity-40"
            >
              ← Anterior
            </button>
            <p className="text-[10px] tabular-nums text-[#707070]">
              Página {paginaSegura} de {paginas}
            </p>
            <button
              type="button"
              onClick={() => setPagina(Math.min(paginas, paginaSegura + 1))}
              disabled={paginaSegura >= paginas}
              className="h-8 rounded-md border border-[#D6D6D6] px-3 text-[11px] font-medium text-[#48484A] transition hover:border-[#C7C7CC] hover:text-[#1D1D1F] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Siguiente →
            </button>
          </div>
        )}
      </section>

      {/* ------------------------- Editar usuario ------------------------- */}
      {editando && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Editar usuario"
          className="fixed inset-0 z-[90] flex items-end justify-center bg-[#1D1D1F]/45 backdrop-blur-[2px] sm:items-center sm:p-4"
        >
          <div className="w-full max-w-[420px] rounded-t-2xl bg-white shadow-[0_-8px_40px_rgba(0,0,0,0.18)] sm:rounded-2xl">
            <header className="flex items-start justify-between gap-3 border-b border-[#E4E4E8] px-5 py-3.5">
              <div className="min-w-0">
                <p className="fa-label">Editar usuario</p>
                <p className="mt-0.5 truncate text-[11px] text-[#6E6E73]">
                  {editando.email} · DNI {editando.dni} · {ROL_LABEL[editando.rol] ?? editando.rol}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditando(null)}
                aria-label="Cerrar edición"
                className="rounded-md p-1 text-[#707070] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              >
                <X size={15} />
              </button>
            </header>
            <div className="space-y-3 px-5 py-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block">
                  <span className={ETIQUETA}>Nombres</span>
                  <input
                    value={eNombres}
                    onChange={(e) => setENombres(e.target.value)}
                    autoFocus
                    className={CAMPO}
                  />
                </label>
                <label className="block">
                  <span className={ETIQUETA}>Apellidos</span>
                  <input
                    value={eApellidos}
                    onChange={(e) => setEApellidos(e.target.value)}
                    className={CAMPO}
                  />
                </label>
              </div>
              <label className="block">
                <span className={ETIQUETA}>Teléfono</span>
                <input
                  value={eTelefono}
                  onChange={(e) => setETelefono(e.target.value)}
                  inputMode="tel"
                  placeholder="Sin teléfono"
                  className={`${CAMPO} tabular-nums`}
                />
              </label>
              <p className="text-[10.5px] leading-relaxed text-[#86868B]">
                El correo, el DNI y el rol no se cambian: son la identidad de
                acceso y los permisos que ya se otorgaron.
              </p>
              {errorDialogo && (
                <p className="text-[11px] leading-relaxed text-[#C21C16]">{errorDialogo}</p>
              )}
            </div>
            <footer className="flex items-center justify-end gap-2 border-t border-[#E4E4E8] bg-[#FAFAFC] px-5 py-3">
              <button
                type="button"
                onClick={() => setEditando(null)}
                className="rounded-lg px-3 py-1.5 text-[11.5px] font-medium text-[#48484A] transition hover:bg-white hover:text-[#1D1D1F]"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => void guardarEdicion()}
                disabled={ocupado}
                className="rounded-lg bg-[#1D1D1F] px-3.5 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-[#333336] disabled:opacity-50"
              >
                {ocupado ? "Guardando…" : "Guardar cambios"}
              </button>
            </footer>
          </div>
        </div>
      )}

      {/* ------------------------ Eliminar usuario ------------------------ */}
      {borrando && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Eliminar usuario"
          className="fixed inset-0 z-[90] flex items-center justify-center bg-[#1D1D1F]/45 p-4 backdrop-blur-[2px]"
        >
          <div className="w-full max-w-[390px] rounded-2xl bg-white p-5 shadow-[0_18px_50px_rgba(0,0,0,0.2)]">
            <p className="text-[13.5px] font-semibold text-[#1D1D1F]">
              ¿Eliminar a {borrando.nombre_completo}?
            </p>
            <p className="mt-1 text-[11.5px] leading-relaxed text-[#6E6E73]">
              Se borra la cuenta {borrando.email}, su alcance y sus sesiones. No
              se puede deshacer. Si sólo querés quitarle el acceso, desactivalo.
            </p>
            <label className="mt-3 block">
              <span className="mb-1 block text-[10.5px] text-[#6E6E73]">
                Escribí el DNI{" "}
                <span className="font-mono tabular-nums">{borrando.dni}</span> para confirmar
              </span>
              <input
                value={confirmacion}
                onChange={(e) =>
                  setConfirmacion(e.target.value.replace(/\D/g, "").slice(0, 8))
                }
                inputMode="numeric"
                placeholder="8 dígitos"
                aria-label="DNI para confirmar la eliminación"
                className="w-full rounded-lg border border-[#D6D6D6] bg-white px-3 py-1.5 font-mono text-[12px] tabular-nums text-[#1D1D1F] outline-none transition focus:border-[#C21C16] focus:ring-2 focus:ring-[#C21C16]/15"
              />
            </label>
            {errorDialogo && (
              <p className="mt-2 rounded-lg border border-[#EFE0C4] bg-[#FFF8E9] px-3 py-2 text-[11px] leading-relaxed text-[#8A5200]">
                {errorDialogo}
              </p>
            )}
            <div className="mt-4 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setBorrando(null)}
                className="rounded-lg px-3 py-1.5 text-[11.5px] font-medium text-[#48484A] transition hover:bg-[#F0F0F2] hover:text-[#1D1D1F]"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => void eliminar()}
                disabled={ocupado || confirmacion !== borrando.dni}
                className="rounded-lg bg-[#C21C16] px-3.5 py-1.5 text-[11.5px] font-semibold text-white transition hover:bg-[#A81712] disabled:cursor-not-allowed disabled:opacity-30"
              >
                {ocupado ? "Eliminando…" : "Eliminar"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
