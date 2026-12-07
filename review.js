const login = document.querySelector('#review-login');
const tokenInput = document.querySelector('#review-token');
const inbox = document.querySelector('#review-inbox');
const list = document.querySelector('#review-list');
const search = document.querySelector('#review-search');
const detail = document.querySelector('#review-detail');
const pageTitle = document.querySelector('#review-page-title');
const preview = document.querySelector('#review-preview');
const message = document.querySelector('#review-message');
const remove = document.querySelector('#review-delete');
const back = document.querySelector('#review-back');
const externalInbox = document.querySelector('#external-inbox');
const externalList = document.querySelector('#external-list');
const externalForm = document.querySelector('#external-form');
const externalMetrics = document.querySelector('#external-metrics');
const addMetric = document.querySelector('#metric-add');
const rejectExternal = document.querySelector('#external-reject');
const closeExternal = document.querySelector('#external-close');
const externalTitle = document.querySelector('#external-title');
const externalSource = document.querySelector('#external-source');
const newProject = document.querySelector('#project-new');
const collectThreads = document.querySelector('#threads-collect');
const collectRecaps = document.querySelector('#recaps-collect');
const externalEditor = document.querySelector('#external-editor');
const publishExternal = externalForm.querySelector('[type=submit]');
const recapEvidence = document.querySelector('#recap-evidence');
const openExisting = document.querySelector('#recap-open-existing');
const candidateTimeline = document.querySelector('#candidate-timeline');
const candidateSteps = document.querySelector('#candidate-steps');
const addStep = document.querySelector('#step-add');
const appendSource = document.querySelector('#append-source');
const appendStep = document.querySelector('#append-step');
const stepTemplate = document.querySelector('#timeline-step');
const maxSteps = 8;
let token;
let cases = [];
let selected;
let pending = [];
let candidate;
let pendingAvailable = true;

