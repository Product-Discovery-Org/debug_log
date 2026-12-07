function followerCount(value) {
  const match = value?.match(/팔로워(?:가|이|는|도)?\s*(?:약\s*)?([\d,]+(?:\.\d+)?)\s*(만\s*)?명/u);
  return match ? Number(match[1].replaceAll(',', '')) * (match[2] ? 10000 : 1) : null;
}

function promotionSituation(query) {
  const phrase = promotionText(query);
  const followers = followerCount(query);
  const lowFollowers = /팔로워(?:가|이|는|도)?\s*(?:(?:아직|거의)\s*)*(?:적|없)|소규모\s*계정/u.test(phrase);
  const zeroReplies = /댓글\s*(?:이|은|도)?\s*0\s*(?:개|건|$)/u.test(phrase);
  const fewReplies = zeroReplies || /댓글\s*(?:이|은|도)?\s*(?:거의\s*)?(?:안\s*달|없|적)/u.test(phrase);
  const lowReaction = /(?:반응|좋아요)(?:이|가|은|도)?\s*(?:거의\s*)?(?:없|적|안\s*나)|무반응/u.test(phrase);
  const installGap = /설치\s*(?:가|는|도)?\s*(?:거의\s*)?(?:안\s*(?:돼|되|나|이어)|없|0)|설치\s*로\s*(?:안\s*이어|이어지지)/u.test(phrase);
  const first = /(?:첫|처음)\s*(?:홍보\s*)?(?:글|게시물|포스트)|처음\s*(?:어떻게\s*)?(?:홍보|알려)/u.test(phrase);
  const followup = /(?:다음|후속|두\s*번째)\s*(?:홍보|글|게시물)/u.test(phrase);
  if (!(fewReplies || lowReaction || lowFollowers || followers !== null || installGap || first || followup)) return null;

  return {
    followers, lowFollowers, zeroReplies, fewReplies, lowReaction, installGap, first, followup,
    channel: phrase.match(/\b(threads|instagram)\b/u)?.[1],
    video: /영상|시연|촬영|화면\s*녹화|데모/u.test(phrase),
  };
}

function lowReactionMatch(item, query) {
  const result = item.result ?? '';
  const counts = [...result.matchAll(/(?:댓글|답글)(?:이|은|는)?\s*(\d+)\s*(?:개|건)/gu)];
  const replies = /(?:아직\s*)?(?:댓글|답글)이\s*(?:없다고|없었다|없었|달리지 않았)/u.test(result)
    ? 0 : Math.min(...counts.map(match => Number(match[1])));
  if (replies === 0) return { score: 16, reason: '답글 0개가 확인된 글' };
  if (!query.zeroReplies && replies <= 2) return { score: 12, reason: `답글 ${replies}개가 기록된 글` };
  if (!query.lowReaction || query.zeroReplies) return null;

  const lowViews = (item.metrics ?? []).find(metric => metric.kind === 'views'
    && hasObservedValue(metric) && /^(?:[1-4]?\d|50)회$/u.test(metricValue(metric)));
  return lowViews ? { score: 10, reason: `${lowViews.label} ${metricValue(lowViews)}` } : null;
}

function followerMatch(item, query) {
  const count = followerCount([item.situation, item.denominator, item.scope].filter(Boolean).join(' '));
  if (count === null) return null;
  const target = query.followers;
  const difference = target === null ? 0 : Math.abs(count - target);
  const range = Math.max(50, target / 2);
  if (target === null ? count > 100 : difference > range) return null;
  return { score: 12 + (target === null ? 0 : 1 - difference / range),
    reason: `팔로워 ${count.toLocaleString('ko-KR')}명으로 기록된 계정` };
}

function installGapMatch(item) {
  const metrics = item.metrics ?? [];
  const downloadZero = metrics.find(metric => metric.kind === 'download' && metric.state === 'zero');
  if (downloadZero) return { score: 16, reason: `${downloadZero.label} 0건` };
  const storeClickZero = metrics.find(metric => metric.kind === 'acquisition' && metric.state === 'zero'
    && /스토어.*클릭/u.test(metric.label));
  if (storeClickZero) return { score: 13, reason: `${storeClickZero.label} 0건` };
  return null;
}

function matchPromotionSituation(item, query) {
  const promotionSteps = [item.title, item.action, ...(item.timeline ?? []).flatMap(step => [step.title, step.detail])]
    .filter(Boolean).join(' ');
  const reaction = (query.fewReplies || query.lowReaction) && lowReactionMatch(item, query);
  if (query.zeroReplies && !reaction) return { score: 0 };
  const matches = [
    reaction,
    query.installGap && installGapMatch(item),
    (query.lowFollowers || query.followers !== null) && followerMatch(item, query),
    query.first && launchTopicsByKey.first(item) && { score: 10, reason: '첫 홍보 글을 올린 과정이 있음' },
    query.followup && launchTopicsByKey.followup(item) && { score: 10, reason: '첫 글 이후 후속 홍보 과정이 있음' },
  ].filter(Boolean);
  if (!matches.length) return { score: 0 };

  let contextScore = 0;
  if (query.channel) {
    const sourceUrls = [item.source?.[1], ...(item.timeline ?? []).flatMap(step => step.sources.map(([, url]) => url))];
    if (promotionText([caseSearchText(item), ...sourceUrls].join(' ')).includes(query.channel)) contextScore += 3;
  }
  const sameFormat = query.video && /영상|시연|촬영|화면\s*녹화|데모/u.test(promotionSteps);
  if (sameFormat) contextScore += 7;
  const reasons = matches.sort((a, b) => b.score - a.score).map(match => match.reason);
  if (sameFormat) reasons.push('영상·시연을 올린 사례');
  // Meeting another requested condition matters more than matching a channel or format.
  return { score: matches.reduce((total, match) => total + match.score, contextScore + matches.length * 20),
    reason: reasons.slice(0, 2).join(' · ') };
}
