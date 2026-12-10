import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def filtered_record_ids(records, selected_year):
    source = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    harness = f"""
const stub = {{
  innerHTML: "",
  value: "",
  addEventListener() {{}},
  querySelectorAll() {{ return []; }}
}};
globalThis.document = {{ querySelector() {{ return stub; }} }};
globalThis.fetch = () => new Promise(() => {{}});
{source}
state.records = {json.dumps(records, ensure_ascii=False)};
state.selectedYear = {json.dumps(selected_year)};
console.log(JSON.stringify(filteredRecords().map((record) => record.id)));
"""
    completed = subprocess.run(
        ["node", "-e", harness],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(completed.stdout)


def test_all_years_orders_newest_dates_first_and_keeps_same_day_order():
    records = [
        {"id": 1, "date": "2017-04-29", "year": 2017},
        {"id": 2, "date": "2024-06-01", "year": 2024},
        {"id": 3, "date": "2024-06-01", "year": 2024},
        {"id": 4, "date": "2020-01-01", "year": 2020},
    ]

    assert filtered_record_ids(records, "all") == [2, 3, 4, 1]


def test_single_year_keeps_the_entered_order():
    records = [
        {"id": 1, "date": "2024-01-01", "year": 2024},
        {"id": 2, "date": "2024-06-01", "year": 2024},
        {"id": 3, "date": "2023-12-01", "year": 2023},
    ]

    assert filtered_record_ids(records, "2024") == [1, 2]


def test_stage_mobile_layout_has_compact_left_aligned_show_titles_and_right_notes():
    script = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    stylesheet = (ROOT / "app" / "static" / "style.css").read_text(encoding="utf-8")

    assert 'class="stage-date-stack"' in script
    assert 'class="stage-team"' in script
    assert 'class="stage-show-name"' in script
    assert "grid-template-columns: max-content minmax(0, 1fr)" in stylesheet
    assert "column-gap: 12px" in stylesheet
    assert ".stage-show-name" in stylesheet
    assert "text-align: left" in stylesheet
    assert "overflow-wrap: anywhere" in stylesheet
    assert "grid-template-columns: minmax(0, 1fr) auto" in stylesheet


def test_stage_page_versions_changed_css_and_script_assets():
    page = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")

    assert "path='style.css') }}?v=20261202-2" in page
    assert "path='app.js') }}?v=20261202-2" in page


def test_stage_page_includes_bilibili_player_controls_before_archive_script():
    page = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")

    assert 'id="stage-player-dialog"' in page
    assert 'id="stage-player-frame"' in page
    assert 'id="stage-player-playlist"' in page
    assert 'id="stage-player-year-select"' in page
    assert page.index('id="stage-player-year-select"') < page.index('id="stage-player-playlist"')
    assert 'id="stage-player-danmaku"' not in page
    assert 'id="stage-player-open"' in page
    assert page.index("stage-player.js") < page.index("app.js")


def test_stage_page_connects_player_and_stops_it_when_dialog_closes():
    script = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    stylesheet = (ROOT / "app" / "static" / "style.css").read_text(encoding="utf-8")

    assert "StagePlayer.parseVideoUrl" in script
    assert "StagePlayer.embedUrl" in script
    assert 'playerFrame.src = ""' in script
    assert "showModal()" in script
    assert ".stage-player-dialog" in stylesheet
    assert "stage-player-frame" in stylesheet
    assert "@media(max-width:720px)" in stylesheet
    assert "grid-template-columns: minmax(0, 1fr) 300px" in stylesheet
    assert ".stage-player-playlist {" in stylesheet
    assert "overflow-y: auto" in stylesheet
