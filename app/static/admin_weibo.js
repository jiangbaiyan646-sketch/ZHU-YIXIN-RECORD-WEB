const report = document.querySelector("#weibo-admin-report");
const workspace = document.querySelector("#weibo-account-workspace");
const selectedName = document.querySelector("#selected-account-name");
const accountForm = document.querySelector("#weibo-account-form");
const postForm = document.querySelector("#weibo-post-form");
const profileMediaForm = document.querySelector("#weibo-profile-media-form");
const mediaInput = document.querySelector("#weibo-media-input");
const dropzone = document.querySelector("#weibo-media-dropzone");
const mediaSummary = document.querySelector("#weibo-media-summary");
const mediaPreview = document.querySelector("#weibo-media-preview");
const searchForm = document.querySelector("#weibo-admin-search");
const searchDate = document.querySelector("#weibo-admin-date");
const searchDateMode = document.querySelector("#weibo-admin-date-mode");
const searchQuery = document.querySelector("#weibo-admin-query");
const existingResults = document.querySelector("#weibo-existing-results");
let stagedMedia = [];
let draggedStagedIndex = null;

function currentSlug() { return postForm?.account_slug.value; }
function readableSize(bytes) { return `${(bytes / 1024 / 1024).toFixed(2)} MB`; }
function make(tag, className, text) { const element = document.createElement(tag); if (className) element.className = className; if (text !== undefined) element.textContent = text; return element; }

function appendFiles(data, files) {
  [...files].forEach((file, index) => {
    data.append("media", file);
    if (file.liveClip) {
      data.append("live_index", String(index));
      data.append("live_video", file.liveClip);
      data.append("live_thumb", file.liveThumb, "preview.jpg");
    }
  });
}

function liveButton(onAdd) {
  const button = make("button", "media-add-button live-add", "＋ 添加 LIVE 实况");
  button.type = "button";
  button.addEventListener("click", () => {
    const dialog = make("dialog", "live-picker");
    dialog.innerHTML = `<form>
      <h2>添加 LIVE 实况</h2>
      <label>静态封面<input type="file" required accept="image/jpeg,image/png,image/webp"></label>
      <label>实况视频<input type="file" required accept="video/mp4,video/webm,video/quicktime"></label>
      <small>建议使用 JPG 和 MP4（H.264），每个文件最多 50 MB。封面和视频合为一项。</small>
      <span role="alert"></span>
      <div><button type="button">取消</button> <button class="primary-button">确认添加</button></div>
    </form>`;
    document.body.append(dialog);
    dialog.addEventListener("close", () => dialog.remove(), {once:true});
    dialog.querySelector("button").onclick = () => dialog.close();
    const submit = dialog.querySelector(".primary-button");
    dialog.onsubmit = async event => {
      event.preventDefault();
      const [cover, clip] = Array.from(dialog.querySelectorAll("input"), input => input.files[0]);
      if (submit.disabled) return;
      submit.disabled = true;
      const status = dialog.querySelector("[role=alert]");
      status.textContent = "正在生成预览图…";
      const url = URL.createObjectURL(cover);
      try {
        if ([cover,clip].some(f => !f.size || f.size > 50*1024*1024)) throw Error("请选择非空、单个不超过 50 MB 的文件。");
        const image = new Image();
        image.src = url;
        await image.decode();
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 480 / Math.max(image.naturalWidth, image.naturalHeight));
        canvas.width = Math.max(1, Math.round(image.naturalWidth*scale));
        canvas.height = Math.max(1, Math.round(image.naturalHeight*scale));
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#fff";
        ctx.fillRect(0,0,canvas.width,canvas.height);
        ctx.drawImage(image,0,0,canvas.width,canvas.height);
        const thumb = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.83));
        if (!thumb) throw Error("缩略图生成失败，请换一张封面。");
        if (!dialog.open) return;
        cover.liveClip = clip;
        cover.liveThumb = thumb;
        onAdd(cover);
        dialog.close();
      } catch (err) {
        status.textContent = err.name === "EncodingError" ? "无法读取封面，请选择 JPG、PNG 或 WebP。" : err.message;
        submit.disabled = false;
      } finally { URL.revokeObjectURL(url); }
    };
    dialog.showModal();
  });
  return button;
}

