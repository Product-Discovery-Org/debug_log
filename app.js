const home = document.querySelector('#home');
const detail = document.querySelector('#detail');
const list = document.querySelector('#case-list');
const results = document.querySelector('#results');
const resultsTitle = document.querySelector('#results-title');
const form = document.querySelector('#search-form');
const queryInput = document.querySelector('#query');
const statusSelect = document.querySelector('#status');
const categorySelect = document.querySelector('#category');
const sourceFilters = document.querySelector('#source-filters');
const quickSearch = document.querySelector('#quick-search');
const empty = document.querySelector('#empty');
const launchTopics = document.querySelector('#launch-topics');
const resultMetric = document.querySelector('#result-metric');
const launchTopicsByKey = {
  first: item => /첫\s*(?:홍보|공개|소개|편|글)|출시\s*(?:알림|소식|직후)/u.test(
    [item.title, item.action, ...(item.timeline ?? []).map(step => step.title)].join(' '),
  ),
  followup: item => item.timeline?.slice(1).some(step => !step.stage || step.stage === 'promotion'),
  conversion: item => item.metrics?.some(metric =>
    (metric.kind === 'acquisition' || conversionKinds.includes(metric.kind)) && hasObservedValue(metric),
  ),
};
const conversionKinds = ['download', 'signup', 'sales', 'usage'];
const resultSearchKinds = {
  조회: 'views', 조회수: 'views', 노출: 'views', 유입: 'acquisition', 방문: 'acquisition',
  설치: 'download', 다운로드: 'download', 가입: 'signup', 신청: 'signup',
  실사용: 'usage', 결제: 'sales', 판매: 'sales', 구매: 'sales',
};
const areaCopy = {
  ai: {
    label: 'AI 에이전트',
    headline: ['에이전트에게 맡긴 일,', '무슨 일이 일어났나?'],
    eyebrow: 'AI 에이전트 사례',
    resultsTitle: '에이전트 사례 탐색',
    image: 'images/agent-hero.jpg',
    intro: '개발부터 마케팅·조사·영업까지, 실제로 맡긴 일과 어디까지 확인했는지 살펴보세요.',
    placeholder: '예. 테스트 안 했는데 완료라고 해요',
    queryLabel: '증상, 업무 또는 프로젝트 검색',
    quick: ['검증 없는 완료', '이전 모델 지침', '잘못된 폴더'],
    guide: '직접 겪은 기록, 공개 운영 회고, 벤치마크는 확인한 범위가 서로 달라요.',
    category: '업무 전체',
  },
  launch: {
    label: '출시·홍보',
    headline: ['혼자 만든 제품,', '어떻게 알렸을까?'],
    eyebrow: '1인·소규모 팀 홍보 사례',
    resultsTitle: '홍보 사례 탐색',
    image: 'images/launch-hero.jpg',
    intro: '첫 홍보 글부터 후속 실험까지, 실제로 한 일과 조회·설치·가입·결제 결과를 비교해 보세요.',
    placeholder: '예. 첫 댓글, 가입 0건',
    queryLabel: '홍보 방식 또는 프로젝트 검색',
    quick: [],
    guide: '',
    category: '팀 유형 전체',
  },
};
let communityCases = [];
let importedCases = [];
let dataState = 'loading';

function allCases() {
  return [...importedCases, ...communityCases];
}

function readRoute() {
  const [path, search] = location.hash.slice(1).split('?', 2);
  const parameters = new URLSearchParams(search);
  const id = path.startsWith('case/') ? path.slice(5) : '';
  const currentCase = id ? allCases().find(item => id === item.id) : undefined;
  const legacyAISearch = !path && parameters.size > 0 && !parameters.has('area');
  const area = currentCase ? caseArea(currentCase)
    : path === 'launch' || parameters.get('area') === 'launch' ? 'launch'
    : path === 'ai' || parameters.get('area') === 'ai' || id || legacyAISearch ? 'ai' : 'launch';
  const topic = parameters.get('topic');
  const metric = parameters.get('metric');
  const category = parameters.get('category');
  const status = parameters.get('status');
  const source = parameters.get('source');
  return {
    id, currentCase, area,
    query: (parameters.get('q') ?? '').slice(0, 160),
    topic: area === 'launch' && Object.hasOwn(launchTopicsByKey, topic) ? topic : '',
    metric: area === 'launch' && [...resultMetric.options].some(option => option.value === metric) ? metric : '',
    category: Object.hasOwn(areaCategories[area], category) ? category : '',
    status: area === 'ai' && Object.hasOwn(statuses, status) ? status : '',
    source: source === 'personal' || source === 'github' ? source : '',
  };
}

