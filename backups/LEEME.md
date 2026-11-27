# `backups/` — volcados de la base

Esta carpeta guarda **el esquema** de la base, no su contenido.

| Archivo | Qué es |
|---|---|
| `computo_arequipa_backup.sql` | `pg_dump --schema-only` de `computo_arequipa` (PostgreSQL 16): tablas, tipos, funciones, vistas, triggers y comentarios. Sin filas. |

## Por qué sin datos

El volcado anterior era un `pg_dump` completo e incluía:

- 15 filas de `usuarios` con correo, DNI, teléfono y `password_hash` bcrypt real.
- 201 filas de `sesiones` con el `token_hash` de sesiones ya emitidas.
- 217 filas de `accesos_log` con correo, IP y `user_agent` de cada intento.
- 43 asignaciones de personeros y 11 filas de `usuario_alcance` (quién cubre
  qué mesa, en qué distrito).

Nada de eso hace falta para reconstruir el sistema, y los hashes de contraseña
no son inocuos: un bcrypt se ataca fuera de línea, con GPU, sin el límite de
intentos que impone el login.

## Cómo reconstruir los datos

Los datos de operación tienen su semilla versionada y son idempotentes: se
pueden correr sobre una base vacía o ya poblada.

```bash
cd backend            # SIEMPRE desde backend/ (importa app.* como paquete MIL)

venv/Scripts/python.exe -m app.seed_arequipa       # catálogo territorial
venv/Scripts/python.exe -m app.load_jne_data      # oferta electoral JNE
venv/Scripts/python.exe -m app.seed_padron_real   # padrón ONPE: 491 locales, 4.194 mesas
venv/Scripts/python.exe -m app.seed_sv            # segunda vuelta: proceso y fórmulas

# Conteo de prueba (modo DEMO sobre el padrón real)
venv/Scripts/python.exe -m app.seed_sv --demo --reset
```

Las cuentas de la jornada salen de `backend/sql/seed_auth_arequipa.sql` y el
usuario demo lo siembra `backend/app/services/seed_auth.py` al arrancar.

## Si se quiere un respaldo completo

A una carpeta fuera del repositorio:

```bash
pg_dump -Fc computo_arequipa > /ruta/fuera/del/repo/computo_arequipa_$(date +%Y%m%d).dump
```

Un volcado **con filas no se versiona**: lleva hashes de clave y tokens de
sesión de personas reales. Los artefactos locales (`backups/limpieza_*.json`)
ya están en `.gitignore`.
