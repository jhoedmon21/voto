"""Router de autenticación: login, sesión, logout y refresh de token."""
from __future__ import annotations

import io
import logging
import re
from datetime import datetime

from fastapi import (APIRouter, Depends, File, HTTPException, Request,
                     UploadFile)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.auth import (autenticar, cerrar_sesion, necesita_refresh,
                           refrescar_sesion, requerir_rol, sesion_actual,
                           usuario_actual, alcance_ubigeos)
from app.core.database import get_db
from app.core.models import (AccesoLog, AsignacionPersonero, CheckinPersonero,
                              ROLES_SISTEMA, Usuario, UsuarioAlcance,
                              UsuarioCredencial, Venue)
from app.core.security import SESSION_TTL_HORAS, hash_password

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: EmailStr
    contrasena: str = Field(min_length=1, max_length=200)
    dispositivo: str | None = Field(default=None, max_length=120)


class TokenOut(BaseModel):
    token: str
    tipo: str = "bearer"
    expira_en_horas: int
    usuario: dict


def _serializar_usuario(usuario: Usuario) -> dict:
    return {
        "id": usuario.id,
        "email": usuario.email or "",
        "dni": usuario.dni,
        "nombres": usuario.nombres,
        "apellidos": usuario.apellidos,
        "nombre_completo": usuario.nombre_completo,
        "rol": usuario.rol,
        "alcance_ubigeos": alcance_ubigeos(usuario),
        "debe_cambiar_clave": usuario.debe_cambiar_clave,
    }


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    """Valida credenciales (bcrypt) y emite un token de sesión."""
    usuario, token, _expira = autenticar(
        db, request, payload.email, payload.contrasena, payload.dispositivo
    )
    return {
        "token": token,
        "tipo": "bearer",
        "expira_en_horas": SESSION_TTL_HORAS,
        "usuario": _serializar_usuario(usuario),
    }


@router.get("/me")
def me(usuario: Usuario = Depends(usuario_actual)):
    """Datos del usuario autenticado, con su alcance territorial."""
    return _serializar_usuario(usuario)


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db),
           sesion: "Sesion" = Depends(sesion_actual)):
    """Revoca la sesión actual (el token deja de servir de inmediato)."""
    cerrar_sesion(db, sesion)
    return {"ok": True, "mensaje": "Sesión cerrada"}


@router.post("/refresh")
def refresh(request: Request, db: Session = Depends(get_db),
            sesion: "Sesion" = Depends(sesion_actual)):
    """Rotación de token: revoca la sesión actual y emite una nueva."""
    token, expira = refrescar_sesion(db, sesion)
    return {"token": token, "tipo": "bearer", "expira_at": expira.isoformat()}


@router.get("/sesion")
def estado_sesion(sesion: "Sesion" = Depends(sesion_actual),
                  usuario: Usuario = Depends(usuario_actual)):
    """Estado de la sesión: expiración y si conviene refrescar el token."""
    return {
        "expira_at": sesion.expira_at.isoformat(),
        "refrescar": necesita_refresh(sesion),
        "rol": usuario.rol,
    }


@router.get("/usuarios")
def listar_usuarios(usuario: Usuario = Depends(usuario_actual),
                    db: Session = Depends(get_db)):
    """Lista usuarios visibles: todos (SUPER_ADMIN) o los del alcance propio.

    Coordinadores ven a su equipo (alcance intersectado) para gestionarlo;
    el resto de roles sólo se ve a sí mismo.
    """
    filas = db.query(Usuario).order_by(Usuario.rol, Usuario.apellidos).all()
    if usuario.rol in ("SUPER_ADMIN", "DIGITADOR_GLOBAL"):
        # Alcance nacional: ambos ven a todo el padrón de usuarios.
        visibles = filas
    elif usuario.rol in ("COORD_PROVINCIAL", "RESPONSABLE_DISTRITAL"):
        prefijos = _prefijos_de(usuario)
        visibles = [
            u for u in filas
            if u.id == usuario.id or any(
                _en_alcance(a, prefijos) for a in alcance_ubigeos(u)
            )
        ]
    else:
        visibles = [u for u in filas if u.id == usuario.id]
    return [_resumen_usuario(u) for u in visibles]


