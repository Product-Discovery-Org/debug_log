function text(value) {
  const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  return value.replace(/[&<>"']/g, character => entities[character]);
}

function statusBadge(item) {
  return `<span class="badge badge-${item.status}">${statuses[item.status]}</span>`;
}

function caseSourceLabel(item) {
  if (item.area === 'launch') return item.community ? '직접 등록' : '수집 사례';
  return item.community ? '개인 사례' : '공개 사례';
}

function launchOrigin(item) {
  return `<span class="launch-origin${item.community ? ' is-submitted' : ''}">${caseSourceLabel(item)}</span>`;
}

function caseMetadata(item) {
  const value = item.community ? item.tool : item.project;
  const label = item.community ? '사용 환경 ' : '';
  return value ? `<p class="metadata">${label}${text(value)}</p>` : '';
}

function sourceLink([label, url], submitted = false) {
  if (!/^https:\/\/[^\s]+$/iu.test(url)) return text(label);
  const rel = submitted ? 'ugc nofollow noopener noreferrer' : 'noopener noreferrer';
  return `<a class="source-link" href="${text(url)}" target="_blank" rel="${rel}">${text(label)}<span class="outbound" aria-hidden="true">↗</span><span class="sr-only"> (새 탭)</span></a>`;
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

function caseDetailContent(item) {
  if (isPromotionSubmission(item)) return promotionSubmissionDetail(item);
  if (item.metrics) return explorationDetail(item);
  const changeHeading = { verified: '어떻게 해결했나', unverified: '바꾼 것', open: '시도한 것' }[item.status];
  const context = item.problem ? `<p>${text(item.problem)}</p>` : '';
  const aside = item.community ? '' : `<aside class="detail-aside">
        ${item.next ? `<section class="next-check"><h2>내 프로젝트에서 먼저 확인할 것</h2><p>${text(item.next)}</p></section>` : ''}
        <section class="sources"><h2>문제와 변경 원문</h2><ul>${item.contextSources.map(source => `<li>${sourceLink(source)}</li>`).join('')}</ul></section>
      </aside>`;
  return `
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
          ${measurementContext(item, '별도 기록 없음')}
        </section>
      </div>
      <section class="story-section story-limit"><h2>남은 문제</h2><p>${text(item.limit)}</p>${item.followUp ? sourceLink(item.followUp) : sectionSources(item.sourcesBySection?.remaining)}</section>
      ${aside}
    </article>`;
}

const promotionDetailJumps = `
  <nav class="detail-jumps" aria-label="홍보 사례 바로가기">
    <button type="button" data-detail-jump="action">홍보 과정</button>
    <button type="button" data-detail-jump="result">결과</button>
    <button type="button" data-detail-jump="source">원문</button>
  </nav>`;

function promotionSubmissionDetail(item) {
  return `
    <div class="detail-heading">
      <div class="detail-kicker">${launchOrigin(item)}<span class="case-source">${text(item.project)}</span></div>
      <h1 id="case-title" tabindex="-1">${text(item.title)}</h1>
    </div>
    ${promotionDetailJumps}
    <article class="case-story" aria-label="사례 내용">
      <div class="detail-outcome">
        <section class="story-section result-change" data-detail-section="action"><h2>실제로 한 일</h2><p>${text(item.action)}</p></section>
        <section class="story-section story-evidence result-proof" data-detail-section="result"><h2>작성자가 남긴 결과</h2><p>${text(item.result)}</p></section>
      </div>
      <section class="sources" data-detail-section="source">
        <h2>홍보 원문과 서비스</h2>
        <ul class="section-sources">
          <li>${sourceLink(item.source, true)}</li>
          <li>${sourceLink(['서비스 방문', item.serviceUrl], true)}</li>
        </ul>
      </section>
    </article>`;
}

function measurementContext(item, missing) {
  return `<dl class="measurement-context">
    <div><dt>측정 기간</dt><dd>${text(item.period || missing)}</dd></div>
    <div><dt>집계 대상·모수</dt><dd>${text(item.denominator || missing)}</dd></div>
  </dl>`;
}

function explorationDetail(item) {
  const outcome = `<section class="story-section story-evidence result-proof" data-detail-section="result"><h2>관측한 결과</h2><p>${text(item.result)}</p></section>`;
  const sequence = item.timeline ? `
    <section class="story-section" data-detail-section="action">
      <h2>${item.timeline.some(step => step.stage) ? '개발·출시·홍보 과정' : '어떤 글을 어떤 순서로 올렸나'}</h2>
      <ol class="promotion-timeline">
        ${item.timeline.map(step => `
          <li>
            <span class="promotion-date">${text(step.date)}</span>
            ${step.stage ? `<span class="category-tag">${text(launchStages[step.stage])}</span>` : ''}
            <h3>${text(step.title)}</h3>
            <p>${text(step.detail)}</p>
            ${sectionSources(step.sources)}
          </li>`).join('')}
      </ol>
    </section>
    ${item.takeaway ? `<section class="story-section"><h2>내 홍보에 적용한다면</h2><p>${text(item.takeaway)}</p></section>` : ''}
    ${outcome}` : `
    <div class="detail-outcome">
      <section class="story-section result-change" data-detail-section="action"><h2>실제로 한 일</h2><p>${text(item.action)}</p></section>
      ${outcome}
    </div>`;
  return `
    <div class="detail-heading">
      <div class="detail-kicker">${item.area === 'launch' ? launchOrigin(item) : ''}<span class="category-tag">${text(caseCategoryLabel(item))}</span><span class="case-source">${text(item.project)}</span></div>
      <h1 id="case-title" tabindex="-1">${text(item.title)}</h1>
    </div>
    ${item.area === 'launch' ? promotionDetailJumps : ''}
    <article class="case-story" aria-label="사례 내용">
      <section class="story-section case-context"><h2>어떤 상황이었나</h2><p>${text(item.situation)}</p></section>
      ${sequence}
      <section class="story-section">
        <h2>결과 지표</h2>
        <dl class="metric-ledger">
          ${item.metrics.map(metric => `<div class="metric-row"><dt><span class="metric-kind">${text(metricKinds[metric.kind])}</span><span>${text(metric.label)}</span></dt>
            <dd><strong class="metric-tag metric-${metric.state}">${text(metricValue(metric))}</strong></dd></div>`).join('')}
        </dl>
        ${measurementContext(item)}
      </section>
      <section class="story-section story-limit"><h2>어디까지 확인했나</h2><p>${text(item.scope)}</p></section>
      <section class="sources" data-detail-section="source"><h2>원문</h2>${sourceLink(item.source)}${sectionSources(item.references)}</section>
    </article>`;
}
