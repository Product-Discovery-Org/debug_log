# 디버그로그

- **AI 에이전트** (`/#ai`)에서 개발, 마케팅, 조사·기획, 영업·서비스 운영의 사례를 찾습니다. 기존 코딩 사례 검색, 상태 필터, 개인 사례와 `#case/<id>` 주소는 그대로 사용할 수 있습니다.
- **홍보** (`/`, `/#launch`)에서는 작성자가 남긴 원문을 따라 출시 전후에 무슨 글을 올렸는지 봅니다. 각 단계에 날짜·순서, 본문이나 영상의 구성, 링크 위치나 요청한 행동, 원문을 붙입니다. 조회, 유입, 첫 다운로드, 가입, 실사용은 서로 다른 지표입니다.
- 편집 사례에는 행동, 관측 결과, 측정 기간, 집계 대상·모수, 확인 범위, 원문을 표시합니다. **0건**은 관측된 결과, **미공개**는 공개 원문에 없는 값, **미확인**은 효과나 귀속을 확인하지 못한 경우, **미실행**은 하지 않은 시도입니다. 운영·팀 보고와 연구 벤치마크는 각각 해당 범위에서만 읽어야 합니다.

편집 사례와 개별 원문 주소는 `exploration_seeds.json`에, 기존 코딩 사례는 `seed_cases.json`에 있습니다. 홍보 영역의 편집 사례는 작성자 계정의 게시물을 날짜순으로 읽고 작성합니다. 게시물이 열리지 않으면 작성자 본인이 남긴 수기나 캡처를 확인해 출처를 표시합니다. 게시물별 조회와 기간 전체 설치처럼 범위가 다른 수치는 따로 표시합니다. `archived`로 표시된 사례는 목록에서 제외하며 기존 상세 주소에서는 계속 읽을 수 있습니다.

## 로컬 실행

Python 3.12 이상에서 `python3 serve.py`를 실행한 뒤 `http://127.0.0.1:18796`을 엽니다. 로컬 개인 사례는 `state/casebook/community.sqlite3`에 저장됩니다. GitHub 주소를 받아 초안을 만드는 `/draft.html`은 로컬 전용이며, 초안 생성에 실행 환경의 `OPENAI_API_KEY`를 사용합니다.

## 운영 배포

기존 Vercel `debug-log` 프로젝트는 정적 화면과 Python API를 배포합니다. 검증한 릴리스 커밋의 파일을 배포합니다. 기존 프로젝트가 연결된 CLI에서는 `vercel deploy --prod`를 사용하고, API로 배포할 때는 기존 프로젝트 ID와 production 대상을 명시합니다. 새 프로젝트나 새 데이터베이스는 필요하지 않습니다.

