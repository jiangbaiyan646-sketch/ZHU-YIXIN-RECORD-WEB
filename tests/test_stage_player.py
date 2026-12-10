import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLAYER_SOURCE = ROOT / "app" / "static" / "stage-player.js"


def evaluate_player(expression: str):
    source_path = json.dumps(str(PLAYER_SOURCE))
    script = f"""
const fs = require('fs');
const path = {source_path};
if (fs.existsSync(path)) require(path);
const api = globalThis.StagePlayer;
const result = api ? ({expression}) : {{ available: false }};
console.log(JSON.stringify(result));
"""
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(completed.stdout)


def test_parses_shared_bilibili_video_and_defaults_to_first_part():
    result = evaluate_player(
        "({ available: true, parsed: api.parseVideoUrl('https://www.bilibili.com/video/BV1TqyWz3En1/?spm_id_from=333.1387.homepage.video_card.click&vd_source=92206992ce14665fd966c94fb0e529c8') })"
    )

    assert result["available"] is True
    assert result["parsed"] == {
        "bvid": "BV1TqyWz3En1",
        "part": 1,
        "watchUrl": "https://www.bilibili.com/video/BV1TqyWz3En1/?p=1",
    }


def test_parses_part_number_and_builds_official_embed_url():
    result = evaluate_player(
        "(() => { const video = api.parseVideoUrl('https://www.bilibili.com/video/BV1TqyWz3En1/?p=4'); return { available: true, video, embed: api.embedUrl(video) }; })()"
    )

    assert result["available"] is True
    assert result["video"]["part"] == 4
    assert result["embed"] == "https://player.bilibili.com/player.html?bvid=BV1TqyWz3En1&p=4&autoplay=1"


def test_playlist_years_only_include_records_with_playable_video_and_song():
    result = evaluate_player(
        "api.playlistYears(["
        "{date:'2017-04-29',year:2017,song_name:'心的旅程',primary_url:'https://www.bilibili.com/video/BV1TqyWz3En1/?p=1'},"
        "{date:'2024-01-01',year:2024,song_name:'新舞台',primary_url:'https://www.bilibili.com/video/BV1B7411m7LV/?p=1'},"
        "{date:'2023-01-01',year:2023,song_name:'非 B 站',primary_url:'https://example.com/video'},"
        "{date:'2022-01-01',year:2022,song_name:'',primary_url:'https://www.bilibili.com/video/BV1B7411m7LV/?p=2'}"
        "])"
    )

    assert result == [2024, 2017]


def test_year_playlist_merges_different_videos_in_date_then_numeric_part_order():
    result = evaluate_player(
        "api.playlistForYear(2017, ["
        "{date:'2017-06-03',year:2017,song_name:'第十首',primary_url:'https://www.bilibili.com/video/BV1TqyWz3En1/?p=10'},"
        "{date:'2017-04-29',year:2017,song_name:'心的旅程',primary_url:'https://www.bilibili.com/video/BV1TqyWz3En1/'},"
        "{date:'2017-05-01',year:2017,song_name:'第三首',primary_url:'https://www.bilibili.com/video/BV1B7411m7LV/?p=3'},"
        "{date:'2017-05-01',year:2017,song_name:'第二首',primary_url:'https://www.bilibili.com/video/BV1B7411m7LV/?p=2'},"
        "{date:'2017-05-02',year:2017,song_name:'重复曲目',primary_url:'https://www.bilibili.com/video/BV1B7411m7LV/?p=2'},"
        "{date:'2017-05-04',year:2017,song_name:'无效链接',primary_url:'https://example.com/video'},"
        "{date:'2024-01-01',year:2024,song_name:'其他年份',primary_url:'https://www.bilibili.com/video/BV1TqyWz3En1/?p=4'}"
        "])"
    )

    assert [(item["bvid"], item["part"], item["label"]) for item in result] == [
        ("BV1TqyWz3En1", 1, "20170429 心的旅程"),
        ("BV1B7411m7LV", 2, "20170501 第二首"),
        ("BV1B7411m7LV", 3, "20170501 第三首"),
        ("BV1TqyWz3En1", 10, "20170603 第十首"),
    ]


