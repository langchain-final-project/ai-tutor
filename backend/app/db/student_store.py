"""Student persistence connections; retain SQLite for local development and tests.

The existing record layer uses a small DB-API surface. PostgreSQL adapts that
surface here so ownership checks, versions and tutor policies stay in one place.
"""

from contextlib import closing, contextmanager
from pathlib import Path
import os
import re
import sqlite3

import psycopg
from psycopg.conninfo import make_conninfo
from sqlalchemy.engine import make_url
from sqlalchemy import event
from app.db.connection import build_engine


STUDENT_SCHEMA = "didgo_app"
DEFAULT_BANK = Path(__file__).resolve().parents[3] / "data/problem_bank/problem_bank.seed.sqlite3"
_TOKENS = re.compile(r"('(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|--[^\n]*|/\*.*?\*/)", re.S)
_IDENTITY_TABLES = {
    "uploaded_problems", "problem_ocr_results", "problem_classifications",
    "problem_submissions", "problem_input_versions", "problem_ocr_job_events",
    "student_work_versions", "solution_verifications", "feedback_view_events",
    "problem_input_type_matches", "tutor_sessions",
    "tutor_turns", "learning_paths", "learning_activities",
}


def is_postgres(database):
    return isinstance(database, str) and database.startswith(("postgres://", "postgresql://", "postgresql+psycopg://"))


def query_one(connection, sql, values=()):
    with closing(connection.execute(sql, values)) as cursor:
        row = cursor.fetchone()
        return dict(zip((column[0] for column in cursor.description), row)) if row is not None else None


def query_all(connection, sql, values=()):
    with closing(connection.execute(sql, values)) as cursor:
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor]


def configured_student_database(default):
    """Keep existing Neon configuration when the student API is introduced."""
    configured = os.getenv("NEON_DATABASE_URL") or os.getenv("DIDGO_DATABASE")
    if configured:
        return configured
    shared = os.getenv("DATABASE_URL", "")
    return shared if is_postgres(shared) else default


def configured_problem_bank(student_database, explicit=None):
    """Resolve a single bank for OCR, student learning and administration."""
    bank = explicit if explicit is not None else os.getenv("DIDGO_TYPE_BANK_DATABASE", "").strip()
    if not bank:
        bank = student_database if is_postgres(student_database) else DEFAULT_BANK
    return bank if is_postgres(bank) else Path(bank).expanduser().resolve()


def postgres_url(database):
    return make_url(database).set(drivername="postgresql+psycopg")


def driver_dsn(database):
    url = postgres_url(database)
    values = dict(url.query)
    values.update({key: value for key, value in {
        "host": url.host, "port": url.port, "user": url.username,
        "password": url.password, "dbname": url.database,
    }.items() if value is not None})
    return make_conninfo(**values)


def connect_postgres(database, *, schema=STUDENT_SCHEMA, **options):
    connection = psycopg.connect(driver_dsn(database), **options)
    try:
        connection.execute(psycopg.sql.SQL('SET LOCAL search_path TO {},public').format(psycopg.sql.Identifier(schema)))
        return connection
    except BaseException:
        connection.close()
        raise


def build_student_engine(database):
    engine = build_engine(postgres_url(database))

    @event.listens_for(engine, 'engine_connect')
    def reflection_schema(connection):
        connection.dialect.default_schema_name = STUDENT_SCHEMA

    @event.listens_for(engine, 'begin')
    def transaction_schema(connection):
        # SET LOCAL is transaction-scoped: safe with Neon's PgBouncer pooler.
        connection.exec_driver_sql('SET LOCAL search_path TO didgo_app,public')

    return engine


