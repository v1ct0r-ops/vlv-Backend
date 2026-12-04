import os
import sys
import argparse
import subprocess
from urllib.parse import urlparse
from config import settings


def obtener_archivos_backup() -> list[str]:
    """Retorna la lista de respaldos ordenados por fecha (el más reciente primero)."""
    if not os.path.exists("backups"):
        return []

    archivos = [
        os.path.join("backups", f)
        for f in os.listdir("backups")
        if f.endswith(".sql")
    ]
    # Ordenar del más reciente al más antiguo
    archivos.sort(key=os.path.getmtime, reverse=True)
    return archivos


def restaurar_snapshot_db(archivo_backup: str) -> bool:
    """Restaura un archivo .sql en la base de datos PostgreSQL mediante psql."""
    if not os.path.exists(archivo_backup):
        print(f" Error: El archivo '{archivo_backup}' no existe.")
        return False

    url = urlparse(settings.DATABASE_URL)
    nombre_bd = url.path.lstrip("/")

    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = url.password

    comando = [
        "psql",
        "-h", url.hostname or "localhost",
        "-p", str(url.port or 5432),
        "-U", url.username or "postgres",
        "-d", nombre_bd,
        "-f", archivo_backup,
    ]

    print(f" Restaurando '{archivo_backup}' en la base de datos '{nombre_bd}'...")
    try:
        subprocess.run(
            comando,
            env=env,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        print(" ¡Restauración completada con éxito!")
        return True
    except subprocess.CalledProcessError as e:
        print(f" [ERROR] Falló la restauración:\n{e.stderr.decode('utf-8')}")
        return False


def main():
    parser = argparse.ArgumentParser(description="CLI para restaurar backups a demanda")
    parser.add_argument(
        "--file",
        "-f",
        type=str,
        help="Ruta directa del archivo .sql a restaurar",
    )
    parser.add_argument(
        "--latest",
        "-l",
        action="store_true",
        help="Restaura automáticamente el último snapshot generado",
    )
    args = parser.parse_args()

    # Caso 1: Se pasa un archivo directo por parámetro
    if args.file:
        restaurar_snapshot_db(args.file)
        return

    archivos = obtener_archivos_backup()

    if not archivos:
        print(" No se encontraron archivos .sql en la carpeta 'backups/'.")
        return

    # Caso 2: Flag --latest / -l
    if args.latest:
        restaurar_snapshot_db(archivos[0])
        return

    # Caso 3: Menú interactivo en consola
    print("\n---  SELECCIONA UN RESPALDO PARA RESTAURAR ---")
    for idx, f in enumerate(archivos, 1):
        print(f" [{idx}] {f}")

    try:
        opcion = int(input("\nIngresa el número del backup a restaurar (0 para cancelar): "))
        if opcion == 0:
            print(" Operación cancelada.")
            return
        if 1 <= opcion <= len(archivos):
            restaurar_snapshot_db(archivos[opcion - 1])
        else:
            print(" Opcion no válida.")
    except ValueError:
        print(" Entrada inválida. Debe ser un número.")


if __name__ == "__main__":
    main()
