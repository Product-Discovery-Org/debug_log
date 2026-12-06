function text(value) {
  const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  return value.replace(/[&<>"']/g, character => entities[character]);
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

function caseDetailContent(item) {
  const changeHeading = { verified: '어떻게 해결했나', unverified: '바꾼 것', open: '시도한 것' }[item.status] || '바꾼 것 또는 시도한 것';
  const context = item.problem ? `<p>${text(item.problem)}</p>` : '';
  const aside = item.community ? '' : `<aside class="detail-aside">
        ${item.next ? `<section class="next-check"><h2>내 프로젝트에서 먼저 확인할 것</h2><p>${text(item.next)}</p></section>` : ''}
        <section class="sources"><h2>문제와 변경 원문</h2><ul>${item.contextSources.map(source => `<li>${sourceLink(source)}</li>`).join('')}</ul></section>
      </aside>`;
  return `
    <div class="detail-heading">
      <div class="detail-kicker">${item.status ? statusBadge(item) : '<span class="badge badge-pending">검토 대기</span>'}<span class="case-source">${caseSourceLabel(item)}</span></div>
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
    </article>`;
}
