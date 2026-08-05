# Guía de Respaldo y Restauración de Base de Datos (a demanda)

Esta guía describe el flujo que todo desarrollador debe seguir para generar un respaldo (*snapshot*) de la base de datos PostgreSQL en Docker y restaurarlo a demanda ante pruebas de migración o pérdida de datos.

---

## Prerrequisitos

* Tener levantados los servicios en Docker (`docker compose up -d`).
* Los contenedores deben llamarse `vlv_api_fastapi` (API) y `vlv_postgres_db` (PostgreSQL).

---

## Flujo Completo de Prueba

### Paso 1: Generar un snapshot preventivo
Ejecuta el comando para crear una copia de seguridad del estado actual de la base de datos. El archivo `.sql` se guardará automáticamente en el directorio `backups/`:

```bash
docker exec -it vlv_api_fastapi python -c "from core.database import SessionLocal; from core.migrate import crear_snapshot_db; print(crear_snapshot_db(SessionLocal()))"