# ---------------------------------------------------------------------------
# Alta y gestión de usuarios (jerarquía operativa)
# ---------------------------------------------------------------------------

# Quién puede crear cada rol. SUPER_ADMIN crea cualquiera; los coordinadores
# sólo crean hacia abajo dentro de su alcance territorial. El DIGITADOR_GLOBAL
# es transversal y SÓLO lo crea SUPER_ADMIN (no aparece en ningún otro set);
# además nunca lleva filas en usuario_alcance (alcance nacional implícito).
ROLES_CREABLES = {
    "SUPER_ADMIN": set(ROLES_SISTEMA),
    "COORD_PROVINCIAL": {"RESPONSABLE_DISTRITAL", "COORD_LOCAL",
                         "DELEGADO_MESA", "PERSONERO"},
    "RESPONSABLE_DISTRITAL": {"COORD_LOCAL", "DELEGADO_MESA", "PERSONERO"},
}


class UsuarioCrearIn(BaseModel):
    email: EmailStr
    dni: str = Field(min_length=8, max_length=8, pattern=r"^[0-9]{8}$")
    nombres: str = Field(min_length=1, max_length=80)
    apellidos: str = Field(min_length=1, max_length=80)
    telefono: str | None = Field(default=None, max_length=20)
    rol: str
    contrasena: str = Field(min_length=8, max_length=200)
    alcance_ubigeos: list[str] = Field(default_factory=list)


class UsuarioEditarIn(BaseModel):
    nombres: str | None = Field(default=None, min_length=1, max_length=80)
    apellidos: str | None = Field(default=None, min_length=1, max_length=80)
    telefono: str | None = Field(default=None, max_length=20)
    activo: bool | None = None
    alcance_ubigeos: list[str] | None = None


class ClaveResetIn(BaseModel):
    nueva_clave: str = Field(min_length=8, max_length=200)


def _resumen_usuario(u: Usuario) -> dict:
    return {
        "id": u.id, "email": u.email or "", "dni": u.dni,
        "nombres": u.nombres, "apellidos": u.apellidos,
        "nombre_completo": u.nombre_completo, "telefono": u.telefono,
        "rol": u.rol, "activo": u.activo,
        "alcance_ubigeos": alcance_ubigeos(u),
        "debe_cambiar_clave": u.debe_cambiar_clave,
        "ultimo_acceso": u.ultimo_acceso.isoformat() if u.ultimo_acceso else None,
    }


def _guardar_credencial(db: Session, usuario: Usuario, clave: str) -> None:
    """Respalda la clave en claro la única vez que el sistema la conoce.

    Se llama en el alta y en el restablecimiento: es la clave que el admin
    acaba de fijar y que va a entregar (por WhatsApp, papel o Excel), así que
    guardarla es registrar lo mismo que ya circula. Alimenta el envío de
    accesos y el Excel de contingencia; borrar la cuenta limpia la fila.
    """
    fila = db.get(UsuarioCredencial, usuario.id)
    if fila is None:
        db.add(UsuarioCredencial(usuario_id=usuario.id, password_visible=clave))
    else:
        fila.password_visible = clave


def _prefijos_de(usuario: Usuario) -> list[str]:
    """Prefijos territoriales del alcance propio ('0401' cubre 0401xx)."""
    return sorted({(u or "").rstrip("0") or u for u in alcance_ubigeos(usuario)})


def _en_alcance(ubigeo: str, prefijos: list[str]) -> bool:
    return any((ubigeo or "").startswith(p) for p in prefijos)