async function request(body, action = '') {
  const response = await fetch(action ? `/api/review?action=${action}` : '/api/review', {
    method: body ? 'POST' : 'GET',
    headers: { Authorization: `Bearer ${token}`, ...(body && { 'Content-Type': 'application/json' }) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function renderList() {
  list.replaceChildren();
  const phrase = search.value.trim().toLowerCase();
  for (const item of cases) {
    const label = caseSourceLabel(item);
    const metaText = [label, item.project || item.tool].filter(Boolean).join(' · ');
    if (!`${item.title} ${metaText}`.toLowerCase().includes(phrase)) continue;
    const row = document.createElement('li');
    const button = document.createElement('button');
    const meta = document.createElement('small');
    button.type = 'button';
    button.className = 'button-muted';
    button.textContent = item.title;
    button.addEventListener('click', () => openCase(item));
    meta.textContent = metaText;
    row.append(button, meta);
    list.append(row);
  }
  if (!list.children.length) {
    const row = document.createElement('li');
    row.textContent = phrase ? '검색에 맞는 사례가 없어요.' : '게시된 사례가 없어요.';
    list.append(row);
  }
}

function showDetail(visible) {
  detail.hidden = !visible;
  inbox.hidden = visible;
  externalInbox.hidden = visible;
  pageTitle.hidden = visible;
  detail.closest('main').classList.toggle('write-page', !visible);
}

function openCase(item) {
  selected = item;
  message.textContent = '';
  preview.innerHTML = caseDetailContent(item);
  const canAppend = item.area === 'launch' && item.metrics && !item.archived;
  appendSource.hidden = !canAppend;
  appendSource.reset();
  appendStep.replaceChildren();
  if (canAppend) appendStep.append(stepField(null));
  showDetail(true);
  preview.querySelector('h1').focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

login.addEventListener('submit', async event => {
  event.preventDefault();
  token = tokenInput.value.trim();
  message.textContent = '관리 목록을 불러오고 있어요.';
  try {
    cases = await request();
    await refreshPending();
    renderList();
    tokenInput.value = '';
    login.hidden = true;
    showDetail(false);
    message.textContent = '';
  } catch (error) {
    token = '';
    message.textContent = error.message;
  }
});

async function refreshPending() {
  try {
    pending = await request(null, 'pending');
    pendingAvailable = true;
  } catch {
    pendingAvailable = false;
  }
  renderPending();
}

function renderPending() {
  externalList.replaceChildren();
  for (const item of pending) {
    const row = document.createElement('li');
    const button = document.createElement('button');
    const meta = document.createElement('small');
    button.type = 'button';
    button.className = 'button-muted';
    button.textContent = item.title;
    button.addEventListener('click', () => editCandidate(item));
    meta.textContent = item.recap
      ? `출시 수기 · 원문 ${item.recap.posts.length}개${item.recap.existingCase ? ' · 기존 프로젝트' : ''}`
      : `${item.source[0]} · ${item.foundOn}`;
    row.append(button, meta);
    externalList.append(row);
  }
  if (!pending.length) {
    const row = document.createElement('li');
    row.textContent = pendingAvailable ? '대기 중인 후보가 없어요.' : '검토 목록을 불러오지 못했어요. 새로고침해 주세요.';
    externalList.append(row);
  }
}

function categoryOptions() {
  const fields = externalForm.elements;
  fields.category.replaceChildren(new Option('선택해 주세요', ''),
    ...Object.entries(areaCategories[fields.area.value]).map(([key, label]) => new Option(label, key)));
  candidateTimeline.disabled = candidateTimeline.hidden = fields.area.value !== 'launch';
}

function updateMetricControls() {
  addMetric.disabled = externalMetrics.children.length >= 5;
  [...externalMetrics.children].forEach((row, index) => {
    row.querySelector('legend').textContent = `지표 ${index + 1}`;
    row.querySelector('button').hidden = externalMetrics.children.length === 1;
  });
}

function metricField() {
  if (externalMetrics.children.length >= 5) return;
  const row = document.createElement('fieldset');
  row.className = 'review-metric';
  row.innerHTML = `<legend></legend>
    <label>지표 종류 <select data-metric="kind" required></select></label>
    <label>지표명 <input data-metric="label" maxlength="60" required></label>
    <label>결과 상태 <select data-metric="state" required></select></label>
    <label>원문에서 확인한 값 <input data-metric="value" maxlength="160" placeholder="예. 100명"></label>
    <button type="button" class="button-muted">이 지표 삭제</button>`;
  const kind = row.querySelector('[data-metric=kind]');
  kind.replaceChildren(new Option('선택해 주세요', ''),
    ...Object.entries(metricKinds).map(([key, label]) => new Option(label, key)));
  const state = row.querySelector('[data-metric=state]');
  state.replaceChildren(...Object.entries(metricStates).map(([key, label]) => new Option(label, key)));
  const value = row.querySelector('[data-metric=value]');
  const sync = () => {
    value.disabled = state.value !== 'reported';
    value.required = !value.disabled;
    value.closest('label').hidden = value.disabled;
    if (value.disabled) value.value = '';
  };
  state.addEventListener('change', sync);
  row.querySelector('button').addEventListener('click', () => {
    row.remove();
    updateMetricControls();
    addMetric.focus();
  });
  sync();
  externalMetrics.append(row);
  updateMetricControls();
  return kind;
}

function stepField(onRemove) {
  const row = stepTemplate.content.firstElementChild.cloneNode(true);
  row.querySelector('select').replaceChildren(new Option('선택해 주세요', ''),
    ...Object.entries(launchStages).map(([key, label]) => new Option(label, key)));
  const removeStep = row.querySelector('[data-remove-step]');
  removeStep.hidden = !onRemove;
  if (onRemove) {
    removeStep.addEventListener('click', () => {
      row.remove();
      onRemove();
    });
  }
  return row;
}

function addCandidateStep() {
  if (candidateSteps.children.length >= maxSteps) return;
  const row = stepField(() => {
    addStep.disabled = false;
    addStep.focus();
  });
  candidateSteps.append(row);
  addStep.disabled = candidateSteps.children.length >= maxSteps;
  return row;
}

function stepData(row) {
  return Object.fromEntries([...row.querySelectorAll('[data-step]')].map(
    field => [field.dataset.step, field.value.trim()],
  ));
}

function editCandidate(item = null) {
  externalForm.reset();
  const fields = externalForm.elements;
  const recap = item?.recap;
  const fromThreads = item?.source[0] === 'Threads 공식 검색';
  const existingCase = cases.find(record => record.id === recap?.existingCase);
  externalEditor.hidden = externalEditor.disabled = Boolean(recap?.existingCase);
  publishExternal.hidden = externalEditor.hidden;
  openExisting.hidden = !existingCase;
  recapEvidence.hidden = !recap;
  recapEvidence.innerHTML = recap
    ? `<section><h4>개발자 수기</h4>${sectionSources(recap.articles)}</section>
       <section><h4>수기에 연결된 Threads 글</h4>${sectionSources(recap.posts)}</section>
       <p>${text(recap.note)}</p>
       ${recap.existingCase ? '<p>기존 프로젝트에 빠진 원문이 있는지 확인해 주세요.</p>' : '<p>게시일과 실제 홍보 행동은 원문에서 확인해 주세요.</p>'}`
    : '';
  fields.area.value = item && !fromThreads && !recap ? 'ai' : 'launch';
  fields.area.disabled = !item || Boolean(recap);
  externalMetrics.replaceChildren();
  candidateSteps.replaceChildren();
  addStep.disabled = false;
  categoryOptions();
  const kind = metricField();
  candidate = item ?? { id: null };
  rejectExternal.hidden = !item;
  externalTitle.textContent = item?.title ?? '원문 링크로 새 프로젝트 작성';
  externalSource.hidden = Boolean(recap) || !item;
  externalSource.innerHTML = item && !recap ? sourceLink(item.source) : '';
  fields.title.value = fromThreads ? '' : [...(item?.title ?? '')].slice(0, 100).join('');
  if (recap && !recap.existingCase) {
    fields.project.value = item.title;
    for (const [label, url] of recap.posts) {
      const row = addCandidateStep();
      row.querySelector('[data-step=stage]').value = 'promotion';
      row.querySelector('[data-step=title]').value = label;
      row.querySelector('[data-step=url]').value = url;
    }
  }
  if (!item) {
    addCandidateStep();
    fields.result.value = fields.period.value = fields.denominator.value = '미공개';
    fields.scope.value = '각 단계의 원문에서 확인한 행동을 기록했습니다.';
    const metric = externalMetrics.firstElementChild;
    kind.value = 'usage';
    metric.querySelector('[data-metric=label]').value = '게시 이후 실제 사용';
    const state = metric.querySelector('[data-metric=state]');
    state.value = 'undisclosed';
    state.dispatchEvent(new Event('change'));
  }
  externalForm.hidden = false;
  externalTitle.focus();
}

function closeCandidate() {
  const hadRSS = Boolean(candidate?.id);
  candidate = null;
  externalForm.hidden = true;
  ((hadRSS && externalList.querySelector('button')) || newProject).focus();
}

async function resolveCandidate(action, payload) {
  const editing = candidate;
  if (!editing) return;
  const id = editing.id;
  const submit = externalForm.querySelector('[type=submit]');
  submit.disabled = rejectExternal.disabled = closeExternal.disabled = true;
  try {
    await request({ ...payload, id, action });
    pending = pending.filter(item => item.id !== id);
    renderPending();
    if (candidate === editing) closeCandidate();
    message.textContent = action === 'reject' ? '후보를 제외했어요.' : '검토한 사례를 공개했어요.';
    if (action !== 'reject') {
      try {
        [cases] = await Promise.all([request(), refreshPending()]);
        renderList();
      } catch {
        message.textContent = '사례를 공개했어요. 게시 목록은 새로고침해서 확인해 주세요.';
      }
    }
  } catch (error) {
    message.textContent = error.message;
  } finally {
    submit.disabled = rejectExternal.disabled = closeExternal.disabled = false;
  }
}

externalForm.elements.area.addEventListener('change', categoryOptions);
newProject.addEventListener('click', () => editCandidate());
collectThreads.addEventListener('click', async () => {
  collectThreads.disabled = true;
  message.textContent = 'Threads에서 공개 사례 후보를 찾고 있어요.';
  try {
    const result = await request({ action: 'collect-threads' });
    const status = {
      not_configured: 'Threads 운영 토큰이 아직 설정되지 않았어요.',
      already_run: '오늘은 이미 Threads 후보를 가져왔어요.',
      auth_required: 'Threads 운영 토큰의 만료 여부와 Meta 검색 권한을 확인해 주세요.',
      rate_limited: 'Meta의 검색 한도에 도달했어요. 시간이 지난 뒤 다시 시도해 주세요.',
      unavailable: 'Threads 검색에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.',
      ok: result.queued ? `새 Threads 후보 ${result.queued}건을 가져왔어요.` : '검토 대기에 추가할 새 Threads 후보가 없어요.',
      partial: `일부 검색에서 새 Threads 후보 ${result.queued}건을 가져왔어요.`,
    };
    if (['ok', 'partial', 'already_run'].includes(result.status)) await refreshPending();
    message.textContent = status[result.status];
  } catch (error) {
    message.textContent = error.message;
  } finally {
    collectThreads.disabled = false;
  }
});
collectRecaps.addEventListener('click', async () => {
  collectRecaps.disabled = true;
  message.textContent = '출시 수기에서 Threads 원문을 찾고 있어요.';
  try {
    const result = await request({ action: 'collect-launch-recaps' });
    const statuses = {
      already_run: '오늘은 이미 출시 수기를 확인했어요.',
      ok: result.queued ? `출시 수기 ${result.queued}개 프로젝트를 검토 대기에 추가했어요.` : '기존 후보를 확인했어요.',
      partial: `일부 수기에 연결하지 못했어요. 새 프로젝트 ${result.queued}건을 추가했어요.`,
      unavailable: '출시 수기에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.',
    };
    await refreshPending();
    message.textContent = statuses[result.status];
  } catch (error) {
    message.textContent = error.message;
  } finally {
    collectRecaps.disabled = false;
  }
});
openExisting.addEventListener('click', () => {
  const item = cases.find(record => record.id === candidate?.recap?.existingCase);
  if (item) {
    closeCandidate();
    openCase(item);
  }
});
addStep.addEventListener('click', () => addCandidateStep()?.querySelector('select').focus());
addMetric.addEventListener('click', () => metricField()?.focus());
closeExternal.addEventListener('click', closeCandidate);
rejectExternal.addEventListener('click', () => {
  if (candidate && window.confirm('이 후보를 제외할까요? 다시 수집해도 대기 목록에 나타나지 않아요.')) {
    resolveCandidate('reject', {});
  }
});
externalForm.addEventListener('submit', event => {
  event.preventDefault();
  if (externalEditor.disabled) return;
  const fields = Object.fromEntries(new FormData(externalForm));
  fields.area = externalForm.elements.area.value;
  // "action" is a story field; the separate API verb must not replace it.
  const metrics = [...externalMetrics.children].map(row => Object.fromEntries(
    [...row.querySelectorAll('[data-metric]:not(:disabled)')].map(field => [field.dataset.metric, field.value.trim()]),
  ));
  const timeline = candidateTimeline.disabled ? [] : [...candidateSteps.children].map(stepData);
  const story = { ...fields, sourceChecked: externalForm.elements.sourceChecked.checked, metrics, timeline };
  resolveCandidate(candidate?.id ? 'publish' : 'create-project', { story });
});

appendSource.addEventListener('submit', async event => {
  event.preventDefault();
  const item = selected;
  if (!item) return;
  const submit = appendSource.querySelector('[type=submit]');
  submit.disabled = true;
  try {
    await request({
      id: item.id, action: 'add-source', step: stepData(appendStep.firstElementChild),
      sourceChecked: appendSource.elements.sourceChecked.checked,
    });
    try {
      [cases] = await Promise.all([request(), refreshPending()]);
      renderList();
      const updated = cases.find(record => record.id === item.id);
      if (selected?.id === item.id && updated) openCase(updated);
      message.textContent = '프로젝트 과정에 원문을 추가했어요.';
    } catch {
      appendSource.reset();
      message.textContent = '원문을 추가했어요. 새로고침하면 과정에서 확인할 수 있어요.';
    }
  } catch (error) {
    message.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});

search.addEventListener('input', renderList);

back.addEventListener('click', () => {
  selected = null;
  message.textContent = '';
  showDetail(false);
  list.querySelector('button')?.focus();
});

remove.addEventListener('click', async () => {
  const item = selected;
  if (!item || !window.confirm(`‘${item.title}’ 글을 삭제할까요?`)) return;
  remove.disabled = true;
  try {
    await request({ id: item.id });
    cases = cases.filter(record => record.id !== item.id);
    renderList();
    if (selected === item) {
      selected = null;
      showDetail(false);
      search.focus();
    }
    message.textContent = '사이트에서 글을 삭제했어요.';
  } catch (error) {
    message.textContent = error.message;
  } finally {
    remove.disabled = false;
  }
});