def test_rejects_non_video_hosts_and_invalid_or_ambiguous_parts():
    result = evaluate_player(
        "({ available: true, invalid: ["
        "api.parseVideoUrl('http://www.bilibili.com/video/BV1TqyWz3En1/'),"
        "api.parseVideoUrl('https://bilibili.com.evil.test/video/BV1TqyWz3En1/'),"
        "api.parseVideoUrl('https://www.bilibili.com/read/cv123/'),"
        "api.parseVideoUrl('https://www.bilibili.com/video/BV1TqyWz3En1/?p=0'),"
        "api.parseVideoUrl('https://www.bilibili.com/video/BV1TqyWz3En1/?p=two'),"
        "api.parseVideoUrl('https://www.bilibili.com/video/BV1TqyWz3En1/?p=2&p=3')"
        "] })"
    )

    assert result["available"] is True
    assert result["invalid"] == [None] * 6


def test_year_filter_preserves_playback_until_video_click_then_switches_in_one_dialog():
    source_paths = json.dumps(
        {
            "player": str(PLAYER_SOURCE),
            "app": str(ROOT / "app" / "static" / "app.js"),
        }
    )
    script = f"""
const fs = require('fs');
const vm = require('vm');
const paths = {source_paths};
require(paths.player);
function node() {{
  return {{
    innerHTML: '', value: '', checked: true, href: '', textContent: '',
    listeners: {{}},
    addEventListener(type, handler) {{ this.listeners[type] = handler; }},
    querySelectorAll() {{ return []; }},
    showModal() {{ this.open = true; this.showCount = (this.showCount ?? 0) + 1; }},
    close() {{ this.open = false; this.listeners.close?.(); }},
  }};
}}
const ids = ['#year-tabs', '#stage-results', '#stage-search', '#stage-player-dialog', '#stage-player-frame', '#stage-player-title', '#stage-player-year-select', '#stage-player-playlist', '#stage-player-open', '#stage-player-close'];
const nodes = Object.fromEntries(ids.map((id) => [id, node()]));
globalThis.document = {{ querySelector: (id) => nodes[id], addEventListener() {{}} }};
globalThis.fetch = () => new Promise(() => {{}});
const appScript = fs.readFileSync(paths.app, 'utf8') + `
state.records = [
  {{ id: 1, date: '2024-01-01', year: 2024, team: 'Team X', show_name: 'Show A', song_name: 'Song A', primary_url: 'https://www.bilibili.com/video/BV1TqyWz3En1/?p=3' }},
  {{ id: 2, date: '2024-01-02', year: 2024, team: 'Team X', show_name: 'Show A', song_name: 'Song B', primary_url: 'https://example.com/video' }},
  {{ id: 3, date: '2017-04-29', year: 2017, team: 'Team X', show_name: 'Show A', song_name: '心的旅程', primary_url: 'https://www.bilibili.com/video/BV1TqyWz3En1/?p=1' }},
  {{ id: 4, date: '2017-06-03', year: 2017, team: 'Team X', show_name: 'Show A', song_name: '青春的约定', primary_url: 'https://www.bilibili.com/video/BV1B7411m7LV/?p=2' }}
];
renderResults();
const link = {{ href: 'https://www.bilibili.com/video/BV1TqyWz3En1/?p=3', textContent: 'Song A', dataset: {{ recordId: '1' }} }};
let prevented = false;
nodes['#stage-results'].listeners.click({{ target: {{ closest: () => link }}, preventDefault: () => {{ prevented = true; }} }});
const embedSrc = nodes['#stage-player-frame'].src;
const initialPlaylist = nodes['#stage-player-playlist'].innerHTML;
const initialYear = nodes['#stage-player-year-select'].value;
const yearOptions = nodes['#stage-player-year-select'].innerHTML;
nodes['#stage-player-year-select'].value = '2017';
nodes['#stage-player-year-select'].listeners.change();
const filteredPlaylist = nodes['#stage-player-playlist'].innerHTML;
const srcAfterYearChange = nodes['#stage-player-frame'].src;
const titleAfterYearChange = nodes['#stage-player-title'].textContent;
const urlAfterYearChange = nodes['#stage-player-open'].href;
nodes['#stage-player-year-select'].value = '2024';
nodes['#stage-player-year-select'].listeners.change();
const returnedPlaylist = nodes['#stage-player-playlist'].innerHTML;
const srcAfterYearReturn = nodes['#stage-player-frame'].src;
nodes['#stage-player-year-select'].value = '2017';
nodes['#stage-player-year-select'].listeners.change();
nodes['#stage-player-playlist'].listeners.click({{ target: {{ closest: () => ({{ dataset: {{ bvid: 'BV1B7411m7LV', part: '2' }} }}) }} }});
const switchedSrc = nodes['#stage-player-frame'].src;
const switchedPlaylist = nodes['#stage-player-playlist'].innerHTML;
const switchedWatchUrl = nodes['#stage-player-open'].href;
const switchedTitle = nodes['#stage-player-title'].textContent;
const stayedInOneDialog = nodes['#stage-player-dialog'].open && nodes['#stage-player-dialog'].showCount === 1;
nodes['#stage-player-dialog'].close();
globalThis.result = {{ html: nodes['#stage-results'].innerHTML, prevented, embedSrc, initialPlaylist, initialYear, yearOptions, filteredPlaylist, srcAfterYearChange, titleAfterYearChange, urlAfterYearChange, returnedPlaylist, srcAfterYearReturn, switchedSrc, switchedPlaylist, switchedWatchUrl, switchedTitle, stayedInOneDialog, dialogClosed: !nodes['#stage-player-dialog'].open, clearedSrc: nodes['#stage-player-frame'].src, clearedPlaylist: nodes['#stage-player-playlist'].innerHTML }};
`;
vm.runInThisContext(appScript);
console.log(JSON.stringify(globalThis.result));
"""
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    result = json.loads(completed.stdout)

    assert 'target="_blank" rel="noopener noreferrer"' in result["html"]
    assert result["prevented"] is True
    assert result["embedSrc"] == "https://player.bilibili.com/player.html?bvid=BV1TqyWz3En1&p=3&autoplay=1"
    assert result["initialYear"] == "2024"
    assert result["yearOptions"].index("2024") < result["yearOptions"].index("2017")
    assert "2020" not in result["yearOptions"]
    assert "20170429 心的旅程" not in result["initialPlaylist"]
    assert 'data-bvid="BV1TqyWz3En1" data-part="3" class="stage-player-playlist__item active"' in result["initialPlaylist"]
    assert result["filteredPlaylist"].index("20170429") < result["filteredPlaylist"].index("20170603")
    assert 'class="stage-player-playlist__item active"' not in result["filteredPlaylist"]
    assert result["srcAfterYearChange"] == result["embedSrc"]
    assert result["srcAfterYearReturn"] == result["embedSrc"]
    assert 'data-bvid="BV1TqyWz3En1" data-part="3" class="stage-player-playlist__item active"' in result["returnedPlaylist"]
    assert result["titleAfterYearChange"] == "Song A"
    assert result["urlAfterYearChange"] == "https://www.bilibili.com/video/BV1TqyWz3En1/?p=3"
    assert result["switchedSrc"] == "https://player.bilibili.com/player.html?bvid=BV1B7411m7LV&p=2&autoplay=1"
    assert 'data-bvid="BV1B7411m7LV" data-part="2" class="stage-player-playlist__item active"' in result["switchedPlaylist"]
    assert result["switchedWatchUrl"] == "https://www.bilibili.com/video/BV1B7411m7LV/?p=2"
    assert result["switchedTitle"] == "青春的约定"
    assert result["stayedInOneDialog"] is True
    assert result["dialogClosed"] is True
    assert result["clearedSrc"] == ""
    assert result["clearedPlaylist"] == ""
