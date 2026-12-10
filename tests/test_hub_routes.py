from fastapi.testclient import TestClient

from app.main import app


def test_hub_has_separate_stage_and_message_destinations():
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "舞台合集" in response.text
    assert "口袋消息合集" in response.text
    assert "微博合集" in response.text
    assert 'href="/stages"' in response.text
    assert 'href="/messages"' in response.text
    assert 'href="/weibo"' in response.text


def test_stage_collection_has_a_link_back_to_home():
    with TestClient(app) as client:
        response = client.get("/stages")

    assert response.status_code == 200
    assert 'class="back-link" href="/"' in response.text
    assert "← 返回首页" in response.text
