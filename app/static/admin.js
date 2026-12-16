const recordsRoot = document.querySelector("#admin-records");
const addForm = document.querySelector("#add-stage-form");
const importForm = document.querySelector("#import-form");
const importReport = document.querySelector("#import-report");
const messageImportForm = document.querySelector("#message-import-form");
const messageImportReport = document.querySelector("#message-import-report");
const yearTabs = document.querySelector("#admin-year-tabs");
const search = document.querySelector("#admin-search");
let records = [];
let selectedYear = "all";
let query = "";

function escapeValue(value) { return String(value ?? "").replace(/[&<>'"]/g, (char) => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#39;", '"':"&quot;"}[char])); }
function normalizeDateInput(value) {
  const digits = String(value ?? "").replace(/\D/g, "");
  return digits.length === 8 ? `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}` : value;
}
function formatDateInput(input) {
  const normalized = normalizeDateInput(input.value);
  if (normalized !== input.value) input.value = normalized;
}
function fields(record) {
  return `<input name="date" value="${escapeValue(record.date)}" placeholder="日期 YYYYMMDD" inputmode="numeric" required><input name="team" value="${escapeValue(record.team)}" placeholder="队伍" required><input name="show_name" value="${escapeValue(record.show_name)}" placeholder="公演名称" required><input name="song_name" value="${escapeValue(record.song_name)}" placeholder="曲目名称（可留空）"><input name="notes" value="${escapeValue(record.notes)}" placeholder="备注"><input name="primary_url" value="${escapeValue(record.primary_url)}" placeholder="主链接（B 站分 P 可用 ?p=2）">`;
}
function filteredRecords() {
  const normalizedQuery = normalizeDateInput(query.trim()).toLowerCase();
  return records.filter((record) => {
    const yearMatches = selectedYear === "all" || record.year === Number(selectedYear);
    const searchable = [record.date, record.team, record.show_name, record.song_name, record.notes].join(" ").toLowerCase();
    return yearMatches && (!normalizedQuery || searchable.includes(normalizedQuery));
  });
}
function renderTabs() {
  const years = [...new Set(records.map((record) => record.year))].sort((a, b) => b - a);
  yearTabs.innerHTML = ["all", ...years].map((year) => {
    const active = String(selectedYear) === String(year) ? " active" : "";
    return `<button class="year-tab${active}" data-year="${year}" type="button">${year === "all" ? "全部年份" : year}</button>`;
  }).join("");
  yearTabs.querySelectorAll("button").forEach((button) => button.addEventListener("click", () => {
    selectedYear = button.dataset.year;
    renderTabs();
    render();
  }));
}
function render() {
  const visible = filteredRecords();
  recordsRoot.innerHTML = visible.length ? visible.map((record) => `<form class="admin-record admin-edit-form" data-id="${record.id}"><button class="record-add-before" type="button" data-action="add-before" title="在此行上方添加">＋</button>${fields(record)}<div class="record-actions"><button type="submit">保存</button><button type="button" data-action="up">上移</button><button type="button" data-action="down">下移</button><button type="button" data-action="delete">删除</button></div></form>`).join("") : `<div class="empty-state">暂无符合条件的舞台记录。</div>`;
}
function newRecordForm(record) {
  return `<form class="admin-add-before" data-add-before="${record.id}">${fields({date: record.date, team: record.team, show_name: record.show_name, song_name: "", notes: "", primary_url: ""})}<div class="record-actions"><button type="submit">保存</button><button type="button" data-action="cancel-add">取消</button></div></form>`;
}
async function payload(form) { return Object.fromEntries(new FormData(form).entries()); }
async function refresh() {
  try {
    const response = await fetch("/api/stages", {cache: "no-store"});
    if (!response.ok) throw new Error("无法读取舞台记录");
    records = await response.json();
    renderTabs();
    render();
  } catch (error) {
    recordsRoot.innerHTML = `<div class="empty-state">舞台记录暂时无法加载，请刷新页面后重试。</div>`;
  }
}

addForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  formatDateInput(addForm.querySelector('[name="date"]'));
  const response = await fetch("/admin/stages", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(await payload(addForm)) });
  if (response.ok) { addForm.reset(); await refresh(); } else alert("新增失败，请检查日期和链接格式。");
});
importForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  importReport.textContent = "正在导入……";
  const button = importForm.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  try {
    const response = await fetch(importForm.action, { method: "POST", body: new FormData(importForm) });
    const report = await response.json();
    if (!response.ok) {
      importReport.textContent = report.errors?.join("。") || report.detail || "请核对导入状态。";
      return;
    }
    importReport.textContent = `已覆盖全部舞台记录，共 ${report.imported_count} 条，跳过空行 ${report.skipped_blank_rows} 行。原件已保存。`;
    importForm.reset();
    await refresh().catch(() => { importReport.textContent += "请刷新页面查看。"; });
  } catch {
    importReport.textContent = "未收到导入结果，请先核对当前版，避免重复上传。";
  } finally {
    button.disabled = false;
  }
});
messageImportForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  messageImportReport.textContent = "正在导入消息……";
  const response = await fetch(messageImportForm.action, { method: "POST", body: new FormData(messageImportForm) });
  const report = await response.json();
  if (response.ok) {
    messageImportReport.textContent = `导入完成：新增 ${report.added_count} 条，牙牙更新 ${report.updated_count} 条，重复跳过 ${report.skipped_existing_count} 条，非成员跳过 ${report.skipped_non_member_count} 条；${report.media_count} 条媒体，跳过空行 ${report.skipped_blank_lines} 行。`;
  } else {
    const errors = (report.errors || []).map((item) => `第 ${item.line} 行：${item.message}`);
    messageImportReport.textContent = `导入失败：${errors.join("；") || report.detail || "未知错误"}`;
  }
});
recordsRoot.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  formatDateInput(form.querySelector('[name="date"]'));
  const beforeId = form.dataset.addBefore;
  const url = beforeId ? `/admin/stages?before_id=${beforeId}` : `/admin/stages/${form.dataset.id}`;
  const method = beforeId ? "POST" : "PUT";
  const response = await fetch(url, { method, headers: {"Content-Type":"application/json"}, body: JSON.stringify(await payload(form)) });
  if (response.ok) await refresh(); else alert("保存失败，请检查输入内容。");
});
recordsRoot.addEventListener("click", async (event) => {
  const action = event.target.dataset.action;
  if (!action) return;
  if (action === "cancel-add") { event.target.closest("form").remove(); return; }
  const form = event.target.closest("form");
  const id = form.dataset.id;
  if (action === "add-before") { form.insertAdjacentHTML("beforebegin", newRecordForm(records.find((record) => String(record.id) === String(id)))); return; }
  if (action === "delete" && !confirm("确定删除这条舞台记录吗？")) return;
  if (action === "delete") await fetch(`/admin/stages/${id}`, { method: "DELETE" });
  if (action === "up" || action === "down") await fetch(`/admin/stages/${id}/move?direction=${action === "up" ? -1 : 1}`, { method: "POST" });
  await refresh();
});
document.addEventListener("input", (event) => { if (event.target.name === "date") formatDateInput(event.target); });
search.addEventListener("input", () => { query = search.value; render(); });
refresh();