function routeFor({ id = '', area = 'launch', query = '', status = '', source = '', category = '', topic = '', metric = '' }) {
  const parameters = new URLSearchParams();
  if (id && area === 'launch') parameters.set('area', area);
  if (query) parameters.set('q', query);
  if (status) parameters.set('status', status);
  if (source) parameters.set('source', source);
  if (category) parameters.set('category', category);
  if (topic) parameters.set('topic', topic);
  if (metric) parameters.set('metric', metric);
  const suffix = parameters.size ? `?${parameters}` : '';
  return `#${id ? `case/${encodeURIComponent(id)}` : area}${suffix}`;
}

function searchable(text) {
  return text.normalize('NFKC').toLowerCase().replace(/[^\p{Letter}\p{Number}]+/gu, ' ').trim();
}

function hasObservedValue(metric) {
  return metric.state === 'reported' || metric.state === 'zero';
}

function matchesQuery(item, query) {
  const phrase = searchable(query);
  if (!phrase) return true;
  const measured = caseArea(item) === 'launch'
    && phrase.match(/^(조회수?|노출|유입|방문|설치|다운로드|가입|신청|실사용|결제|판매|구매)(?:가|이)?\s*(0\s*(?:건|명|회|개)|미공개|미확인)$/u);
  if (measured) {
    const state = measured[2].startsWith('0') ? 'zero' : measured[2] === '미공개' ? 'undisclosed' : 'unverified';
    return item.metrics?.some(metric => metric.kind === resultSearchKinds[measured[1]] && metric.state === state);
  }

  const words = searchable([item.title, item.topic, item.project, item.tool, item.keywords, item.cardSummary,
    caseCategoryLabel(item), item.action, item.result, item.period, item.scope,
    ...(item.timeline ?? []).flatMap(step => [
      launchStages[step.stage], step.title, step.detail, ...step.sources.map(([label]) => label),
    ]),
    ...((item.metrics ?? []).map(metric => `${metricKinds[metric.kind]} ${metric.label} ${metricValue(metric)}`)),
  ].filter(Boolean).join(' '));
  if (words.includes(phrase) || words.replaceAll(' ', '').includes(phrase.replaceAll(' ', ''))) return true;

  const filler = new Set(['안', '오류', '문제', '했는데', '했어요', '해요', '계속', '자꾸']);
  const terms = phrase.split(' ').filter(word => !filler.has(word));
  const caseWords = words.split(' ');
  return terms.length > 0 && terms.every(term => {
    const root = term.replace(/(?<=.{2})(?:했어요|했는데|인가요|이에요|이랑|으로|에서|에도|인데|라고|이|가|을|를|에|은|는|도|만)$/u, '');
    return caseWords.some(word => word.startsWith(root));
  });
}

