const form = document.querySelector("#avatar-rule-form");
const list = document.querySelector("#avatar-rule-list");
const report = document.querySelector("#avatar-rule-report");
const cancel = document.querySelector("#avatar-rule-cancel");

function displayTime(value) { return value ? value.replace("T", " ") : "持续生效"; }
function formTime(value) { return value || ""; }
function resetForm() { form.reset(); form.rule_id.value = ""; form.image.required = true; cancel.hidden = true; }
function escapeHtml(value) { return String(value ?? "").replace(/[&<>'"]/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[char])); }

async function loadRules() {
  const response = await fetch("/admin/message-avatars/rules");
  const payload = await response.json();
  list.innerHTML = payload.items.map(item => `<article class="message-avatar-rule"><img src="${escapeHtml(item.image_url)}" alt="头像预览"><div><strong>${escapeHtml(displayTime(item.start_at))} — ${escapeHtml(displayTime(item.end_at))}</strong><small>${escapeHtml(item.original_filename)}</small></div><button type="button" data-edit="${item.id}">编辑</button><button type="button" data-delete="${item.id}">删除</button></article>`).join("") || "<p>还没有头像规则。</p>";
  window.avatarRules = payload.items;
}

form.addEventListener("submit", async event => {
  event.preventDefault(); report.textContent = "";
  const id = form.rule_id.value; const data = new FormData(form);
  if (id && !data.get("image")?.name) data.delete("image");
  const response = await fetch(id ? `/admin/message-avatars/rules/${id}` : "/admin/message-avatars/rules", {method: id ? "PUT" : "POST", body: data});
  const payload = await response.json();
  if (!response.ok) { report.textContent = payload.detail || "保存失败"; return; }
  resetForm(); await loadRules(); report.textContent = "已保存。";
});

list.addEventListener("click", async event => {
  const id = event.target.dataset.edit || event.target.dataset.delete; if (!id) return;
  const item = (window.avatarRules || []).find(rule => String(rule.id) === id);
  if (event.target.dataset.edit) { form.rule_id.value = item.id; form.start_at.value = formTime(item.start_at); form.end_at.value = formTime(item.end_at); form.image.required = false; cancel.hidden = false; form.scrollIntoView({behavior:"smooth"}); return; }
  if (!confirm("确定删除这条头像规则吗？")) return;
  const response = await fetch(`/admin/message-avatars/rules/${id}`, {method:"DELETE"});
  if (!response.ok) { report.textContent = "删除失败"; return; }
  resetForm(); await loadRules(); report.textContent = "已删除。";
});
cancel.addEventListener("click", resetForm);
loadRules().catch(() => { report.textContent = "头像规则暂时无法加载。"; });
