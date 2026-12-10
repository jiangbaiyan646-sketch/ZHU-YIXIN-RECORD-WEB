from app.weibo_db import create_weibo_account, create_weibo_post
from app.weibo_models import WeiboAccount, WeiboPost


def seed(client):
    create_weibo_account(client.db_path, WeiboAccount("large", "GNZ48-朱怡欣-", "大号简介", "https://weibo.com/large", None, None))
    create_weibo_account(client.db_path, WeiboAccount("small", "朱怡欣小号", "小号简介", None, None, None))
    large_post_id = create_weibo_post(client.db_path, WeiboPost(None, "large", "2026-10-16T12:00:00", "大号最新微博"))
    create_weibo_post(client.db_path, WeiboPost(None, "small", "2026-10-17T12:00:00", "小号独有微博"))
    return large_post_id


def test_weibo_hub_and_account_page_keep_accounts_separate(client):
    seed(client)

    hub = client.get("/weibo")
    account = client.get("/weibo/large")
    missing = client.get("/weibo/missing")

    assert hub.status_code == 200
    assert "GNZ48-朱怡欣-" in hub.text
    assert "朱怡欣小号" in hub.text
    assert account.status_code == 200
    assert "GNZ48-朱怡欣-" in account.text
    assert "朱怡欣小号" not in account.text
    assert missing.status_code == 404


def test_weibo_post_api_returns_only_current_account(client):
    seed(client)

    response = client.get("/api/weibo/large/posts?page_size=10")

    assert response.status_code == 200
    payload = response.json()
    assert [post["text_content"] for post in payload["items"]] == ["大号最新微博"]
    assert payload["next_cursor"] is None


def test_weibo_post_api_accepts_next_page_cursor(client):
    seed(client)
    create_weibo_post(client.db_path, WeiboPost(None, "large", "2026-10-15T12:00:00", "大号较早微博"))

    first_page = client.get("/api/weibo/large/posts?page_size=1")

    assert first_page.status_code == 200
    first_payload = first_page.json()
    assert [post["text_content"] for post in first_payload["items"]] == ["大号最新微博"]
    assert first_payload["next_cursor"]

    second_page = client.get("/api/weibo/large/posts", params={"page_size": 1, "cursor": first_payload["next_cursor"]})

    assert second_page.status_code == 200
    assert [post["text_content"] for post in second_page.json()["items"]] == ["大号较早微博"]


def test_weibo_post_detail_api_returns_only_requested_account_post(client):
    post_id = seed(client)

    matching = client.get(f"/api/weibo/large/posts/{post_id}")
    wrong_account = client.get(f"/api/weibo/small/posts/{post_id}")
    missing = client.get("/api/weibo/large/posts/999999")

    assert matching.status_code == 200
    assert matching.json()["text_content"] == "大号最新微博"
    assert wrong_account.status_code == 404
    assert missing.status_code == 404


def test_weibo_account_page_has_responsive_navigation_hooks(client):
    seed(client)

    page = client.get("/weibo/large").text

    assert 'id="weibo-navigation"' in page
    assert "data-mobile-nav-toggle" in page
    assert "data-floating-back-to-top" in page
    assert "style.css?v=weibo-navigation-11" in page
