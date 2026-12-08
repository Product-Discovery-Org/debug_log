const home = document.querySelector('#home');
const detail = document.querySelector('#detail');
const list = document.querySelector('#case-list');
const results = document.querySelector('#results');
const resultsTitle = document.querySelector('#results-title');
const form = document.querySelector('#search-form');
const queryInput = document.querySelector('#query');
const clearQuery = document.querySelector('#clear-query');
const statusSelect = document.querySelector('#status');
const categorySelect = document.querySelector('#category');
const sourceFilters = document.querySelector('#source-filters');
const quickSearch = document.querySelector('#quick-search');
const empty = document.querySelector('#empty');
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
const metricSearchPattern = new RegExp(
  `^(?:앱\\s+|유료\\s+)?(${Object.keys(resultSearchKinds).join('|')})(?:가|이|는|은)?\\s*(0\\s*(?:건|명|회|개)|미공개|미확인|기록|결과)?$`,
  'u',
);
const legacyTopics = { first: '첫 홍보', followup: '후속 홍보', conversion: '유입·전환 기록' };
const legacyMetrics = { views: '조회', acquisition: '유입', download: '설치', signup: '가입', usage: '실사용', sales: '결제' };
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
    label: '홍보',
    headline: ['혼자 만든 서비스,', '어떻게 알렸을까?'],
    eyebrow: '1인·소규모 팀 홍보 사례',
    resultsTitle: '홍보 사례 탐색',
    image: 'images/promotion-hero.jpg',
    intro: '첫 홍보 글부터 후속 실험까지, 실제로 한 일과 조회·설치·가입·결제 결과를 비교해 보세요.',
    placeholder: '상황을 적어보세요',
    queryLabel: '홍보 고민, 방식 또는 서비스 검색',
    quick: ['첫 글이 막혀요', '댓글이 안 달려요', '팔로워가 적어요', '설치로 안 이어져요'],
    guide: '',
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
  const oldTopic = parameters.get('topic');
  const oldMetric = parameters.get('metric');
  const oldQuery = area === 'launch' && (Object.hasOwn(legacyTopics, oldTopic) ? legacyTopics[oldTopic]
    : Object.hasOwn(legacyMetrics, oldMetric) ? `${legacyMetrics[oldMetric]} 기록` : '');
  const category = parameters.get('category');
  const status = parameters.get('status');
  const source = parameters.get('source');
  return {
    id, currentCase, area,
    query: (parameters.get('q') ?? (oldQuery || '')).slice(0, 160),
    category: area === 'ai' && Object.hasOwn(areaCategories[area], category) ? category : '',
    status: area === 'ai' && Object.hasOwn(statuses, status) ? status : '',
    source: source === 'personal' || source === 'github' ? source : '',
  };
}

function routeFor({ id = '', area = 'launch', query = '', status = '', source = '', category = '' }) {
  const parameters = new URLSearchParams();
  if (id && area === 'launch') parameters.set('area', area);
  if (query) parameters.set('q', query);
  if (status) parameters.set('status', status);
  if (source) parameters.set('source', source);
  if (category) parameters.set('category', category);
  const suffix = parameters.size ? `?${parameters}` : '';
  return `#${id ? `case/${encodeURIComponent(id)}` : area}${suffix}`;
}

function searchable(text) {
  return text.normalize('NFKC').toLowerCase().replace(/[^\p{Letter}\p{Number}]+/gu, ' ').trim();
}

function hasObservedValue(metric) {
  return metric.state === 'reported' || metric.state === 'zero';
}

function caseSearchText(item) {
  return [item.title, item.topic, item.project, item.tool, item.keywords, item.cardSummary,
    caseCategoryLabel(item), item.action, item.result, item.period, item.scope,
    item.source?.[0], ...(item.references ?? []).map(([label]) => label),
    ...(item.timeline ?? []).flatMap(step => [
      launchStages[step.stage], step.title, step.detail, ...step.sources.map(([label]) => label),
    ]),
    ...((item.metrics ?? []).map(metric => `${metricKinds[metric.kind]} ${metric.label} ${metricValue(metric)}`)),
  ].filter(Boolean).join(' ');
}

