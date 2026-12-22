import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import external_db, uploads
from .external_db import DbTarget, ExternalDbError
from .models import ChatMessage, Connection, QueryLog
from .sql_guard import SqlValidationError, classify

User = get_user_model()
TMP = Path(tempfile.mkdtemp(prefix="avn_tests_"))


def make_sqlite(name="tienda.sqlite3"):
    path = TMP / name
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript("CREATE TABLE clientes (id INTEGER PRIMARY KEY, nombre TEXT, ciudad TEXT);"
                     "INSERT INTO clientes VALUES (1,'Ana','Madrid'),(2,'Luis','Sevilla'),(3,'Eva','Madrid');")
    db.commit()
    db.close()
    return path


class SqlGuardTests(TestCase):
    def test_reads(self):
        for sql in ["SELECT 1", "  select * from t;", "WITH x AS (SELECT 1) SELECT * FROM x", "EXPLAIN SELECT 1",
                    "SHOW TABLES", "PRAGMA table_info(t)", "```sql\nSELECT 1;\n```"]:
            self.assertEqual(classify(sql)[1], "read", sql)

    def test_writes(self):
        for sql in ["DELETE FROM t", "UPDATE t SET a=1 WHERE id=2", "INSERT INTO t VALUES (1)", "DROP TABLE t",
                    "WITH x AS (SELECT 1) DELETE FROM t", "SELECT * INTO OUTFILE '/tmp/x' FROM t", "PRAGMA query_only = 0",
                    "ATTACH DATABASE 'x' AS y"]:
            self.assertEqual(classify(sql)[1], "write", sql)

    def test_multiple_statements_rejected(self):
        with self.assertRaises(SqlValidationError):
            classify("SELECT 1; DROP TABLE clientes")


@override_settings(SQLITE_ALLOWED_DIRS=[TMP.resolve()])
class ExternalDbTests(TestCase):
    def setUp(self):
        self.target = DbTarget(db_type="sqlite", database=str(make_sqlite()), name="t")

    def test_read_query(self):
        res = external_db.run_query(self.target, "SELECT ciudad, COUNT(*) n FROM clientes GROUP BY ciudad ORDER BY n DESC", "read")
        self.assertEqual(res["columns"], ["ciudad", "n"])
        self.assertEqual(res["rows"][0], ["Madrid", 2])

    def test_read_only_blocks_writes_even_if_misclassified(self):
        with self.assertRaises(ExternalDbError):
            external_db.run_query(self.target, "DELETE FROM clientes", "read")
        res = external_db.run_query(self.target, "SELECT COUNT(*) FROM clientes", "read")
        self.assertEqual(res["rows"][0][0], 3)

    def test_write_query(self):
        res = external_db.run_query(self.target, "UPDATE clientes SET ciudad='Bilbao' WHERE id=1", "write")
        self.assertEqual(res["affected_rows"], 1)

    def test_sqlite_outside_allowed_dirs(self):
        with self.assertRaises(ExternalDbError):
            external_db.run_query(DbTarget(db_type="sqlite", database=str(Path.home() / "x.db")), "SELECT 1", "read")

    def test_schema(self):
        schema = external_db.get_schema(self.target)
        self.assertEqual(schema[0]["name"], "clientes")
        self.assertTrue(schema[0]["columns"][0]["pk"])