dropzone?.after(liveButton(file => addFiles([file])));

function renderStagedMedia() {
  mediaSummary.textContent = stagedMedia.length ? `待上传 ${stagedMedia.length} 项（可拖动排序）` : "尚未选择文件";
  mediaPreview.replaceChildren(...stagedMedia.map((file, index) => {
    const card = document.createElement("article"); card.className = "weibo-media-preview__item"; card.draggable = true;
    card.addEventListener("dragstart", () => { draggedStagedIndex = index; card.classList.add("dragging"); });
    card.addEventListener("dragend", () => { draggedStagedIndex = null; card.classList.remove("dragging"); });
    card.addEventListener("dragover", (event) => event.preventDefault());
    card.addEventListener("drop", (event) => { event.preventDefault(); if (draggedStagedIndex === null || draggedStagedIndex === index) return; const [moved] = stagedMedia.splice(draggedStagedIndex, 1); stagedMedia.splice(index, 0, moved); renderStagedMedia(); });
    const remove = make("button", "weibo-media-preview__remove", "×"); remove.type = "button"; remove.title = "从待上传清单移除";
    remove.addEventListener("click", () => { stagedMedia.splice(index, 1); renderStagedMedia(); });
    if (file.type.startsWith("image/")) { const image = document.createElement("img"); image.onload = image.onerror = () => URL.revokeObjectURL(image.src); image.src = URL.createObjectURL(file); image.alt = file.name; card.append(image); }
    else { card.append(make("div", "weibo-media-preview__video", "▶ 视频")); }
    if (file.liveClip) card.append(make("span","live-badge","◎ LIVE"));
    card.append(remove, make("small", "", `${file.liveClip ? file.liveClip.name + " + " : ""}${file.name} · ${readableSize(file.size)}`));
    return card;
  }));
}

function addFiles(files) { const incoming = [...files].filter((file) => file.type.startsWith("image/") || file.type.startsWith("video/")); stagedMedia.push(...incoming); renderStagedMedia(); if (incoming.length !== files.length) report.textContent = "已忽略不支持的文件，仅保留图片和视频。"; }

async function appendStoredMedia(postId, files) {
  if (!files.length) return;
  const data = new FormData(); appendFiles(data, files);
  report.textContent = "正在追加媒体文件……";
  const response = await fetch(`/admin/weibo/posts/${postId}/media`, {method: "POST", body: data});
  const payload = await response.json();
  report.textContent = response.ok ? "媒体文件已添加到本条微博末尾。" : (payload.detail || "添加媒体失败，请检查文件。");
  if (response.ok) loadExistingPosts();
}

async function saveStoredMediaOrder(postId, media) {
  const mediaIds = [...media.querySelectorAll("[data-media-id]")].map((card) => Number(card.dataset.mediaId));
  try {
    const response = await fetch(`/admin/weibo/posts/${postId}/media-order`, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({media_ids: mediaIds})});
    if (response.ok) { report.textContent = "媒体顺序已保存。"; return; }
    const payload = await response.json(); throw new Error(payload.detail || "媒体排序保存失败");
  } catch (error) {
    report.textContent = `${error.message || "媒体排序保存失败"}，已恢复服务器顺序。`;
    await loadExistingPosts();
  }
}