def _puede_gestionar(creador: Usuario, objetivo: Usuario) -> None:
    """403 si el creador no puede gestionar al objetivo (rol o alcance)."""
    if creador.rol == "SUPER_ADMIN":
        return
    if objetivo.rol not in ROLES_CREABLES.get(creador.rol, set()):
        raise HTTPException(
            status_code=403,
            detail=f"Tu rol ({creador.rol}) no puede gestionar rol {objetivo.rol}",
        )
    prefijos = _prefijos_de(creador)
    if not prefijos or not all(
        _en_alcance(a, prefijos) for a in alcance_ubigeos(objetivo)
    ):
        raise HTTPException(
            status_code=403, detail="El usuario está fuera de tu alcance territorial",
        )


def _validar_alcance_nuevo(creador: Usuario, rol: str, alcance: list[str]) -> None:
    if rol not in ROLES_SISTEMA:
        raise HTTPException(status_code=422, detail=f"Rol inválido: {rol}")
    if rol not in ROLES_CREABLES.get(creador.rol, set()):
        raise HTTPException(
            status_code=403,
            detail=f"Tu rol ({creador.rol}) no puede crear rol {rol}",
        )
    if not all(isinstance(u, str) and len(u) == 6 and u.isdigit() for u in alcance):
        raise HTTPException(status_code=422, detail="Alcance: ubigeos de 6 dígitos")
    if creador.rol != "SUPER_ADMIN":
        prefijos = _prefijos_de(creador)
        fuera = [u for u in alcance if not _en_alcance(u, prefijos)]
        if fuera or (rol != "SUPER_ADMIN" and not alcance):
            raise HTTPException(
                status_code=403,
                detail=f"Alcance fuera de tu jurisdicción: {', '.join(fuera) or 'vacío'}",
            )


@router.post("/usuarios")
def crear_usuario(payload: UsuarioCrearIn,
                  usuario: Usuario = Depends(usuario_actual),
                  db: Session = Depends(get_db)):
    """Alta de usuarios: SUPER_ADMIN crea cualquiera; coordinadores crean
    hacia abajo dentro de su alcance. Devuelve el usuario sin hash."""
    _validar_alcance_nuevo(usuario, payload.rol, payload.alcance_ubigeos)
    if db.query(Usuario).filter(Usuario.email == payload.email).first():
        raise HTTPException(status_code=409, detail="El email ya está registrado")
    if db.query(Usuario).filter(Usuario.dni == payload.dni).first():
        raise HTTPException(status_code=409, detail="El DNI ya está registrado")
    nuevo = Usuario(
        email=payload.email, dni=payload.dni,
        nombres=payload.nombres.strip(), apellidos=payload.apellidos.strip(),
        telefono=payload.telefono, rol=payload.rol,
        password_hash=hash_password(payload.contrasena),
        debe_cambiar_clave=True, activo=True,
    )
    db.add(nuevo)
    db.flush()
    for ubigeo in dict.fromkeys(payload.alcance_ubigeos):
        db.add(UsuarioAlcance(usuario_id=nuevo.id, ubigeo=ubigeo))
    _guardar_credencial(db, nuevo, payload.contrasena)
    db.commit()
    db.refresh(nuevo)
    logger.info("usuario creado: %s (%s) por %s", nuevo.email, nuevo.rol, usuario.email)
    return _resumen_usuario(nuevo)


@router.patch("/usuarios/{usuario_id}")
def editar_usuario(usuario_id: int, payload: UsuarioEditarIn,
                   usuario: Usuario = Depends(usuario_actual),
                   db: Session = Depends(get_db)):
    """Edita nombre, teléfono, estado activo y alcance. No permite desactivarse
    a sí mismo ni tocar SUPER_ADMIN sin serlo."""
    objetivo = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if objetivo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if objetivo.rol == "SUPER_ADMIN" and usuario.rol != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Sólo SUPER_ADMIN gestiona SUPER_ADMIN")
    _puede_gestionar(usuario, objetivo)
    if payload.activo is False and objetivo.id == usuario.id:
        raise HTTPException(status_code=422, detail="No puedes desactivarte a ti mismo")
    if payload.nombres is not None:
        objetivo.nombres = payload.nombres.strip()
    if payload.apellidos is not None:
        objetivo.apellidos = payload.apellidos.strip()
    if payload.telefono is not None:
        objetivo.telefono = payload.telefono.strip() or None
    if payload.activo is not None:
        objetivo.activo = payload.activo
        if not payload.activo:
            objetivo.intentos_fallidos = 0
    if payload.alcance_ubigeos is not None:
        _validar_alcance_nuevo(usuario, objetivo.rol, payload.alcance_ubigeos)
        db.query(UsuarioAlcance).filter(UsuarioAlcance.usuario_id == objetivo.id).delete()
        for ubigeo in dict.fromkeys(payload.alcance_ubigeos):
            db.add(UsuarioAlcance(usuario_id=objetivo.id, ubigeo=ubigeo))
    db.commit()
    db.refresh(objetivo)
    return _resumen_usuario(objetivo)


