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

from . import external_db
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


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)