function createStoredMediaCard(item) {
  const card = make("article", "weibo-admin-media-card"); card.dataset.mediaId = String(item.id); card.draggable = true;
  const preview = item.kind === "video" ? document.createElement("video") : document.createElement("img"); preview.src = `/weibo-media/${item.relative_path}`; preview.loading = "lazy";
  if (item.kind === "video") { preview.preload = "metadata"; preview.muted = true; card.append(preview, make("span", "weibo-admin-media-card__play", "▶")); }
  else { preview.alt = "已上传的微博图片"; card.append(preview); }
  if (item.live_url) card.append(make("span","live-badge","◎ LIVE"));
  const remove = make("button", "media-remove-chip", `删除${item.live_url ? "实况" : item.kind === "video" ? "视频" : "图片"}`); remove.type = "button";
  remove.addEventListener("click", async () => { if (!confirm("确定删除这个媒体文件吗？")) return; const deleted = await fetch(`/admin/weibo/media/${item.id}`, {method: "DELETE"}); if (deleted.ok) loadExistingPosts(); else report.textContent = "删除媒体失败，请重试。"; });
  card.append(remove); return card;
}

function addExistingMediaEditor(post, media) {
  const input = document.createElement("input"); input.type = "file"; input.multiple = true; input.hidden = true; input.accept = "image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm,video/quicktime";
  const addButton = make("button", "media-add-button", "＋ 添加图片或视频"); addButton.type = "button"; addButton.addEventListener("click", () => input.click()); input.addEventListener("change", () => { appendStoredMedia(post.id, input.files); input.value = ""; });
  media.dataset.sortableMedia = "stored"; media.addEventListener("dragover", (event) => { event.preventDefault(); media.classList.add("drag-over"); }); media.addEventListener("dragleave", () => media.classList.remove("drag-over"));
  media.addEventListener("drop", async (event) => { event.preventDefault(); media.classList.remove("drag-over"); if (event.dataTransfer.files.length) { await appendStoredMedia(post.id, event.dataTransfer.files); return; } const draggedId = event.dataTransfer.getData("text/plain"); const dragged = media.querySelector(`[data-media-id="${draggedId}"]`); const target = event.target.closest("[data-media-id]"); if (!dragged || dragged === target) return; if (target && media.contains(target)) media.insertBefore(dragged, target); else media.append(dragged); await saveStoredMediaOrder(post.id, media); });
  media.querySelectorAll("[data-media-id]").forEach((card) => { card.addEventListener("dragstart", (event) => { event.dataTransfer.setData("text/plain", card.dataset.mediaId); card.classList.add("dragging"); }); card.addEventListener("dragend", () => card.classList.remove("dragging")); });
  media.append(input, addButton, liveButton(file => appendStoredMedia(post.id, [file])));
}

async function loadExistingPosts() {
  const slug = currentSlug(); if (!slug) return;
  const params = new URLSearchParams({account_slug: slug}); if (searchQuery.value.trim()) params.set("q", searchQuery.value.trim()); else if (searchDate.value) params.set(searchDateMode.value === "exact" ? "exact_date" : "before_date", searchDate.value);
  const response = await fetch(`/admin/weibo/posts?${params}`); const payload = await response.json(); existingResults.replaceChildren();
  if (!response.ok) { existingResults.append(make("p", "empty-state", payload.detail || "无法读取已保存微博。")); return; }
  if (!payload.items.length) { existingResults.append(make("p", "empty-state", "没有符合条件的已录入微博。")); return; }
  payload.items.forEach((post) => {
    const card = make("article", "weibo-admin-post"); const form = document.createElement("form"); form.className = "weibo-admin-post__form";
    const date = document.createElement("input"); date.type = "date"; date.name = "posted_at"; date.value = post.posted_at.slice(0, 10);
    const text = document.createElement("textarea"); text.name = "text_content"; text.rows = 5; text.value = post.text_content;
    const save = make("button", "primary-button", "保存修改"); save.type = "submit"; const remove = make("button", "danger-button", "删除本条微博"); remove.type = "button"; form.append(date, text, save, remove);
    const media = make("div", "weibo-admin-post__media"); post.media.forEach((item) => media.append(createStoredMediaCard(item))); addExistingMediaEditor(post, media); card.append(form, media);
    form.addEventListener("submit", async (event) => { event.preventDefault(); const editResponse = await fetch(`/admin/weibo/posts/${post.id}`, {method: "PUT", body: new FormData(form)}); const editPayload = await editResponse.json(); report.textContent = editResponse.ok ? "微博已修改。" : (editPayload.detail || "保存失败，请检查日期和文案。"); if (editResponse.ok) loadExistingPosts(); });
    remove.addEventListener("click", async () => { if (!confirm("确定删除这条微博及其媒体文件吗？此操作不能撤销。")) return; const deleteResponse = await fetch(`/admin/weibo/posts/${post.id}`, {method: "DELETE"}); const deletePayload = await deleteResponse.json(); report.textContent = deleteResponse.ok ? "微博已删除。" : (deletePayload.detail || "删除失败，请重试。"); if (deleteResponse.ok) loadExistingPosts(); });
    existingResults.append(card);
  });
}

