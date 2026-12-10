(() => {
  const $ = (selector) => document.querySelector(selector);
  const show = (selector, message) => { const node = $(selector); if (node) node.textContent = message; };
  const request = async (url, options = {}) => {
    const response = await fetch(url, options);
    let result;
    try { result = await response.json(); } catch { result = {}; }
    if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : `保存失败（${response.status}）`);
    return result;
  };
  const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const formObject = (form) => Object.fromEntries(new FormData(form).entries());

  const createForm = $('#create-exam');
  if (createForm) createForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    show('#create-status', '正在创建…');
    try {
      const result = await request('/admin/exams', json('POST', formObject(createForm)));
      location.href = `/admin/exams/${result.id}`;
    } catch (error) { show('#create-status', error.message); }
  });

  const root = $('[data-practice-id]');
  if (!root) return;
  const base = `/admin/exams/${root.dataset.practiceId}`;
  let practice = JSON.parse($('#practice-data').textContent);
  let editingId = null;

  $('#practice-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    show('#practice-status', '正在保存…');
    try {
      practice = await request(base, json('PATCH', formObject(event.currentTarget)));
      show('#practice-status', '问卷设置已保存。');
      document.title = `${practice.title} · 问卷管理`;
    } catch (error) { show('#practice-status', error.message); }
  });

  const optionRows = $('#option-rows');
  function addOption(text = '', correct = false) {
    const row = document.createElement('div');
    row.className = 'option-row';
    const check = document.createElement('input');
    check.type = $('#question-type').value === 'single' ? 'radio' : 'checkbox';
    check.name = 'correctOption';
    check.checked = correct;
    check.setAttribute('aria-label', '正确答案');
    const field = document.createElement('input');
    field.type = 'text'; field.placeholder = '选项内容'; field.value = text; field.required = true;
    const remove = document.createElement('button');
    remove.type = 'button'; remove.className = 'danger'; remove.textContent = '删除';
    remove.addEventListener('click', () => row.remove());
    row.append(check, field, remove);
    optionRows.append(row);
  }
  function syncType() {
    const blank = $('#question-type').value === 'blank';
    $('#options-area').hidden = blank;
    $('#blank-area').hidden = !blank;
    for (const check of optionRows.querySelectorAll('input[name=correctOption]')) {
      check.type = $('#question-type').value === 'single' ? 'radio' : 'checkbox';
    }
  }
  $('#question-type').addEventListener('change', syncType);
  $('#add-option').addEventListener('click', () => addOption());
  $('#new-question').addEventListener('click', () => openQuestion());
  $('#cancel-editor').addEventListener('click', () => { $('#question-editor').hidden = true; });

  function renderQuestions() {
    const list = $('#questions-list'); list.replaceChildren();
    practice.questions.forEach((question) => {
      const row = document.createElement('div'); row.className = 'question-row';
      const title = document.createElement('span'); title.textContent = `${question.position}. ${question.prompt}`;
      const edit = document.createElement('button'); edit.type = 'button'; edit.className = 'secondary'; edit.textContent = '编辑';
      edit.addEventListener('click', () => openQuestion(question));
      const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'danger'; remove.textContent = '删除';
      remove.addEventListener('click', async () => {
        if (!confirm(`确定删除第 ${question.position} 题吗？`)) return;
        try { await request(`${base}/questions/${question.id}`, { method: 'DELETE' }); await refresh(); }
        catch (error) { alert(error.message); }
      });
      row.append(title, edit, remove); list.append(row);
    });
  }
  async function refresh() { practice = await request(`${base}/data`); renderQuestions(); }

  function openQuestion(question = null) {
    editingId = question?.id || null;
    const form = $('#question-form'); form.reset(); optionRows.replaceChildren();
    $('#question-heading').textContent = question ? `编辑第 ${question.position} 题` : '新增题目';
    form.elements.type.value = question?.type || 'single';
    form.elements.prompt.value = question?.prompt || '';
    form.elements.points.value = question?.points || 10;
    form.elements.explanation.value = question?.explanation || '';
    form.elements.blankAnswer.value = question?.blankAnswer || '';
    for (const option of question?.options || []) addOption(option.text, option.isCorrect);
    if (!question) { addOption(); addOption(); }
    syncType();
    $('#question-editor').hidden = false;
    $('#media-editor').hidden = !editingId;
    show('#question-status', ''); show('#media-status', '');
    renderMedia(question);
    $('#question-editor').scrollIntoView({ behavior: 'smooth' });
  }

  $('#question-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = { type: form.elements.type.value, prompt: form.elements.prompt.value, points: Number(form.elements.points.value), explanation: form.elements.explanation.value };
    if (data.type === 'blank') data.blankAnswer = form.elements.blankAnswer.value;
    else data.options = [...optionRows.children].map((row) => ({ text: row.querySelector('input[type=text]').value, isCorrect: row.querySelector('input[name=correctOption]').checked }));
    show('#question-status', '正在保存…');
    try {
      const question = await request(editingId ? `${base}/questions/${editingId}` : `${base}/questions`, json(editingId ? 'PATCH' : 'POST', data));
      editingId = question.id;
      await refresh();
      $('#media-editor').hidden = false;
      show('#question-status', '题目已保存。可继续上传图片、音频或视频。');
      renderMedia(question);
    } catch (error) { show('#question-status', error.message); }
  });

  function renderMedia(question) {
    const box = $('#media-current'); box.replaceChildren();
    if (!question) return;
    for (const [placement, label, media] of [['prompt', '题干', question.media], ['explanation', '解析', question.explanationMedia]]) {
      if (!media) continue;
      const row = document.createElement('div'); row.className = 'media-line';
      const name = document.createElement('span'); name.textContent = `${label}：${media.kind} `;
      const link = document.createElement('a'); link.href = media.url; link.target = '_blank'; link.rel = 'noopener'; link.textContent = '查看文件';
      const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'danger'; remove.textContent = '移除';
      remove.addEventListener('click', async () => {
        if (!confirm(`确定移除${label}媒体吗？`)) return;
        try { await request(`${base}/questions/${editingId}/media?placement=${placement}`, { method: 'DELETE' }); await refresh(); renderMedia(practice.questions.find((q) => q.id === editingId)); }
        catch (error) { show('#media-status', error.message); }
      });
      row.append(name, link, remove); box.append(row);
    }
  }
  $('#media-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = new FormData(form);
    const file = payload.get('file');
    if (payload.get('placement') === 'explanation' && !file.type.startsWith('image/')) { show('#media-status', '解析只能上传图片。'); return; }
    show('#media-status', '正在上传…');
    try {
      await request(`${base}/questions/${editingId}/media`, { method: 'POST', body: payload });
      await refresh(); renderMedia(practice.questions.find((q) => q.id === editingId));
      form.reset(); show('#media-status', '媒体已保存。');
    } catch (error) { show('#media-status', error.message); }
  });
  renderQuestions();
})();