@router.delete("/usuarios/{usuario_id}")
def eliminar_usuario(usuario_id: int,
                     usuario: Usuario = Depends(requerir_rol("SUPER_ADMIN")),
                     db: Session = Depends(get_db)):
    """Borra una cuenta del sistema. Sólo SUPER_ADMIN.

    Los coordinadores gestionan a su equipo (crear, editar, desactivar,
    restablecer clave), pero el borrado es del administrador: una baja mal
    dada pierde asignaciones y fichas sin reversa fácil. Para sacar a alguien
    del sistema sin borrar su historial, el camino es desactivarlo.

    Dos cosas no se permiten ni al SUPER_ADMIN: borrarse a sí mismo (dejaría
    la sesión abierta apuntando a una cuenta que ya no existe) y quedarse sin
    ningún SUPER_ADMIN activo. Un personero con check-ins tampoco: esos
    registros son la prueba de que estuvo en la mesa — ahí se desactiva.
    """
    objetivo = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if objetivo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if objetivo.id == usuario.id:
        raise HTTPException(status_code=422, detail="No puedes eliminar tu propia cuenta")
    if objetivo.rol == "SUPER_ADMIN" and usuario.rol != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Sólo SUPER_ADMIN gestiona SUPER_ADMIN")
    _puede_gestionar(usuario, objetivo)

    if objetivo.rol == "SUPER_ADMIN":
        otros = (db.query(Usuario)
                 .filter(Usuario.rol == "SUPER_ADMIN", Usuario.id != objetivo.id,
                         Usuario.activo.is_(True))
                 .count())
        if objetivo.activo and otros == 0:
            raise HTTPException(
                status_code=422,
                detail="Es el último SUPER_ADMIN activo: nombra otro antes de eliminarlo")

    asignaciones = [fila.id for fila in
                    db.query(AsignacionPersonero.id)
                    .filter(AsignacionPersonero.usuario_id == objetivo.id).all()]
    if asignaciones:
        checkins = (db.query(CheckinPersonero)
                    .filter(CheckinPersonero.asignacion_id.in_(asignaciones))
                    .count())
        if checkins:
            raise HTTPException(
                status_code=409,
                detail=(f"{objetivo.nombre_completo} tiene {checkins} check-in(s) "
                        "registrados. Desactívalo en vez de eliminarlo."))
        db.query(CheckinPersonero).filter(
            CheckinPersonero.asignacion_id.in_(asignaciones)).delete(
                synchronize_session=False)
        db.query(AsignacionPersonero).filter(
            AsignacionPersonero.usuario_id == objetivo.id).delete(
                synchronize_session=False)

    nombre, email, rol = objetivo.nombre_completo, objetivo.email, objetivo.rol
    # Puede ser el coordinador de su colegio. En SQLite no hay FK que lo pase a
    # NULL, así que se limpia a mano para no dejar el local apuntando a una
    # cuenta borrada (en PostgreSQL el SET NULL también lo haría).
    db.query(Venue).filter(Venue.coordinador_id == objetivo.id).update(
        {Venue.coordinador_id: None}, synchronize_session=False)
    # El respaldo de su clave ya no sirve a nada: fuera (SQLite no cascada).
    db.query(UsuarioCredencial).filter(
        UsuarioCredencial.usuario_id == objetivo.id).delete(
            synchronize_session=False)
    db.delete(objetivo)      # alcance y sesiones caen por delete-orphan
    db.commit()
    logger.info("usuario eliminado: %s (%s) por %s", email, rol, usuario.email)
    return {"ok": True, "eliminado": nombre, "email": email}


