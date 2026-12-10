const state = { records: [], selectedYear: "all", query: "" };
const yearTabs = document.querySelector("#year-tabs");
const results = document.querySelector("#stage-results");
const search = document.querySelector("#stage-search");
const playerDialog = document.querySelector("#stage-player-dialog");
const playerFrame = document.querySelector("#stage-player-frame");
const playerTitle = document.querySelector("#stage-player-title");
const playerYearSelect = document.querySelector("#stage-player-year-select");
const playerPlaylist = document.querySelector("#stage-player-playlist");
const playerOpenLink = document.querySelector("#stage-player-open");
let currentVideo = null;
let currentPlaylist = [];

function normalizeDateQuery(value) {
  const digits = String(value ?? "").replace(/\D/g, "");
  return digits.length === 8 ? `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}` : value;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#39;", '"':"&quot;"}[char]));
}

function filteredRecords() {
  const query = state.query.trim().toLowerCase();
  const records = state.records.filter((record) => {
    const yearMatches = state.selectedYear === "all" || record.year === Number(state.selectedYear);
    const searchable = [record.date, record.team, record.show_name, record.song_name, record.notes].join(" ").toLowerCase();
    return yearMatches && (!query || searchable.includes(query));
  });
  if (state.selectedYear === "all") {
    return records.sort((first, second) => String(second.date ?? "").localeCompare(String(first.date ?? "")));
  }
  return records;
}

function renderTabs() {
  const years = [...new Set(state.records.map((record) => record.year))].sort((a, b) => b - a);
  yearTabs.innerHTML = ["all", ...years].map((year) => {
    const label = year === "all" ? "全部年份" : year;
    const active = String(state.selectedYear) === String(year) ? " active" : "";
    return `<button class="year-tab${active}" data-year="${year}" role="tab" aria-selected="${active ? "true" : "false"}">${label}</button>`;
  }).join("");
  yearTabs.querySelectorAll("button").forEach((button) => button.addEventListener("click", () => {
    state.selectedYear = button.dataset.year;
    renderTabs();
    renderResults();
  }));
}

function renderSongName(record) {
  if (!record.song_name) return `<span class="attendance-only">仅参加公演</span>`;
  if (!record.primary_url) return escapeHtml(record.song_name);

  const video = StagePlayer.parseVideoUrl(record.primary_url);
  if (video) {
    return `<a href="${escapeHtml(video.watchUrl)}" data-bilibili-video data-record-id="${escapeHtml(record.id)}">${escapeHtml(record.song_name)}</a>`;
  }
  return `<a href="${escapeHtml(record.primary_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(record.song_name)}</a>`;
}

function renderResults() {
  const records = filteredRecords();
  if (!records.length) {
    results.innerHTML = `<div class="empty-state">没有找到符合条件的舞台记录。</div>`;
    return;
  }
  const searching = Boolean(state.query.trim());
  const groups = [];
  records.forEach((record) => {
    const last = groups[groups.length - 1];
    if (!searching && last && last.date === record.date && last.team === record.team && last.showName === record.show_name) last.records.push(record);
    else groups.push({ date: record.date, team: record.team, showName: record.show_name, records: [record] });
  });
  results.innerHTML = groups.map((group) => `
    <article class="stage-group">
      <div class="group-meta">
        <div class="stage-date-stack"><time>${escapeHtml(group.date)}</time><span class="stage-team">${escapeHtml(group.team)}</span></div>
        <span class="stage-show-name">${escapeHtml(group.showName)}</span>
      </div>
      <div class="song-list">${group.records.map((record) => `
        <div class="song-row">
          <div class="song-name">${renderSongName(record)}</div>
          <div class="song-note">${escapeHtml(record.notes)}</div>
        </div>`).join("")}</div>
    </article>`).join("");
}

function renderStagePlaylist() {
  playerPlaylist.innerHTML = currentPlaylist.map((entry) => {
    const active = entry.bvid === currentVideo?.bvid && entry.part === currentVideo?.part;
    return `<button type="button" data-bvid="${escapeHtml(entry.bvid)}" data-part="${entry.part}" class="stage-player-playlist__item${active ? " active" : ""}" aria-current="${active ? "true" : "false"}">${escapeHtml(entry.label)}</button>`;
  }).join("");
}

function selectStageVideo(item) {
  currentVideo = { bvid: item.bvid, part: item.part };
  playerTitle.textContent = item.songName;
  playerOpenLink.href = item.watchUrl;
  playerFrame.src = StagePlayer.embedUrl(currentVideo);
  renderStagePlaylist();
}

function openStagePlayer(video, record) {
  const years = StagePlayer.playlistYears(state.records);
  playerYearSelect.innerHTML = years.map((year) => `<option value="${year}">${year}</option>`).join("");
  playerYearSelect.value = String(record.year);
  currentPlaylist = StagePlayer.playlistForYear(record.year, state.records);
  const selected = currentPlaylist.find((item) => item.bvid === video.bvid && item.part === video.part)
    ?? { ...video, songName: record.song_name };
  selectStageVideo(selected);
  playerDialog.showModal();
}

function stopStagePlayer() {
  playerFrame.src = "";
  currentVideo = null;
  currentPlaylist = [];
  playerYearSelect.innerHTML = "";
  playerPlaylist.innerHTML = "";
}

results.addEventListener("click", (event) => {
  const link = event.target.closest("a[data-bilibili-video]");
  if (!link) return;
  const record = state.records.find((item) => String(item.id) === link.dataset.recordId);
  const video = StagePlayer.parseVideoUrl(link.href);
  if (!video || !record) return;
  event.preventDefault();
  openStagePlayer(video, record);
});

playerYearSelect.addEventListener("change", () => {
  if (!currentVideo) return;
  currentPlaylist = StagePlayer.playlistForYear(playerYearSelect.value, state.records);
  renderStagePlaylist();
});

playerPlaylist.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-bvid][data-part]");
  if (!button || !currentVideo) return;
  const item = currentPlaylist.find((entry) => entry.bvid === button.dataset.bvid && entry.part === Number(button.dataset.part));
  if (item && (item.bvid !== currentVideo.bvid || item.part !== currentVideo.part)) selectStageVideo(item);
});

document.querySelector("#stage-player-close").addEventListener("click", () => playerDialog.close());
playerDialog.addEventListener("close", stopStagePlayer);
playerDialog.addEventListener("click", (event) => {
  if (event.target === playerDialog) playerDialog.close();
});

search.addEventListener("input", () => { state.query = normalizeDateQuery(search.value); renderResults(); });
fetch("/api/stages").then((response) => response.json()).then((records) => {
  state.records = records;
  renderTabs();
  renderResults();
}).catch(() => { results.innerHTML = `<div class="empty-state">舞台记录暂时无法加载，请稍后再试。</div>`; });
