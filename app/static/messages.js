const state = {
  messages: [],
  media: [],
  mode: "messages",
  startDate: "",
  endDate: "",
  previewIndex: 0,
  query: "",
  order: "desc",
  messagePage: 0,
  messageHasMore: false,
  mediaPage: 0,
  mediaHasMore: false,
};

const results = document.querySelector("#message-results");
const startDate = document.querySelector("#message-start-date");
const endDate = document.querySelector("#message-end-date");
const clearDate = document.querySelector("#message-clear-date");
const todayButton = document.querySelector("#message-today");
const modeButtons = [...document.querySelectorAll(".message-mode")];
const queryInput = document.querySelector("#message-query");
const orderSelect = document.querySelector("#message-order");
const filterForm = document.querySelector("#message-filter-form");
const showAllButton = document.querySelector("#message-show-all");
const loadStatus = document.querySelector("#message-load-status");
const messageSidebar = document.querySelector("[data-message-sidebar]");
const messageSidebarPlaceholder = document.querySelector("[data-message-sidebar-placeholder]");
const messageArchive = document.querySelector(".message-archive");

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#39;", '"':"&quot;"}[char]));
}

function formatTime(value) {
  return String(value ?? "").replace("T", " ");
}

function mediaInRange(item) {
  const date = String(item.message?.timestamp ?? "").slice(0, 10);
  return (!state.startDate || date >= state.startDate) && (!state.endDate || date <= state.endDate);
}

function imageMarkup(item, className = "message-media-image") {
  return `<img class="${className}" src="${escapeHtml(item.url)}" alt="${escapeHtml(item.kind === "video" ? "视频预览图" : "消息图片")}" loading="lazy" data-media-error="true">`;
}

function mediaMarkup(item) {
  if (item.kind === "audio") {
    return `<audio class="message-audio" src="${escapeHtml(item.url)}" controls preload="metadata">你的浏览器无法播放这条音频。</audio>`;
  }
  if (item.kind === "video") {
    return `<button class="message-video" type="button" data-preview-media="${escapeHtml(item.id)}" aria-label="播放视频"><video src="${escapeHtml(item.url)}" muted preload="metadata" playsinline></video><span class="video-play">▶</span></button>`;
  }
  return `<button class="message-image-button" type="button" data-preview-media="${escapeHtml(item.id)}">${imageMarkup(item)}</button>`;
}

function avatarMarkup(message) {
  const name = message.sender.name || "?";
  if (!message.sender.avatar_url) return `<span>${escapeHtml(name.slice(0, 1))}</span>`;
  const avatarUrl = message.sender.avatar_url.startsWith("/")
    ? message.sender.avatar_url
    : `/api/messages/avatar/${escapeHtml(message.id)}`;
  return `<img src="${escapeHtml(avatarUrl)}" alt="" loading="lazy" data-avatar-error="true" data-avatar-fallback="${escapeHtml(name.slice(0, 1))}">`;
}

function renderLive(message) {
  const cover = message.live?.cover_url ? `<img src="${escapeHtml(message.live.cover_url)}" alt="" loading="lazy">` : "";
  return `<div class="live-placeholder">${cover}<div><span class="live-label">直播消息</span><strong>${escapeHtml(message.live?.title || message.text)}</strong><small>直播合集准备中</small></div></div>`;
}

function renderMessage(message) {
  const avatar = avatarMarkup(message);
  const media = (message.media || []).map(mediaMarkup).join("");
  const text = message.text ? `<p>${escapeHtml(message.text)}</p>` : "";
  const reply = message.reply_summary ? `<blockquote>${message.reply_member_name ? `<strong class="reply-member-name">回复 ${escapeHtml(message.reply_member_name)}：</strong>` : ""}${escapeHtml(message.reply_summary)}</blockquote>` : "";
  const fallback = !text && !reply && !media ? `<p class="message-unsupported">暂不支持显示此类消息（${escapeHtml(message.type)}）</p>` : "";
  const body = message.type === "LIVEPUSH" ? renderLive(message) : `${text}${reply}${media ? `<div class="message-inline-media">${media}</div>` : ""}${fallback}`;
  return `<article class="chat-message"><div class="message-avatar chat-avatar">${avatar}</div><div class="chat-content"><header class="chat-meta"><strong>${escapeHtml(message.sender.name)}</strong><time>${escapeHtml(formatTime(message.timestamp))}</time></header><div class="chat-bubble">${body}</div></div></article>`;
}

function renderMessages() {
  if (!state.messages.length) {
    results.innerHTML = `<div class="empty-state">该日期范围内没有消息。</div>`;
    return;
  }
  results.innerHTML = state.messages.map(renderMessage).join("");
  if (state.messageHasMore) results.insertAdjacentHTML("beforeend", `<button class="load-more" id="message-load-more" type="button">加载更多消息</button>`);
  bindMediaErrors();
  bindAvatarErrors();
}

