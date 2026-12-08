const params = new URLSearchParams(location.search);
const isPromotion = params.get('area') === 'launch';
const analyticsArea = isPromotion ? 'launch' : 'ai';
analyticsPageView(analyticsArea, 'write');
const headingText = isPromotion ? '내 홍보 사례 올리기' : '내 사례 쓰기';
const form = document.querySelector(isPromotion ? '#promotion-form' : '#case-form');
const preview = document.querySelector('#case-preview');
const pageHeading = document.querySelector('#write-heading');
const writeIntro = document.querySelector('#write-intro');
const feedback = document.querySelector('#write-feedback');
const publish = document.querySelector('#publish-case');
const edit = document.querySelector('#edit-case');
const extra = document.querySelector('#write-extra');
const cardSummary = document.querySelector('#preview-card-summary');
const fields = isPromotion ? ['project', 'title', 'serviceUrl', 'promotionUrl', 'action', 'result']
  : ['title', 'tool', 'situation', 'change', 'evidence', 'remaining', 'status'];
const from = isPromotion ? null : params.get('from');
let originCase;
let storageKey;
let draft;

function readStorage(key) {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
}

function storeDraft() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(draft));
    return true;
  } catch {
    feedback.textContent = '이 브라우저에서 개인 기록을 저장할 수 없어요.';
    return false;
  }
}

function writerId() {
  const key = 'casebook:writer';
  const existing = localStorage.getItem(key);
  if (existing) return existing;
  const id = crypto.randomUUID();
  localStorage.setItem(key, id);
  return id;
}

function synchronizeRequirements() {
  if (isPromotion) return;
  const status = form.elements.status.value;
  form.elements.change.required = status !== 'open';
  form.elements.evidence.required = status === 'verified';
  document.querySelector('#change-label').hidden = form.elements.change.required;
  document.querySelector('#evidence-label').hidden = form.elements.evidence.required;
  if (form.elements.change.required) extra.open = true;
}

function gatherFields() {
  return Object.fromEntries(fields.map(key => [key, form.elements[key].value.trim()]));
}

