const form = document.querySelector('#draft-form');
const input = document.querySelector('#github-url');
const submit = document.querySelector('#run-draft');
const progress = document.querySelector('#draft-progress');
const errorMessage = document.querySelector('#draft-error');
const result = document.querySelector('#draft-result');
const outputTitle = document.querySelector('#generated-title');
const outputSections = document.querySelector('#generated-sections');
const sourceItems = document.querySelector('#source-items');
const warnings = document.querySelector('#draft-warnings');

const sections = [
  ['card_summary', '목록용 소개', 'draft-card-summary'],
  ['situation', '발생한 상황', ''],
  ['change', '바꾼 것', ''],
  ['verified', '어디까지 확인했나', 'story-evidence'],
  ['remaining', '남은 문제', 'story-limit'],
];
const sourceKinds = { pull: 'PR 본문', issue: '이슈', comment: '댓글', files: '변경 파일', checks: 'CI' };
const checkLabels = { success: '통과', failure: '실패', skipped: '건너뜀', cancelled: '취소', neutral: '중립', pending: '대기 중', queued: '대기 중', in_progress: '실행 중' };

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function githubLink(url, label, className = '') {
  const link = node('a', label, className);
  if (typeof url === 'string' && url.startsWith('https://github.com/')) {
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
  }
  return link;
}

function sourceCard(source, checks) {
  const item = node('details', '', 'draft-source-item');
  item.id = `source-${source.id}`;
  const summary = node('summary');
  summary.append(node('span', sourceKinds[source.kind], 'draft-source-type'), node('span', source.label));
  item.append(summary);
  if (source.kind === 'checks') {
    const list = node('ul', '', 'draft-checks');
    for (const check of checks) {
      const row = node('li');
      row.append(githubLink(check.url, check.name), node('span', checkLabels[check.state] ?? check.state, `check-${check.state}`));
      list.append(row);
    }
    item.append(list);
  }
  item.append(node('pre', source.excerpt, 'draft-excerpt'), githubLink(source.url, 'GitHub 원문 열기', 'source-link'));
  return item;
}

function showResult(data) {
  const { draft, sources, checks, counts } = data;
  const lookup = new Map(sources.map(source => [source.id, source]));
  document.querySelector('#generated-kind').textContent = draft ? '검토용 초안' : '원문 수집 결과';
  outputTitle.textContent = draft?.title ?? 'GitHub 원문을 모았어요';
  const metadata = document.querySelector('#generated-project');
  metadata.replaceChildren(githubLink(data.target_url, data.repo));
  if (data.pull) metadata.append(node('span', `PR HEAD ${data.pull.head_sha.slice(0, 8)}`));
  document.querySelector('#source-counts').textContent = `PR 본문 ${sources.filter(source => source.kind === 'pull').length}개 · 댓글 ${counts.comments}개 · CI 체크 ${counts.checks}개`;
  const displayed = counts.selected_comments < counts.comments ? [`읽어 온 댓글 중 ${counts.selected_comments}개를 초안 근거로 제공했어요.`] : [];
  warnings.replaceChildren(...[...displayed, ...data.warnings].map(message => node('li', message)));
  warnings.hidden = warnings.children.length === 0;
  sourceItems.replaceChildren(...sources.map(source => sourceCard(source, checks)));

  outputSections.hidden = !draft;
  outputSections.replaceChildren();
  if (draft) {
    for (const [key, label, className] of sections) {
      const field = draft[key];
      if (!field) continue;
      const section = node('section', '', `story-section ${className}`);
      section.append(node('h3', label), node('p', field.text));
      const references = node('div', '', 'draft-citations');
      for (const id of field.refs) {
        const source = lookup.get(id);
        if (source) references.append(githubLink(source.url, source.label));
      }
      section.append(references.children.length ? references : node('span', '직접 연결된 출처 없음', 'draft-no-citation'));
      outputSections.append(section);
    }
  }
  result.hidden = false;
  outputTitle.focus();
}

document.querySelector('#draft-samples').addEventListener('click', event => {
  const example = event.target.closest('[data-url]');
  if (example) {
    input.value = example.dataset.url;
    input.focus();
  }
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (submit.disabled) return;
  result.hidden = true;
  errorMessage.hidden = true;
  submit.disabled = true;
  submit.textContent = '생성 중';
  form.setAttribute('aria-busy', 'true');
  progress.textContent = 'GitHub 원문을 모아 초안을 만들고 있어요. 잠시 기다려 주세요.';

  try {
    if (location.protocol === 'file:') throw new Error('로컬 미리보기 주소에서 초안 만들기를 열어 주세요.');
    const response = await fetch('/api/draft', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: input.value.trim() }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    showResult(data);
    progress.textContent = data.draft ? '출처와 함께 초안을 만들었어요.' : '초안 작성이 완료되지 않아 수집한 원문을 표시했어요.';
  } catch (error) {
    errorMessage.textContent = error instanceof SyntaxError || error instanceof TypeError
      ? '초안 서버에 연결하지 못했어요. 로컬 미리보기를 다시 열어 주세요.' : error.message;
    errorMessage.hidden = false;
    progress.textContent = '';
  } finally {
    form.removeAttribute('aria-busy');
    submit.disabled = false;
    submit.textContent = '초안 만들기';
  }
});

const communityMetrics = document.querySelector('#community-metrics');
communityMetrics.addEventListener('toggle', async () => {
  if (!communityMetrics.open) return;
  const note = document.querySelector('#metric-note');
  try {
    const response = await fetch('/api/community/counts');
    if (!response.ok) throw Error('counts unavailable');
    const counts = await response.json();
    document.querySelector('#metric-completed').textContent = `브라우저 ${counts.completed_browsers}개 · 기록 ${counts.completed_cases}건`;
    document.querySelector('#metric-published').textContent = `브라우저 ${counts.published_browsers}개 · 사례 ${counts.published_cases}건`;
    note.textContent = '한 브라우저에서 여러 건을 작성해도 참여 브라우저는 하나로 계산해요.';
  } catch {
    note.textContent = '참여 현황을 불러오지 못했어요.';
  }
});