@router.post("/usuarios/{usuario_id}/clave")
def reset_clave(usuario_id: int, payload: ClaveResetIn,
                usuario: Usuario = Depends(usuario_actual),
                db: Session = Depends(get_db)):
    """Restablece la contraseña (el usuario deberá cambiarla al entrar)."""
    objetivo = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if objetivo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if objetivo.rol == "SUPER_ADMIN" and usuario.rol != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Sólo SUPER_ADMIN gestiona SUPER_ADMIN")
    _puede_gestionar(usuario, objetivo)
    objetivo.password_hash = hash_password(payload.nueva_clave)
    objetivo.debe_cambiar_clave = True
    objetivo.intentos_fallidos = 0
    objetivo.bloqueado_hasta = None
    _guardar_credencial(db, objetivo, payload.nueva_clave)
    db.commit()
    logger.info("clave restablecida a %s por %s", objetivo.email, usuario.email)
    return {"ok": True, "mensaje": f"Clave de {objetivo.email} restablecida"}


# ---------------------------------------------------------------------------
# Credenciales: WhatsApp, Excel de contingencia y restauración
# ---------------------------------------------------------------------------

# Formato internacional sin '+' para wa.me: Perú = 51 + 9 dígitos.
_TELEFONO_DIGITOS = re.compile(r"\D+")


def _telefono_wa(telefono: str | None) -> str | None:
    """Normaliza un teléfono local a wa.me (51 + 9 dígitos).

    Acepta '959 000 009', '+51 959000009', '51959000009'. Devuelve None si no
    se puede normalizar a un número peruano válido.
    """
    if not telefono:
        return None
    digitos = _TELEFONO_DIGITOS.sub("", telefono)
    if len(digitos) == 9 and digitos.startswith("9"):
        return f"51{digitos}"
    if len(digitos) == 11 and digitos.startswith("51") and digitos[2] == "9":
        return digitos
    return None