function card(item, route) {
  if (item.metrics) return route.area === 'launch' ? launchCard(item, route) : evidenceCard(item, route);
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

function evidenceCard(item, route) {
  const metrics = item.timeline ? '' : `
    <ul class="metric-tags" aria-label="결과 지표">
      ${item.metrics.map(metric => `<li class="metric-tag metric-${metric.state}">${text(metricKinds[metric.kind])} <strong>${text(metricValue(metric))}</strong></li>`).join('')}
    </ul>`;
  return `
    <article class="case-card">
      <a class="case-link" href="${routeFor({ ...route, id: item.id })}">
        <div class="card-top"><span class="case-source">${text(item.project)}</span><span class="category-tag">${text(caseCategoryLabel(item))}</span></div>
        <div class="card-heading"><h3>${text(item.title)}</h3></div>
        <div class="card-body">
          <p class="card-summary">${text(item.timeline ? item.action : item.result)}</p>
          ${metrics}
        </div>
        <span class="card-action">사례 보기<i class="chevron" aria-hidden="true"></i></span>
      </a>
    </article>`;
}

function launchCard(item, route) {
  const lead = item.metrics.find(metric => metric.kind === route.metric && hasObservedValue(metric)) ?? item.metrics[0];
  const remaining = item.metrics.filter(metric => metric !== lead);
  const observedConversion = conversionKinds.flatMap(kind => remaining.filter(
    metric => metric.kind === kind && hasObservedValue(metric),
  ));
  const companion = (conversionKinds.includes(lead.kind) && remaining.find(metric => metric.kind === 'views'))
    || observedConversion[0] || remaining.find(metric => conversionKinds.includes(metric.kind)) || remaining[0];
  const shown = companion ? [lead, companion] : [lead];

  return `
    <article class="case-card launch-card">
      <a class="case-link" href="${routeFor({ ...route, id: item.id })}">
        <div class="card-top"><span class="case-source">${text(item.project)}</span><span class="category-tag">${text(caseCategoryLabel(item))}</span></div>
        <div class="card-heading"><h3>${text(item.title)}</h3></div>
        <div class="launch-card-action">
          <span>실제로 한 일</span>
          <p>${text(item.action)}</p>
        </div>
        <div class="launch-card-results">
          <span>관측 결과</span>
          <dl>${shown.map(metric => `
            <div>
              <dt>${text(metric.label)}</dt>
              <dd><strong class="launch-metric metric-${metric.state}">${text(metricValue(metric))}</strong></dd>
            </div>`).join('')}</dl>
        </div>
        <span class="card-action">홍보 과정 보기<i class="chevron" aria-hidden="true"></i></span>
      </a>
    </article>`;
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
      <div><h2>${item.metrics ? '비슷한 사례가 있나요?' : '같은 증상을 겪었나요?'}</h2><p>내 환경에서 겪은 일과 시도해 본 방법을 기록해 보세요.</p></div>
      <a class="search-submit" href="write.html?${query}">${item.metrics ? '내 사례 쓰기' : '나도 이 증상을 겪었어요'}</a>
    </section>`;
}

function renderDetail(item, route) {
  document.title = `${item.title} · 디버그로그`;
  detail.innerHTML = `
    <nav aria-label="사례 탐색">
      <a class="back-link" href="${routeFor({ ...route, id: '' })}"><i class="chevron" aria-hidden="true"></i>${route.query ? '검색 결과로' : '사례 목록으로'}</a>
    </nav>
    ${caseDetailContent(item)}
    ${caseParticipation(item, route)}`;
}

let previousCase;
let previousArea;

function renderArea(area) {
  if (previousArea === area) return;
  const copy = areaCopy[area];
  const isLaunch = area === 'launch';
  document.body.dataset.area = area;
  document.querySelector('#area-label').textContent = copy.eyebrow;
  const emphasis = document.createElement('em');
  emphasis.textContent = copy.headline[1];
  document.querySelector('#area-title').replaceChildren(copy.headline[0], document.createElement('br'), emphasis);
  const illustration = document.querySelector('#area-image');
  if (illustration.getAttribute('src') !== copy.image) illustration.src = copy.image;
  document.querySelector('#browse-launch').hidden = !isLaunch;
  document.querySelector('#hero-search').hidden = isLaunch;
  document.querySelector('#results-search').hidden = !isLaunch;
  document.querySelector(isLaunch ? '#results-search' : '#hero-search').prepend(form);
  launchTopics.hidden = !isLaunch;
  document.querySelector('#result-control').hidden = !isLaunch;
  sourceFilters.hidden = isLaunch;
  document.querySelector('.hero-intro').textContent = copy.intro;
  queryInput.placeholder = copy.placeholder;
  queryInput.labels[0].textContent = copy.queryLabel;
  const guide = document.querySelector('#results-guide');
  guide.textContent = copy.guide;
  guide.hidden = !copy.guide;
  document.querySelector('#status-control').hidden = area !== 'ai';
  quickSearch.replaceChildren(...copy.quick.map(value => {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.query = value;
    button.textContent = value;
    return button;
  }));
  categorySelect.replaceChildren(new Option(copy.category, ''), ...Object.entries(areaCategories[area]).map(
    ([key, label]) => new Option(label, key),
  ));
  document.querySelectorAll('.explore-nav [data-area]').forEach(link => {
    if (link.dataset.area === area) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  previousArea = area;
}

function render() {
  const route = readRoute();
  const onDetail = Boolean(route.currentCase);
  const changedArea = previousArea !== route.area;
  renderArea(route.area);
  home.hidden = onDetail;
  detail.hidden = !onDetail;

  if (onDetail) {
    renderDetail(route.currentCase, route);
    document.querySelector('#case-title').focus({ preventScroll: true });
    window.scrollTo(0, 0);
  } else {
    document.title = `디버그로그 · ${areaCopy[route.area].label}`;
    queryInput.value = route.query;
    statusSelect.value = route.status;
    categorySelect.value = route.category;
    resultMetric.value = route.metric;
    launchTopics.querySelectorAll('[data-topic]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.topic === route.topic));
    });
    quickSearch.querySelectorAll('[data-query]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.query === route.query));
    });
    sourceFilters.querySelectorAll('[data-source]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.source === route.source));
    });

    const matching = allCases().filter(item => {
      const source = item.community ? 'personal' : 'github';
      return !item.archived && caseArea(item) === route.area
        && (!route.category || route.category === caseCategory(item))
        && (!route.source || route.source === source)
        && (!route.status || item.status === route.status)
        && (!route.topic || launchTopicsByKey[route.topic](item))
        && (!route.metric || item.metrics?.some(metric => metric.kind === route.metric && hasObservedValue(metric)))
        && matchesQuery(item, route.query);
    });
    resultsTitle.textContent = route.query ? '검색 결과' : areaCopy[route.area].resultsTitle;
    document.querySelector('#result-count').textContent = dataState === 'loading' ? '불러오는 중' : `${matching.length}건`;
    const notice = document.querySelector('#case-load-message');
    notice.textContent = dataState === 'partial' ? '일부 사례를 불러오지 못했어요. 잠시 뒤 새로고침해 주세요.'
      : route.id && dataState === 'ready' ? '이 사례를 찾을 수 없어요.' : '';
    notice.hidden = !notice.textContent;
    list.innerHTML = matching.map(item => card(item, route)).join('');
    list.hidden = matching.length === 0;
    empty.hidden = matching.length !== 0 || dataState !== 'ready';

    if (changedArea) {
      window.scrollTo(0, 0);
    } else if (previousCase && !route.id) {
      results.scrollIntoView();
      const link = [...list.querySelectorAll('.case-link')].find(anchor => anchor.hash.split('?')[0] === `#case/${previousCase}`);
      (link ?? resultsTitle).focus({ preventScroll: true });
    }
  }

  previousCase = route.currentCase?.id;
}