function matchesWords(words, phrase, filler) {
  if (words.includes(phrase) || words.replaceAll(' ', '').includes(phrase.replaceAll(' ', ''))) return true;

  const terms = phrase.split(' ').filter(word => !filler.has(word));
  const caseWords = words.split(' ');
  return terms.length > 0 && terms.every(term => {
    const root = term.replace(/(?<=.{2})(?:했어요|했는데|인가요|이에요|이랑|으로|에서|에도|인데|라고|이|가|을|를|에|은|는|도|만)$/u, '');
    return caseWords.some(word => word.startsWith(root));
  });
}

const aiSearchFiller = new Set(['안', '오류', '문제', '했는데', '했어요', '해요', '계속', '자꾸']);
const promotionSearchFiller = new Set(['홍보', '마케팅', '방법', '사례', '어떻게', '했나요', '싶어요']);

function promotionText(value) {
  return searchable(value)
    .replace(/(?:스레드|쓰레드|threads)/gu, ' threads ')
    .replace(/(?:인스타그램|인스타|instagram)/gu, ' instagram ')
    .replace(/(?:설치|다운로드)/gu, ' 설치 ')
    .replace(/(?:답글|댓글)/gu, ' 댓글 ')
    .replace(/\s+/gu, ' ').trim();
}

function parsePromotionSearch(query) {
  const phrase = searchable(query);
  if (!phrase || /^(?:홍보|마케팅)(?:를)?(?: 어떻게.*| 방법| 사례)?$/u.test(phrase)) return {};

  const metric = phrase.match(metricSearchPattern);
  if (metric) {
    const state = metric[2]?.startsWith('0') ? 'zero'
      : metric[2] === '미공개' ? 'undisclosed' : metric[2] === '미확인' ? 'unverified' : '';
    const label = /^(?:노출|방문|신청)$/u.test(metric[1]) ? metric[1] : '';
    return { kind: resultSearchKinds[metric[1]], state, label };
  }

  if (/^(?:첫|초기)\s*(?:사용자|고객|유저)(?:를|을)?(?:\s*\d+\s*(?:명|건))?(?:\s*(?:모으|확보|모집|어떻게).*)?$/u.test(phrase)) {
    return { topic: 'first', firstUser: true };
  }
  const firstConversion = phrase.match(/^첫\s*(설치|다운로드|가입|결제|판매|구매)(?:를|을)?(?:\s*(?:만들|모으|확보|유도|어떻게).*)?$/u);
  if (firstConversion) return { kind: resultSearchKinds[firstConversion[1]] };
  if (/^첫\s*(?:홍보|소개)(?: 방법| 사례)?$/u.test(phrase)) return { topic: 'first' };
  if (/^(?:후속 홍보|후속 글)(?: 방법| 사례)?$/u.test(phrase)) return { topic: 'followup' };
  if (/^(?:유입 전환|전환)(?: 기록| 사례)?$/u.test(phrase)) return { topic: 'conversion' };

  const situation = promotionSituation(query);
  if (situation) return { situation };
  if (/^(?:조회|노출).*(?:설치|다운로드)/u.test(phrase)) {
    return { kind: 'download', preferViews: true };
  }
  return { phrase: promotionText(query) };
}

function metricMatches(metric, search) {
  return metric.kind === search.kind && (!search.label || metric.label.includes(search.label))
    && (search.state ? metric.state === search.state : hasObservedValue(metric));
}

function promotionMatch(item, search) {
  if (search.situation) return matchPromotionSituation(item, search.situation);
  if (search.kind) {
    const metric = item.metrics?.find(entry => metricMatches(entry, search));
    if (!metric) return { score: 0 };
    const hasViews = search.preferViews && item.metrics.some(entry => entry.kind === 'views' && hasObservedValue(entry));
    return { score: hasViews ? 3 : 1, reason: `${metric.label} ${metricValue(metric)}` };
  }
  if (search.topic) {
    const fits = launchTopicsByKey[search.topic](item);
    const userRecruitment = search.firstUser && /(?:첫|초기)\s*(?:사용자|고객|유저)|(?:사용자|고객|유저)\s*모집/u.test(caseSearchText(item));
    if (userRecruitment) return { score: 3, reason: '첫 사용자 모집을 다룬 사례' };
    return fits ? { score: 1, reason: `${legacyTopics[search.topic]}을 다룬 사례` } : { score: 0 };
  }
  if (!search.phrase) return { score: 1 };
  const words = promotionText(caseSearchText(item));
  if (!matchesWords(words, search.phrase, promotionSearchFiller)) return { score: 0 };
  if (promotionText(item.project ?? '').includes(search.phrase)) return { score: 4, reason: '서비스 이름이 검색어와 일치' };
  if (promotionText(item.title).includes(search.phrase)) return { score: 3, reason: '사례 제목이 검색어와 일치' };
  return { score: 1, reason: '사례 내용이 검색어와 일치' };
}

