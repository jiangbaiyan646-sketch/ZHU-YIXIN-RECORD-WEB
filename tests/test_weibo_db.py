from app.db import init_db
from app.weibo_db import create_weibo_account, create_weibo_post, list_weibo_posts
from app.weibo_models import WeiboAccount, WeiboPost


def make_account(slug: str, name: str) -> WeiboAccount:
    return WeiboAccount(slug=slug, display_name=name, bio="", profile_url=None, avatar_path=None, cover_path=None)


def make_post(account_slug: str, posted_at: str, text_content: str) -> WeiboPost:
    return WeiboPost(id=None, account_slug=account_slug, posted_at=posted_at, text_content=text_content, is_draft=False)


def test_posts_are_isolated_newest_first_and_support_date_and_text_filters(tmp_path):
    db_path = str(tmp_path / "weibo.db")
    init_db(db_path)
    create_weibo_account(db_path, make_account("large", "大号"))
    create_weibo_account(db_path, make_account("small", "小号"))
    create_weibo_post(db_path, make_post("large", "2018-02-01T09:00:00", "早安 春天"))
    create_weibo_post(db_path, make_post("large", "2018-02-02T09:00:00", "晚安 春天"))
    create_weibo_post(db_path, make_post("large", "2026-10-16T12:00:00", "最新消息"))
    create_weibo_post(db_path, make_post("small", "2026-10-17T12:00:00", "小号独有内容"))

    all_large = list_weibo_posts(db_path, "large", page_size=10)
    before_day = list_weibo_posts(db_path, "large", before_date="2018-02-01", page_size=10)
    exact_day = list_weibo_posts(db_path, "large", exact_date="2018-02-01", page_size=10)
    keyword_on_day = list_weibo_posts(db_path, "large", before_date="2018-02-02", query="晚安", page_size=10)

    assert [post.text_content for post in all_large.items] == ["最新消息", "晚安 春天", "早安 春天"]
    assert [post.text_content for post in before_day.items] == ["早安 春天"]
    assert [post.text_content for post in exact_day.items] == ["早安 春天"]
    assert [post.text_content for post in keyword_on_day.items] == ["晚安 春天"]
