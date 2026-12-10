from pathlib import Path

from openpyxl import Workbook

from app.db import list_stage_records


def _xlsx(path: Path, rows: list[list[str]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["日期", "队伍", "公演名称", "曲目名称", "备注"])
    for row in rows:
        sheet.append(row)
    workbook.save(path)


def test_authenticated_import_normalizes_same_day_rows(client, tmp_path):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    source = tmp_path / "stages.xlsx"
    _xlsx(source, [["2018-01-01", "Team X", "Show A", "Song 1", ""], ["", "", "", "Song 2", ""]])

    response = client.post("/admin/import", files={"file": ("stages.xlsx", source.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert response.status_code == 200
    assert response.json()["imported_count"] == 2
    assert [record.song_name for record in list_stage_records(client.db_path)] == ["Song 1", "Song 2"]


def test_failed_import_does_not_replace_existing_records(client, tmp_path):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "Keep"})
    source = tmp_path / "invalid.xlsx"
    _xlsx(source, [["", "", "", "No date", ""]])

    response = client.post("/admin/import", files={"file": ("invalid.xlsx", source.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert response.status_code == 422
    assert "第 2 行" in response.json()["errors"][0]
    assert [record.song_name for record in list_stage_records(client.db_path)] == ["Keep"]


def test_empty_import_does_not_delete_existing_records(client, tmp_path):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "Keep"})
    source = tmp_path / "headers-only.xlsx"
    _xlsx(source, [])

    response = client.post("/admin/import", files={"file": ("headers-only.xlsx", source.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert response.status_code == 422
    assert [record.song_name for record in list_stage_records(client.db_path)] == ["Keep"]


def test_corrupt_workbook_returns_import_report(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})

    response = client.post("/admin/import", files={"file": ("broken.xlsx", b"not an excel workbook", "application/octet-stream")})

    assert response.status_code == 422
    assert response.json()["errors"]