@router.get("/usuarios/credenciales.xlsx")
def exportar_credenciales(usuario: Usuario = Depends(requerir_rol("SUPER_ADMIN")),
                          db: Session = Depends(get_db)):
    """Excel con las credenciales de todas las cuentas: el plan B.

    Si el sistema cae el día de la jornada, este archivo es lo único que hace
    falta para reconstruir los accesos (columnas idénticas a las que lee
    POST /api/auth/usuarios/importar-credenciales). Las claves que el sistema
    no llegó a respaldar (cuentas creadas antes del respaldo, semillas) salen
    vacías: hay que restablecerlas una vez para que queden cubiertas.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    filas = (
        db.query(Usuario)
        .outerjoin(UsuarioCredencial, UsuarioCredencial.usuario_id == Usuario.id)
        .order_by(Usuario.rol, Usuario.apellidos, Usuario.nombres)
        .all()
    )
    claves = {c.usuario_id: c.password_visible
              for c in db.query(UsuarioCredencial).all()}

    wb = Workbook()
    ws = wb.active
    ws.title = "usuarios"
    encabezados = ["Email", "Contrasena", "Nombres", "Apellidos", "DNI",
                   "Telefono", "Rol", "Alcance", "Estado"]
    ws.append(encabezados)
    for celda in ws[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="1D1D1F")

    for u in filas:
        ws.append([
            u.email or "",
            claves.get(u.id, ""),
            u.nombres,
            u.apellidos,
            u.dni,
            u.telefono or "",
            u.rol,
            " ".join(alcance_ubigeos(u)),
            "activo" if u.activo else "inactivo",
        ])
    anchos = [34, 20, 16, 20, 12, 14, 22, 24, 10]
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = "A2"

    con_clave = sum(1 for u in filas if u.id in claves)
    hoja = wb.create_sheet("LEEME")
    hoja.column_dimensions["A"].width = 100
    for linea in [
        f"Respaldo de credenciales — Cómputo Rápido Arequipa 2026",
        f"Generado: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        f"Cuentas: {len(filas)} · con clave respaldada: {con_clave} "
        f"(sin clave: {len(filas) - con_clave})",
        "",
        "RESTAURAR EL SISTEMA CON ESTE ARCHIVO:",
        "  1. Sistema > Usuarios > «Cargar Excel».",
        "  2. Se crean las cuentas que falten y se actualizan las existentes",
        "     (por Email; si el email no existe, se busca por DNI).",
        "  3. Las filas con Contrasena vacía NO se les cambia la clave:",
        "     restablecela a mano (botón Clave) y vuelve a generar este Excel.",
        "",
        "Las claves viajan en claro: guardá el archivo bajo llave y no lo",
        "reenvíes por canales que no sean los del comando.",
    ]:
        hoja.append([linea])
    hoja["A1"].font = Font(bold=True)

    nombre = f"credenciales_computo_{datetime.now().strftime('%Y%m%d-%H%M')}.xlsx"
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    logger.info("Excel de credenciales generado (%s cuentas, %s con clave) por %s",
                len(filas), con_clave, usuario.email)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.get("/usuarios/{usuario_id}/credencial")
def credencial_usuario(usuario_id: int,
                       usuario: Usuario = Depends(requerir_rol("SUPER_ADMIN")),
                       db: Session = Depends(get_db)):
    """La clave respaldada de una cuenta: alimenta el mensaje de WhatsApp.

    Sólo existe si el sistema fijó esa clave (alta o restablecimiento); para
    cuentas sembradas o anteriores al respaldo la respuesta es 404 y el camino
    es restablecer la clave primero.
    """
    objetivo = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if objetivo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    fila = db.get(UsuarioCredencial, objetivo.id)
    if fila is None or not fila.password_visible:
        raise HTTPException(
            status_code=404,
            detail=(f"{objetivo.nombre_completo} no tiene clave respaldada: "
                    "restablecé la clave (botón Clave) y volvé a intentar."))
    return {
        "usuario_id": objetivo.id,
        "email": objetivo.email,
        "nombre_completo": objetivo.nombre_completo,
        "rol": objetivo.rol,
        "password_visible": fila.password_visible,
    }


def _celda_txt(valor) -> str:
    """Celda de Excel a texto limpio (las numéricas vienen como float)."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


_ESTADO_SI = {"activo", "si", "sí", "true", "x", "1"}
_ESTADO_NO = {"inactivo", "no", "false", "0"}
_ALIASES = {
    "email": {"email", "correo", "usuario"},
    "contrasena": {"contrasena", "contraseña", "clave", "password"},
    "nombres": {"nombres", "nombre"},
    "apellidos": {"apellidos", "apellido"},
    "dni": {"dni", "documento"},
    "telefono": {"telefono", "teléfono", "celular", "whatsapp"},
    "rol": {"rol", "perfil"},
    "alcance": {"alcance", "alcance_ubigeos", "ubigeos", "territorio"},
    "estado": {"estado", "activo"},
}


