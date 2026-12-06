const home = document.querySelector('#home');
const detail = document.querySelector('#detail');
const list = document.querySelector('#case-list');
const results = document.querySelector('#results');
const resultsTitle = document.querySelector('#results-title');
const form = document.querySelector('#search-form');
const queryInput = document.querySelector('#query');
const statusSelect = document.querySelector('#status');
const sourceFilters = document.querySelector('#source-filters');
const quickSearch = document.querySelector('#quick-search');
const empty = document.querySelector('#empty');
const baseTitle = document.title;
let communityCases = [];
let importedCases = [];

function allCases() {
  return [...importedCases, ...cases, ...communityCases];
}

function text(value) {
  const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  return value.replace(/[&<>"']/g, character => entities[character]);
}

function readRoute() {
  const [path, search] = location.hash.slice(1).split('?');
  const parameters = new URLSearchParams(search);
  const status = parameters.get('status');
  const source = parameters.get('source');
  return {
    currentCase: allCases().find(item => path === `case/${item.id}`),
    query: parameters.get('q') ?? '',
    status: Object.hasOwn(statuses, status) ? status : '',
    source: source === 'personal' || source === 'github' ? source : '',
  };
}

function routeFor({ id = '', query = '', status = '', source = '' }) {
  const parameters = new URLSearchParams();
  if (query) parameters.set('q', query);
  if (status) parameters.set('status', status);
  if (source) parameters.set('source', source);
  const suffix = parameters.size ? `?${parameters}` : '';
  return `#${id ? `case/${id}` : ''}${suffix}`;
}

function searchable(text) {
  return text.normalize('NFKC').toLowerCase().replace(/[^\p{Letter}\p{Number}]+/gu, ' ').trim();
}

function matchesQuery(item, query) {
  const phrase = searchable(query);
  if (!phrase) return true;

  const words = searchable([item.title, item.topic, item.project, item.tool, item.keywords, item.cardSummary].filter(Boolean).join(' '));
  if (words.includes(phrase) || words.replaceAll(' ', '').includes(phrase.replaceAll(' ', ''))) return true;

  const filler = new Set(['안', '오류', '문제', '했는데', '했어요', '해요', '계속', '자꾸']);
  const terms = phrase.split(' ').filter(word => !filler.has(word));
  const caseWords = words.split(' ');
  return terms.length > 0 && terms.every(term => {
    const root = term.replace(/(?<=.{2})(?:했어요|했는데|인가요|이에요|이랑|으로|에서|에도|인데|라고|이|가|을|를|에|은|는|도|만)$/u, '');
    return caseWords.some(word => word.startsWith(root));
  });
}

function statusBadge(item) {
  return `<span class="badge badge-${item.status}">${statuses[item.status]}</span>`;
}

function caseSourceLabel(item) {
  return item.community ? '개인 사례' : '공개 사례';
}

function caseMetadata(item) {
  const value = item.community ? item.tool : item.project;
  const label = item.community ? '사용 환경' : '저장소';
  return value ? `<p class="metadata">${label} ${text(value)}</p>` : '';
}

function card(item, route) {
  const snippet = item.cardSummary || suggestedCardSummary(item.situation);
  const note = item.status === 'open' && (item.remaining || item.limit)
    ? ['남은 문제', item.remaining || item.limit]
    : [item.community ? '작성자 확인' : '검증 근거', item.evidence];
  return `
    <article class="case-card">
      <a class="case-link" href="${routeFor({ ...route, id: item.id })}">
        <div class="card-top">
          <span class="case-source">${caseSourceLabel(item)}</span>
          ${statusBadge(item)}
        </div>
        <div class="card-heading">
          <h3>${text(item.title)}</h3>
          ${caseMetadata(item)}
        </div>
        <div class="card-body">
          <p class="card-summary">${text(cardExcerpt(snippet))}</p>
          ${note[1] ? `<dl class="card-evidence"><dt>${note[0]}</dt><dd>${text(cardExcerpt(note[1], 65))}</dd></dl>` : ''}
        </div>
        <span class="card-action">사례 보기<i class="chevron" aria-hidden="true"></i></span>
      </a>
    </article>`;
}

function sourceLink([label, url]) {
  return `<a class="source-link" href="${text(url)}" target="_blank" rel="noopener noreferrer">${text(label)}<span class="outbound" aria-hidden="true">↗</span><span class="sr-only"> (새 탭)</span></a>`;
}

function sectionSources(sources) {
  if (!sources?.length) return '';
  return `<ul class="section-sources">${sources.map(source => `<li>${sourceLink(source)}</li>`).join('')}</ul>`;
}

function caseVerification(item) {
  if (item.community) {
    const origin = !item.evidence ? '확인 기록 없음' : item.status === 'verified' ? '작성자 직접 확인' : '작성자 확인 기록';
    const record = item.evidence || '작성자가 확인 결과를 아직 남기지 않았어요.';
    return `
      <span class="proof-origin">${origin}</span>
      <p class="personal-proof">${text(record)}</p>
      <p class="proof-note">개인 사례이며 공개 원문 링크가 제공되지 않았어요.</p>`;
  }

  if (item.sourcesBySection) {
    return `<p>${text(item.verification)}</p>${sectionSources(item.sourcesBySection.verified)}`;
  }

  return `
    <ul class="proof-list">
      ${item.checks.map(check => `
        <li>
          <div class="proof-method"><h3>${text(check.method)}</h3>${sourceLink(check.source)}</div>
          <p>${text(check.scope)}</p>
        </li>`).join('')}
    </ul>`;
}

function caseParticipation(item, route) {
  const root = item.related || item.id;
  const linked = allCases().filter(other => other.id !== item.id && (other.related || other.id) === root);
  const topics = linked.map(other => `
    <li><a href="${routeFor({ ...route, id: other.id })}">
      <span>${text(other.title)}</span><small>${caseSourceLabel(other)}</small>
    </a></li>`).join('');
  const here = routeFor({ ...route, id: item.id });
  const query = new URLSearchParams({ from: item.id, back: here });
  return `
    ${topics ? `<section class="related-cases" aria-labelledby="related-title"><h2 id="related-title">같은 증상의 다른 사례</h2><ul>${topics}</ul></section>` : ''}
    <section class="participate">
      <div><h2>같은 증상을 겪었나요?</h2><p>내 환경에서 겪은 일과 시도해 본 방법을 기록해 보세요.</p></div>
      <a class="search-submit" href="write.html?${query}">나도 이 증상을 겪었어요</a>
    </section>`;
}

function renderDetail(item, route) {
  document.title = `${item.title} · 디버그로그`;
  const changeHeading = { verified: '어떻게 해결했나', unverified: '바꾼 것', open: '시도한 것' }[item.status];
  const context = item.problem ? `<p>${text(item.problem)}</p>` : '';
  const aside = item.community ? '' : `<aside class="detail-aside">
        ${item.next ? `<section class="next-check"><h2>내 프로젝트에서 먼저 확인할 것</h2><p>${text(item.next)}</p></section>` : ''}
        <section class="sources"><h2>문제와 변경 원문</h2><ul>${item.contextSources.map(source => `<li>${sourceLink(source)}</li>`).join('')}</ul></section>
      </aside>`;
  detail.innerHTML = `
    <nav aria-label="사례 탐색">
      <a class="back-link" href="${routeFor(route)}"><i class="chevron" aria-hidden="true"></i>${route.query ? '검색 결과로' : '사례 목록으로'}</a>
    </nav>
    <div class="detail-heading">
      <div class="detail-kicker">${statusBadge(item)}<span class="case-source">${caseSourceLabel(item)}</span></div>
      <h1 id="case-title" tabindex="-1">${text(item.title)}</h1>
      ${caseMetadata(item)}
    </div>
    <article class="case-story" aria-label="사례 내용">
      <section class="story-section case-context">
        <h2>발생한 상황</h2>
        <p>${text(item.situation)}</p>
        ${context}
        ${sectionSources(item.sourcesBySection?.situation)}
      </section>
      <div class="detail-outcome">
        <section class="story-section result-change">
          <h2>${changeHeading}</h2>
          <p>${text(item.fix)}</p>
          ${item.fixSource ? sourceLink(item.fixSource) : sectionSources(item.sourcesBySection?.change)}
        </section>
        <section class="story-section story-evidence result-proof">
          <h2>어디까지 확인했나</h2>
          ${caseVerification(item)}
        </section>
      </div>
      <section class="story-section story-limit"><h2>남은 문제</h2><p>${text(item.limit)}</p>${item.followUp ? sourceLink(item.followUp) : sectionSources(item.sourcesBySection?.remaining)}</section>
      ${aside}
    </article>
    ${caseParticipation(item, route)}`;
}

let previousCase;

function render() {
  const route = readRoute();
  const onDetail = Boolean(route.currentCase);
  home.hidden = onDetail;
  detail.hidden = !onDetail;

  if (onDetail) {
    renderDetail(route.currentCase, route);
    document.querySelector('#case-title').focus({ preventScroll: true });
    window.scrollTo(0, 0);
  } else {
    document.title = baseTitle;
    queryInput.value = route.query;
    statusSelect.value = route.status;
    quickSearch.querySelectorAll('[data-query]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.query === route.query));
    });
    sourceFilters.querySelectorAll('[data-source]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.source === route.source));
    });

    const matching = allCases().filter(item => {
      const source = item.community ? 'personal' : 'github';
      return (!route.source || route.source === source)
        && (!route.status || item.status === route.status)
        && matchesQuery(item, route.query);
    });
    resultsTitle.textContent = route.query || route.status || route.source ? '검색 결과' : '사례 목록';
    document.querySelector('#result-count').textContent = `${matching.length}건`;
    list.innerHTML = matching.map(item => card(item, route)).join('');
    list.hidden = matching.length === 0;
    empty.hidden = matching.length !== 0;

    if (previousCase) {
      results.scrollIntoView();
      const link = [...list.querySelectorAll('.case-link')].find(anchor => anchor.hash.startsWith(`#case/${previousCase}`));
      (link ?? sourceFilters.querySelector('[aria-pressed=true]')).focus({ preventScroll: true });
    }
  }

  previousCase = route.currentCase?.id;
}

