"""One-writer local SQLite store. Domain events retain the Phase 1 event schema."""

from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3

SCHEMA = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sessions(
 session_id TEXT PRIMARY KEY, clinic_id TEXT NOT NULL, scenario TEXT NOT NULL, seed INTEGER NOT NULL,
 owner TEXT NOT NULL, generation INTEGER NOT NULL, current_run_id TEXT NOT NULL,
 state_version INTEGER NOT NULL CHECK(state_version>0), created_at TEXT NOT NULL);
CREATE TABLE runs(
 run_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id), generation INTEGER NOT NULL,
 scenario_json TEXT NOT NULL, initial_clock TEXT NOT NULL, simulation_time TEXT NOT NULL,
 control_status TEXT NOT NULL, speed INTEGER NOT NULL, dispatch_mode TEXT NOT NULL,
 actual_state_json TEXT NOT NULL, observed_state_json TEXT NOT NULL,
 known_event_sequence INTEGER NOT NULL, updated_at TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
 UNIQUE(session_id,generation));
CREATE TABLE events(
 event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), event_sequence INTEGER NOT NULL,
 event_type TEXT NOT NULL, encounter_id TEXT, occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
 event_json TEXT NOT NULL, UNIQUE(run_id,event_sequence));
CREATE INDEX events_receipts ON events(run_id,recorded_at,event_sequence);
CREATE TABLE patients(
 run_id TEXT NOT NULL REFERENCES runs(run_id), encounter_id TEXT NOT NULL, ticket INTEGER NOT NULL,
 status TEXT NOT NULL, state_json TEXT NOT NULL, PRIMARY KEY(run_id,encounter_id), UNIQUE(run_id,ticket));
CREATE TABLE operations(
 run_id TEXT NOT NULL REFERENCES runs(run_id), operation_sequence INTEGER NOT NULL,
 simulation_time TEXT NOT NULL, kind TEXT NOT NULL, payload_json TEXT NOT NULL,
 PRIMARY KEY(run_id,operation_sequence));
CREATE TABLE commands(
 session_id TEXT NOT NULL, command_id TEXT NOT NULL, actor TEXT NOT NULL, digest TEXT NOT NULL,
 response_json TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(session_id,command_id));
CREATE TABLE predictions(
 prediction_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), encounter_id TEXT NOT NULL,
 episode INTEGER NOT NULL, prediction_at TEXT NOT NULL, generated_at TEXT NOT NULL,
 state_version INTEGER NOT NULL, known_event_sequence INTEGER NOT NULL,
 features_json TEXT NOT NULL, models_json TEXT NOT NULL, primary_json TEXT NOT NULL,
 outcome_status TEXT NOT NULL DEFAULT 'pending', next_called_at TEXT, actual_wait_minutes REAL,
 UNIQUE(run_id,encounter_id,state_version));
CREATE INDEX prediction_history ON predictions(run_id,encounter_id,state_version);
CREATE TABLE model_versions(name TEXT PRIMARY KEY, version TEXT, status TEXT NOT NULL, artifact_sha256 TEXT, loaded_at TEXT NOT NULL);
CREATE TABLE auth_sessions(token_hash TEXT PRIMARY KEY, role TEXT NOT NULL, actor TEXT NOT NULL, expires_at TEXT NOT NULL);
"""


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock_file = (self.directory / "backend.lock").open("a+b")
        if self.lock_file.tell() == 0:
            self.lock_file.write(b"0")
            self.lock_file.flush()
        self.lock_file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock_file.close()
            raise RuntimeError("此模擬資料庫已有服務使用，請勿啟動第二個寫入程序") from None
        self.db = sqlite3.connect(self.directory / "simulation.sqlite3", check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:
            self.db.executescript("BEGIN IMMEDIATE;" + SCHEMA +
                                  "INSERT INTO metadata VALUES('data_origin','synthetic');"
                                  "INSERT INTO metadata VALUES('schema_version','phase3-1');COMMIT;")
        elif "metadata" not in tables or dict(self.db.execute("SELECT key,value FROM metadata")) != {
                "data_origin": "synthetic", "schema_version": "phase3-1"}:
            self.close()
            raise RuntimeError("拒絕開啟非候安心 Phase 3 合成資料庫")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA busy_timeout=5000")

    @contextmanager
    def read_scope(self):
        # Coordinator's RLock already protects reads in the local single writer.
        yield self.db

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def close(self):
        if hasattr(self, "db"):
            self.db.close()
        if not self.lock_file.closed:
            self.lock_file.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            self.lock_file.close()
