"""Ficheros subidos a la demo (CSV, Excel o SQLite) convertidos en una BD SQLite temporal.

El fichero del usuario nunca se usa tal cual: se leen sus datos y se escriben en una BD
SQLite nueva, solo con tablas, columnas y filas (sin vistas, triggers ni expresiones de su
esquema). Esa BD vive en DEMO_UPLOAD_DIR durante DEMO_UPLOAD_TTL_MINUTES, se abre en modo
solo lectura. Cada persona (IP) tiene DEMO_UPLOAD_QUESTIONS preguntas al día con
sus ficheros, suba los que suba.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import secrets
import sqlite3
import tempfile
import time
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time as dtime
from pathlib import Path
from typing import Callable

from django.conf import settings
from django.core.cache import cache

from .external_db import DbTarget

MAX_TABLES = 20
MAX_COLUMNS = 60
MAX_ROWS_TOTAL = 100_000
MAX_XLSX_UNCOMPRESSED = 80 * 1024 * 1024  # protección frente a «zip bombs»
SQLITE_MAGIC = b"SQLite format 3\x00"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")


class UploadError(ValueError):
    """Error con un mensaje apto para mostrar al usuario."""


@dataclass
class Table:
    name: str
    columns: list[str]
    types: list[str]
    rows: list[list]
    pk: list[str] | None = None
    fks: list[tuple[str, str, str]] | None = None  # (columna, tabla_ref, columna_ref)
    labels: dict[str, str] | None = None  # columna -> cabecera original, si cambió al limpiarla


# --- Utilidades ------------------------------------------------------------------------


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _identifier(raw, fallback: str) -> str:
    """Nombre de tabla o columna legible y sin caracteres raros: «Fecha de alta» -> fecha_de_alta."""
    text = unicodedata.normalize("NFKD", str(raw if raw is not None else "")).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:50]
    if not text:
        return fallback
    return f"c_{text}" if text[0].isdigit() else text


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        if n in seen:
            seen[n] += 1
            n = f"{n}_{seen[n]}"
        seen.setdefault(n, 1)
        out.append(n)
    return out


_INT = re.compile(r"^[-+]?\d{1,18}$")
_FLOAT_DOT = re.compile(r"^[-+]?\d*\.\d+$|^[-+]?\d+\.?\d*[eE][-+]?\d+$")
_FLOAT_ES = re.compile(r"^[-+]?\d{1,3}(\.\d{3})*,\d+$|^[-+]?\d+,\d+$")
_DATE_ES = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$")
_DATE_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")


def _infer_column(values: list[str]) -> tuple[str, Callable]:
    """Tipo SQL y conversor para una columna de texto (CSV)."""
    filled = [v for v in values if v != ""]
    if not filled:
        return "TEXT", lambda v: v or None

    def all_match(rx):
        return all(rx.match(v) for v in filled)

    if all_match(_INT):
        return "INTEGER", lambda v: int(v) if v else None
    if all(_INT.match(v) or _FLOAT_DOT.match(v) for v in filled):
        return "REAL", lambda v: float(v) if v else None
    if all(_INT.match(v) or _FLOAT_ES.match(v) for v in filled):
        return "REAL", lambda v: float(v.replace(".", "").replace(",", ".")) if v else None
    if all_match(_DATE_ISO):
        return "DATE", lambda v: v or None

    def es_date(v):
        if not v:
            return None
        d, m, y = (int(x) for x in _DATE_ES.match(v).groups())
        return date(y, m, d).isoformat()

    if all_match(_DATE_ES):
        try:
            for v in filled[:2000]:
                es_date(v)
            return "DATE", es_date
        except ValueError:
            pass
    return "TEXT", lambda v: v or None


def _table_from_text_rows(name: str, header: list, body: list[list[str]]) -> Table:
    width = min(MAX_COLUMNS, max([len(header), *(len(r) for r in body[:1000])] or [0]))
    if width == 0:
        raise UploadError("El fichero está vacío.")
    header = (list(header) + [""] * width)[:width]
    columns = _dedupe([_identifier(h, f"columna_{i + 1}") for i, h in enumerate(header)])
    body = [(list(r) + [""] * width)[:width] for r in body]
    body = [[c.strip() for c in r] for r in body if any(c.strip() for c in r)]
    types, rows = [], [[None] * width for _ in body]
    for j in range(width):
        sql_type, conv = _infer_column([r[j] for r in body])
        types.append(sql_type)
        for i, r in enumerate(body):
            rows[i][j] = conv(r[j])
    labels = {c: str(h).strip()[:80] for c, h in zip(columns, header) if str(h or "").strip() and str(h).strip() != c}
    return Table(name=name, columns=columns, types=types, rows=rows, labels=labels or None)


# --- Lectores por formato -------------------------------------------------------------


class _Semicolon(csv.excel):
    delimiter = ";"


def _read_csv(data: bytes, stem: str) -> list[Table]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # CSV de Excel en Windows
    if "\x00" in text:
        raise UploadError("El fichero no parece un CSV de texto.")
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = _Semicolon if sample.count(";") > sample.count(",") else csv.excel
    rows = []
    for row in csv.reader(io.StringIO(text), dialect):
        rows.append(row)
        if len(rows) > MAX_ROWS_TOTAL + 1:
            raise UploadError(f"El fichero tiene demasiadas filas (máximo {MAX_ROWS_TOTAL:,}).".replace(",", "."))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise UploadError("El CSV necesita una fila de cabecera y al menos una fila de datos.")
    return [_table_from_text_rows(_identifier(stem, "datos"), rows[0], rows[1:])]


def _cell_to_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == dtime(0) else v.isoformat(sep=" ", timespec="seconds")
    if isinstance(v, (date, dtime)):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return str(v)


def _read_xlsx(data: bytes) -> list[Table]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if sum(i.file_size for i in zf.infolist()) > MAX_XLSX_UNCOMPRESSED:
                raise UploadError("El Excel es demasiado grande una vez descomprimido.")
    except zipfile.BadZipFile as exc:
        raise UploadError("El fichero no es un Excel (.xlsx) válido.") from exc

    import openpyxl  # import diferido: solo hace falta al subir Excel

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lanza excepciones muy variadas con ficheros corruptos
        raise UploadError("No he podido leer el Excel. Guárdalo como .xlsx y vuelve a intentarlo.") from exc

    tables, total, names = [], 0, []
    try:
        for ws in wb.worksheets[:MAX_TABLES]:
            rows = []
            for row in ws.iter_rows(values_only=True, max_col=MAX_COLUMNS):
                cells = [_cell_to_text(v).strip() for v in row]
                if any(cells):
                    rows.append(cells)
                    total += 1
                    if total > MAX_ROWS_TOTAL:
                        raise UploadError(f"El Excel tiene demasiadas filas (máximo {MAX_ROWS_TOTAL:,}).".replace(",", "."))
            if len(rows) < 2:
                continue  # hoja vacía o solo cabecera
            names.append(_identifier(ws.title, f"hoja_{len(names) + 1}"))
            tables.append(_table_from_text_rows(names[-1], rows[0], rows[1:]))
    finally:
        wb.close()
    if not tables:
        raise UploadError("El Excel no tiene ninguna hoja con cabecera y datos.")
    for t, n in zip(tables, _dedupe(names)):
        t.name = n
    return tables


_SAFE_TYPE = re.compile(r"^[A-Za-z][A-Za-z0-9 _(),]{0,40}$")


def _read_sqlite(data: bytes) -> list[Table]:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src.sqlite3"
        src.write_bytes(data)
        try:
            con = sqlite3.connect(f"file:{src.as_posix()}?mode=ro&immutable=1", uri=True)
        except sqlite3.Error as exc:
            raise UploadError("El fichero no es una base de datos SQLite válida.") from exc
        try:
            # No se ejecuta nada del esquema del fichero (vistas, triggers, valores por defecto...).
            con.execute("PRAGMA trusted_schema = OFF")
            con.execute("PRAGMA query_only = ON")
            names = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "AND sql NOT LIKE 'CREATE VIRTUAL%' ORDER BY name")]
            if not names:
                raise UploadError("La base de datos SQLite no tiene tablas.")
            tables, total = [], 0
            for name in names[:MAX_TABLES]:
                info = con.execute(f"PRAGMA table_info({_quote(name)})").fetchall()[:MAX_COLUMNS]
                if not info:
                    continue
                columns = [c[1] for c in info]
                types = [c[2] if _SAFE_TYPE.match(c[2] or "") else "" for c in info]
                pk = [c[1] for c in sorted(info, key=lambda c: c[5]) if c[5]]
                fks = [(f[3], f[2], f[4]) for f in con.execute(f"PRAGMA foreign_key_list({_quote(name)})")
                       if f[3] in columns and f[2] in names and f[4]]
                limit = MAX_ROWS_TOTAL - total
                if limit <= 0:
                    raise UploadError(f"La base de datos tiene demasiadas filas (máximo {MAX_ROWS_TOTAL:,}).".replace(",", "."))
                select = f"SELECT {', '.join(_quote(c) for c in columns)} FROM {_quote(name)} LIMIT {limit + 1}"
                rows = [list(r) for r in con.execute(select)]
                if len(rows) > limit:
                    raise UploadError(f"La base de datos tiene demasiadas filas (máximo {MAX_ROWS_TOTAL:,}).".replace(",", "."))
                total += len(rows)
                tables.append(Table(name=name, columns=columns, types=types, rows=rows, pk=pk or None, fks=fks or None))
            return tables
        except sqlite3.DatabaseError as exc:
            raise UploadError("El fichero no es una base de datos SQLite válida o está dañado.") from exc
        finally:
            con.close()


def read_tables(data: bytes, filename: str) -> list[Table]:
    if not data:
        raise UploadError("El fichero está vacío.")
    stem, _, ext = filename.rpartition(".")
    ext = ext.lower() if stem else ""
    if data.startswith(SQLITE_MAGIC):
        return _read_sqlite(data)
    if ext in ("xlsx", "xlsm") or data.startswith(b"PK\x03\x04"):
        return _read_xlsx(data)
    if ext == "xls":
        raise UploadError("El formato .xls antiguo no está soportado. Guárdalo como .xlsx o CSV.")
    if ext in ("csv", "tsv", "txt", ""):
        return _read_csv(data, stem or filename)
    raise UploadError("Formato no soportado. Sube un fichero CSV, Excel (.xlsx) o SQLite.")


def write_sqlite(tables: list[Table], path: Path) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        for t in tables:
            cols = [f"{_quote(c)} {ty}".strip() for c, ty in zip(t.columns, t.types)]
            if t.pk:
                cols.append(f"PRIMARY KEY ({', '.join(_quote(c) for c in t.pk)})")
            for col, ref_t, ref_c in t.fks or []:
                cols.append(f"FOREIGN KEY ({_quote(col)}) REFERENCES {_quote(ref_t)}({_quote(ref_c)})")
            con.execute(f"CREATE TABLE {_quote(t.name)} ({', '.join(cols)})")
            marks = ", ".join("?" * len(t.columns))
            con.executemany(f"INSERT INTO {_quote(t.name)} VALUES ({marks})", t.rows)
        con.commit()
    except sqlite3.Error as exc:
        raise UploadError(f"No he podido importar los datos: {exc}") from exc
    finally:
        con.close()
    tmp.replace(path)


# --- Almacenamiento temporal -----------------------------------------------------------


def _upload_dir() -> Path:
    d = Path(settings.DEMO_UPLOAD_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ttl_seconds() -> int:
    return settings.DEMO_UPLOAD_TTL_MINUTES * 60


def cleanup() -> None:
    """Borra los ficheros caducados y, si hay demasiados, los más antiguos."""
    files = sorted(_upload_dir().glob("*.sqlite3"), key=lambda p: p.stat().st_mtime)
    limit = time.time() - _ttl_seconds()
    keep = []
    for f in files:
        if f.stat().st_mtime < limit:
            f.unlink(missing_ok=True)
        else:
            keep.append(f)
    for f in keep[: max(0, len(keep) - settings.DEMO_UPLOAD_MAX_FILES + 1)]:
        f.unlink(missing_ok=True)


def _meta_key(token: str) -> str:
    return f"demo_upload:{token}"


QUOTA_SECONDS = 24 * 3600


def _quota_key(ident: str) -> str:
    return f"demo_upload_quota:{ident}"


def _hash_key(ident: str, digest: str) -> str:
    return f"demo_upload_hash:{ident}:{digest}"


def store(data: bytes, filename: str, ident: str) -> dict:
    """Convierte el fichero y lo guarda. Devuelve los metadatos públicos.

    Si la misma persona vuelve a subir el mismo fichero, se reutiliza el que ya tenía.
    """
    if len(data) > settings.DEMO_UPLOAD_MAX_MB * 1024 * 1024:
        raise UploadError(f"El fichero supera el máximo de {settings.DEMO_UPLOAD_MAX_MB} MB.")
    digest = hashlib.sha256(data).hexdigest()
    previous = cache.get(_hash_key(ident, digest))
    if previous and (meta := get(previous)):
        return {"token": previous, "reused": True, **public_meta(meta, ident)}

    tables = read_tables(data, filename)
    if not any(t.rows for t in tables):
        raise UploadError("El fichero no tiene filas de datos.")
    cleanup()
    token = secrets.token_urlsafe(24)
    path = _upload_dir() / f"{token}.sqlite3"
    write_sqlite(tables, path)
    name = Path(filename).name[:80] or "Mis datos"
    labels = [f"{t.name}.{c} = «{h}»" for t in tables for c, h in (t.labels or {}).items()]
    meta = {"name": name, "path": str(path), "expires_at": time.time() + _ttl_seconds(), "labels": "; ".join(labels)[:1500]}
    cache.set(_meta_key(token), meta, _ttl_seconds())
    cache.set(_hash_key(ident, digest), token, _ttl_seconds())
    return {"token": token, "reused": False, **public_meta(meta, ident)}


def get(token: str) -> dict | None:
    if not token or not TOKEN_RE.match(token):
        return None
    meta = cache.get(_meta_key(token))
    if not meta or not Path(meta["path"]).is_file():
        return None
    return meta


# --- Cupo de preguntas: por persona (IP) y día, no por fichero --------------------------


def questions_left(ident: str) -> int:
    return max(0, settings.DEMO_UPLOAD_QUESTIONS - cache.get(_quota_key(ident), 0))


def public_meta(meta: dict, ident: str) -> dict:
    return {
        "name": meta["name"],
        "questions_left": questions_left(ident),
        "max_questions": settings.DEMO_UPLOAD_QUESTIONS,
        "expires_in": max(0, int(meta["expires_at"] - time.time())),
    }


def take_question(ident: str) -> int | None:
    """Gasta una pregunta del cupo diario. Devuelve las que quedan, o None si no quedaba ninguna."""
    key = _quota_key(ident)
    cache.add(key, 0, QUOTA_SECONDS)  # el día empieza con la primera pregunta
    try:
        used = cache.incr(key)
    except ValueError:  # caducó justo entre add e incr
        cache.add(key, 1, QUOTA_SECONDS)
        used = 1
    if used > settings.DEMO_UPLOAD_QUESTIONS:
        cache.decr(key)
        return None
    return settings.DEMO_UPLOAD_QUESTIONS - used


def give_back_question(ident: str) -> None:
    try:
        if cache.get(_quota_key(ident), 0) > 0:
            cache.decr(_quota_key(ident))
    except ValueError:
        pass


def target(token: str, meta: dict) -> DbTarget:
    return DbTarget(db_type="sqlite", database=meta["path"], name=meta["name"],
                    cache_key=f"schema:upload:{token}", trusted_path=True)


def extra_info(meta: dict) -> str:
    return (f'Datos subidos por el usuario desde el fichero "{meta["name"]}". Cada hoja o fichero es una tabla y los '
            "nombres de columna vienen de su cabecera. Las fechas están en formato AAAA-MM-DD."
            + (f" Cabeceras originales de las columnas (pueden indicar unidades o monedas): {meta['labels']}." if meta.get("labels") else ""))
