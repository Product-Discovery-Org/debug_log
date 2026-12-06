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

const cases = [
  {
    id: 'verification-gate',
    topic: '검증 누락',
    project: 'oh-my-codex',
    region: '국내',
    status: 'verified',
    title: '검증 근거 없이 완료로 넘어감',
    cardSummary: '코드 변경에 검증 근거가 없으면 팀 작업이 검증 단계에 남도록 바꿨어요.',
    keywords: '검증 없는 완료 검증 증거 근거 테스트 안 했는데 완료라고 해요 테스트 안 돌리고 완료 테스트를 안 돌렸는데 완료됐어요 테스트 안 돌림 테스트 누락 테스트 없이 완료 완료라고만 함 허위 완료 실행 안 함 로그 CI codex',
    situation: '팀 에이전트가 코드를 바꾼 뒤, 검증 근거를 남기지 않아도 작업이 완료 처리됐어요.',
    change: '검증 근거가 없으면 검증 단계에 남김',
    evidence: '완료 상태 전환을 회귀 테스트로 확인',
    remaining: '보고 내용과 실제 실행 로그의 일치 여부 미확인',
    problem: '검증 함수는 테스트에서만 호출됐어요. 실제 작업을 완료 처리할 때는 검증 결과를 확인하지 않았어요.',
    fix: '팀 작업의 완료 판정에 검증 단계를 연결했다. 코드 변경 작업에서 정해진 형태의 근거가 없으면 팀이 team-verify 단계에 머물게 했다.',
    fixSource: ['수정 PR #351', 'https://github.com/Yeachan-Heo/oh-my-codex/pull/351'],
    checks: [
      {
        method: '회귀 테스트',
        scope: '검증 근거가 없으면 검증 단계에 남고, 근거를 추가하면 작업이 완료되는지 확인했다.',
        source: ['변경된 테스트 보기', 'https://github.com/Yeachan-Heo/oh-my-codex/pull/351/files'],
      },
    ],
    limit: '제출한 근거와 실제 명령 실행 기록이 일치하는지는 공개 검증 범위에서 확인되지 않았다.',
    next: '팀 에이전트가 검증 결과를 비운 채 완료를 보고했을 때 작업 상태가 바뀌는지 확인해 보세요.',
    contextSources: [
      ['문제 이슈 #298', 'https://github.com/Yeachan-Heo/oh-my-codex/issues/298'],
    ],
  },
  {
    id: 'model-prompt',
    topic: '모델 전환',
    project: 'oh-my-openagent',
    region: '국내',
    status: 'verified',
    title: '모델을 바꿔도 이전 모델 지침이 들어감',
    cardSummary: '화면에서 선택한 모델에 맞춰 시스템 프롬프트 전체를 다시 만들도록 바꿨어요.',
    keywords: '모델을 바꿨는데 이전 모델 지침이 나와요 모델 바꿨는데 프롬프트 그대로 모델 변경 모델 전환 모델 교체 예전 지시 프롬프트 이전 지침 설정 시스템 프롬프트 open code opencode TUI',
    situation: 'OpenCode 터미널 화면에서 설정 파일과 다른 모델을 골라도 처음 등록한 모델의 전용 지침이 남았어요.',
    change: '현재 모델에 맞춰 시스템 프롬프트를 다시 구성',
    evidence: '제보자 로컬 재검증',
    remaining: '같은 모델에서 연속 요청 시 별도 문제가 제보됨',
    problem: '첫 수정 뒤에도 실제 화면에서 같은 증상이 나타나 변경을 되돌렸어요.',
    fix: '기존 프롬프트의 한 줄을 교체하는 방식에서, 현재 선택된 모델에 맞춰 시스템 프롬프트 전체를 다시 구성하는 방식으로 바꿨다.',
    fixSource: ['수정 PR #5359', 'https://github.com/code-yeongyu/oh-my-openagent/pull/5359'],
    checks: [
      {
        method: '제보자 재검증',
        scope: '최초 제보자가 변경 리비전을 직접 빌드해 화면에서 고른 모델의 지침이 적용되는지 확인했다.',
        source: ['제보자 댓글', 'https://github.com/code-yeongyu/oh-my-openagent/pull/5359#issuecomment-4728410724'],
      },
    ],
    limit: '같은 모델로 연속 요청을 보낼 때 프롬프트가 바뀐다는 별도 제보가 있다. 후속 이슈는 2026년 12월 6일 확인 당시 열린 상태였다.',
    next: '설정 파일과 화면에서 서로 다른 모델을 고른 뒤, 실제 요청에 들어간 시스템 지침이 어느 모델 것인지 대조해 보세요.',
    followUp: ['후속 제보 #5578', 'https://github.com/code-yeongyu/oh-my-openagent/issues/5578'],
    contextSources: [
      ['문제 이슈 #5297', 'https://github.com/code-yeongyu/oh-my-openagent/issues/5297'],
      ['첫 수정 #5316', 'https://github.com/code-yeongyu/oh-my-openagent/pull/5316'],
      ['되돌림 #5361', 'https://github.com/code-yeongyu/oh-my-openagent/pull/5361'],
    ],
  },
  {
    id: 'wrong-directory',
    topic: '파일 위치',
    project: 'first-fluke/oh-my-agent',
    region: '국내',
    status: 'verified',
    title: '에이전트가 헬퍼를 엉뚱한 폴더에 만듦',
    cardSummary: '저장소 전용 지침을 남기고, 코드가 들어갈 위치를 자동 검사로 확인하도록 바꿨어요.',
    keywords: '잘못된 폴더 경로 틀림 엉뚱한 파일 폴더가 엉뚱해요 잘못된 위치 디렉터리 파일 저장 파일 생성 위치 폴더에 만들어요 다른 경로 헬퍼 퍼스트 플루크 first fluke agents.md codex',
    situation: '에이전트가 Codex 전용 폴더(cli/vendors/codex/)에 넣어야 할 새 헬퍼를 다른 위치에 만들었어요.',
    change: '저장소 전용 규칙을 남기고 자동 검사를 추가',
    evidence: '0/3회 → 3/3회 · 목표 경로',
    remaining: '다른 과제와 저장소에서의 효과 미확인',
    problem: '기존 지침으로 같은 작업을 세 번 실행했는데, 세 번 모두 지정한 폴더에 넣지 못했어요.',
    fix: '범용 안내와 중복 문서를 줄이고 저장소 전용 규칙을 남겼다. 자동으로 판정할 수 있는 규칙은 코드 검사와 회귀 테스트로 옮겼다.',
    fixSource: ['수정 PR #1104', 'https://github.com/first-fluke/oh-my-agent/pull/1104'],
    checks: [
      {
        method: '팀 비교 실험',
        scope: '같은 과제를 조건별로 세 번씩 실행했다. 목표 경로에 구현한 횟수는 기존 지침 0/3회, 저장소 전용 규칙 3/3회, 루트 지침만 사용한 경우 2/3회였다.',
        source: ['PR 본문의 실험표', 'https://github.com/first-fluke/oh-my-agent/pull/1104'],
      },
    ],
    limit: '공개 비교는 과제 한 가지에 한정된다. 다른 과제나 저장소에서의 효과, 장기 재발 여부는 확인되지 않았다.',
    next: '에이전트가 자주 어기는 경로 규칙 하나를 골라, 지침을 바꾸기 전후에 같은 작업의 생성 경로를 비교해 보세요.',
    contextSources: [
      ['변경 파일', 'https://github.com/first-fluke/oh-my-agent/pull/1104/files'],
    ],
  },
];
