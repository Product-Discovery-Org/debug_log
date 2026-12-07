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
let token;
let cases = [];
let selected;

async function request(body) {
  const response = await fetch('/api/review', {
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
  pageTitle.hidden = visible;
  detail.closest('main').classList.toggle('write-page', !visible);
}

function openCase(item) {
  selected = item;
  message.textContent = '';
  preview.innerHTML = caseDetailContent(item);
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