function renderGallery() {
  if (!state.media.length) {
    results.innerHTML = `<div class="empty-state">该日期范围内没有图片/视频。</div>`;
    return;
  }
  results.innerHTML = `<div class="media-grid">${state.media.map((item) => `<article class="media-card"><button class="media-preview-button" type="button" data-preview-media="${escapeHtml(item.id)}">${item.kind === "video" ? `<video class="gallery-video" src="${escapeHtml(item.url)}" muted preload="metadata" playsinline></video><span class="video-play">▶</span>` : imageMarkup(item, "gallery-image")}</button><div class="media-meta"><strong>${escapeHtml(item.message.sender.name)}</strong><time>${escapeHtml(formatTime(item.message.timestamp))}</time></div></article>`).join("")}</div>`;
  if (state.mediaHasMore) results.insertAdjacentHTML("beforeend", `<button class="load-more" id="media-load-more" type="button">加载更多图片/视频</button>`);
  bindMediaErrors();
}

function visibleMedia() {
  return mediaForPreview();
}

function mediaForPreview() {
  if (state.mode === "media") return state.media;
  return state.messages.flatMap((message) => (message.media || [])
    .filter((item) => item.kind === "image" || item.kind === "video")
    .map((item) => ({
      ...item,
      message: {
        id: message.id,
        source_key: message.source_key,
        timestamp: message.timestamp,
        sort_time: message.sort_time,
        sender: message.sender,
      },
    })));
}

function openPreview(mediaId) {
  const visible = visibleMedia();
  const index = visible.findIndex((item) => String(item.id) === String(mediaId));
  if (index < 0) return;
  state.previewIndex = index;
  let modal = document.querySelector("#media-modal");
  if (!modal) {
    document.body.insertAdjacentHTML("beforeend", `<div id="media-modal" class="media-modal" role="dialog" aria-modal="true" aria-label="媒体预览"><div class="media-modal-backdrop" data-close-modal="true"></div><div class="media-modal-content"><button class="media-modal-close" type="button" data-close-modal="true">×</button><button class="media-modal-prev" type="button" data-preview-step="-1">‹</button><div id="media-modal-body"></div><button class="media-modal-next" type="button" data-preview-step="1">›</button></div></div>`);
    modal = document.querySelector("#media-modal");
  }
  modal.classList.add("open");
  renderPreview();
}

function renderPreview() {
  const visible = visibleMedia();
  const item = visible[state.previewIndex];
  const body = document.querySelector("#media-modal-body");
  if (!body || !item) return;
  const source = escapeHtml(item.url);
  body.innerHTML = item.kind === "video" ? `<video src="${source}" controls autoplay playsinline></video>` : `<img src="${source}" alt="消息图片">`;
  const download = item.kind === "video" ? `<a class="media-modal-download" href="/api/messages/media/${escapeHtml(item.id)}/download">⬇ 下载 MP4</a>` : "";
  body.insertAdjacentHTML("beforeend", `<p class="media-modal-caption">${escapeHtml(item.message.sender.name)} · ${escapeHtml(formatTime(item.message.timestamp))}</p>${download}`);
}

function closePreview() {
  document.querySelector("#media-modal-body video")?.pause();
  document.querySelector("#media-modal-body")?.replaceChildren();
  document.querySelector("#media-modal")?.classList.remove("open");
}

function render() {
  if (state.mode === "media") renderGallery();
  else renderMessages();
}

function bindMediaErrors() {
  document.querySelectorAll("[data-media-error]").forEach((element) => {
    element.addEventListener("error", () => {
      const placeholder = document.createElement("span");
      placeholder.className = "media-error";
      placeholder.textContent = "媒体暂时无法加载";
      element.replaceWith(placeholder);
    }, {once: true});
  });
}

function bindAvatarErrors() {
  document.querySelectorAll("[data-avatar-error]").forEach((element) => {
    element.addEventListener("error", () => {
      const fallback = document.createElement("span");
      fallback.textContent = element.dataset.avatarFallback || "?";
      element.replaceWith(fallback);
    }, {once: true});
  });
}

function setStatus(text) {
  loadStatus.textContent = text;
}

function requestParams(page) {
  const params = new URLSearchParams({room_id: "1279521", order: state.order, page_size: "100"});
  if (page) params.set("page", String(page));
  if (state.startDate) params.set("start_date", state.startDate);
  if (state.endDate) params.set("end_date", state.endDate);
  if (state.query) params.set("q", state.query);
  return params;
}

