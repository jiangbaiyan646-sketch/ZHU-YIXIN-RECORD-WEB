const profile = document.querySelector(".weibo-profile");
const slug = profile?.dataset.accountSlug;
const form = document.querySelector("#weibo-search");
const results = document.querySelector("#weibo-results");
const dateInput = document.querySelector("#weibo-date");
const dateField = document.querySelector(".weibo-date-field");
const dateMode = document.querySelector("#weibo-date-mode");
const queryInput = document.querySelector("#weibo-query");
const navigation = document.querySelector("[data-weibo-navigation]");
const navigationPlaceholder = document.querySelector("[data-navigation-placeholder]");
const mobileNavigationToggle = document.querySelector("[data-mobile-nav-toggle]");
const backToTopButton = document.querySelector("[data-back-to-top]");
const floatingBackToTopButton = document.querySelector("[data-floating-back-to-top]");
const profileHeader = document.querySelector(".weibo-profile__header");
let focusedPostId = new URLSearchParams(window.location.search).get("post");
let mobileNavigationThreshold = 0;
let activeViewRequest = 0;
let mediaLoadState = null;
let postsLoadState = null;

function node(tag, className, text) { const element = document.createElement(tag); if (className) element.className = className; if (text !== undefined) element.textContent = text; return element; }
function displayDate(value) { return value.slice(0, 10).replaceAll("-", "/"); }
function excerpt(text) { return text.trim().replaceAll(/\s+/g, " ").slice(0, 58) || "这条微博没有文案"; }
function apiUrl(path) { return `/api/weibo/${encodeURIComponent(slug)}${path}`; }
function beginViewRequest() { activeViewRequest += 1; return activeViewRequest; }
function isCurrentViewRequest(requestId) { return requestId === activeViewRequest; }
function syncDateHint() { dateField?.classList.toggle("has-value", Boolean(dateInput?.value)); }
function updateQueryPlaceholder() { if (queryInput) queryInput.placeholder = isMobileNavigation() ? "输入关键词查询" : "搜索微博文案"; }

function liveViewer(panel, cover, item) {
  const stage = node("div", "live-stage");
  const button = node("button", "live-toggle", "◎ LIVE  播放");
  button.type = "button";
  const status = node("span", "live-status");
  status.setAttribute("role","status");
  cover.draggable = false;
  stage.append(cover, button, status);
  panel.insertBefore(stage, panel.querySelector(".weibo-media-modal__caption"));
  let video, timer, start;
  function cancel() { clearTimeout(timer); start = null; }
  function reset() {
    cancel();
    const old = video;
    video = null;
    if (old) {
      old.pause();
      old.removeAttribute("src");
      old.load();
      old.remove();
    }
    cover.style.visibility = "";
    button.textContent = "◎ LIVE  播放";
    status.textContent = "";
  }
  function play() {
    if (video) return;
    const player = video = document.createElement("video");
    player.playsInline = true;
    player.controls = true;
    player.poster = item.url;
    button.textContent = "■ 返回封面";
    status.textContent = "加载中…";
    function fail() {
      if (video !== player) return;
      reset();
      status.textContent = "无法播放，请重试或换用支持此格式的浏览器";
    }
    player.onplaying = () => {
      if (video !== player) return;
      status.textContent = "";
      cover.style.visibility = "hidden";
    };
    player.onended = () => { if (video === player) reset(); };
    player.onerror = fail;
    stage.prepend(player);
    player.src = item.live_url;
    player.play().catch(fail);
  }
  button.onclick = () => video ? reset() : play();
  cover.oncontextmenu = event => event.preventDefault();
  cover.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0) return;
    cancel();
    start = [event.clientX,event.clientY];
    timer = setTimeout(play,450);
  };
  cover.onpointermove = e => {
    if (start && Math.hypot(e.clientX-start[0],e.clientY-start[1]) > 12) cancel();
  };
  for (const type of ["pointerup","pointercancel","pointerleave"]) cover.addEventListener(type,cancel);
  return reset;
}

function openMediaModal(item) {
  const modal = node("div", "weibo-media-modal");
  const backdrop = node("button", "weibo-media-modal__backdrop"); backdrop.type = "button"; backdrop.setAttribute("aria-label", "关闭大图预览");
  const panel = node("section", "weibo-media-modal__panel");
  const close = node("button", "weibo-media-modal__close", "×"); close.type = "button"; close.setAttribute("aria-label", "关闭大图预览");
  const preview = item.kind === "video" ? document.createElement("video") : document.createElement("img");
  preview.src = item.url; if (item.kind === "video") { preview.controls = true; preview.autoplay = true; } else preview.alt = "微博图片大图";
  const caption = node("p", "weibo-media-modal__caption", excerpt(item.post.text_content));
  const link = document.createElement("a"); link.href = item.post.detail_url; link.textContent = "查看完整微博";
  let stopLive;
  const dismiss = () => { stopLive?.(); modal.remove(); }; backdrop.addEventListener("click", dismiss); close.addEventListener("click", dismiss);
  modal.addEventListener("keydown", (event) => { if (event.key === "Escape") dismiss(); });
  panel.append(close, preview, caption, link);
  if (item.live_url) stopLive = liveViewer(panel, preview, item);
  modal.append(backdrop, panel); document.body.append(modal); close.focus();
}

