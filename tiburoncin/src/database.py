import sqlite3

from src.config import DB_PATH

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS trabajadores (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    dni              TEXT UNIQUE NOT NULL,
    nombre           TEXT NOT NULL,
    apellido         TEXT,
    cargo            TEXT,
    fecha_nacimiento TEXT,
    correo           TEXT,
    celular          TEXT,
    estado           TEXT NOT NULL DEFAULT 'ACTIVO',
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS documentos_generados (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    dni_trabajador   TEXT NOT NULL,
    tipo_documento   TEXT NOT NULL,
    fecha_generacion TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    ruta_archivo     TEXT NOT NULL,
    FOREIGN KEY (dni_trabajador) REFERENCES trabajadores(dni)
);

CREATE TABLE IF NOT EXISTS capacitaciones (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    tema                TEXT NOT NULL,
    fecha               TEXT NOT NULL,
    hora                TEXT,
    cantidad_asistentes INTEGER NOT NULL DEFAULT 0,
    ruta_archivo        TEXT NOT NULL,
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS entregas_epp (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    dni_trabajador   TEXT NOT NULL,
    fecha            TEXT NOT NULL,
    area             TEXT,
    equipos          TEXT,
    ruta_archivo     TEXT NOT NULL,
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    FOREIGN KEY (dni_trabajador) REFERENCES trabajadores(dni)
);

"""


class Conexion(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, factory=Conexion)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Respaldar una base existente antes de una migración de esquema.
    if DB_PATH.exists():
        import sqlite3 as _sqlite
        with _sqlite.connect(DB_PATH, factory=Conexion) as previo:
            columnas = {r[1] for r in previo.execute('PRAGMA table_info(trabajadores)')}
        if columnas and 'apellido' not in columnas:
            from src.respaldo import crear_respaldo
            crear_respaldo(DB_PATH.parent.parent)
    with get_connection() as conn:
        conn.executescript(_SCHEMA)
        columnas = {r[1] for r in conn.execute('PRAGMA table_info(trabajadores)')}
        if 'apellido' not in columnas:
            conn.execute('ALTER TABLE trabajadores ADD COLUMN apellido TEXT')