function selectAccount(button) { const slug = button.dataset.slug; document.querySelectorAll(".weibo-account-card").forEach((item) => item.classList.toggle("active", item === button)); workspace.hidden = false; selectedName.textContent = button.querySelector("strong").textContent; postForm.account_slug.value = slug; profileMediaForm.account_slug.value = slug; report.textContent = `已选择“${selectedName.textContent}”，现在可以上传资料图片或录入微博。`; loadExistingPosts(); }
mediaInput?.addEventListener("change", () => { addFiles(mediaInput.files); mediaInput.value = ""; });
["dragenter", "dragover"].forEach((type) => dropzone?.addEventListener(type, (event) => { event.preventDefault(); dropzone.classList.add("dragging"); }));
["dragleave", "drop"].forEach((type) => dropzone?.addEventListener(type, (event) => { event.preventDefault(); dropzone.classList.remove("dragging"); }));
dropzone?.addEventListener("drop", (event) => addFiles(event.dataTransfer.files)); dropzone?.addEventListener("click", () => mediaInput.click());
document.querySelectorAll(".weibo-account-card").forEach((button) => button.addEventListener("click", () => selectAccount(button)));
accountForm?.addEventListener("submit", async (event) => { event.preventDefault(); report.textContent = "正在建立账号……"; const response = await fetch("/admin/weibo/accounts", {method: "POST", body: new FormData(accountForm)}); const payload = await response.json(); if (!response.ok) { report.textContent = payload.detail || "建立失败，请检查输入。"; return; } window.location.reload(); });
postForm?.addEventListener("submit", async (event) => { event.preventDefault(); report.textContent = "正在保存……"; const data = new FormData(postForm); appendFiles(data, stagedMedia); const response = await fetch(postForm.action, {method: "POST", body: data}); const payload = await response.json(); if (!response.ok) { report.textContent = payload.detail || "保存失败，请检查输入。"; return; } postForm.querySelector('[name="text_content"]').value = ""; stagedMedia = []; renderStagedMedia(); report.textContent = `已保存本条微博，含 ${payload.media?.length || 0} 个媒体文件，可继续录入下一条。`; loadExistingPosts(); });
profileMediaForm?.addEventListener("submit", async (event) => { event.preventDefault(); const slug = profileMediaForm.account_slug.value; report.textContent = "正在上传资料图片……"; const response = await fetch(`/admin/weibo/accounts/${encodeURIComponent(slug)}/profile-media`, {method: "POST", body: new FormData(profileMediaForm)}); const payload = await response.json(); report.textContent = response.ok ? "账号资料图片已更新。" : (payload.detail || "上传失败，请检查文件。"); });
searchForm?.addEventListener("submit", (event) => { event.preventDefault(); loadExistingPosts(); }); searchDate?.addEventListener("change", () => { if (searchDate.value) searchQuery.value = ""; }); searchQuery?.addEventListener("input", () => { if (searchQuery.value.trim()) searchDate.value = ""; });
