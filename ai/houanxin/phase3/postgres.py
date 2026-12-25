"""PostgreSQL adapter for the existing event store, with transaction fencing.

Only deployment/storage concerns live here. Events, replay, labels and queue
policy use the unchanged Phase 3 coordinator. A new process takes a fenced
writer epoch, so a rolling deployment cannot run two simulation clocks.
"""
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
import re

from .config import DomainError
from .storage import SCHEMA


class Row:
    def __init__(self, names, values):
        self.names, self.values = names, values
    def keys(self):
        return self.names
    def __getitem__(self, key):
        return self.values[key if isinstance(key, int) else self.names.index(key)]
    def __iter__(self):
        return iter(self.values)


def row_factory(cursor):
    names = [c.name for c in cursor.description] if cursor.description else []
    return lambda values: Row(names, values)


class Connection:
    def __init__(self, store):
        self.store = store
    def execute(self, sql, values=()):
        # All SQL is static application SQL, never user supplied. Existing
        # statements contain no quoted question marks or percent operators.
        if not self.store.in_transaction:
            self.store.assert_owner()
        return self.store.connection.execute(sql.replace("?", "%s"), values)


class PostgresStore:
    def __init__(self, directory, url, schema="houanxin_staging"):
        import psycopg
        from psycopg import sql
        if not re.fullmatch(r"houanxin_(staging|test_[a-z0-9_]+)", schema):
            raise ValueError("Refusing a schema outside the synthetic staging/test namespace")
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.writer = uuid4().hex
        self.in_transaction = False
        self.connection = psycopg.connect(url, autocommit=True, connect_timeout=15,
                                         row_factory=row_factory, prepare_threshold=None)
        try:
            with self.connection.transaction():
                # Transaction lock serializes initial schema creation only.
                self.connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (schema,))
                self.connection.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
                self.connection.execute(sql.SQL("SET search_path TO {} ").format(sql.Identifier(schema)))
                self.connection.execute("SET statement_timeout TO '15s'")
                self.connection.execute("SET lock_timeout TO '10s'")
                tables = {r[0] for r in self.connection.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname=%s", (schema,))}
                if not tables:
                    for statement in SCHEMA.replace("INTEGER", "BIGINT").replace(" REAL", " DOUBLE PRECISION").split(";"):
                        if statement.strip():
                            self.connection.execute(statement)
                    for key, value in {"data_origin":"synthetic", "schema_version":"phase3-1",
                                       "environment":"staging", "writer_id":self.writer}.items():
                        self.connection.execute("INSERT INTO metadata VALUES(%s,%s)", (key,value))
                else:
                    if "metadata" not in tables:
                        raise ValueError("Refusing an existing unmarked database schema")
                    meta = dict(self.connection.execute("SELECT key,value FROM metadata"))
                    if (meta.get("data_origin") != "synthetic" or meta.get("schema_version") != "phase3-1"
                            or meta.get("environment") != "staging" or set(meta) != {
                                "data_origin","schema_version","environment","writer_id"}):
                        raise ValueError("Refusing a non-staging or incompatible database")
                    # This UPDATE waits for an active old-process transaction.
                    # Once committed, every old-process read/write is rejected.
                    self.connection.execute("UPDATE metadata SET value=%s WHERE key='writer_id'", (self.writer,))
            self.db = Connection(self)
        except BaseException:
            self.connection.close()
            raise

    def assert_owner(self, *, lock=False):
        query = "SELECT value FROM metadata WHERE key='writer_id'" + (" FOR UPDATE" if lock else "")
        row = self.connection.execute(query).fetchone()
        if not row or row[0] != self.writer:
            raise DomainError("WRITER_REPLACED", "服務版本已切換，請稍後重新整理", 503)

    @contextmanager
    def read_scope(self):
        if self.in_transaction:
            yield self.db
        else:
            # One lease check for an entire projection, not every SQL statement.
            with self.transaction() as db:
                yield db

    @contextmanager
    def transaction(self):
        with self.connection.transaction():
            self.assert_owner(lock=True)
            self.in_transaction = True
            try:
                yield self.db
            finally:
                self.in_transaction = False

    def close(self):
        self.connection.close()
