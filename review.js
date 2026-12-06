const login = document.querySelector('#review-login');
const tokenInput = document.querySelector('#review-token');
const inbox = document.querySelector('#review-inbox');
const list = document.querySelector('#review-list');
const detail = document.querySelector('#review-detail');
const pageTitle = document.querySelector('#review-page-title');
const preview = document.querySelector('#review-preview');
const editor = document.querySelector('#review-editor');
const back = document.querySelector('#review-back');
const message = document.querySelector('#review-message');
const form = document.querySelector('#review-form');
const retry = document.querySelector('#review-retry');
const sections = document.querySelector('#review-sections');
const sectionNames = {
  card_summary: '카드 요약',
  situation: '발생한 상황',
  change: '바꾼 것 또는 시도한 것',
  verified: '어디까지 확인했나',
  remaining: '남은 문제',
};
const stateLabels = { collecting: '수집 중', pending: '검토 대기', failed: '수집 또는 초안 생성 실패' };
let token;
let selected;
let activeRecord;

async function request(id = '', body) {
  const path = id ? `/api/review?id=${encodeURIComponent(id)}` : '/api/review';
  const response = await fetch(path, {
    method: body ? 'POST' : 'GET',
    headers: { Authorization: `Bearer ${token}`, ...(body && { 'Content-Type': 'application/json' }) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function showList(records) {
  list.replaceChildren();
  for (const item of records) {
    const row = document.createElement('li');
    const button = document.createElement('button');
    const meta = document.createElement('small');
    button.type = 'button';
    button.className = 'button-muted';
    button.textContent = item.title || item.url.split('/').slice(-2).join(' #');
    button.addEventListener('click', () => openDraft(item));
    meta.textContent = [item.repo, item.day, stateLabels[item.state], item.error].filter(Boolean).join(' · ');
    row.append(button, meta);
    list.append(row);
  }
  if (!records.length) {
    const row = document.createElement('li');
    row.textContent = '검토할 사례가 아직 없어요.';
    list.append(row);
  }
}

function renderSources(sources) {
  const container = document.querySelector('#review-sources');
  container.replaceChildren();
  for (const source of sources) {
    const row = document.createElement('li');
    const link = document.createElement('a');
    const excerpt = document.createElement('p');
    link.className = 'source-link';
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = `${source.id} ${source.label} ↗`;
    excerpt.textContent = source.excerpt;
    row.append(link, excerpt);
    container.append(row);
  }
  document.querySelector('#review-evidence').hidden = !sources.length;
}

function renderDraft(item, sources) {
  sections.replaceChildren();
  editor.open = false;
  editor.hidden = !item.draft || item.state !== 'pending';
  if (editor.hidden) return;
  form.elements.title.value = item.draft.title;
  form.elements.status.value = '';
  for (const [key, name] of Object.entries(sectionNames)) {
    const field = document.createElement('fieldset');
    const legend = document.createElement('legend');
    const textarea = document.createElement('textarea');
    const choices = document.createElement('details');
    const summary = document.createElement('summary');
    const entry = item.draft[key];
    field.className = 'story-section';
    legend.textContent = name;
    textarea.name = key;
    textarea.setAttribute('aria-label', name);
    textarea.required = true;
    textarea.maxLength = key === 'card_summary' ? 100 : 1200;
    textarea.rows = key === 'card_summary' ? 2 : 3;
    textarea.value = entry.text;
    summary.textContent = '이 항목의 출처';
    choices.append(summary);
    for (const source of sources) {
      const label = document.createElement('label');
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.value = source.id;
      input.name = `ref-${key}`;
      input.checked = entry.refs.includes(source.id);
      label.append(input, ` ${source.id} ${source.label}`);
      choices.append(label);
    }
    field.append(legend, textarea, choices);
    sections.append(field);
  }
}

function readDraftFields() {
  const values = new FormData(form);
  const content = Object.fromEntries(Object.keys(sectionNames).map(key => [
    key, { text: values.get(key).trim(), refs: values.getAll(`ref-${key}`) },
  ]));
  return { title: values.get('title').trim(), status: values.get('status'), sections: content };
}

function renderPreview() {
  if (!activeRecord?.draft || editor.hidden) {
    preview.replaceChildren();
    return;
  }
  const { title, status, sections: content } = readDraftFields();
  const sources = new Map(activeRecord.evidence.sources.map(source => [source.id, source]));
  const sourcesBySection = Object.fromEntries(Object.entries(content).map(([key, entry]) => [
    key, entry.refs.map(ref => {
      const source = sources.get(ref);
      return [source.label, source.url];
    }),
  ]));
  preview.innerHTML = caseDetailContent({
    title, status, project: activeRecord.repo, sourcesBySection,
    situation: content.situation.text, fix: content.change.text,
    verification: content.verified.text, limit: content.remaining.text,
    contextSources: [['원본 GitHub 기록', activeRecord.url]],
  });
}

function showDetail(visible) {
  detail.hidden = !visible;
  inbox.hidden = visible;
  pageTitle.hidden = visible;
  detail.closest('main').classList.toggle('write-page', !visible);
}

async function openDraft(item) {
  selected = item.id;
  message.textContent = '초안을 불러오고 있어요.';
  try {
    const record = await request(item.id);
    if (selected !== item.id) return;
    const sources = record.evidence?.sources || [];
    message.textContent = [item.error, ...(record.evidence?.warnings || [])].filter(Boolean).join(' · ');
    document.querySelector('#review-original').href = record.url;
    renderSources(sources);
    document.querySelector('#review-evidence').open = false;
    renderDraft(record, sources);
    activeRecord = record;
    renderPreview();
    document.querySelector('#review-failed').hidden = !editor.hidden;
    retry.parentElement.hidden = record.state !== 'failed' || !sources.length;
    showDetail(true);
    (preview.querySelector('h1') || back).focus({ preventScroll: true });
    window.scrollTo(0, 0);
  } catch (error) {
    if (selected === item.id) message.textContent = error.message;
  }
}

login.addEventListener('submit', async event => {
  event.preventDefault();
  token = tokenInput.value.trim();
  message.textContent = '검토 목록을 불러오고 있어요.';
  try {
    showList(await request());
    tokenInput.value = '';
    login.hidden = true;
    showDetail(false);
    message.textContent = '';
  } catch (error) {
    token = '';
    message.textContent = error.message;
  }
});

async function decide(body) {
  const controls = [...form.querySelectorAll('button'), retry];
  controls.forEach(button => { button.disabled = true; });
  const id = selected;
  try {
    const result = await request(id, body);
    if (selected === id) showDetail(false);
    showList(await request());
    const label = {
      published: '사례를 공개했어요.', rejected: '검토 대기열에서 제외했어요.',
      pending: '출처가 붙은 초안을 만들었어요.', failed: '초안 생성에 실패했어요. 목록에서 실패 이유를 확인해 주세요.',
    };
    message.textContent = label[result.state];
  } catch (error) {
    message.textContent = error.message;
  } finally {
    controls.forEach(button => { button.disabled = false; });
  }
}

back.addEventListener('click', () => {
  selected = null;
  activeRecord = null;
  message.textContent = '';
  showDetail(false);
  list.querySelector('button')?.focus();
});

form.addEventListener('input', renderPreview);
form.addEventListener('submit', event => {
  event.preventDefault();
  decide({ decision: 'publish', ...readDraftFields() });
});

document.querySelector('#review-reject').addEventListener('click', () => decide({ decision: 'reject' }));

retry.addEventListener('click', () => decide({ decision: 'retry' }));