@override_settings(SQLITE_ALLOWED_DIRS=[TMP.resolve()], AI_SUMMARIZE_RESULTS=False)
class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.db_path = make_sqlite()
        self.alice = User.objects.create_user("alice@x.com", "alice@x.com", "Sup3r-secreta!")
        self.bob = User.objects.create_user("bob@x.com", "bob@x.com", "Sup3r-secreta!")
        self.admin = User.objects.create_user("admin@x.com", "admin@x.com", "Sup3r-secreta!", is_staff=True, is_superuser=True)
        self.client = APIClient()

    def login(self, user):
        self.client.force_authenticate(user)

    def create_connection(self):
        self.login(self.alice)
        r = self.client.post("/api/connections/", {"name": "Tienda", "db_type": "sqlite", "database": self.db_path.name,
                                                   "password": "secreto"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def test_register_and_login(self):
        r = self.client.post("/api/auth/register/", {"first_name": "Carla", "email": "Carla@X.com", "password": "Otra-clave-larga1"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        r = self.client.post("/api/auth/login/", {"email": "carla@x.com", "password": "Otra-clave-larga1"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)
        r = self.client.post("/api/auth/login/", {"email": "carla@x.com", "password": "mal"}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_password_is_encrypted_and_never_returned(self):
        conn_id = self.create_connection()
        conn = Connection.objects.get(pk=conn_id)
        self.assertNotIn("secreto", conn.password_encrypted)
        self.assertEqual(conn.password, "secreto")
        r = self.client.get(f"/api/connections/{conn_id}/")
        self.assertNotIn("password", r.data)
        self.assertTrue(r.data["has_password"])

    def test_users_cannot_see_others_connections(self):
        conn_id = self.create_connection()
        self.login(self.bob)
        self.assertEqual(self.client.get("/api/connections/").data, [])
        self.assertEqual(self.client.get(f"/api/connections/{conn_id}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/connections/{conn_id}/").status_code, 404)
        r = self.client.post("/api/conversations/", {"connection": conn_id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_anonymous_is_rejected(self):
        self.assertEqual(self.client.get("/api/connections/").status_code, 401)
        self.assertEqual(self.client.post("/api/connections/test/", {}, format="json").status_code, 401)

    def test_admin_endpoints_require_admin(self):
        self.login(self.alice)
        self.assertEqual(self.client.get("/api/admin/users/").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/admin/users/{self.alice.pk}/", {"is_admin": True}, format="json").status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get("/api/admin/users/").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/admin/users/{self.admin.pk}/").status_code, 400)

    @mock.patch("api.llm.complete_json")
    def test_chat_read_then_write_with_confirmation(self, llm):
        conn_id = self.create_connection()
        conv = self.client.post("/api/conversations/", {"connection": conn_id}, format="json").data

        llm.return_value = {"answer": "Clientes por ciudad", "sql": "SELECT ciudad, COUNT(*) AS total FROM clientes GROUP BY ciudad",
                            "chart": {"type": "bar", "x": "ciudad", "y": "total"}}
        r = self.client.post(f"/api/conversations/{conv['id']}/ask/", {"content": "¿Clientes por ciudad?"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        msg = r.data["assistant_message"]
        self.assertEqual(msg["sql_status"], "executed")
        self.assertEqual(msg["result"]["row_count"], 2)
        self.assertEqual(msg["chart"]["type"], "bar")
        self.assertEqual(r.data["title"], "¿Clientes por ciudad?")

        llm.return_value = {"answer": "Borraré a Luis", "sql": "DELETE FROM clientes WHERE id = 2"}
        r = self.client.post(f"/api/conversations/{conv['id']}/ask/", {"content": "Borra a Luis"}, format="json")
        msg = r.data["assistant_message"]
        self.assertEqual(msg["sql_status"], "pending")
        self.assertEqual(self._count(), 3)  # todavía no se ha ejecutado

        self.login(self.bob)  # otro usuario no puede confirmarla
        self.assertEqual(self.client.post(f"/api/messages/{msg['id']}/execute/").status_code, 404)

        self.login(self.alice)
        r = self.client.post(f"/api/messages/{msg['id']}/execute/")
        self.assertEqual(r.data["sql_status"], "executed")
        self.assertEqual(r.data["result"]["affected_rows"], 1)
        self.assertEqual(self._count(), 2)
        self.assertEqual(self.client.post(f"/api/messages/{msg['id']}/execute/").status_code, 400)  # no se repite
        self.assertEqual(QueryLog.objects.filter(kind="write").count(), 1)

    @mock.patch("api.llm.complete_json")
    def test_chat_retries_after_sql_error(self, llm):
        conn_id = self.create_connection()
        conv = self.client.post("/api/conversations/", {"connection": conn_id}, format="json").data
        llm.side_effect = [{"answer": "a", "sql": "SELECT nope FROM clientes"},
                           {"answer": "b", "sql": "SELECT nombre FROM clientes"}]
        r = self.client.post(f"/api/conversations/{conv['id']}/ask/", {"content": "nombres"}, format="json")
        self.assertEqual(r.data["assistant_message"]["sql_status"], "executed")
        self.assertIn("no such column", llm.call_args_list[1].args[0][-1]["content"])

    @mock.patch("api.llm.complete_json")
    def test_demo_blocks_writes(self, llm):
        llm.return_value = {"answer": "Borro todo", "sql": "DELETE FROM clientes"}
        r = self.client.post("/api/demo/ask/", {"content": "borra los clientes"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["sql_status"], "blocked")
        self.assertFalse(ChatMessage.objects.exists())

    def _count(self):
        with closing(sqlite3.connect(self.db_path)) as db:
            return db.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]


def _upload(client, name, data):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return client.post("/api/demo/upload/", {"file": SimpleUploadedFile(name, data)}, format="multipart")


@override_settings(DEMO_UPLOAD_DIR=TMP / "uploads", DEMO_DB_PATH=TMP / "demo" / "demo.sqlite3",
                   AI_SUMMARIZE_RESULTS=False, DEMO_UPLOAD_QUESTIONS=2)
class DemoUploadTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_csv_types_and_spanish_formats(self):
        csv_data = "Nombre;Fecha alta;Importe (€);Unidades\nAna;03/01/2026;1.234,50;3\nLuis;15/02/2026;12,5;\n".encode("cp1252")
        r = _upload(self.client, "Ventas Enero.csv", csv_data)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["questions_left"], 2)
        [table] = r.data["tables"]
        self.assertEqual(table["name"], "ventas_enero")
        cols = {c["name"]: c["type"] for c in table["columns"]}
        self.assertEqual(cols, {"nombre": "TEXT", "fecha_alta": "DATE", "importe": "REAL", "unidades": "INTEGER"})
        meta = uploads.get(r.data["token"])
        res = external_db.run_query(uploads.target(r.data["token"], meta), "SELECT SUM(importe), MIN(fecha_alta) FROM ventas_enero", "read")
        self.assertEqual(res["rows"][0], [1247.0, "2026-01-03"])

    def test_xlsx_each_sheet_is_a_table(self):
        import io as _io
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.title = "Clientes"
        wb.active.append(["id", "ciudad"])
        wb.active.append([1, "Madrid"])
        ws = wb.create_sheet("Vacía")
        ws.append(["solo cabecera"])
        buf = _io.BytesIO()
        wb.save(buf)
        r = _upload(self.client, "libro.xlsx", buf.getvalue())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual([t["name"] for t in r.data["tables"]], ["clientes"])

    def test_sqlite_is_rebuilt_without_views_or_triggers(self):
        src = TMP / "subida.sqlite3"
        src.unlink(missing_ok=True)
        with closing(sqlite3.connect(src)) as db:
            db.executescript("CREATE TABLE a (id INTEGER PRIMARY KEY, x TEXT);"
                             "CREATE TABLE b (id INTEGER PRIMARY KEY, a_id INTEGER REFERENCES a(id));"
                             "INSERT INTO a VALUES (1, 'uno'); INSERT INTO b VALUES (1, 1);"
                             "CREATE VIEW v AS SELECT * FROM a;"
                             "CREATE TRIGGER t AFTER INSERT ON a BEGIN DELETE FROM b; END;")
            db.commit()
        r = _upload(self.client, "mia.db", src.read_bytes())
        self.assertEqual(r.status_code, 201, r.data)
        tables = {t["name"]: t for t in r.data["tables"]}
        self.assertEqual(set(tables), {"a", "b"})
        self.assertEqual(tables["b"]["foreign_keys"][0]["ref_table"], "a")
        with closing(sqlite3.connect(uploads.get(r.data["token"])["path"])) as db:
            self.assertEqual(db.execute("SELECT type, name FROM sqlite_master WHERE type IN ('view','trigger')").fetchall(), [])

    def test_rejects_bad_files(self):
        self.assertEqual(_upload(self.client, "x.pdf", b"%PDF-1.4").status_code, 400)
        self.assertEqual(_upload(self.client, "x.csv", b"").status_code, 400)
        self.assertEqual(_upload(self.client, "x.db", b"SQLite format 3\x00basura").status_code, 400)
        with override_settings(DEMO_UPLOAD_MAX_MB=0):
            self.assertEqual(_upload(self.client, "x.csv", b"a,b\n1,2\n").status_code, 413)

    @mock.patch("api.llm.complete_json")
    def test_question_limit_and_read_only(self, llm):
        token = _upload(self.client, "d.csv", b"ciudad,n\nMadrid,2\nSevilla,1\n").data["token"]
        llm.return_value = {"answer": "Total", "sql": "SELECT SUM(n) AS total FROM d"}
        r = self.client.post("/api/demo/ask/", {"content": "total", "upload": token}, format="json")
        self.assertEqual((r.status_code, r.data["questions_left"], r.data["result"]["rows"]), (200, 1, [[3]]))
        llm.return_value = {"answer": "Borro", "sql": "DELETE FROM d"}
        r = self.client.post("/api/demo/ask/", {"content": "borra", "upload": token}, format="json")
        self.assertEqual((r.data["sql_status"], r.data["questions_left"]), ("blocked", 0))
        r = self.client.post("/api/demo/ask/", {"content": "otra", "upload": token}, format="json")
        self.assertEqual((r.status_code, r.data["code"]), (403, "upload_exhausted"))
        self.assertEqual(self.client.get(f"/api/demo/upload/{token}/").data["questions_left"], 0)

        # Volver a subir el mismo fichero (u otro distinto) no da más preguntas.
        again = _upload(self.client, "d.csv", b"ciudad,n\nMadrid,2\nSevilla,1\n").data
        self.assertEqual((again["token"], again["reused"], again["questions_left"]), (token, True, 0))
        other = _upload(self.client, "e.csv", b"a,b\n1,2\n").data
        self.assertEqual((other["reused"], other["questions_left"]), (False, 0))
        r = self.client.post("/api/demo/ask/", {"content": "x", "upload": other["token"]}, format="json")
        self.assertEqual(r.status_code, 403)
        # Otra IP sí tiene su propio cupo.
        r = self.client.post("/api/demo/ask/", {"content": "x", "upload": other["token"]}, format="json", REMOTE_ADDR="10.9.9.9")
        self.assertEqual((r.status_code, r.data["questions_left"]), (200, 1))

        r = self.client.post("/api/demo/ask/", {"content": "x", "upload": "token-que-no-existe-123456"}, format="json")
        self.assertEqual((r.status_code, r.data["code"]), (404, "upload_gone"))

    @mock.patch("api.llm.complete_json")
    def test_datasets(self, llm):
        r = self.client.get("/api/demo/", {"dataset": "colegio"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("notas", {t["name"] for t in r.data["tables"]})
        self.assertEqual({d["key"] for d in r.data["datasets"]}, {"tienda", "colegio", "clinica"})
        self.assertEqual(self.client.get("/api/demo/", {"dataset": "nope"}).status_code, 400)
        llm.return_value = {"answer": "x", "sql": "SELECT COUNT(*) AS n FROM citas"}
        r = self.client.post("/api/demo/ask/", {"content": "citas", "dataset": "clinica"}, format="json")
        self.assertEqual(r.data["result"]["rows"], [[900]])


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class LlmKeyFallbackTests(TestCase):
    """Si Groq rechaza la clave principal, se usa la de reserva sin que el usuario lo note."""

    def setUp(self):
        from . import llm
        self.llm = llm
        llm._rejected_keys.clear()
        self.calls = []

    def _fake_client(self, bad_keys=(), rate_limited=False):
        import groq
        import httpx

        def error(cls, code):
            return cls("x", response=httpx.Response(code, request=httpx.Request("POST", "https://api.groq.com")), body=None)

        def factory(key):
            def create(**kwargs):
                self.calls.append((key, kwargs["model"]))
                if key in bad_keys:
                    raise error(groq.AuthenticationError, 401)
                if rate_limited:
                    raise error(groq.RateLimitError, 429)
                return mock.Mock(choices=[mock.Mock(message=mock.Mock(content='{"answer": "ok"}'))])
            return mock.Mock(chat=mock.Mock(completions=mock.Mock(create=create)))
        return factory

    @override_settings(GROQ_API_KEY="gsk_main", GROQ_FALLBACK_API_KEY="gsk_spare")
    def test_rejected_key_switches_to_spare_and_is_remembered(self):
        with mock.patch.object(self.llm, "_client", self._fake_client(bad_keys={"gsk_main"})):
            self.assertEqual(self.llm.complete_json([]), {"answer": "ok"})
            self.assertEqual([k for k, _ in self.calls], ["gsk_main", "gsk_spare"])
            self.calls.clear()
            self.llm.complete_json([])
            self.assertEqual([k for k, _ in self.calls], ["gsk_spare"])  # la rechazada ya no se prueba

    @override_settings(GROQ_API_KEY="gsk_main", GROQ_FALLBACK_API_KEY="gsk_spare")
    def test_all_keys_rejected(self):
        with mock.patch.object(self.llm, "_client", self._fake_client(bad_keys={"gsk_main", "gsk_spare"})):
            with self.assertRaisesMessage(self.llm.LlmUnavailable, "no es válida"):
                self.llm.complete_json([])

    @override_settings(GROQ_API_KEY="gsk_main", GROQ_FALLBACK_API_KEY="gsk_spare")
    def test_rate_limit_does_not_switch_key(self):
        with mock.patch.object(self.llm, "_client", self._fake_client(rate_limited=True)):
            with self.assertRaisesMessage(self.llm.LlmUnavailable, "límite"):
                self.llm.complete_json([])
        self.assertEqual({k for k, _ in self.calls}, {"gsk_main"})  # el límite es de la cuenta: otra clave no ayuda

    @override_settings(GROQ_API_KEY="", GROQ_FALLBACK_API_KEY="")
    def test_no_key(self):
        with self.assertRaisesMessage(self.llm.LlmUnavailable, "Falta GROQ_API_KEY"):
            self.llm.complete_json([])