async function loadMessages({append = false} = {}) {
  const page = append ? state.messagePage + 1 : 1;
  if (!append) {
    state.messages = [];
    state.messagePage = 0;
    state.messageHasMore = false;
    results.innerHTML = `<div class="empty-state">正在读取消息…</div>`;
  }
  setStatus("正在读取消息…");
  const response = await fetch(`/api/messages?${requestParams(page)}`);
  if (!response.ok) throw new Error("消息加载失败");
  const payload = await response.json();
  state.messages = append ? [...state.messages, ...payload.items] : payload.items;
  state.messagePage = payload.page;
  state.messageHasMore = payload.has_more;
  setStatus(`共找到 ${payload.total} 条消息${state.messages.length < payload.total ? `，已显示 ${state.messages.length} 条` : ""}`);
  renderMessages();
}

async function loadMediaPage({append = false} = {}) {
  const page = append ? state.mediaPage + 1 : 1;
  if (!append) {
    state.media = [];
    state.mediaPage = 0;
    state.mediaHasMore = false;
    results.innerHTML = `<div class="empty-state">正在读取图片/视频…</div>`;
  }
  setStatus("正在读取图片/视频…");
  const params = requestParams(page);
  params.delete("q");
  const response = await fetch(`/api/messages/media?${params}`);
  if (!response.ok) throw new Error("媒体加载失败");
  const payload = await response.json();
  state.media = append ? [...state.media, ...payload.items] : payload.items;
  state.mediaPage = payload.page;
  state.mediaHasMore = payload.has_more;
  setStatus(`共找到 ${payload.total} 条图片/视频${state.media.length < payload.total ? `，已显示 ${state.media.length} 条` : ""}`);
  renderGallery();
}

function markFiltersPending() {
  setStatus("筛选条件已修改，点击“确认筛选”开始查询。");
}

function resetFilterControls() {
  startDate.value = "";
  endDate.value = "";
  queryInput.value = "";
}

function applyFilters() {
  state.startDate = startDate.value;
  state.endDate = endDate.value;
  state.query = queryInput.value.trim();
  state.order = orderSelect.value;
  state.media = [];
  state.mediaPage = 0;
  state.mediaHasMore = false;
  return state.mode === "media" ? loadMediaPage() : loadMessages();
}

filterForm.addEventListener("submit", (event) => { event.preventDefault(); applyFilters().catch(showLoadError); });
[startDate, endDate, queryInput, orderSelect].forEach((control) => control.addEventListener("change", markFiltersPending));
queryInput.addEventListener("input", markFiltersPending);
queryInput.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); applyFilters().catch(showLoadError); } });
clearDate.addEventListener("click", () => { resetFilterControls(); applyFilters().catch(showLoadError); });
showAllButton.addEventListener("click", () => { resetFilterControls(); applyFilters().catch(showLoadError); });
modeButtons.forEach((button) => button.addEventListener("click", () => {
  state.mode = button.dataset.mode;
  modeButtons.forEach((item) => item.classList.toggle("active", item === button));
  if (state.mode === "media" && !state.media.length) loadMediaPage().catch(showLoadError);
  else render();
}));
results.addEventListener("click", (event) => {
  const preview = event.target.closest("[data-preview-media]");
  if (preview) openPreview(preview.dataset.previewMedia);
  if (event.target.closest("#message-load-more")) loadMessages({append: true}).catch(showLoadError);
  if (event.target.closest("#media-load-more")) loadMediaPage({append: true}).catch(showLoadError);
});
document.addEventListener("click", (event) => {
  if (event.target.closest("[data-close-modal]")) closePreview();
  const step = event.target.closest("[data-preview-step]")?.dataset.previewStep;
  if (step) { const total = visibleMedia().length; state.previewIndex = (state.previewIndex + Number(step) + total) % total; renderPreview(); }
});
function showLoadError() {
  setStatus("加载失败，请稍后再试。");
  results.innerHTML = `<div class="empty-state">消息记录暂时无法加载，请稍后再试。</div>`;
}

function updateMessageSidebar() {
  if (!messageSidebar || !messageArchive || !window.matchMedia("(min-width: 1220px)").matches) {
    messageSidebar?.classList.remove("is-desktop-floating");
    messageSidebarPlaceholder?.style.removeProperty("height");
    return;
  }
  const shouldFloat = messageArchive.getBoundingClientRect().top <= 16;
  if (shouldFloat && !messageSidebar.classList.contains("is-desktop-floating")) {
    messageSidebarPlaceholder?.style.setProperty("height", `${messageSidebar.offsetHeight}px`);
    messageSidebar.classList.add("is-desktop-floating");
  } else if (!shouldFloat && messageSidebar.classList.contains("is-desktop-floating")) {
    messageSidebar.classList.remove("is-desktop-floating");
    messageSidebarPlaceholder?.style.removeProperty("height");
  }
}

window.addEventListener("scroll", updateMessageSidebar, {passive: true});
window.addEventListener("resize", updateMessageSidebar);
updateMessageSidebar();

loadMessages().catch(showLoadError);