function card(item, route, promotionSearch, reason) {
  if (promotionSearch && (item.metrics || isPromotionSubmission(item))) return launchCard(item, route, promotionSearch, reason);
  if (item.metrics) return evidenceCard(item, route);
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

function launchCard(item, route, search, reason) {
  const metrics = item.metrics ?? [];
  const lead = metrics.find(metric => metricMatches(metric, search)) ?? metrics[0];
  const remaining = metrics.filter(metric => metric !== lead);
  const observedConversion = conversionKinds.flatMap(kind => remaining.filter(
    metric => metric.kind === kind && hasObservedValue(metric),
  ));
  const companion = (conversionKinds.includes(lead?.kind) && remaining.find(metric => metric.kind === 'views'))
    || observedConversion[0] || remaining.find(metric => conversionKinds.includes(metric.kind)) || remaining[0];
  const shown = lead ? [lead, companion].filter(Boolean) : [];

  return `
    <article class="case-card launch-card">
      <a class="case-link" href="${routeFor({ ...route, id: item.id })}">
        <div class="card-top">
          <span class="case-source">${text(item.project)}</span>
          <div class="launch-card-labels">
            ${launchOrigin(item)}
            ${item.category ? `<span class="category-tag">${text(caseCategoryLabel(item))}</span>` : ''}
          </div>
        </div>
        <div class="card-heading"><h3>${text(item.title)}</h3></div>
        ${reason ? `<p class="launch-match-reason"><strong>추천 이유</strong> ${text(reason)}</p>` : ''}
        <div class="launch-card-action">
          <span>실제로 한 일</span>
          <p>${text(item.action)}</p>
        </div>
        <div class="launch-card-results">
          <span>${item.community ? '작성자가 남긴 결과' : '관측 결과'}</span>
          ${shown.length ? `<dl>${shown.map(metric => `
            <div>
              <dt>${text(metric.label)}</dt>
              <dd><strong class="launch-metric metric-${metric.state}">${text(metricValue(metric))}</strong></dd>
            </div>`).join('')}</dl>` : `<p class="reported-result">${text(item.result)}</p>`}
        </div>
        <span class="card-action">홍보 과정 보기<i class="chevron" aria-hidden="true"></i></span>
      </a>
    </article>`;
}

function caseParticipation(item, route) {
  if (isPromotionSubmission(item)) return '';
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
let previousHash;
let previousDataState;

function syncClearQuery() {
  clearQuery.hidden = document.body.dataset.area !== 'launch' || !queryInput.value;
}

function scrollToSection(section) {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  section.scrollIntoView({ block: 'start', behavior: reduceMotion ? 'auto' : 'smooth' });
}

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
  document.querySelector(isLaunch ? '.promotion-search-controls' : '#hero-search').append(form, quickSearch);
  document.querySelector('#category-control').hidden = isLaunch;
  const writeAction = document.querySelector('#write-action');
  writeAction.textContent = isLaunch ? '내 홍보 사례 올리기' : '내 사례 쓰기';
  writeAction.href = isLaunch ? 'write.html?area=launch' : 'write.html';
  sourceFilters.querySelector('[data-source=personal]').textContent = isLaunch ? '직접 등록' : '개인 사례';
  sourceFilters.querySelector('[data-source=github]').textContent = isLaunch ? '수집 사례' : '공개 사례';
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
  if (!isLaunch) {
    categorySelect.replaceChildren(new Option(copy.category, ''), ...Object.entries(areaCategories.ai).map(
      ([key, label]) => new Option(label, key),
    ));
  }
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
    if (previousHash !== location.hash || changedArea) queryInput.value = route.query;
    syncClearQuery();
    statusSelect.value = route.status;
    categorySelect.value = route.category;
    quickSearch.querySelectorAll('[data-query]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.query === route.query));
    });
    sourceFilters.querySelectorAll('[data-source]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.source === route.source));
    });

    const phrase = searchable(route.query);
    const promotionSearch = route.area === 'launch' ? parsePromotionSearch(route.query) : null;
    const matching = allCases().filter(item => {
      const source = item.community ? 'personal' : 'github';
      return !item.archived && caseArea(item) === route.area
        && (!route.category || route.category === caseCategory(item))
        && (!route.source || route.source === source)
        && (!route.status || item.status === route.status);
    }).map(item => ({
      item,
      ...(promotionSearch ? promotionMatch(item, promotionSearch)
        : { score: Number(!phrase || matchesWords(searchable(caseSearchText(item)), phrase, aiSearchFiller)) }),
    })).filter(result => result.score > 0).sort((a, b) => b.score - a.score);
    resultsTitle.textContent = promotionSearch?.situation ? '추천 사례'
      : route.query ? '검색 결과' : areaCopy[route.area].resultsTitle;
    document.querySelector('#result-count').textContent = dataState === 'loading' ? '불러오는 중' : `${matching.length}건`;
    const notice = document.querySelector('#case-load-message');
    notice.textContent = dataState === 'partial' ? '일부 사례를 불러오지 못했어요. 잠시 뒤 새로고침해 주세요.'
      : route.id && dataState === 'ready' ? '이 사례를 찾을 수 없어요.' : '';
    notice.hidden = !notice.textContent;
    list.classList.toggle('results-updated', route.area === 'launch' && !previousCase
      && (previousHash !== location.hash || previousDataState !== dataState));
    list.innerHTML = matching.map(({ item, reason }) => card(item, route, promotionSearch, reason)).join('');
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
  previousHash = location.hash;
  previousDataState = dataState;
  if (onDetail || !route.id || dataState !== 'loading') {
    analyticsPageView(route.area, onDetail ? 'case' : 'list', route.currentCase?.id);
  }
}

