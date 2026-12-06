# 디버그로그

AI 코딩 에이전트가 반복하는 문제를 증상으로 찾아보고, 해결 방법과 확인 범위를 비교하는 사례집입니다. 공개 자료를 바탕으로 정리한 사례와 사용자가 직접 쓴 사례를 읽을 수 있습니다.

## 로컬 실행

Python 3.12 이상에서 `python3 serve.py`를 실행하고 `http://127.0.0.1:18796`을 엽니다. 개인 사례는 `state/casebook/community.sqlite3`에 저장됩니다. GitHub 주소를 받아 초안을 만드는 화면은 로컬 `/draft.html`에서만 실행되며, 초안 생성에는 로그인한 Codex CLI가 필요합니다.

## 운영 배포

Vercel은 홈, 상세, 작성 화면을 정적 파일로 제공하고 Python 함수로 개인 사례를 처리합니다. Vercel에 Turso를 연결해 서버 전용 `TURSO_DATABASE_URL`과 `TURSO_AUTH_TOKEN`을 설정합니다. 배포 대상 DB 환경 변수로 `python3 production_store.py`를 한 번 실행하면 테이블이 생성됩니다. 기능 배포는 `vercel deploy --prod`를 사용합니다.
