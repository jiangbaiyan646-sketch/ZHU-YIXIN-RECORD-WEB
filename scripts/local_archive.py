"""Build a local, public-only archive. Never copy database files into the web root."""
from collections import defaultdict
import json
import re
from pathlib import Path
from fastapi.testclient import TestClient
from .local_files import WORK, ROOT

PUBLIC = WORK / 'public'
CHUNK = 500


def write(name, value):
    file = PUBLIC / 'archive' / (name + '.json')
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(file)


def chunks(name, rows):
    # The day index is small. Load the text index only on keyword searches.
    days = defaultdict(list)
    for start in range(0, len(rows), CHUNK):
        part = rows[start:start+CHUNK]
        write(f'{name}/{start//CHUNK}', part)
        for i, row in enumerate(part, start):
            stamp = row.get('message', row)['timestamp'][:10]
            ranges = days[stamp]
            if ranges and ranges[-1][1] == i:
                ranges[-1][1] += 1
            else:
                ranges.append([i, i+1])
    write(name+'/index', dict(total=len(rows), chunk=CHUNK, days=days))


def messages(db):
    from app.config import MESSAGE_ROOM_ID, ZHU_YIXIN_EXPORT_SENDER_ID
    from app.message_avatar_db import list_message_avatar_rules
    from app.routes_messages import list_messages, list_media, _message_dict, _media_dict
    rules = list_message_avatar_rules(db, ZHU_YIXIN_EXPORT_SENDER_ID)
    from app.message_avatar_storage import public_message_avatar_url
    urls = {r.relative_path: public_message_avatar_url(r.relative_path) for r in rules}
    grouped = defaultdict(list)
    for item in list_media(db, MESSAGE_ROOM_ID):
        grouped[item.message_id].append(_media_dict(item))
    rows, gallery, search = [], [], []
    for msg in list_messages(db, MESSAGE_ROOM_ID):
        media = grouped.get(msg.id, [])
        row = _message_dict(db, msg, media, avatar_rules=rules, avatar_urls=urls)
        rows.append(row)
        search.append([row['text'] or '', row['reply_summary'] or ''])
        for item in media:
            gallery.append(dict(item, message={k:row[k] for k in ('id','source_key','timestamp','sort_time','sender')}))
    chunks('messages', rows)
    chunks('gallery', gallery)
    write('messages/search', search)
    print('口袋消息',len(rows),'媒体',len(gallery))


def build(app, db):
    from app.routes_weibo import weibo_accounts, weibo_posts, weibo_directory
    from app.routes_chronicle import chronicle_albums, chronicle_events
    from app.routes_public import public_records
    routes = ['/', '/stages', '/weibo', '/messages', '/chronicle', '/chronicle/photos']
    stages, albums = public_records(db), chronicle_albums()
    write('stages', stages)
    write('chronicle/albums', albums)
    write('chronicle/events', chronicle_events())
    print('舞台',len(stages),'相册',len(albums),'公式照',sum(len(a['images']) for a in albums))
    for account in weibo_accounts()['items']:
        slug = account['slug']
        if not re.fullmatch('[a-zA-Z0-9_-]+',slug):
            raise ValueError('微博账号路径不合法')
        routes.append('/weibo/'+slug)
        posts = []
        cursor = None
        while True:
            page = weibo_posts(slug, page_size=100, cursor=cursor)
            posts.extend(page['items'])
            cursor = page['next_cursor']
            if not cursor:
                break
        for post in posts:
            for item in post['media']:
                thumb = item['url'] + '.webp'
                if thumb.startswith('/weibo-media/') and (WORK/'thumbs'/thumb[1:]).is_file():
                    item['thumbnail'] = '/thumbs'+thumb
        write('weibo/'+slug+'/posts', posts)
        write('weibo/'+slug+'/directory', weibo_directory(slug))
        print('微博',slug,len(posts))
    messages(db)
    ui = PUBLIC / 'archive' / 'ui'
    ui.mkdir(exist_ok=True)
    scripts = ['app.js', 'messages.js', 'weibo.js', 'chronicle.js', 'chronicle_photos.js']
    for name in scripts:
        js = (ROOT / 'app' / 'static' / name).read_text(encoding='utf-8')
        (ui / name).write_text(js.replace('fetch(', 'window.archiveFetch('), encoding='utf-8')
    pages = {}
    with TestClient(app) as client:
        for route in routes:
            html = client.get(route).raise_for_status().text
            file = PUBLIC / route.lstrip('/') / 'index.html'
            file.parent.mkdir(parents=True, exist_ok=True)
            html = html.replace('</head>', '<script src="/static/archive.js"></script></head>')
            for name in scripts:
                html = html.replace('/static/' + name, '/archive/ui/' + name)
            file.write_text(html, encoding='utf-8')
            pages[route] = file
    return pages