function navigateTo(hash) {
  if (location.hash === hash) return;
  window.history.pushState(null, '', hash);
  render();
}

function updateList(changes = {}) {
  const { area, source } = readRoute();
  navigateTo(routeFor({ area, query: queryInput.value.trim(), status: statusSelect.value,
    source, category: area === 'ai' ? categorySelect.value : '', ...changes }));
}

form.addEventListener('submit', event => {
  event.preventDefault();
  if (queryInput.value.trim()) analyticsEvent('case_search', { area: previousArea, search_method: 'typed' });
  updateList();
});

queryInput.addEventListener('input', syncClearQuery);
clearQuery.addEventListener('click', () => {
  queryInput.value = '';
  updateList();
  syncClearQuery();
  queryInput.focus();
});

quickSearch.addEventListener('click', event => {
  const button = event.target.closest('[data-query]');
  if (!button) return;
  analyticsEvent('case_search', { area: previousArea, search_method: 'example' });
  updateList({ query: button.dataset.query });
});

sourceFilters.addEventListener('click', event => {
  const button = event.target.closest('[data-source]');
  if (button) updateList({ source: button.dataset.source });
});

statusSelect.addEventListener('change', () => updateList());
categorySelect.addEventListener('change', () => updateList());

document.querySelector('#browse-launch').addEventListener('click', () => {
  analyticsEvent('browse_cases_click', { area: 'launch' });
  document.querySelector('#promotion-search-title').focus({ preventScroll: true });
  scrollToSection(results);
});

detail.addEventListener('click', event => {
  const button = event.target.closest('[data-detail-jump]');
  if (!button) return;
  const section = detail.querySelector(`[data-detail-section="${button.dataset.detailJump}"]`);
  const heading = section.querySelector('h2');
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
  scrollToSection(section);
});

document.addEventListener('click', event => {
  const link = event.target.closest('a');
  if (!link) return;
  const area = previousArea;
  if (link.matches('.case-link, .related-cases a')) {
    analyticsEvent('case_open', { area, case_id: link.hash.split('?')[0].slice('#case/'.length) });
  } else if (link.matches('#detail .source-link')) {
    analyticsEvent('source_click', { area, case_id: previousCase });
  } else if (link.matches('#write-action, .participate a')) {
    analyticsEvent('case_write_click', { area, entry_point: link.id ? 'header' : 'detail' });
  }
});

document.querySelector('#reset').addEventListener('click', () => {
  navigateTo(routeFor({ area: readRoute().area }));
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
        const communityItem = { ...item, community: true };
        if (isPromotionSubmission(communityItem)) return communityItem;
        const source = importedCases.find(original => original.id === item.related);
        return {
          ...communityItem,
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