function mediaButton(item, className = "weibo-media-button") {
  const button = node("button", className); button.type = "button"; button.addEventListener("click", () => openMediaModal(item));
  if (item.kind === "video") { const video = document.createElement("video"); video.src = item.url; video.preload = "metadata"; video.muted = true; const play = node("span", "video-play", "▶"); button.append(video, play); }
  else {
    const image = document.createElement("img");
    image.loading = "lazy";
    image.alt = "微博图片";
    if (item.thumbnail) image.addEventListener("error", () => { image.src = item.url; }, {once: true});
    image.src = item.thumbnail || item.url;
    button.append(image);
    if (item.live_url) button.append(node("span","live-badge","◎ LIVE"));
  }
  return button;
}

function postArticle(post, focused = false) {
  const article = node("article", focused ? "weibo-post weibo-post--focused" : "weibo-post");
  article.id = `post-${post.id}`;
  const time = node("time", "weibo-post-time", displayDate(post.posted_at)); time.dateTime = post.posted_at;
  const text = node("p", "weibo-post-text", post.text_content);
  article.append(time, text);
  if (post.media?.length) { const media = node("div", "weibo-post-media"); post.media.forEach((item) => media.append(mediaButton({ ...item, post }))); article.append(media); }
  return article;
}

function renderPosts(items) {
  results.replaceChildren();
  if (!items.length) { results.append(node("p", "empty-state", "未找到符合条件的微博。")); return; }
  items.forEach((post) => results.append(postArticle(post)));
}

function clearFocusedUrl() {
  const url = new URL(window.location.href);
  url.searchParams.delete("post");
  history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
}

function leaveFocusedState() {
  if (!focusedPostId) return;
  focusedPostId = null;
  clearFocusedUrl();
}

function scrollToArchiveStart() { profile?.scrollIntoView({ behavior: "smooth", block: "start" }); }

function updatePostsLoadStatus(state, text) {
  if (postsLoadState === state) state.status.textContent = text;
}

async function loadNextPostsPage() {
  const state = postsLoadState;
  if (!state || state.loading || state.exhausted || !isCurrentViewRequest(state.requestId)) return;
  state.loading = true;
  updatePostsLoadStatus(state, "正在加载更多微博，请稍候…");
  const params = new URLSearchParams({ page_size: "50" });
  if (state.query) params.set("q", state.query);
  else if (state.date) params.set(state.dateMode === "exact" ? "exact_date" : "before_date", state.date);
  if (state.cursor) params.set("cursor", state.cursor);
  try {
    const response = await fetch(`${apiUrl("/posts")}?${params}`);
    if (!isCurrentViewRequest(state.requestId) || postsLoadState !== state) return;
    if (!response.ok) { updatePostsLoadStatus(state, "微博暂时无法加载，请稍后重试。"); return; }
    const payload = await response.json();
    if (!isCurrentViewRequest(state.requestId) || postsLoadState !== state) return;
    payload.items.forEach((post) => state.list.append(postArticle(post)));
    state.loadedPosts = state.loadedPosts || payload.items.length > 0;
    state.cursor = payload.next_cursor;
    state.exhausted = !state.cursor;
    if (!state.loadedPosts && state.exhausted) {
      results.replaceChildren(node("p", "empty-state", "未找到符合条件的微博。"));
      postsLoadState = null;
      return;
    }
    updatePostsLoadStatus(state, state.exhausted ? "已显示全部微博。" : "继续向下滚动即可加载更早微博");
  } finally {
    if (postsLoadState === state) state.loading = false;
  }
}

function maybeLoadMorePosts() {
  const state = postsLoadState;
  if (!state || state.loading || state.exhausted || !isCurrentViewRequest(state.requestId)) return;
  const pageBottom = window.scrollY + window.innerHeight;
  if (pageBottom >= document.documentElement.scrollHeight - 1600) loadNextPostsPage();
}

function loadPosts({ scrollToStart = false } = {}) {
  mediaLoadState = null;
  const requestId = beginViewRequest();
  const list = node("div", "weibo-post-list");
  const status = node("p", "weibo-post-load-status", "正在加载微博…");
  postsLoadState = {
    requestId,
    list,
    status,
    cursor: null,
    loading: false,
    exhausted: false,
    loadedPosts: false,
    date: dateInput.value,
    dateMode: dateMode.value,
    query: queryInput.value.trim(),
  };
  results.replaceChildren(list, status);
  const firstPage = loadNextPostsPage();
  if (scrollToStart) firstPage.then(() => { if (isCurrentViewRequest(requestId)) scrollToArchiveStart(); });
  return firstPage;
}