def translate_sql(statement, *, parameters=False):
    """Translate only the SQL constructs used by the existing record layer."""
    statement = re.sub(r"strftime\(\s*'%Y-%m-%dT%H:%M:%fZ'\s*,\s*'now'\s*\)",
                       "to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"')", statement)
    statement = re.sub(r"json_extract\(\s*([\w.]+)\s*,\s*'\$\.([\w.]+)'\s*\)",
                       lambda m: f"({m[1]}::jsonb #>> '{{{m[2].replace('.', ',')}}}')", statement)
    statement = re.sub(r"\bjson_valid\(", "didgo_app.valid_json(", statement)
    statement = re.sub(r"json_type\(\s*([\w.]+)\s*\)", r"jsonb_typeof(\1::jsonb)", statement)
    statement = re.sub(r"json_array_length\(\s*([\w.]+)\s*\)", r"jsonb_array_length(\1::jsonb)", statement)
    parts = _TOKENS.split(statement)
    for index in range(0, len(parts), 2):
        parts[index] = re.sub(r"\browid\b", "storage_order", parts[index], flags=re.I)
    if parameters:
        for index, part in enumerate(parts):
            parts[index] = part.replace("%", "%%")
            if index % 2 == 0:
                parts[index] = parts[index].replace("?", "%s")
        statement = "".join(parts)
        statement = re.sub(r"%s\s+IS\s+NULL", "CAST(%s AS TEXT) IS NULL", statement, flags=re.I)
    else:
        statement = "".join(parts)
    return statement


class RecordRow:
    """sqlite3.Row-compatible named and positional access."""
    def __init__(self, names, values):
        self.names, self.values = names, values

    def keys(self):
        return self.names

    def __getitem__(self, key):
        return self.values[self.names.index(key)] if isinstance(key, str) else self.values[key]

    def __iter__(self):
        return iter(self.values)

    def __len__(self):
        return len(self.values)


class StoreCursor:
    def __init__(self, cursor=None, *, connection=None, values=(), names=()):
        self.cursor, self.connection = cursor, connection
        self.values = iter(values)
        self.names = names
        self.lastrowid = None

    @property
    def description(self):
        return self.cursor.description if self.cursor else [(name,) for name in self.names]

    @property
    def rowcount(self):
        return self.cursor.rowcount if self.cursor else 0

    def fetchone(self):
        row = self.cursor.fetchone() if self.cursor else next(self.values, None)
        if row is not None and self.connection and self.connection.row_factory is not None:
            return RecordRow([c[0] for c in self.description], row)
        return row

    def fetchall(self):
        return list(self)

    def __iter__(self):
        while (row := self.fetchone()) is not None:
            yield row

    def close(self):
        if self.cursor:
            self.cursor.close()


class PostgresStore:
    def __init__(self, database, *, write=False, schema=STUDENT_SCHEMA):
        try:
            self.raw = connect_postgres(database, schema=schema)
            self.raw.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ" if not write else
                             "SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            if write:
                # SQLite's BEGIN IMMEDIATE serialized these writes too. Preserve
                # that behavior while the existing version checks are retained.
                self.raw.execute("SELECT pg_advisory_xact_lock(hashtext('didgo.student.write'))")
        except psycopg.Error as error:
            if hasattr(self, 'raw'):
                self.raw.close()
            raise sqlite3.OperationalError("PostgreSQL connection unavailable") from error
        self.row_factory = None

    def execute(self, statement, parameters=()):
        if re.fullmatch(r"\s*PRAGMA\s+foreign_keys\s*;?\s*", statement, flags=re.I):
            return StoreCursor(values=[(1,)], names=["foreign_keys"])
        if re.fullmatch(r"\s*PRAGMA\s+foreign_keys\s*=\s*ON\s*;?\s*", statement, flags=re.I):
            return StoreCursor()
        info = re.fullmatch(r"\s*PRAGMA\s+table_info\((\w+)\)\s*;?\s*", statement, flags=re.I)
        if info:
            return self.execute("""SELECT ordinal_position-1,column_name,data_type,
                CASE WHEN is_nullable='NO' THEN 1 ELSE 0 END,column_default,0
                FROM information_schema.columns WHERE table_schema='didgo_app'
                AND table_name=? ORDER BY ordinal_position""", (info[1],))
        translated = translate_sql(statement, parameters=bool(parameters))
        insert = re.match(r"\s*INSERT\s+INTO\s+(\w+)\b", statement, re.I)
        returning = bool(insert and insert[1] in _IDENTITY_TABLES and not re.search(r"\bRETURNING\b", statement, re.I))
        if returning:
            translated = translated.rstrip().rstrip(";") + " RETURNING id"
        try:
            cursor = StoreCursor(self.raw.execute(translated, parameters or None), connection=self)
            if returning:
                row = cursor.cursor.fetchone()
                cursor.lastrowid = row[0] if row else None
            return cursor
        except psycopg.IntegrityError as error:
            raise sqlite3.IntegrityError("Stored record constraint failed") from error
        except psycopg.Error as error:
            raise sqlite3.OperationalError("PostgreSQL record query failed") from error

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


@contextmanager
def record_connection(database, *, write=False):
    if is_postgres(database):
        connection = PostgresStore(database, write=write)
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
        return
    uri = Path(database).resolve().as_uri() + "?mode=rw"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
    finally:
        connection.close()


@contextmanager
def bank_connection(database):
    if is_postgres(database):
        connection = PostgresStore(database, schema="public")
        connection.row_factory = sqlite3.Row
        try:
            connection.raw.execute("SET TRANSACTION READ ONLY")
            yield connection
        finally:
            connection.rollback()
            connection.close()
    else:
        connection = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()
