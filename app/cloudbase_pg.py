"""SQLite-style business query adapter backed by CloudBase PG Storage RPC.

Only FastAPI uses the server API key. Browser code never receives it.
"""

from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import urllib.request


class CloudBaseRow(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class CloudBaseCursor:
    def __init__(self, rows: list[dict], rowcount: int):
        self.rows = [CloudBaseRow(row) for row in rows]
        self.rowcount = rowcount
        self.lastrowid = self.rows[0].get("id") if self.rows else None

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


class CloudBaseConnection:
    def __init__(self):
        env_id = os.environ.get("CLOUDBASE_ENV_ID", "")
        key = os.environ.get("CLOUDBASE_API_KEY", "")
        if not env_id or not key:
            raise RuntimeError("CloudBase PG requires CLOUDBASE_ENV_ID and CLOUDBASE_API_KEY")
        self.url = f"https://{env_id}.api.tcloudbasegateway.com/v1/rdb/rest/rpc/app_sql"
        self.key = key
        self.last_insert_id = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def close(self):
        pass

    def execute(self, sql: str, parameters=()) -> CloudBaseCursor:
        statement = sql.strip()
        if statement.upper().startswith("PRAGMA FOREIGN_KEYS"):
            return CloudBaseCursor([], 0)
        if statement.upper() == "SELECT LAST_INSERT_ROWID()":
            return CloudBaseCursor([{"last_insert_rowid": self.last_insert_id}], 1)
        body = json.dumps({"statement": statement, "parameters": list(parameters)}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                error = json.loads(exc.read(4096))
                code = str(error.get("code", ""))
                message = str(error.get("message", ""))[:200]
            except (ValueError, AttributeError):
                code, message = "", ""
            if code in {"DATABASE_23505", "DATABASE_23503", "DATABASE_23514"}:
                raise sqlite3.IntegrityError(message) from exc
            raise RuntimeError(f"CloudBase database error: HTTP {exc.code} {code}: {message}") from exc
        if not isinstance(result, dict) or not isinstance(result.get("rows"), list):
            raise RuntimeError("Unexpected CloudBase database response")
        cursor = CloudBaseCursor(result["rows"], int(result.get("rowcount", 0)))
        if statement.upper().startswith("INSERT") and cursor.lastrowid is not None:
            self.last_insert_id = cursor.lastrowid
        return cursor

    def call_rpc(self, name: str, arguments: dict) -> dict:
        if name not in {"app_save_practice_attempt", "app_replace_stages", "app_excel_version"}:
            raise ValueError("Unsupported CloudBase RPC")
        request = urllib.request.Request(
            self.url.rsplit("/", 1)[0] + "/" + name,
            data=json.dumps(arguments, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"CloudBase RPC failed: HTTP {exc.code}") from None
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected CloudBase RPC response")
        return result

    def executemany(self, sql: str, sequences):
        last = CloudBaseCursor([], 0)
        for parameters in sequences:
            last = self.execute(sql, parameters)
        return last

    def executescript(self, _sql):
        raise RuntimeError("CloudBase schema is managed by migrations, not application startup")
