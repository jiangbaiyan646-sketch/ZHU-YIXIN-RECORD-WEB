(() => {
  const app = document.querySelector('#exam-app');
  if (!app) return;
  const slug = app.dataset.slug;
  const storageKey = `pig-exam:${slug}`;
  const escape = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
  const mediaHTML = (media) => {
    if (!media || !/^\/uploads\/[a-zA-Z0-9._-]+$/.test(media.url)) return '';
    const src = escape(media.url);
    const alt = escape(media.altText || '题目附件');
    if (media.kind === 'image') return `<img class="exam-media" src="${src}" alt="${alt}" loading="lazy">`;
    if (media.kind === 'audio') return `<audio class="exam-media" controls src="${src}">浏览器不支持音频播放。</audio>`;
    if (media.kind === 'video') return `<video class="exam-media" controls playsinline src="${src}">浏览器不支持视频播放。</video>`;
    return '';
  };
  const request = async (url, body) => {
    const response = await fetch(url, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || '请求失败，请重试。');
    return data;
  };
  let practice;
  let state;
  let tick;
  const save = () => { try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch { /* Browser storage may be unavailable. */ } };
  const clear = () => { state = null; try { sessionStorage.removeItem(storageKey); } catch { /* optional */ } };
  const showError = (message) => {
    const target = app.querySelector('.exam-error');
    if (target) target.textContent = message;
  };
  const duration = (seconds) => {
    const value = Math.max(0, Math.floor(seconds));
    return `${Math.floor(value / 3600) ? `${Math.floor(value / 3600)} 小时 ` : ''}${Math.floor(value % 3600 / 60)} 分 ${value % 60} 秒`;
  };
  const updateTimer = () => {
    const target = app.querySelector('[data-elapsed]');
    if (target && state?.startedAt) target.textContent = duration(Date.now() / 1000 - state.startedAt);
  };
  const resetTick = () => { if (tick) clearInterval(tick); tick = setInterval(updateTimer, 1000); updateTimer(); };
  const answerLabel = (question, answer) => {
    if (question.type === 'blank') return `「${escape(answer)}」`;
    const ids = Array.isArray(answer) ? answer : [answer];
    return ids.map((id) => escape(question.options.find((item) => item.id === id)?.text || '未知选项')).join('、') || '未作答';
  };
  const renderIntro = () => {
    const total = practice.questions.reduce((sum, question) => sum + question.points, 0);
    app.innerHTML = `<section class="archive-panel exam-card"><p class="eyebrow">${escape(practice.copy.eyebrowText)}</p><h1>${escape(practice.title)}</h1><p class="exam-muted">${escape(practice.description)}</p><div class="exam-stats"><div class="exam-stat"><strong>${practice.questions.length}</strong>道题目</div><div class="exam-stat"><strong>${total}</strong>总分</div><div class="exam-stat"><strong>不限时</strong>记录用时</div></div><div class="exam-feedback"><h3>${escape(practice.copy.tipTitle)}</h3><p>${escape(practice.copy.tipBody)}</p></div><div class="exam-actions"><button class="exam-button" id="exam-start">开始考试</button></div><p class="exam-error" role="alert"></p></section>`;
    app.querySelector('#exam-start').addEventListener('click', async (event) => {
      event.currentTarget.disabled = true;
      try {
        const started = await request(`/api/exam/${encodeURIComponent(slug)}/start`, {});
        state = { practiceId: practice.id, token: started.token, startedAt: started.startedAt, index: 0, answers: {}, grades: {}, result: null };
        save(); renderQuestion();
      } catch (error) { event.currentTarget.disabled = false; showError(error.message); }
    });
  };
  const renderQuestion = () => {
    const question = practice.questions[state.index];
    if (!question) { renderIntro(); return; }
    const grade = state.grades[question.id];
    const options = question.type === 'blank' ? `<input class="exam-input" name="answer" type="text" autocomplete="off" placeholder="输入答案（空格和标点须完全一致）" ${grade ? 'disabled' : ''}>` : `<div class="exam-options">${question.options.map((option) => `<label class="exam-option"><input type="${question.type === 'multiple' ? 'checkbox' : 'radio'}" name="answer" value="${escape(option.id)}" ${grade ? 'disabled' : ''}><span>${escape(option.text)}</span></label>`).join('')}</div>`;
    app.innerHTML = `<section class="archive-panel exam-card"><div class="exam-progress"><span>第 ${state.index + 1} / ${practice.questions.length} 题</span><span>已用 <span data-elapsed>0 分 0 秒</span></span></div><div class="exam-meter"><span style="width:${(state.index + 1) / practice.questions.length * 100}%"></span></div><p class="eyebrow">${question.type === 'single' ? '单选题' : question.type === 'multiple' ? '多选题' : '填空题'} · ${question.points} 分</p><h2 class="exam-prompt">${escape(question.prompt)}</h2>${mediaHTML(question.media)}<form id="exam-form">${options}${grade ? '' : '<button class="exam-button" type="submit">提交答案</button>'}</form><div id="exam-feedback"></div><p class="exam-error" role="alert"></p></section>`;
    if (grade) {
      const saved = state.answers[question.id];
      if (question.type === 'blank') app.querySelector('input[name="answer"]').value = saved;
      else app.querySelectorAll('input[name="answer"]').forEach((input) => { input.checked = Array.isArray(saved) ? saved.includes(input.value) : saved === input.value; });
      renderFeedback(question, grade);
    } else {
      app.querySelector('#exam-form').addEventListener('submit', async (event) => {
        event.preventDefault();
        const input = app.querySelectorAll('input[name="answer"]');
        const answer = question.type === 'blank' ? input[0].value : question.type === 'multiple' ? [...input].filter((item) => item.checked).map((item) => item.value) : [...input].find((item) => item.checked)?.value;
        if (answer === undefined || answer === '' || Array.isArray(answer) && !answer.length) { showError('请先作答。'); return; }
        const button = event.currentTarget.querySelector('button'); button.disabled = true;
        try {
          const feedback = await request(`/api/exam/${encodeURIComponent(slug)}/questions/${encodeURIComponent(question.id)}/grade`, { token: state.token, answer });
          state.answers[question.id] = answer; state.grades[question.id] = feedback; save(); renderQuestion();
        } catch (error) { button.disabled = false; showError(error.message); }
      });
    }
    resetTick();
  };
  const renderFeedback = (question, grade) => {
    const target = app.querySelector('#exam-feedback');
    target.innerHTML = `<div class="exam-feedback ${grade.isCorrect ? 'correct' : ''}"><h3>${escape(grade.isCorrect ? practice.copy.correctFeedbackText : practice.copy.incorrectFeedbackText)}</h3><p>本题 ${grade.earnedPoints} / ${grade.possiblePoints} 分</p>${grade.isCorrect ? '' : `<p><strong>你的答案：</strong>${answerLabel(question, state.answers[question.id])}</p><p><strong>正确答案：</strong>${answerLabel(question, grade.correctAnswer)}</p>${grade.explanation ? `<p><strong>题目解析：</strong>${escape(grade.explanation)}</p>` : ''}${mediaHTML(grade.explanationMedia)}`}<div class="exam-actions"><button class="exam-button" id="exam-next">${state.index === practice.questions.length - 1 ? '查看成绩' : '下一题'}</button></div></div>`;
    target.querySelector('#exam-next').addEventListener('click', async (event) => {
      if (state.index < practice.questions.length - 1) { state.index += 1; save(); renderQuestion(); return; }
      event.currentTarget.disabled = true;
      try {
        state.result = await request(`/api/exam/${encodeURIComponent(slug)}/complete`, { token: state.token, answers: state.answers });
        save(); renderResult();
      } catch (error) { event.currentTarget.disabled = false; showError(error.message); }
    });
  };
  const renderResult = () => {
    if (tick) clearInterval(tick);
    const result = state.result;
    const mistakes = practice.questions.filter((question) => !state.grades[question.id]?.isCorrect);
    app.innerHTML = `<section class="archive-panel exam-card"><p class="eyebrow">答题完成 · 匿名编号 ${escape(result.publicCode)}</p><h1>考试成绩</h1><div class="exam-stats"><div class="exam-stat"><strong>${result.score} / ${result.maxScore}</strong>总分</div><div class="exam-stat"><strong>${result.correctCount} / ${result.questionCount}</strong>答对题数</div><div class="exam-stat"><strong>${duration(result.durationSeconds)}</strong>答题用时</div></div><p class="exam-muted">开始：${escape(new Date(result.startedAt).toLocaleString('zh-CN'))}　完成：${escape(new Date(result.completedAt).toLocaleString('zh-CN'))}</p><div class="exam-review"><h2>查看错题</h2>${mistakes.length ? mistakes.map((question) => { const grade = state.grades[question.id]; return `<details><summary>第 ${question.position} 题 · ${escape(question.prompt)} · ${grade.earnedPoints}/${grade.possiblePoints} 分</summary><p><strong>你的答案：</strong>${answerLabel(question, state.answers[question.id])}</p><p><strong>正确答案：</strong>${answerLabel(question, grade.correctAnswer)}</p>${question.options.length ? `<ul>${question.options.map((option) => `<li>${escape(option.text)}${Array.isArray(grade.correctAnswer) && grade.correctAnswer.includes(option.id) ? ' ✓ 正确答案' : ''}</li>`).join('')}</ul>` : ''}${grade.explanation ? `<p><strong>解析：</strong>${escape(grade.explanation)}</p>` : ''}${mediaHTML(grade.explanationMedia)}</details>`; }).join('') : '<p>全部答对啦！</p>'}</div><div class="exam-actions"><button class="exam-button" id="exam-restart">重新作答</button><a class="exam-link" href="/exam">返回考试列表</a></div></section>`;
    app.querySelector('#exam-restart').addEventListener('click', () => { clear(); renderIntro(); });
  };
  (async () => {
    try {
      practice = await request(`/api/exam/${encodeURIComponent(slug)}`);
      try { state = JSON.parse(sessionStorage.getItem(storageKey) || 'null'); } catch { state = null; }
      if (state?.practiceId !== practice.id || !state?.token || !state?.answers || !state?.grades) clear();
      if (state?.result) renderResult(); else if (state) renderQuestion(); else renderIntro();
    } catch (error) { app.innerHTML = `<section class="archive-panel exam-card"><p class="exam-error">${escape(error.message)}</p></section>`; }
  })();
})();
