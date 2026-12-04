"""Migración idempotente: agrega empresa_id a las tablas de negocio existentes.

Por qué existe: Base.metadata.create_all() solo CREA tablas que faltan; nunca
ALTERa una tabla que ya existe. En una base con datos previos (tu postgres),
la columna empresa_id nueva no aparece sola. Esta función la agrega, rellena
(backfill) las filas viejas con la empresa inicial y fija la FK + NOT NULL.

Es idempotente: si la columna ya existe (base fresca creada por create_all, o
un segundo arranque), no hace nada.
"""
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url
import os
import subprocess
from datetime import datetime
from config import settings

# Tablas raíz que llevan empresa_id. Las tablas hijas (detalles, ventas, ajustes)
# quedan aisladas por tenant a través de su FK al padre, no necesitan la columna.
TABLAS = ["productos", "movimientos_inventarios", "ingresos_factura", "rendiciones"]


def _tiene_columna(db: Session, tabla: str, columna: str) -> bool:
    dialecto = db.get_bind().dialect.name
    if dialecto == "sqlite":
        filas = db.execute(text(f"PRAGMA table_info({tabla})")).fetchall()
        return any(fila[1] == columna for fila in filas)
    # postgres (y compatibles): information_schema estándar
    q = text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = :t AND column_name = :c"
    )
    return db.execute(q, {"t": tabla, "c": columna}).first() is not None


def migrate_add_empresa_id(db: Session, empresa_id: int) -> None:
    """Agrega empresa_id a las tablas que aún no la tienen y hace backfill al
    tenant dado. En bases frescas es no-op (la columna ya la creó create_all)."""
    dialecto = db.get_bind().dialect.name

    for tabla in TABLAS:
        if _tiene_columna(db, tabla, "empresa_id"):
            continue

        # 1) columna nullable para poder rellenar las filas existentes
        db.execute(text(f"ALTER TABLE {tabla} ADD COLUMN empresa_id INTEGER"))
        # 2) backfill: todo lo viejo pertenece a la empresa inicial
        db.execute(text(f"UPDATE {tabla} SET empresa_id = :eid"), {"eid": empresa_id})

        if dialecto == "postgresql":
            # 3) recién ahora NOT NULL (ya no hay filas con null) + FK
            db.execute(text(f"ALTER TABLE {tabla} ALTER COLUMN empresa_id SET NOT NULL"))
            db.execute(text(
                f"ALTER TABLE {tabla} ADD CONSTRAINT fk_{tabla}_empresa "
                f"FOREIGN KEY (empresa_id) REFERENCES empresas(id)"
            ))
        # sqlite no soporta ALTER para NOT NULL/FK, pero ahí las tablas se crean
        # frescas desde el modelo, así que esta rama casi nunca corre en sqlite.

        db.commit()
        print(f" Migración: empresa_id agregada a {tabla} (backfill empresa {empresa_id}).")

    _migrar_unique_producto_formato(db)
    _migrar_fechas_a_timestamptz(db)


def migrate_add_chofer_id(db: Session) -> None:
    """Agrega rendiciones.chofer_id (FK a usuarios) si aún no existe.

    Nullable a propósito: el `chofer` era (y sigue siendo) un string libre; las
    rendiciones previas no tienen una cuenta asociada, así que quedan con
    chofer_id NULL. No hacemos backfill automático porque el nombre libre no
    siempre matchea de forma única una cuenta de usuario. Idempotente."""
    if _tiene_columna(db, "rendiciones", "chofer_id"):
        return

    dialecto = db.get_bind().dialect.name
    db.execute(text("ALTER TABLE rendiciones ADD COLUMN chofer_id INTEGER"))
    if dialecto == "postgresql":
        # sqlite no soporta ADD CONSTRAINT por ALTER; ahí la FK se declara al
        # crear la tabla fresca desde el modelo. En postgres la agregamos aquí.
        db.execute(text(
            "ALTER TABLE rendiciones ADD CONSTRAINT fk_rendiciones_chofer "
            "FOREIGN KEY (chofer_id) REFERENCES usuarios(id)"
        ))
    db.commit()
    print(" Migración: rendiciones.chofer_id agregada (FK usuarios, nullable).")


_COLUMNAS_VALES = [
    ("productos", "descuento_vale"),
    ("rendiciones", "total_vales"),
    ("rendiciones", "total_descuento_vales"),
]


def migrate_add_columnas_vales(db: Session) -> None:
    """Agrega las columnas nuevas de vales de gas si faltan.

    create_all() ya crea la tabla nueva rendiciones_vales, pero NO altera tablas
    existentes: por eso estas columnas se agregan a mano. Idempotente; default 0
    para que las filas viejas queden consistentes.

    - productos.descuento_vale
    - rendiciones.total_vales
    - rendiciones.total_descuento_vales
    """
    hubo_cambios = False
    for tabla, columna in _COLUMNAS_VALES:
        if _tiene_columna(db, tabla, columna):
            continue
        db.execute(text(
            f"ALTER TABLE {tabla} ADD COLUMN {columna} NUMERIC(12,2) NOT NULL DEFAULT 0"
        ))
        hubo_cambios = True
        print(f" Migración: {tabla}.{columna} agregada (default 0).")
    if hubo_cambios:
        db.commit()


