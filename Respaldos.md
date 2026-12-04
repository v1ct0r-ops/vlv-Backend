# Guía de Respaldo y Restauración de Base de Datos (a demanda)

Esta guía describe el flujo que cualquier desarrollador debe seguir para generar un respaldo (*snapshot*) de la base de datos PostgreSQL en Docker y restaurarlo a demanda ante pruebas de migración, fallos o pérdida de datos.

---

## Prerrequisitos

* Tener levantados los servicios con Docker Compose (`docker compose up -d`).
* Los contenedores del proyecto deben estar ejecutándose con los nombres `vlv_api_fastapi` (API) y `vlv_postgres_db` (PostgreSQL).

---

## Flujo Completo de Prueba

### Paso 1: Generar un snapshot preventivo
Ejecuta el comando para crear una copia de seguridad del estado actual de la base de datos. El archivo `.sql` se guardará automáticamente en el directorio `backups/`:

`docker exec -it vlv_api_fastapi python -c "from core.migrate import crear_snapshot_db; print(crear_snapshot_db())"`

> Además, al arrancar la API se genera un respaldo automático **solo si hay migraciones pendientes** en `core/migrate.py`. Si ese respaldo falla (por ejemplo, la imagen no tiene `pg_dump` porque no se reconstruyó con `--build`), la API no arranca, para no migrar sin copia de seguridad.
>
> La carpeta `backups/` está en `.gitignore`: los respaldos contienen datos reales (usuarios, hashes, ventas) y **nunca** deben subirse al repositorio.

---

### Paso 2: Eliminar la base de datos (Simular pérdida de datos)
Para probar que la restauración funciona correctamente, fuerza el cierre de las conexiones activas y destruye la base de datos `gas_db`:

`docker exec -it vlv_postgres_db psql -U gas_user -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'gas_db' AND pid <> pg_backend_pid(); DROP DATABASE gas_db;"`

---

### Paso 3: Recrear la base de datos vacía
Crea una base de datos limpia para recibir la información del respaldo:

`docker exec -it vlv_postgres_db createdb -U gas_user gas_db`

---

### Paso 4: Ejecutar la restauración

Elige una de las tres opciones según la necesidad de la prueba:

* **Modo Interactivo (Menú de selección):**
  Muestra una lista numerada de los backups alojados en `backups/` para seleccionar cuál restaurar.
  
  `docker exec -it vlv_api_fastapi python restore.py`

* **Restaurar el snapshot más reciente:**
  Aplica directamente el último archivo `.sql` generado.
  
  `docker exec -it vlv_api_fastapi python restore.py -l`

* **Restaurar un archivo específico:**
  Indica la ruta exacta del snapshot deseado.
  
  `docker exec -it vlv_api_fastapi python restore.py -f backups/snapshot_gas_db_YYYYMMDD_HHMMSS.sql`

---

### Paso 5: Verificar la restauración
Comprueba que las tablas e información se hayan recuperado exitosamente en PostgreSQL:

`docker exec -it vlv_postgres_db psql -U gas_user -d gas_db -c "\dt"`
