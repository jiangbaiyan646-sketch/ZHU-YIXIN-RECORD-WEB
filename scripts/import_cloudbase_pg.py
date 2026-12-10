"""Import verified SQLite backup rows into CloudBase PostgreSQL over HTTP.

The schema migration must be applied first. This script is resumable and keeps
the admin API key in an environment variable; it never logs credentials or row
contents. It deliberately does not upload media files.
"""

from __future__ import annotations

import json
import getpass
import os
from pathlib import Path
import re
import sqlite3
import sys
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
BACKUP = ROOT / "data" / "backup-restored-20261207" / "data"
TABLES = (
    ("stages.db", "stage_records"),
    ("stages.db", "message_archives"),
    ("stages.db", "messages"),
    ("stages.db", "media_items"),
    ("stages.db", "weibo_accounts"),
    ("stages.db", "weibo_posts"),
    ("stages.db", "weibo_media"),
    ("stages.db", "chronicle_events"),
    ("stages.db", "chronicle_albums"),
    ("stages.db", "chronicle_images"),
    ("stages.db", "message_avatar_rules"),
    ("quiz.sqlite", "practices"),
    ("quiz.sqlite", "questions"),
    ("quiz.sqlite", "options"),
    ("quiz.sqlite", "media"),
    ("quiz.sqlite", "practice_attempts"),
    ("quiz.sqlite", "practice_attempt_answers"),
)


