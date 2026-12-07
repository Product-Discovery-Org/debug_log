const statuses = {
  verified: '해결 완료',
  unverified: '검증 미확인',
  open: '미해결',
};

const areaCategories = {
  ai: { development: '개발', marketing: '마케팅', research: '조사·기획', 'sales-ops': '영업 운영', operations: '서비스 운영' },
  launch: { team: '팀', solo: '1인 개발', creator: '개인 운영', service: '서비스 운영' },
};

const launchStages = { development: '개발', launch: '출시', promotion: '홍보' };

const metricKinds = {
  views: '조회', acquisition: '유입·신규', download: '다운로드·설치',
  signup: '가입', usage: '실사용', sales: '판매·주문', operations: '운영', benchmark: '벤치마크',
};

const metricStates = {
  reported: '원문 보고', zero: '0건·0명 등', undisclosed: '미공개', unverified: '미확인', 'not-run': '미실행',
};

function caseArea(item) { return item?.area || 'ai'; }
function isPromotionSubmission(item) { return item.community && item.area === 'launch' && Boolean(item.serviceUrl); }
function caseCategory(item) { return item.category || 'development'; }
function caseCategoryLabel(item) { return areaCategories[caseArea(item)][caseCategory(item)]; }
function metricValue(metric) {
  if (metric.state === 'reported') return metric.value;
  if (metric.state === 'zero') return metric.kind === 'views' ? '0회' : '0건';
  return metricStates[metric.state];
}

function cardExcerpt(value, limit = 100) {
  const compact = value.trim().replace(/\s+/gu, ' ');
  const characters = [...compact];
  if (characters.length <= limit) return compact;
  const visible = characters.slice(0, limit - 1).join('').trimEnd();
  const boundary = visible.lastIndexOf(' ');
  return `${boundary >= limit * .75 ? visible.slice(0, boundary) : visible}…`;
}

function suggestedCardSummary(situation) {
  const line = situation.trim().split(/\r?\n/u, 1)[0];
  const sentence = line.match(/^.*?[.!?。！？](?=\s|$)/u)?.[0];
  return cardExcerpt(sentence ?? line);
}