async function send(action, payload) {
  const response = await fetch(`/api/community/${action}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw Error(data.error);
  return data;
}

async function reportCompletion() {
  try {
    await send('complete', { id: draft.id, writer: writerId() });
  } catch {
    feedback.textContent = '개인 기록은 저장됐어요. 참여 집계는 연결이 복구되면 반영할 수 있어요.';
  }
}

function showPreview(focus = true) {
  const { values } = draft;
  const title = document.querySelector('#preview-title');
  title.textContent = values.title;
  document.querySelector('#preview-info').textContent = isPromotion ? values.project
    : [values.tool, statuses[values.status]].filter(Boolean).join(' · ');
  if (!isPromotion) cardSummary.value = draft.cardSummary || suggestedCardSummary(values.situation);
  const story = document.querySelector('#preview-story');
  story.replaceChildren();
  const sections = isPromotion ? [
    ['실제로 한 일', values.action, ''], ['관측한 결과', values.result || '미공개', 'story-evidence'],
    ['홍보 글 링크', values.promotionUrl, ''], ['서비스 링크', values.serviceUrl, ''],
  ] : [
    ['발생한 상황', values.situation, ''], ['바꾼 것', values.change, ''],
    ['어디까지 확인했나', values.evidence, 'story-evidence'], ['남은 문제', values.remaining, 'story-limit'],
  ];
  for (const [label, content, style] of sections) {
    if (!content) continue;
    const section = document.createElement('section');
    section.className = `story-section ${style}`;
    const heading = document.createElement('h3');
    heading.textContent = label;
    const paragraph = document.createElement('p');
    paragraph.textContent = content;
    section.append(heading, paragraph);
    story.append(section);
  }
  form.hidden = true;
  preview.hidden = false;
  pageHeading.textContent = '사례 미리보기';
  document.title = '사례 미리보기 · 디버그로그';
  writeIntro.hidden = true;
  if (focus) title.focus();
}

function markMissingFields() {
  for (const key of fields) {
    const field = form.elements[key];
    if (field.required && !field.value.trim()) field.setAttribute('aria-invalid', 'true');
    else field.removeAttribute('aria-invalid');
  }
}

form.addEventListener('input', () => {
  synchronizeRequirements();
  if (form.dataset.validationAttempted) markMissingFields();
  draft.values = gatherFields();
  storeDraft();
});

form.addEventListener('invalid', event => {
  if (extra.contains(event.target)) extra.open = true;
  form.dataset.validationAttempted = 'true';
  markMissingFields();
}, true);

cardSummary.addEventListener('input', () => {
  draft.cardSummary = cardSummary.value.trim();
  storeDraft();
});

form.addEventListener('submit', event => {
  event.preventDefault();
  feedback.textContent = '';
  draft.values = gatherFields();
  const missing = fields.find(key => form.elements[key].required && !draft.values[key]);
  if (missing) {
    form.elements[missing].value = '';
    form.reportValidity();
    return;
  }
  delete form.dataset.validationAttempted;
  markMissingFields();
  draft.preview = true;
  if (!storeDraft()) return;
  showPreview();
  reportCompletion();
});

edit.addEventListener('click', () => {
  draft.preview = false;
  feedback.textContent = '';
  storeDraft();
  preview.hidden = true;
  form.hidden = false;
  pageHeading.textContent = headingText;
  document.title = `${headingText} · 디버그로그`;
  writeIntro.hidden = false;
  form.elements[isPromotion ? 'action' : 'situation'].focus();
});

publish.addEventListener('click', async () => {
  publish.disabled = true;
  edit.disabled = true;
  feedback.textContent = '사례를 공개하고 있어요.';
  try {
    const publication = isPromotion ? { ...draft.values, area: 'launch' } : {
      ...draft.values, cardSummary: cardSummary.value.trim() || suggestedCardSummary(draft.values.situation),
      related: originCase?.related || originCase?.id || '',
    };
    const data = await send('publish', { ...publication, id: draft.id, writer: writerId() });
    analyticsEvent('case_published', { area: analyticsArea });
    if (readStorage(storageKey)?.id === draft.id) localStorage.removeItem(storageKey);
    location.assign(`index.html#case/${data.id}`);
  } catch (error) {
    feedback.textContent = error instanceof TypeError || error instanceof SyntaxError
      ? '공개에 실패했어요. 저장된 기록에서 다시 시도할 수 있어요.' : error.message;
    publish.disabled = false;
    edit.disabled = false;
  }
});

async function initialize() {
  const endpoint = from?.startsWith('community-') ? 'cases' : 'public-cases';
  if (from) {
    try {
      const response = await fetch(`/api/community/${endpoint}`);
      if (response.ok) originCase = (await response.json()).find(item => item.id === from);
    } catch {
      feedback.textContent = '연결된 사례를 불러오지 못했어요.';
    }
  }
  if (isPromotion) {
    pageHeading.textContent = headingText;
    document.title = `${headingText} · 디버그로그`;
    writeIntro.textContent = '서비스 링크와 실제로 올린 홍보 글을 남겨주세요. 아직 결과를 모르면 비워도 돼요.';
    document.querySelector('#write-back').href = 'index.html#launch';
    document.querySelector('#preview-origin').textContent = '직접 등록';
    cardSummary.closest('.write-card-summary').hidden = true;
  }
  storageKey = `casebook:record:${isPromotion ? 'promotion' : originCase?.id ?? 'new'}`;
  draft = readStorage(storageKey) ?? {
    id: crypto.randomUUID(), preview: false,
    values: isPromotion ? {} : { title: originCase?.title ?? '', status: 'open' },
  };
  for (const key of fields) form.elements[key].value = draft.values[key] ?? '';
  if (!isPromotion && ['tool', 'change', 'evidence', 'remaining'].some(key => draft.values[key])) extra.open = true;
  synchronizeRequirements();

  if (originCase) {
    const back = document.querySelector('#write-back');
    const fragment = `#case/${originCase.id}`;
    const requestedBack = params.get('back');
    back.href = `index.html${requestedBack?.split('?')[0] === fragment ? requestedBack : fragment}`;
    back.lastChild.textContent = '원본 사례로';
    const origin = document.querySelector('#write-origin');
    origin.href = back.href;
    origin.textContent = originCase.title;
    document.querySelector('#write-context').hidden = false;
  }
  if (draft.preview) {
    showPreview(false);
    reportCompletion();
  } else {
    form.hidden = false;
  }
}

initialize();