# (tabla, columna) que guardan fechas y deben ser timestamptz (UTC en BD).
_COLUMNAS_FECHA = [
    ("movimientos_inventarios", "fecha"),
    ("rendiciones", "fecha"),
    ("ingresos_factura", "fecha"),
    ("usuarios", "creado_en"),
    ("empresas", "creado_en"),
]


def _migrar_fechas_a_timestamptz(db: Session) -> None:
    """Convierte las columnas de fecha de `timestamp` (naive) a `timestamptz`.

    Las filas viejas se guardaron con datetime.now() en un servidor UTC, o sea
    su hora naive YA es UTC. Por eso el USING reinterpreta el valor como UTC
    (`AT TIME ZONE 'UTC'`), sin desplazarlo. Idempotente: si la columna ya es
    timestamptz, no hace nada. Solo postgres (en sqlite no aplica el tipo)."""
    if db.get_bind().dialect.name != "postgresql":
        return

    for tabla, columna in _COLUMNAS_FECHA:
        q = text(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c"
        )
        fila = db.execute(q, {"t": tabla, "c": columna}).first()
        if fila is None or fila[0] == "timestamp with time zone":
            continue  # tabla nueva ya nace correcta, o no existe aún

        db.execute(text(
            f"ALTER TABLE {tabla} ALTER COLUMN {columna} "
            f"TYPE timestamptz USING {columna} AT TIME ZONE 'UTC'"
        ))
        db.commit()
        print(f" Migración: {tabla}.{columna} convertida a timestamptz (UTC).")


def _existe_constraint(db: Session, nombre: str) -> bool:
    q = text(
        "SELECT 1 FROM information_schema.table_constraints "
        "WHERE constraint_name = :n"
    )
    return db.execute(q, {"n": nombre}).first() is not None


def _migrar_unique_producto_formato(db: Session) -> None:
    """En postgres, cambia el UNIQUE global de productos.formato por uno
    compuesto (empresa_id, formato). Idempotente. No aplica en sqlite (ahí la
    tabla se crea fresca con el constraint correcto)."""
    if db.get_bind().dialect.name != "postgresql":
        return

    # nombre por defecto del UNIQUE de columna que crea postgres: <tabla>_<col>_key
    db.execute(text("ALTER TABLE productos DROP CONSTRAINT IF EXISTS productos_formato_key"))

    if not _existe_constraint(db, "uq_producto_empresa_formato"):
        db.execute(text(
            "ALTER TABLE productos ADD CONSTRAINT uq_producto_empresa_formato "
            "UNIQUE (empresa_id, formato)"
        ))
    db.commit()


def hay_migraciones_pendientes(db: Session) -> bool:
    """True si alguna migración de este módulo todavía tiene algo que aplicar.

    Permite respaldar la BD solo cuando de verdad se va a ALTERar algo, y no en
    cada arranque (con --reload o varios workers eso llenaría backups/)."""
    if any(not _tiene_columna(db, tabla, "empresa_id") for tabla in TABLAS):
        return True
    if not _tiene_columna(db, "rendiciones", "chofer_id"):
        return True
    if any(not _tiene_columna(db, tabla, columna) for tabla, columna in _COLUMNAS_VALES):
        return True

    # el resto de las migraciones solo aplica en postgres
    if db.get_bind().dialect.name != "postgresql":
        return False
    if _existe_constraint(db, "productos_formato_key"):
        return True
    if not _existe_constraint(db, "uq_producto_empresa_formato"):
        return True
    q = text(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = :t AND column_name = :c"
    )
    for tabla, columna in _COLUMNAS_FECHA:
        fila = db.execute(q, {"t": tabla, "c": columna}).first()
        if fila is not None and fila[0] != "timestamp with time zone":
            return True
    return False


def crear_snapshot_db() -> str:
    """Respalda la BD con pg_dump en backups/ y devuelve la ruta del archivo.

    Lanza RuntimeError si el respaldo falla (pg_dump no instalado, credenciales,
    etc.) para que quien llama aborte en vez de migrar sin copia de seguridad.
    Si el motor no es postgres (sqlite en tests) no hay nada que respaldar y
    devuelve "".
    """
    url = make_url(settings.DATABASE_URL)
    if not url.drivername.startswith("postgres"):
        return ""

    os.makedirs("backups", exist_ok=True)
    fecha = datetime.now().strftime("%Y%m%d_%H%M%S")
    archivo_backup = os.path.join("backups", f"snapshot_{url.database}_{fecha}.sql")

    # la clave va por variable de entorno, no por argumento (no queda en `ps`)
    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password

    comando = [
        "pg_dump",
        "-h", url.host or "localhost",
        "-p", str(url.port or 5432),
        "-U", url.username or "postgres",
        "-d", url.database,
        "-f", archivo_backup,
    ]

    try:
        subprocess.run(comando, env=env, check=True, capture_output=True)
    except FileNotFoundError:
        raise RuntimeError(
            "pg_dump no está instalado. En Docker: reconstruir la imagen "
            "(docker-compose up -d --build)."
        )
    except subprocess.CalledProcessError as e:
        # no dejar un respaldo a medias que después parezca válido
        if os.path.exists(archivo_backup):
            os.remove(archivo_backup)
        detalle = e.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"pg_dump falló: {detalle}")

    return archivo_backup
