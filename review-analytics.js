const analyticsPanel = document.querySelector('#review-analytics');
const analyticsForm = document.querySelector('#analytics-period');
const analyticsContent = document.querySelector('#analytics-report');
const analyticsStatus = document.querySelector('#analytics-status');
const analyticsRange = document.querySelector('#analytics-range');
const analyticsTotals = document.querySelector('#analytics-totals');
const analyticsActions = document.querySelector('#analytics-actions');
const analyticsSources = document.querySelector('#analytics-sources');
const analyticsCardsStatus = document.querySelector('#analytics-cards-status');
const analyticsCardTable = document.querySelector('#analytics-card-table');
const analyticsCards = document.querySelector('#analytics-cards');
const analyticsNumber = new Intl.NumberFormat('ko-KR');
let analyticsLoading = false;

function formatCount(value, unit) {
  return value === null ? '—' : `${analyticsNumber.format(value)}${unit}`;
}

function renderAnalyticsRow(label, values) {
  const row = document.createElement('tr');
  const heading = document.createElement('th');
  heading.scope = 'row';
  heading.append(label);
  row.append(heading);
  for (const value of values) row.insertCell().textContent = value;
  return row;
}

function renderAnalyticsReport(report, cases) {
  const { start, end, totals, events, sources, cards } = report;
  analyticsRange.textContent = `${start === end ? end : `${start} ~ ${end}`} · 한국 시간 · GA4`;
  analyticsTotals.replaceChildren(...[
    ['활성 사용자', totals.activeUsers, '명'],
    ['방문', totals.sessions, '건'],
    ['페이지 조회', totals.screenPageViews, '회'],
    ['카드 클릭', events.case_open, '회'],
  ].map(([label, value, unit]) => {
    const metric = document.createElement('div');
    const term = document.createElement('dt');
    const definition = document.createElement('dd');
    term.textContent = label;
    definition.textContent = formatCount(value, unit);
    metric.append(term, definition);
    return metric;
  }));
  analyticsActions.textContent = [
    `원문 클릭 ${formatCount(events.source_click, '회')}`,
    `검색 ${formatCount(events.case_search, '회')}`,
    `글쓰기 클릭 ${formatCount(events.case_write_click, '회')}`,
  ].join(' · ');

  analyticsSources.replaceChildren(...sources.map(({ source, sessions, cardClicks }) => {
    const label = source === '(direct) / (none)' ? '직접 방문 · 출처 미확인'
      : source === '(not set)' ? '출처 미확인' : source;
    return renderAnalyticsRow(label, [formatCount(sessions, '건'), formatCount(cardClicks, '회')]);
  }));
  if (!sources.length) {
    const row = analyticsSources.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 3;
    cell.textContent = '표시할 유입 기록이 없어요.';
  }

  const titles = new Map(cases.map(item => [item.id, item.title]));
  analyticsCards.replaceChildren(...(cards ?? []).map(({ id, clicks }) => {
    const title = titles.get(id);
    const label = title ? document.createElement('a') : `사례 ID · ${id}`;
    if (title) {
      label.href = `index.html#case/${encodeURIComponent(id)}`;
      label.className = 'analytics-link';
      label.textContent = title;
    }
    return renderAnalyticsRow(label, [formatCount(clicks, '회')]);
  }));
  analyticsCardTable.hidden = !cards?.length;
  analyticsCardsStatus.textContent = cards === null ? 'GA4에서 카드별 집계를 아직 불러올 수 없어요.'
    : !cards.length && events.case_open ? '사례 ID가 집계된 클릭이 아직 없어요.'
    : cards.length ? '사례 ID가 확인된 클릭 기준이에요.' : '표시할 카드 클릭이 없어요.';
}

async function loadAnalyticsReport(fetchReport, cases) {
  if (analyticsLoading) return;
  analyticsLoading = true;
  const days = analyticsForm.elements.days;
  const submit = analyticsForm.querySelector('button');
  days.disabled = submit.disabled = true;
  analyticsContent.hidden = true;
  analyticsRange.textContent = '';
  analyticsStatus.textContent = 'GA4 결산을 불러오고 있어요.';
  try {
    const report = await fetchReport(days.value);
    renderAnalyticsReport(report, cases);
    analyticsContent.hidden = false;
    analyticsStatus.textContent = report.limited
      ? 'GA4의 집계 제한으로 일부 숫자나 항목이 생략될 수 있어요.' : '';
  } catch (error) {
    analyticsStatus.textContent = error instanceof SyntaxError || error instanceof TypeError
      ? '결산을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.' : error.message;
  } finally {
    days.disabled = submit.disabled = false;
    analyticsLoading = false;
  }
}
