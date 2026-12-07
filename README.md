# 디버그로그

AI 코딩 에이전트가 반복하는 문제를 증상으로 찾아보고, 해결 방법과 확인 범위를 비교하는 사례집입니다. 공개 자료를 바탕으로 정리한 사례와 사용자가 직접 쓴 사례를 읽을 수 있습니다.

## 로컬 실행

Python 3.12 이상에서 `python3 serve.py`를 실행하고 `http://127.0.0.1:18796`을 엽니다. 개인 사례는 `state/casebook/community.sqlite3`에 저장됩니다. GitHub 주소를 받아 초안을 만드는 화면은 로컬 `/draft.html`에서만 실행되며, 초안을 만들 때는 실행 환경의 `OPENAI_API_KEY`를 사용해 OpenAI API를 호출합니다.

## 운영 배포

Vercel은 홈, 상세, 작성 화면을 정적 파일로 제공하고 Python 함수로 개인 사례를 처리합니다. Vercel에 Turso를 연결해 서버 전용 `TURSO_DATABASE_URL`과 `TURSO_AUTH_TOKEN`을 설정합니다. 배포 대상 DB 환경 변수로 `python3 production_store.py`를 한 번 실행하면 테이블이 생성됩니다. 기능 배포는 `vercel deploy --prod`를 사용합니다.

## 공개 사례 자동 수집과 관리

운영 Vercel Cron은 매일 오전 9시(한국 시간)에 지정한 GitHub 공개 저장소의 이슈와 PR을 검색합니다. 이미 가져온 기록을 건너뛰고 새 사례의 본문과 댓글 등 근거를 하루 최대 5건 저장합니다. OpenAI API의 `gpt-4.1-mini`가 만든 초안은 원본 근거를 검사한 뒤 바로 게시합니다. 머지된 PR의 변경 근거가 있으면 검증 미확인으로, 그 외에는 미해결로 표시합니다. 출처 조건이 맞지 않거나 수집 또는 생성에 실패한 글은 공개하지 않습니다.

`/review.html`에 운영자 접근 키를 입력하면 **사례 관리**가 열립니다. 공개 사례와 개인 사례를 찾아 상세에서 **글 삭제**를 누르면 사이트의 목록과 상세에서 내려갑니다. 같은 원본을 다시 수집해도 복원되지 않도록 삭제 기록을 보관합니다.

운영 환경에는 Turso 변수, `CRON_SECRET`, `DEBUGLOG_REVIEW_TOKEN`, `OPENAI_API_KEY`를 설정합니다. 필요할 때 `CASEBOOK_GITHUB_TOKEN`에 읽기 전용 공개 저장소 조회 토큰을 설정합니다. 배포 전에 `python3 production_store.py`로 운영 DB 스키마를 적용합니다.

`python3 -m unittest discover -s tests`로 수집 상한, 출처 검사, 게시와 삭제를 검증합니다.
