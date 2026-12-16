from app.db import list_stage_records


def test_admin_mutation_requires_login(client):
    response = client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "B"})

    assert response.status_code == 401


def test_admin_can_login_and_create_stage(client):
    login = client.post("/admin/login", data={"username": "admin", "password": "secret"})
    create = client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "B"})

    assert login.status_code == 303
    assert create.status_code == 201
    assert create.json()["song_name"] == "B"


def test_admin_accepts_compact_date_and_normalizes_it(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})

    create = client.post("/admin/stages", json={"date": "20200101", "team": "X", "show_name": "A", "song_name": "B"})

    assert create.status_code == 201
    assert create.json()["date"] == "2020-01-01"
    assert list_stage_records(client.db_path)[0].event_date == "2020-01-01"


def test_invalid_login_is_rejected(client):
    response = client.post("/admin/login", data={"username": "admin", "password": "wrong"})

    assert response.status_code == 401


def test_admin_can_update_delete_and_move_records(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    first = client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "First"}).json()
    second = client.post("/admin/stages", json={"date": "2018-01-02", "team": "X", "show_name": "A", "song_name": "Second"}).json()

    moved = client.post(f"/admin/stages/{second['id']}/move?direction=-1")
    updated = client.put(f"/admin/stages/{first['id']}", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "Updated"})
    deleted = client.delete(f"/admin/stages/{second['id']}")

    assert moved.status_code == 200
    assert updated.status_code == 200
    assert updated.json()["song_name"] == "Updated"
    assert deleted.status_code == 200


def test_admin_can_insert_a_record_before_an_existing_row(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    first = client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "First"}).json()
    client.post("/admin/stages", json={"date": "2018-01-02", "team": "X", "show_name": "A", "song_name": "Last"})

    inserted = client.post(f"/admin/stages?before_id={first['id']}", json={"date": "20180101", "team": "X", "show_name": "A", "song_name": "Before"})

    assert inserted.status_code == 201
    assert [record.song_name for record in list_stage_records(client.db_path)] == ["Before", "First", "Last"]


def test_admin_page_exposes_record_management_controls(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "B"})

    response = client.get("/admin")

    assert response.status_code == 200
    assert 'name="song_name"' in response.text
    assert "admin-search" in response.text
    assert "/static/admin.js?v=20261216-workbooks" in response.text
    assert "/admin/workbooks/current" in response.text
    assert "/admin/workbooks/previous" in response.text


def test_admin_explains_how_to_enter_bilibili_parts(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})

    response = client.get("/admin")

    assert "每条舞台填写对应的 B 站视频链接" in response.text
    assert "?p=2" in response.text


def test_admin_page_does_not_embed_existing_records_in_html(client):
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    client.post("/admin/stages", json={"date": "2018-01-01", "team": "X", "show_name": "A", "song_name": "I'm here"})

    response = client.get("/admin")

    assert response.status_code == 200
    assert "I'm here" not in response.text