function renderFocusedPost(post) {
  results.replaceChildren();
  const actions = node("div", "weibo-focus-actions");
  const note = node("span", "weibo-focus-note", "正在查看这一条完整微博");
  const back = node("button", "", "返回全部微博"); back.type = "button"; back.addEventListener("click", () => exitFocusedPost());
  actions.append(note, back);
  results.append(actions, postArticle(post, true));
}

async function loadFocusedPost(postId) {
  mediaLoadState = null;
  postsLoadState = null;
  const requestId = beginViewRequest();
  const response = await fetch(apiUrl(`/posts/${encodeURIComponent(postId)}`));
  if (!isCurrentViewRequest(requestId)) return;
  if (!response.ok) {
    results.replaceChildren(node("p", "empty-state", "这条微博暂时无法查看。"));
    return;
  }
  const post = await response.json();
  if (!isCurrentViewRequest(requestId)) return;
  renderFocusedPost(post);
  scrollToArchiveStart();
}

async function exitFocusedPost() {
  leaveFocusedState();
  await loadPosts({ scrollToStart: true });
}

function closeMobileNavigation() {
  if (!navigation?.classList.contains("is-floating")) return;
  navigation.classList.remove("is-open");
  mobileNavigationToggle?.setAttribute("aria-expanded", "false");
}

function isMobileNavigation() { return window.matchMedia("(max-width: 720px)").matches; }
function isDesktopNavigation() { return window.matchMedia("(min-width: 1220px)").matches; }

function updateDesktopNavigation() {
  if (!navigation) return;
  if (!isDesktopNavigation()) {
    navigation.classList.remove("is-desktop-floating");
    if (!isMobileNavigation()) navigationPlaceholder?.style.removeProperty("height");
    return;
  }
  const shouldFloat = (profileHeader?.getBoundingClientRect().bottom ?? 1) <= 0;
  if (shouldFloat && !navigation.classList.contains("is-desktop-floating")) {
    navigationPlaceholder?.style.setProperty("height", `${navigation.offsetHeight}px`);
    navigation.classList.add("is-desktop-floating");
  } else if (!shouldFloat && navigation.classList.contains("is-desktop-floating")) {
    navigation.classList.remove("is-desktop-floating");
    navigationPlaceholder?.style.removeProperty("height");
  }
}

function refreshMobileNavigationThreshold() {
  if (!navigation || navigation.classList.contains("is-floating")) return;
  mobileNavigationThreshold = navigation.getBoundingClientRect().top + window.scrollY;
}

function updateMobileNavigation() {
  if (!navigation) return;
  if (!isMobileNavigation()) {
    navigation.classList.remove("is-floating", "is-open");
    if (!navigation.classList.contains("is-desktop-floating")) navigationPlaceholder?.style.removeProperty("height");
    mobileNavigationToggle?.setAttribute("aria-expanded", "false");
    return;
  }
  const shouldFloat = window.scrollY > mobileNavigationThreshold;
  if (shouldFloat && !navigation.classList.contains("is-floating")) {
    navigationPlaceholder?.style.setProperty("height", `${navigation.offsetHeight}px`);
    navigation.classList.add("is-floating");
  } else if (!shouldFloat && navigation.classList.contains("is-floating")) {
    navigation.classList.remove("is-floating", "is-open");
    navigationPlaceholder?.style.removeProperty("height");
    mobileNavigationToggle?.setAttribute("aria-expanded", "false");
  }
}

function updateMediaLoadStatus(state, text) {
  if (mediaLoadState === state) state.status.textContent = text;
}

async function loadNextMediaPage() {
  const state = mediaLoadState;
  if (!state || state.loading || state.exhausted || !isCurrentViewRequest(state.requestId)) return;
  state.loading = true;
  let shouldContinue = false;
  updateMediaLoadStatus(state, "正在加载更多图片与视频，请稍候…");
  const params = new URLSearchParams({ page_size: "36" });
  if (state.cursor) params.set("cursor", state.cursor);
  try {
    const response = await fetch(`${apiUrl("/posts")}?${params}`);
    if (!isCurrentViewRequest(state.requestId) || mediaLoadState !== state) return;
    if (!response.ok) { updateMediaLoadStatus(state, "加载失败，请稍后再试。"); return; }
    const payload = await response.json();
    if (!isCurrentViewRequest(state.requestId) || mediaLoadState !== state) return;
    const media = payload.items.flatMap((post) => (post.media || []).map((item) => ({ ...item, post })));
    media.forEach((item) => state.grid.append(mediaButton(item, "weibo-media-grid__item")));
    state.loadedMedia = state.loadedMedia || media.length > 0;
    state.cursor = payload.next_cursor;
    state.exhausted = !state.cursor;
    if (!state.loadedMedia && state.exhausted) {
      results.replaceChildren(node("p", "empty-state", "暂未上传图片或视频。"));
      mediaLoadState = null;
      return;
    }
    updateMediaLoadStatus(state, state.exhausted ? "已显示全部图片与视频。" : "继续向下滚动即可加载更多");
    shouldContinue = !media.length && !state.exhausted;
  } finally {
    if (mediaLoadState === state) state.loading = false;
  }
  if (shouldContinue) loadNextMediaPage();
  else maybeLoadMoreMedia();
}

