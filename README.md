# 디버그로그

AI 코딩 에이전트가 반복하는 문제를 증상으로 찾아보고, 해결 방법과 확인 범위를 비교하는 사례집입니다. 공개 자료를 바탕으로 정리한 사례와 사용자가 직접 쓴 사례를 읽을 수 있습니다.

## 로컬 실행

Python 3.12 이상에서 `python3 serve.py`를 실행하고 `http://127.0.0.1:18796`을 엽니다. 개인 사례는 `state/casebook/community.sqlite3`에 저장됩니다. GitHub 주소를 받아 초안을 만드는 화면은 로컬 `/draft.html`에서만 실행되며, 초안을 만들 때는 실행 환경의 `OPENAI_API_KEY`를 사용해 OpenAI API를 호출합니다.

## 운영 배포

Vercel은 홈, 상세, 작성 화면을 정적 파일로 제공하고 Python 함수로 개인 사례를 처리합니다. Vercel에 Turso를 연결해 서버 전용 `TURSO_DATABASE_URL`과 `TURSO_AUTH_TOKEN`을 설정합니다. 배포 대상 DB 환경 변수로 `python3 production_store.py`를 한 번 실행하면 테이블이 생성됩니다. 기능 배포는 `vercel deploy --prod`를 사용합니다.

## 공개 사례 자동 수집과 검토

운영 Vercel Cron은 매일 오전 9시(한국 시간)에 지정한 GitHub 공개 저장소의 이슈와 PR을 검색합니다. 이미 수집된 기록과 MVP에 등록된 원본을 건너뛰고 새 사례의 본문과 댓글 등 근거를 하루 최대 5건 저장합니다. 초안은 OpenAI API의 `gpt-4.1-mini`로 생성합니다. 원문은 생성 실패 뒤에도 검토 화면에서 다시 사용할 수 있습니다.

`/review.html`에 운영자 접근 키를 입력하면 비공개 검토 대기열이 열립니다. 본문과 항목별 출처를 수정할 수 있으며, 해결 상태를 선택하고 **검토 완료 및 공개**를 눌러야 홈에 표시됩니다. LLM은 공개 여부를 결정하거나 링크를 생성할 권한이 없습니다.

운영 변수는 기존 Turso 값에 `CRON_SECRET`과 `DEBUGLOG_REVIEW_TOKEN`을 추가합니다. 서버 전용 `OPENAI_API_KEY`를 Vercel Production에 Secret으로 등록한 뒤 다시 배포합니다. 선택 변수 `CASEBOOK_GITHUB_TOKEN`에는 필요할 때 공개 저장소를 조회하는 읽기 전용 토큰을 설정합니다. 배포 전에 `python3 production_store.py`로 운영 DB 스키마를 적용합니다.

`python3 -m unittest discover -s tests`로 수집 상한과 승인 전 비공개 동작을 검증합니다.