function updateList(changes = {}) {
  const { source } = readRoute();
  location.hash = routeFor({ query: queryInput.value.trim(), status: statusSelect.value, source, ...changes });
}

form.addEventListener('submit', event => {
  event.preventDefault();
  updateList();
});

quickSearch.addEventListener('click', event => {
  const button = event.target.closest('[data-query]');
  if (button) updateList({ query: button.dataset.query });
});

sourceFilters.addEventListener('click', event => {
  const button = event.target.closest('[data-source]');
  if (button) updateList({ source: button.dataset.source });
});

statusSelect.addEventListener('change', () => updateList());

document.querySelector('#reset').addEventListener('click', () => {
  location.hash = '#';
  queryInput.focus();
});

document.querySelector('.skip-link').addEventListener('click', event => {
  event.preventDefault();
  document.querySelector('#main').focus();
});

window.addEventListener('hashchange', render);

async function loadCases(path) {
  const response = await fetch(path);
  if (!response.ok) throw Error('cases unavailable');
  return response.json();
}

async function refreshCases() {
  if (location.protocol !== 'file:') {
    const [published, personal] = await Promise.allSettled([
      loadCases('/api/community/public-cases'), loadCases('/api/community/cases'),
    ]);
    if (published.status === 'fulfilled') importedCases = published.value;
    if (personal.status === 'fulfilled') {
      communityCases = personal.value.map(item => {
        const source = [...cases, ...importedCases].find(original => original.id === item.related);
        return {
          ...item, community: true,
          topic: source?.topic || '개인 경험',
          keywords: [source?.keywords, item.situation, item.change].filter(Boolean).join(' '),
          fix: item.change || '시도한 내용 미기록',
          limit: item.remaining || (item.status === 'open' ? '해결 방법을 찾는 중' : '작성자가 남은 범위를 적지 않음'),
        };
      });
    }
  }
  render();
}

window.addEventListener('pageshow', event => {
  if (event.persisted) refreshCases();
});
refreshCases();