function maybeLoadMoreMedia() {
  const state = mediaLoadState;
  if (!state || state.loading || state.exhausted || !isCurrentViewRequest(state.requestId)) return;
  const pageBottom = window.scrollY + window.innerHeight;
  if (pageBottom >= document.documentElement.scrollHeight - 1600) loadNextMediaPage();
}

function loadMedia() {
  postsLoadState = null;
  const requestId = beginViewRequest();
  const grid = node("div", "weibo-media-grid");
  const status = node("p", "weibo-media-load-status", "正在加载图片与视频…");
  mediaLoadState = { requestId, grid, status, cursor: null, loading: false, exhausted: false, loadedMedia: false };
  results.replaceChildren(grid, status);
  loadNextMediaPage();
}

async function loadDirectory() {
  mediaLoadState = null;
  postsLoadState = null;
  const requestId = beginViewRequest();
  const response = await fetch(apiUrl("/directory"));
  if (!isCurrentViewRequest(requestId) || !response.ok) return;
  const payload = await response.json();
  if (!isCurrentViewRequest(requestId)) return;
  const items = payload.items;
  results.replaceChildren(); if (!items.length) { results.append(node("p", "empty-state", "暂未整理微博目录。")); return; }
  const list = node("div", "weibo-directory");
  items.forEach((item) => {
    const button = node("button", "year-tab", `${item.year} 年 ${item.month} 月（${item.post_count} 条）`);
    button.addEventListener("click", () => { dateInput.value = `${item.year}-${String(item.month).padStart(2, "0")}-01`; syncDateHint(); dateMode.value = "before"; queryInput.value = ""; loadPosts({ scrollToStart: true }); closeMobileNavigation(); });
    list.append(button);
  });
  results.append(list);
}

form?.addEventListener("submit", (event) => { event.preventDefault(); leaveFocusedState(); loadPosts({ scrollToStart: true }); closeMobileNavigation(); });
dateInput?.addEventListener("input", syncDateHint);
dateInput?.addEventListener("change", () => { syncDateHint(); if (dateInput.value) queryInput.value = ""; });
queryInput?.addEventListener("input", () => { if (queryInput.value.trim()) { dateInput.value = ""; syncDateHint(); } });
document.querySelectorAll("[data-mode]").forEach((button) => button.addEventListener("click", () => {
  const mode = button.dataset.mode;
  if (mode === "posts") { leaveFocusedState(); dateInput.value = ""; syncDateHint(); queryInput.value = ""; loadPosts({ scrollToStart: true }); closeMobileNavigation(); }
  else if (mode === "media") { leaveFocusedState(); loadMedia(); closeMobileNavigation(); }
  else if (mode === "directory") { leaveFocusedState(); loadDirectory(); closeMobileNavigation(); }
  else { if (navigation?.classList.contains("is-floating")) navigation.classList.add("is-open"); mobileNavigationToggle?.setAttribute("aria-expanded", "true"); queryInput.focus(); }
}));
mobileNavigationToggle?.addEventListener("click", () => { const open = navigation.classList.toggle("is-open"); mobileNavigationToggle.setAttribute("aria-expanded", String(open)); });
function returnToTop() { closeMobileNavigation(); window.scrollTo({ top: 0, behavior: "smooth" }); }
backToTopButton?.addEventListener("click", returnToTop);
floatingBackToTopButton?.addEventListener("click", returnToTop);
function updateNavigation() { updateDesktopNavigation(); updateMobileNavigation(); maybeLoadMorePosts(); maybeLoadMoreMedia(); }
window.addEventListener("scroll", updateNavigation, { passive: true });
window.addEventListener("resize", () => { updateQueryPlaceholder(); refreshMobileNavigationThreshold(); updateNavigation(); });

if (slug) {
  requestAnimationFrame(() => { syncDateHint(); updateQueryPlaceholder(); refreshMobileNavigationThreshold(); updateNavigation(); });
  if (focusedPostId) loadFocusedPost(focusedPostId); else loadPosts();
}