기존 서버 변수는 `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `CRON_SECRET`, `DEBUGLOG_REVIEW_TOKEN`, `OPENAI_API_KEY`입니다. GitHub 조회에 필요하면 `CASEBOOK_GITHUB_TOKEN`(공개 저장소 읽기 전용)을 사용합니다. 기존 기본 스키마를 처음 준비할 때만 해당 DB 환경에서 `python3 production_store.py`를 실행합니다. 외부 후보 테이블은 첫 수집이나 프로젝트 공개 때, 추가 과정 테이블은 기존 사례에 처음 원문을 추가할 때 생성합니다.

`/review.html`의 **유입 결산**은 [Google Analytics Data API](https://developers.google.com/analytics/devguides/reporting/data/v1/quickstart)로 한국 시간 기준 오늘·최근 7일·최근 30일을 조회합니다. GA4 속성 `568161443`의 뷰어 권한을 가진 전용 서비스 계정 JSON을 Vercel 서버 비밀 변수 `DEBUGLOG_GA4_SERVICE_ACCOUNT`에 저장합니다. 카드별 집계에는 이벤트 범위 맞춤 측정기준 `case_id`가 필요합니다.

## 수집과 운영자 검토

Vercel Cron의 기존 `/api/crawl`은 매일 한국 시간 오전 9시에 수집 경로를 독립 실행합니다.

1. **기존 GitHub 수집**은 지정한 공개 저장소의 이슈·PR을 조회하고 최대 5건까지 근거를 저장합니다. `gpt-4.1-mini`로 만든 초안은 기존 근거·게시 규칙을 그대로 따릅니다.
2. **외부 공개 피드**는 다음 RSS·Atom 피드의 제목과 원문 링크를 수집합니다. 허용 목록 및 링크 규칙은 `external_cases.py`에 있습니다.

   | 출처 | 공개 피드 | 받아들이는 원문 주소 |
   | --- | --- | --- |
   | 요기요 기술블로그 | [공개 피드](https://techblog.yogiyo.co.kr/feed) | 같은 호스트의 Medium 글 ID |
   | 디프만 블로그 | [공개 피드](https://depromeet.medium.com/feed) | 같은 호스트의 Medium 글 ID |
   | 판단의 기록 | [공개 피드](https://yjcoding.tistory.com/rss) | 같은 호스트의 숫자 글 번호 |
   | Fadongkwon Soft | [공개 Atom](https://fadongkwon.com/feed.xml) | 같은 호스트의 한국어 게시물 |
   | 오뚝이 개발자 | [공개 RSS](https://rriver2.tistory.com/rss) | 같은 호스트에서 앱 개발·출시와 관련된 글 |

외부 수집은 일자별 한 번, 최대 5요청·피드당 후보 최대 10건을 처리합니다. 요청당 5초 타임아웃, 피드 256 KiB 상한(오뚝이 개발자는 2 MiB), 링크 2,048자·제목 160자 상한을 둡니다. 오뚝이 개발자는 최신 최대 30개 항목의 제목과 카테고리에서 관련 글을 찾습니다. 피드 요청은 허용 목록에서만 이루어지며 리디렉션, DTD, 외부 엔티티는 허용하지 않습니다. 쿼리와 프래그먼트를 제거하고 출처와 글 ID로 중복을 판정합니다. 초기 사례, 이미 검토한 원문, 사례의 과정에 연결한 블로그 글은 대기 목록에 중복 등록되지 않습니다. 일부 피드가 실패해도 나머지를 처리하고 기존 자료를 보존합니다.

`/review.html`에서 기존 운영자 접근 키로 **외부 사례 검토 대기**를 엽니다. 블로그 후보를 검토하거나 **원문 링크로 새 프로젝트 작성**을 열어 시작할 수 있습니다. 홍보 편집 폼에서 **과정 추가**를 눌러 개발·출시·홍보 단계와 실제로 한 행동, 게시일, 원문 주소를 입력합니다. 이후 원문을 찾으면 **게시된 사례** 목록에서 해당 프로젝트를 열고 **과정에 원문 추가**를 사용합니다. 공개 상세는 블로그, Threads, Instagram 게시물·릴스 원문을 같은 사례에 날짜순으로 표시합니다.

원문 링크 직접 등록에는 Threads 계정이나 API 토큰이 필요 없습니다. 수치가 공개되지 않았으면 미공개, 효과를 검증할 수 없으면 미확인으로 남깁니다. 검토 대기에 있는 후보는 **검토 완료 및 공개**를 눌러 게시합니다. 관련 없는 후보는 제외할 수 있고, 게시된 사례를 삭제해도 수집으로 복원되지 않습니다.

### 출시 수기에서 Threads 원문 수집

`launch_recaps.py`에 프로젝트별 개발자 수기 주소, 작성자 계정, 수기에 근거한 사례 내용을 등록합니다. 정기 수집과 관리자 **출시 수기 수집 및 공개**는 등록한 수기에서 같은 작성자의 Threads 게시물 링크를 모아 공개 목록에 바로 반영합니다. 기존 프로젝트는 상세에 원문을 연결합니다. 등록한 첫 수기 주소로 프로젝트를 식별하고, Threads 게시물 ID로 도메인·계정명·추적 쿼리가 다른 주소를 한 번만 표시합니다. 등록을 제외했거나 삭제한 사례는 재수집으로 복원되지 않습니다.

결과에는 공개된 측정 기간과 지표를 씁니다. 게시일이 불명확하면 미확인으로 표시하고, 조회·다운로드·결제는 각 지표로 기록합니다. Threads 로그인이나 API 토큰은 필요하지 않습니다.

### Threads 공식 검색

`THREADS_ACCESS_TOKEN`이 설정된 운영 환경에서 Meta의 [키워드 검색 API](https://developers.facebook.com/documentation/threads/keyword-search)를 사용합니다. `1인개발`, `1인 개발`, `앱 출시`, `베타 모집`을 최근 3일 범위에서 최신순으로 검색합니다. 실행당 최대 4요청과 후보 최대 20건을 처리하고 한 작성자의 후보는 최대 2건만 넣습니다. 팔로워 수나 계정 게시물 목록 API는 사용하지 않습니다. 운영자 검토 대기에 원문 URL과 작성자·검색어를 표시하고 게시물 본문이나 이미지는 복사하지 않습니다. 개인 브라우저 세션과 쿠키는 사용하지 않습니다.

1. [Meta 개발자 대시보드](https://developers.facebook.com/apps/)에서 디버그로그 앱을 만들고 [Access the Threads API](https://developers.facebook.com/documentation/threads/get-started/create-an-app) 사용 사례를 추가합니다. 개인 프로필 대신 프로젝트 운영용 Threads 프로필을 인증합니다. 개발 단계에서 필요하면 해당 프로필을 앱 테스트 역할에 추가합니다.
2. Meta가 요구하는 앱 설정과 사업 확인을 완료하고, [App Review](https://developers.facebook.com/docs/resp-plat-initiatives/app-review/introduction/)에서 `threads_keyword_search`의 공개 검색 사용을 요청합니다. API 호출에 기본 권한 `threads_basic`도 필요합니다. 심사 설명에는 “운영자가 개발 사례 후보의 원문 링크를 찾고 확인합니다. 공개 사이트에는 운영자가 작성한 사례와 원문 링크가 표시됩니다”라고 적습니다. **Threads 후보 가져오기**에서 검색하고 결과를 검토하는 화면을 기록합니다. 승인 전 테스트 결과는 인증한 프로필이 직접 게시한 글로 제한됩니다. 심사 테스트에는 운영자 접근 키 대신 분리된 테스트 환경의 접근 수단을 사용합니다.
3. 운영 프로필의 [Threads 장기 사용자 토큰](https://developers.facebook.com/documentation/threads/get-started/long-lived-tokens)을 발급합니다. Vercel의 `debug-log` 프로젝트에서 Production 서버 비밀 `THREADS_ACCESS_TOKEN`으로 직접 저장하고 다시 배포합니다. 이후 `/review.html`의 **Threads 후보 가져오기**로 실행하고 다른 작성자의 후보가 들어오는지 확인합니다. 이 버튼과 정기 수집은 같은 한국 시간 기준 일일 실행 기록을 공유합니다.

장기 토큰은 60일 유효하며, 만료 전 갱신한 값으로 Vercel 비밀을 교체하고 다시 배포합니다. 토큰 값과 앱 시크릿은 코드, 브라우저 화면, 로그에 기록하지 않습니다. 토큰 미설정, 권한 오류, 한도 오류가 발생해도 블로그와 GitHub 수집은 계속 동작합니다.

## 검증

- `python3 -m unittest discover -s tests` — 수집 경로, 상한·허용 출처, 중복 제거, 부분 실패, 외부 검토 및 삭제를 검증합니다.
- `python3 external_cases.py --check` — 다섯 공개 피드의 연결·파싱을 확인합니다. 저장하거나 게시하지 않습니다.
- Playwright와 Chromium이 설치된 환경에서 `python3 tests/browser_smoke.py` — 임시 SQLite로 두 탐색 영역, 기존 상세 경로, 검색·작성, 운영자 검토·삭제를 브라우저에서 검증합니다. `--base-url https://debug-log-phi.vercel.app`을 붙이면 운영에서는 읽기 검증만 합니다.