function updateList(changes = {}) {
  const { area, source, topic } = readRoute();
  location.hash = routeFor({ area, query: queryInput.value.trim(), status: statusSelect.value,
    source, topic, metric: resultMetric.value, category: categorySelect.value, ...changes });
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
categorySelect.addEventListener('change', () => updateList());
resultMetric.addEventListener('change', () => updateList());

launchTopics.addEventListener('click', event => {
  const button = event.target.closest('[data-topic]');
  if (button) updateList({ topic: button.dataset.topic });
});

document.querySelector('#browse-launch').addEventListener('click', () => {
  resultsTitle.focus({ preventScroll: true });
  results.scrollIntoView({ block: 'start' });
});

document.querySelector('#reset').addEventListener('click', () => {
  location.hash = routeFor({ area: readRoute().area });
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
  const data = await response.json();
  if (!Array.isArray(data)) throw Error('unexpected case list');
  return data;
}

async function refreshCases() {
  if (location.protocol !== 'file:') {
    const [published, personal] = await Promise.allSettled([
      loadCases('/api/community/public-cases'), loadCases('/api/community/cases'),
    ]);
    if (published.status === 'fulfilled') importedCases = published.value;
    if (personal.status === 'fulfilled') {
      communityCases = personal.value.map(item => {
        const source = importedCases.find(original => original.id === item.related);
        return {
          ...item, community: true,
          area: source?.area,
          category: source?.category,
          topic: source?.topic || '개인 경험',
          keywords: [source?.keywords, item.situation, item.change].filter(Boolean).join(' '),
          fix: item.change || '시도한 내용 미기록',
          limit: item.remaining || (item.status === 'open' ? '해결 방법을 찾는 중' : '작성자가 남은 범위를 적지 않음'),
        };
      });
    }
    dataState = published.status === 'fulfilled' && personal.status === 'fulfilled' ? 'ready' : 'partial';
  } else {
    dataState = 'partial';
  }
  render();
}

window.addEventListener('pageshow', event => {
  if (event.persisted) refreshCases();
});
render();
refreshCases();