@router.post("/usuarios/importar-credenciales")
async def importar_credenciales(
        archivo: UploadFile = File(...),
        usuario: Usuario = Depends(requerir_rol("SUPER_ADMIN")),
        db: Session = Depends(get_db)):
    """Upsert de cuentas desde el Excel de credenciales: el plan B de vuelta.

    Crea las cuentas que falten y actualiza las existentes (casando por Email;
    si no existe y el DNI sí, se actualiza esa cuenta y su email). Una fila con
    error NO aborta las demás: cada fila se confirma sola y el resultado cuenta
    creados/actualizados y detalla los errores por número de fila.
    """
    from openpyxl import load_workbook

    if (archivo.filename or "").lower().endswith(".xlsx") is False:
        raise HTTPException(422, "El archivo debe ser .xlsx (el mismo Excel que genera «Excel»).")
    datos = await archivo.read()
    if len(datos) > 5 * 1024 * 1024:
        raise HTTPException(422, "El Excel supera los 5 MB.")
    try:
        wb = load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
    except Exception as e:  # archivo corrupto o que no es xlsx
        raise HTTPException(422, f"No se pudo leer el Excel: {e}") from e

    ws = wb["usuarios"] if "usuarios" in wb.sheetnames else wb[wb.sheetnames[0]]
    filas_iter = ws.iter_rows(values_only=True)
    try:
        cabecera = next(filas_iter)
    except StopIteration:
        raise HTTPException(422, "El Excel está vacío.") from None
    columnas: dict[str, int] = {}
    for idx, celda in enumerate(cabecera):
        nombre = _celda_txt(celda).lower()
        for campo, alias in _ALIASES.items():
            if nombre in alias and campo not in columnas:
                columnas[campo] = idx
    if "email" not in columnas:
        raise HTTPException(
            422, "Falta la columna Email (primera fila del Excel: Email, Contrasena, …).")

    def campo_de(fila, campo: str) -> str:
        idx = columnas.get(campo)
        return _celda_txt(fila[idx]) if idx is not None and idx < len(fila) else ""

    resumen = {"creados": 0, "actualizados": 0,
               "errores": []}  # type: dict[str, object]

    for n_fila, fila in enumerate(filas_iter, start=2):
        if not any(_celda_txt(v) for v in fila):
            continue  # fila vacía de relleno
        vals = {campo: campo_de(fila, campo) for campo in _ALIASES}
        email = vals["email"].lower()
        try:
            if "@" not in email or len(email) > 160:
                raise ValueError(f"email inválido: «{vals['email']}»")

            clave = vals["contrasena"]
            if clave and len(clave) < 8:
                raise ValueError("la Contrasena debe tener al menos 8 caracteres")

            dni = vals["dni"]
            if dni and not re.fullmatch(r"\d{8}", dni):
                raise ValueError(f"DNI inválido: «{dni}» (8 dígitos)")

            rol = vals["rol"]
            if rol and rol.upper() not in ROLES_SISTEMA:
                raise ValueError(f"rol desconocido: «{rol}»")
            rol = rol.upper() if rol else None

            alcance = [u for u in re.split(r"[,;\s]+", vals["alcance"])
                       if re.fullmatch(r"\d{6}", u)]
            if vals["alcance"] and not alcance:
                raise ValueError(
                    f"alcance inválido: «{vals['alcance']}» (ubigeos de 6 dígitos)")

            estado_txt = vals["estado"].lower()
            activo = (True if estado_txt in _ESTADO_SI
                       else False if estado_txt in _ESTADO_NO else None)

            objetivo = db.query(Usuario).filter(Usuario.email == email).first()
            if objetivo is None and dni:
                # Restaurar sin Email coincidente: el DNI manda (la persona es
                # la misma; el correo del respaldo reemplaza al actual).
                objetivo = db.query(Usuario).filter(Usuario.dni == dni).first()

            if objetivo is None:
                # ---- alta ----
                if not dni:
                    raise ValueError("cuenta nueva sin DNI (columna obligatoria)")
                if db.query(Usuario).filter(Usuario.dni == dni).first():
                    raise ValueError(f"el DNI {dni} ya pertenece a otra cuenta")
                if not (vals["nombres"] and vals["apellidos"]):
                    raise ValueError("cuenta nueva sin Nombres/Apellidos")
                if not rol:
                    raise ValueError("cuenta nueva sin Rol")
                if not clave:
                    raise ValueError("cuenta nueva sin Contrasena")
                es_global = rol in ("SUPER_ADMIN", "DIGITADOR_GLOBAL")
                if not es_global and not alcance:
                    raise ValueError("cuenta territorial sin Alcance")
                nuevo = Usuario(
                    email=email, dni=dni,
                    nombres=vals["nombres"], apellidos=vals["apellidos"],
                    telefono=vals["telefono"] or None, rol=rol,
                    password_hash=hash_password(clave),
                    debe_cambiar_clave=True, activo=activo if activo is not None else True,
                )
                db.add(nuevo)
                db.flush()
                # SQLite reutiliza el rowid de una cuenta borrada y su FK no
                # cascada: si quedaron filas de alcance huérfanas con ese id,
                # chocarían contra el UNIQUE. Se limpian antes de insertar.
                db.query(UsuarioAlcance).filter(
                    UsuarioAlcance.usuario_id == nuevo.id).delete(
                        synchronize_session=False)
                for ubigeo in dict.fromkeys(alcance):
                    db.add(UsuarioAlcance(usuario_id=nuevo.id, ubigeo=ubigeo))
                _guardar_credencial(db, nuevo, clave)
                db.commit()
                resumen["creados"] += 1
            else:
                # ---- actualización ----
                if dni and objetivo.dni != dni:
                    raise ValueError(
                        f"DNI distinto al registrado ({objetivo.dni})")
                if vals["nombres"]:
                    objetivo.nombres = vals["nombres"]
                if vals["apellidos"]:
                    objetivo.apellidos = vals["apellidos"]
                if vals["telefono"]:
                    objetivo.telefono = vals["telefono"]
                if rol and rol != objetivo.rol:
                    objetivo.rol = rol
                if objetivo.email != email:
                    tomado = (db.query(Usuario)
                              .filter(Usuario.email == email,
                                      Usuario.id != objetivo.id).first())
                    if tomado:
                        raise ValueError(f"el email {email} ya pertenece a otra cuenta")
                    objetivo.email = email
                if activo is not None and activo != objetivo.activo:
                    if objetivo.id == usuario.id and not activo:
                        raise ValueError("no puedes desactivarte a ti mismo")
                    if (objetivo.rol == "SUPER_ADMIN" and not activo
                            and not db.query(Usuario)
                            .filter(Usuario.rol == "SUPER_ADMIN",
                                    Usuario.id != objetivo.id,
                                    Usuario.activo.is_(True)).count()):
                        raise ValueError(
                            "es el último SUPER_ADMIN activo: no se desactiva")
                    objetivo.activo = activo
                if alcance:
                    db.query(UsuarioAlcance).filter(
                        UsuarioAlcance.usuario_id == objetivo.id).delete(
                            synchronize_session=False)
                    for ubigeo in dict.fromkeys(alcance):
                        db.add(UsuarioAlcance(usuario_id=objetivo.id, ubigeo=ubigeo))
                if clave:
                    objetivo.password_hash = hash_password(clave)
                    objetivo.debe_cambiar_clave = True
                    objetivo.intentos_fallidos = 0
                    objetivo.bloqueado_hasta = None
                    _guardar_credencial(db, objetivo, clave)
                db.commit()
                resumen["actualizados"] += 1
        except ValueError as e:
            db.rollback()
            resumen["errores"].append(
                {"fila": n_fila, "usuario": email or vals.get("dni", ""),
                 "error": str(e)})  # type: ignore[union-attr]
        except Exception as e:  # noqa: BLE001 — la fila no debe tumbar la carga
            db.rollback()
            logger.exception("fila %s del Excel de credenciales: %s", n_fila, e)
            resumen["errores"].append(
                {"fila": n_fila, "usuario": email, "error": f"error inesperado: {e}"})

    wb.close()
    logger.info("importación de credenciales: %s creados, %s actualizados, "
                "%s errores (por %s)", resumen["creados"], resumen["actualizados"],
                len(resumen["errores"]), usuario.email)
    return resumen


@router.get("/accesos")
def ultimos_accesos(usuario: Usuario = Depends(requerir_rol("SUPER_ADMIN")),
                    db: Session = Depends(get_db), limite: int = 50):
    """Bitácora de accesos: sólo SUPER_ADMIN."""
    limite = max(1, min(limite, 200))
    filas = (
        db.query(AccesoLog)
        .order_by(AccesoLog.created_at.desc())
        .limit(limite)
        .all()
    )
    return [
        {
            "id": a.id, "email": str(a.email) if a.email else None,
            "exitoso": a.exitoso, "ip": a.ip, "detalle": a.detalle,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in filas
    ]