def identifier(value: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", value):
        raise ValueError("Invalid SQL identifier")
    return '"' + value + '"'


class CloudBasePg:
    def __init__(self) -> None:
        env_id = os.environ.get("CLOUDBASE_ENV_ID", "")
        key = os.environ.get("CLOUDBASE_API_KEY", "") or getpass.getpass("CloudBase server API key: ")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", env_id) or not key:
            raise RuntimeError("Set CLOUDBASE_ENV_ID and CLOUDBASE_API_KEY in the process environment")
        self.url = f"https://{env_id}.api.tcloudbasegateway.com/v1/rdb/exec-pgsql"
        self.rest_base = f"https://{env_id}.api.tcloudbasegateway.com/v1/rdb/rest"
        self.key = key

    def execute(self, sql: str, parameters: list | None = None) -> list[dict]:
        body = json.dumps({"sql": sql, "parameters": parameters or []}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={
                "Authorization": "Bearer " + self.key,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            # Never log the request body: it contains private backup rows.
            try:
                error = json.loads(exc.read(4096))
                code = str(error.get("code", ""))[:60]
                message = str(error.get("message", ""))[:200]
            except (ValueError, AttributeError):
                code, message = "", ""
            raise RuntimeError(f"CloudBase SQL request failed: HTTP {exc.code} {code}: {message}") from exc
        if not isinstance(result, list):
            raise RuntimeError("Unexpected CloudBase SQL response")
        return result

    def insert_rows(self, table: str, columns: list[str], rows: list[tuple]) -> None:
        body = json.dumps([dict(zip(columns, row)) for row in rows], ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{self.rest_base}/{table}",
            data=body,
            method="POST",
            headers={
                "Authorization": "Bearer " + self.key,
                "Content-Type": "application/json",
                "Prefer": "resolution=ignore-duplicates,return=minimal",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=120):
                pass
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read(4096))
                code = str(error.get("code", ""))[:60]
                message = str(error.get("message", ""))[:200]
            except (ValueError, AttributeError):
                code, message = "", ""
            raise RuntimeError(f"CloudBase insert failed: {table} HTTP {exc.code} {code}: {message}") from exc

    def count_rows(self, table: str) -> int:
        request = urllib.request.Request(
            f"{self.rest_base}/{table}",
            method="HEAD",
            headers={"Authorization": "Bearer " + self.key, "Prefer": "count=exact"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            content_range = response.headers.get("Content-Range", "")
        if "/" not in content_range or not content_range.rsplit("/", 1)[1].isdigit():
            raise RuntimeError(f"CloudBase did not return an exact count for {table}")
        return int(content_range.rsplit("/", 1)[1])

    def rpc(self, statement: str, parameters: list | None = None) -> dict:
        request = urllib.request.Request(
            self.rest_base + "/rpc/app_sql",
            data=json.dumps({"statement": statement, "parameters": parameters or []}).encode("utf-8"),
            method="POST",
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read(4096))
                code = str(error.get("code", ""))[:60]
                message = str(error.get("message", ""))[:200]
            except (ValueError, AttributeError):
                code, message = "", ""
            raise RuntimeError(f"CloudBase RPC failed: HTTP {exc.code} {code}: {message}") from exc
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected CloudBase RPC response")
        return result


def import_table(client: CloudBasePg, source: Path, table: str) -> None:
    with sqlite3.connect(source) as db:
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({identifier(table)})")]
        pk = [row[1] for row in db.execute(f"PRAGMA table_info({identifier(table)})") if row[5]]
        if not columns or len(pk) != 1:
            raise RuntimeError(f"Expected one primary key on {table}")
        expected = int(db.execute(f"SELECT COUNT(*) FROM {identifier(table)}").fetchone()[0])
        column_sql = ", ".join(map(identifier, columns))
        cursor = db.execute(f"SELECT {column_sql} FROM {identifier(table)} ORDER BY {identifier(pk[0])}")
        batch: list[tuple] = []
        batch_bytes = 0

        def flush() -> None:
            nonlocal batch_bytes
            if not batch:
                return
            client.insert_rows(table, columns, batch)
            batch.clear()
            batch_bytes = 0

        for index, row in enumerate(cursor, 1):
            row_bytes = len(json.dumps(list(row), ensure_ascii=False).encode("utf-8"))
            if batch and (len(batch) >= 100 or batch_bytes + row_bytes > 100_000):
                flush()
            batch.append(tuple(row))
            batch_bytes += row_bytes
            if index % 1000 == 0:
                print(f"{table}: {index}/{expected}", flush=True)
        flush()
    actual = client.count_rows(table)
    if actual != expected:
        raise RuntimeError(f"{table}: expected {expected} rows, found {actual}")
    if pk[0] == "id" and columns[0] == "id" and db_id_is_integer(source, table):
        print(f"{table}: identity sequence must be advanced after import", flush=True)
    print(f"{table}: verified {actual} rows", flush=True)


def db_id_is_integer(source: Path, table: str) -> bool:
    with sqlite3.connect(source) as db:
        return any(row[1] == "id" and row[2].upper() == "INTEGER" for row in db.execute(f"PRAGMA table_info({identifier(table)})"))


def main() -> None:
    if "--probe" in sys.argv:
        client = CloudBasePg()
        print(client.execute("SELECT current_user, current_setting('transaction_read_only') AS read_only, pg_is_in_recovery() AS in_recovery"))
        return
    if "--probe-rpc" in sys.argv:
        client = CloudBasePg()
        print(client.rpc("SELECT id, event_date FROM stage_records WHERE id=?", [5510]))
        return
    if "--probe-rpc-write" in sys.argv:
        client = CloudBasePg()
        result = client.rpc("UPDATE stage_records SET display_order=display_order WHERE id=?", [5510])
        print({"rowcount": result.get("rowcount"), "id": result.get("rows", [{}])[0].get("id")})
        return
    if "--execute" not in sys.argv:
        print("Dry run: schema source and row counts only. Pass --execute to write to CloudBase.")
        for filename, table in TABLES:
            with sqlite3.connect(BACKUP / filename) as db:
                count = db.execute(f"SELECT COUNT(*) FROM {identifier(table)}").fetchone()[0]
            print(f"{filename}/{table}: {count}")
        return
    client = CloudBasePg()
    selected = TABLES
    if "--start-table" in sys.argv:
        start = sys.argv[sys.argv.index("--start-table") + 1]
        names = [table for _, table in TABLES]
        if start not in names:
            raise RuntimeError(f"Unknown start table: {start}")
        selected = TABLES[names.index(start):]
    for filename, table in selected:
        import_table(client, BACKUP / filename, table)


if __name__ == "__main__":
    main()

