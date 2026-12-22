"""Acceso a las bases de datos externas de los usuarios (MySQL, PostgreSQL, SQLite)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core.cache import cache
from sqlalchemy import URL, create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

DEFAULT_PORTS = {"mysql": 3306, "postgresql": 5432}
DIALECT_NAMES = {"mysql": "MySQL", "postgresql": "PostgreSQL", "sqlite": "SQLite"}
SCHEMA_CACHE_SECONDS = 300


class ExternalDbError(Exception):
    """Error al conectar o ejecutar SQL en la BD del usuario (mensaje apto para mostrar)."""


@dataclass(frozen=True)
class DbTarget:
    db_type: str
    database: str
    host: str = ""
    port: int | None = None
    username: str = ""
    password: str = ""
    name: str = ""
    cache_key: str | None = None  # Para cachear el esquema (None = sin caché)
    trusted_path: bool = False  # True solo para la BD demo interna

    @classmethod
    def from_connection(cls, conn) -> "DbTarget":
        return cls(
            db_type=conn.db_type,
            database=conn.database,
            host=conn.host,
            port=conn.port,
            username=conn.username,
            password=conn.password,
            name=conn.name,
            cache_key=f"schema:{conn.pk}:{conn.updated_at.timestamp()}",
        )

    @property
    def dialect_name(self) -> str:
        return DIALECT_NAMES.get(self.db_type, self.db_type)


# --- SQLite: rutas permitidas ------------------------------------------------


def resolve_sqlite_path(raw: str) -> Path:
    """Resuelve la ruta y comprueba que está dentro de SQLITE_ALLOWED_DIRS."""
    allowed = settings.SQLITE_ALLOWED_DIRS
    raw_path = Path((raw or "").strip())
    if not raw_path.name:
        raise ExternalDbError("Indica el nombre o la ruta del fichero SQLite.")
    path = (raw_path if raw_path.is_absolute() else allowed[0] / raw_path).resolve()
    if not any(path.is_relative_to(d) for d in allowed):
        dirs = ", ".join(str(d) for d in allowed)
        raise ExternalDbError(f"Por seguridad, los ficheros SQLite deben estar dentro de: {dirs}")
    return path


# --- Engines -----------------------------------------------------------------


def _engine(target: DbTarget, read_only: bool) -> Engine:
    timeout = settings.SQL_TIMEOUT_SECONDS
    if target.db_type == "sqlite":
        path = Path(target.database).resolve() if target.trusted_path else resolve_sqlite_path(target.database)
        if not path.is_file():
            raise ExternalDbError(f"No existe el fichero SQLite: {path.name}")
        mode = "ro" if read_only else "rw"
        return create_engine(
            f"sqlite:///file:{path.as_posix()}?mode={mode}&uri=true",
            poolclass=NullPool,
            connect_args={"timeout": timeout},
        )

    if target.db_type == "mysql":
        url = URL.create(
            "mysql+pymysql",
            username=target.username or None,
            password=target.password or None,
            host=target.host or "localhost",
            port=target.port or DEFAULT_PORTS["mysql"],
            database=target.database,
            query={"charset": "utf8mb4"},
        )
        connect_args = {"connect_timeout": 5, "read_timeout": timeout + 5, "write_timeout": timeout + 5}
    elif target.db_type == "postgresql":
        url = URL.create(
            "postgresql+psycopg",
            username=target.username or None,
            password=target.password or None,
            host=target.host or "localhost",
            port=target.port or DEFAULT_PORTS["postgresql"],
            database=target.database,
        )
        connect_args = {"connect_timeout": 5, "options": f"-c statement_timeout={timeout * 1000}"}
    else:
        raise ExternalDbError(f"Tipo de base de datos no soportado: {target.db_type}")

    # NullPool: cada operación abre y cierra su conexión (sin fugas ni estado compartido).
    return create_engine(url, poolclass=NullPool, connect_args=connect_args)


def _friendly_error(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    msg = str(orig if orig is not None else exc).strip()
    return msg.split("\n[SQL:")[0].split("\n(Background on this error")[0][:1000]


# --- Operaciones -------------------------------------------------------------


def test_connection(target: DbTarget) -> None:
    engine = _engine(target, read_only=True)
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except SQLAlchemyError as exc:
        raise ExternalDbError(f"No se pudo conectar: {_friendly_error(exc)}") from exc
    finally:
        engine.dispose()


def get_schema(target: DbTarget) -> list[dict]:
    """Devuelve [{name, kind, columns:[{name,type,pk,nullable}], foreign_keys:[...]}]."""
    if target.cache_key and (cached := cache.get(target.cache_key)) is not None:
        return cached

    engine = _engine(target, read_only=True)
    try:
        insp = inspect(engine)
        tables = [(t, "table") for t in insp.get_table_names()] + [(v, "view") for v in insp.get_view_names()]
        schema = []
        for name, kind in tables[:300]:
            try:
                pk = set(insp.get_pk_constraint(name).get("constrained_columns") or [])
                columns = [
                    {"name": c["name"], "type": str(c["type"]), "pk": c["name"] in pk, "nullable": c.get("nullable", True)}
                    for c in insp.get_columns(name)
                ]
                fks = [
                    {
                        "columns": fk["constrained_columns"],
                        "ref_table": fk["referred_table"],
                        "ref_columns": fk["referred_columns"],
                    }
                    for fk in (insp.get_foreign_keys(name) if kind == "table" else [])
                ]
            except SQLAlchemyError:
                columns, fks = [], []
            schema.append({"name": name, "kind": kind, "columns": columns, "foreign_keys": fks})
        _sample_categorical_values(engine, target.db_type, schema)
    except SQLAlchemyError as exc:
        raise ExternalDbError(f"No se pudo leer la estructura de la base de datos: {_friendly_error(exc)}") from exc
    finally:
        engine.dispose()

    if target.cache_key:
        cache.set(target.cache_key, schema, SCHEMA_CACHE_SECONDS)
    return schema


_TEXT_TYPES = ("CHAR", "TEXT", "ENUM", "STRING", "CITEXT")
_SAMPLE_MAX_DISTINCT = 12
_SAMPLE_MAX_COLUMNS = 150


def _sample_categorical_values(engine: Engine, db_type: str, schema: list[dict]) -> None:
    """Añade `values` a las columnas de texto con pocos valores distintos (estados, tipos, categorías...).

    Así la IA sabe que, p. ej., el estado es 'entregado' y no 'Entregado'. Muestreo acotado
    (primeras 5000 filas) y en modo solo lectura para no cargar la BD.
    """
    quote = engine.dialect.identifier_preparer.quote
    budget = _SAMPLE_MAX_COLUMNS
    try:
        with engine.connect() as conn:
            _enter_read_only(conn, db_type)
            for table in schema:
                for col in table["columns"]:
                    if budget <= 0:
                        return
                    if col["pk"] or not any(t in col["type"].upper() for t in _TEXT_TYPES):
                        continue
                    if col["type"].upper().startswith(("VARCHAR(", "CHAR(")):
                        try:
                            if int(col["type"].split("(")[1].split(")")[0]) > 60:
                                continue  # textos largos (nombres, emails...): no son categorías
                        except ValueError:
                            pass
                    budget -= 1
                    t, c = quote(table["name"]), quote(col["name"])
                    sql = (f"SELECT DISTINCT {c} FROM (SELECT {c} FROM {t} LIMIT 5000) AS s "
                           f"WHERE {c} IS NOT NULL LIMIT {_SAMPLE_MAX_DISTINCT + 1}")
                    try:
                        values = [r[0] for r in conn.exec_driver_sql(sql).fetchall()]
                    except SQLAlchemyError:
                        conn.rollback()
                        if db_type != "sqlite":
                            _enter_read_only(conn, db_type)
                        continue
                    if 0 < len(values) <= _SAMPLE_MAX_DISTINCT and all(isinstance(v, str) and len(v) <= 40 for v in values):
                        col["values"] = sorted(values)
            conn.rollback()
    except SQLAlchemyError:
        pass  # El muestreo es una mejora opcional: nunca debe impedir leer el esquema.


def schema_to_text(schema: list[dict], max_chars: int) -> str:
    lines = []
    for table in schema:
        cols = ", ".join(
            f"{c['name']} {c['type']}{' PK' if c['pk'] else ''}{'' if c['nullable'] else ' NOT NULL'}"
            + (f" [valores: {', '.join(repr(v) for v in c['values'])}]" if c.get("values") else "")
            for c in table["columns"]
        )
        line = f"- {table['name']}{' (vista)' if table['kind'] == 'view' else ''}: {cols}"
        for fk in table["foreign_keys"]:
            line += f"; FK ({', '.join(fk['columns'])}) -> {fk['ref_table']}({', '.join(fk['ref_columns'])})"
        lines.append(line)
    text = "\n".join(lines) or "(la base de datos no tiene tablas)"
    if len(text) > max_chars:
        text = text[:max_chars] + "\n... (esquema truncado; hay más tablas)"
    return text


def _jsonable(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() and abs(value) < 2**53 else float(value)
    if isinstance(value, (datetime, date, dtime)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<binario {len(bytes(value))} bytes>"
    if isinstance(value, UUID):
        return str(value)
    return str(value)


def run_query(target: DbTarget, sql: str, kind: str) -> dict:
    """Ejecuta UNA sentencia ya validada. Las lecturas, en modo solo lectura."""
    read_only = kind == "read"
    engine = _engine(target, read_only=read_only)
    max_rows = settings.SQL_MAX_ROWS
    started = time.monotonic()
    try:
        with engine.connect() as conn:
            if read_only:
                _enter_read_only(conn, target.db_type)
            result = conn.execution_options(no_parameters=True).exec_driver_sql(sql)
            payload = {"columns": [], "rows": [], "row_count": 0, "truncated": False, "affected_rows": None}
            if result.returns_rows:
                columns = list(result.keys())
                fetched = result.fetchmany(max_rows + 1)
                payload.update(
                    columns=columns,
                    rows=[[_jsonable(v) for v in row] for row in fetched[:max_rows]],
                    row_count=min(len(fetched), max_rows),
                    truncated=len(fetched) > max_rows,
                )
            if read_only:
                conn.rollback()
            else:
                payload["affected_rows"] = result.rowcount if result.rowcount is not None and result.rowcount >= 0 else None
                conn.commit()
    except SQLAlchemyError as exc:
        raise ExternalDbError(_friendly_error(exc)) from exc
    finally:
        engine.dispose()
    payload["duration_ms"] = int((time.monotonic() - started) * 1000)
    return payload


def _enter_read_only(conn, db_type: str) -> None:
    timeout_ms = settings.SQL_TIMEOUT_SECONDS * 1000
    if db_type == "sqlite":
        conn.exec_driver_sql("PRAGMA query_only = ON")
    elif db_type == "postgresql":
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
    elif db_type == "mysql":
        # Aplica a las transacciones *siguientes* de la sesión: por eso el commit final,
        # para que la consulta del usuario empiece una transacción nueva de solo lectura.
        conn.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
        for stmt in (f"SET SESSION max_execution_time = {timeout_ms}", f"SET SESSION max_statement_time = {timeout_ms / 1000}"):
            try:  # MySQL usa max_execution_time; MariaDB, max_statement_time.
                conn.exec_driver_sql(stmt)
            except SQLAlchemyError:
                pass
        conn.commit()
