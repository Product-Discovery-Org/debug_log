const statuses = {
  verified: '해결 완료',
  unverified: '검증 미확인',
  open: '미해결',
};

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
