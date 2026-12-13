# TUI 입력 개선 + 자동 wake/세션 인덱스 — session tui-20261212-200342-0590d0 summary
(2026-12-13, status: COMPLETE — 전체 완료·검증됨. 최종 상태는 .miniouto/plans/auto-wake-and-session-index.md 참조.
전체 스위트 최종 1865 passed, 5 skipped, 1 failed(기존 환경 의존 flaky — HEAD에서도 동일 재현 확정).
커밋 안 됨(사용자 지시 없음). 잔여 한계/니트는 플랜 M5 섹션과 최종 보고 참조.)

## 1. Background & Goal (Why)
사용자 요청 3건(한국어):
1. **[완료]** TUI 공급자 등록 시 API key 입력 모달에서 붙여넣기가 채팅 입력창으로 새는 버그 수정 + 채팅 입력창에 브라우저급 편집 키(Shift+화살표 선택, 경계에서 위/아래→문서 처음/끝, Home/End, Ctrl 조합, 선택 치환/삭제/복사 등).
2. **[진행 중]** 알람/메시지 자동 활성화: 지금은 수동 wake(TUI poll/`chat --alarms -c`)에 의존해 메시지가 쌓이거나 무시됨. 새 규칙: 주입 시 대상 세션 소유 프로세스가 돌고 있으면 기존처럼 주입만, 없으면 자동으로 detached wake run을 띄워 큐 처리 후 종료. 깨어난 run이 어떤 메시지를 받았는지 추적 가능해야 함. "알람 왔는지 폴링"은 불필요해짐.
3. **[진행 중]** 세션 인덱싱: 목록 읽기가 매번 전체 세션 JSON 파싱이라 느림(실측 601파일/807MB).

**중요 소유자 지시(되돌리기 금지)**: 입력 포커스에서도 **plain Home/End는 로그 스크롤 유지**. 에디터는 Ctrl/Shift 조합만 가져감(Ctrl+Home/End 문서 처음/끝, Shift+Home/End 줄 선택, Shift+PageUp/Down 선택 페이징). plain PageUp/Down도 로그 스크롤 유지.

## 2. Current State (What)
### Done (1단계, 전부 검증됨, 커밋 안 됨)
- src/miniouto/cli/tui/pt.py — TextState에 insert_text(개행→스페이스, 탭→4스페이스, 선택 치환), selection/selected_text/select_all/clear_selection, _anchor, modifier-aware named edits(Shift 선택 확장, Ctrl 워드), _kill_word anchor 정리
- src/miniouto/cli/tui/widgets.py — ChatInput에 _anchor 선택, Shift 확장 이동, 경계 Up/Down→문서 처음/끝(_move_row/_caret_row 통일: 논리줄 끝 캐럿은 그 줄 마지막 행, 소프트랩 경계는 다음 행 유지), Ctrl+Home/End, Ctrl+A/K/U/W, 선택 치환/삭제, handle_paste CRLF 정규화+빈 paste 선택 삭제, _selected_runs 반전 하이라이트
- src/miniouto/cli/tui/modals.py — Modal.handle_paste 기본 swallow(True), TextInput/TextInputModal.handle_paste 체인, _split_on_selection 반전, DEFAULT_KEY_BINDINGS 갱신(Home/End="scroll the log to top / bottom", Ctrl+Home/End·Shift+Home/End 행 추가, Ctrl+Shift+C 중복 정리), KEYS_MAX_ROWS=24(키 팝업은 고정 목록이라 LIST_MAX_ROWS=20 대신 사용, render()에서 isinstance 분기)
- src/miniouto/cli/tui/app.py — _route_paste 모달 우선(getattr 방어, 없으면 swallow), action_copy_text 모달 선택→채팅 선택→로그 선택 순서(_modal_selection_text/_drop_modal_selection), handle_key에 입력 포커스+ctrl/shift 조합만 에디터로 라우팅(약 1842행, SIM102 준수 단일 if)
- tests/test_tui_{pt,widgets,app,modals}.py — 신규 테스트 다수(선택/경계/붙여넣기/라우팅/하이라이트/키 팝업 문구)
- 검증: 전체 스위트 `uv run pytest -q -p no:randomly` → **1787 passed, 5 skipped**; `uvx ruff check src/ tests/` → All checks passed; 헤드리스+실pty 드라이버 통과(/tmp/tui-input-pty-check.py, /tmp/tui-input-pty-real.py — 둘 다 "OK")

### In progress (2단계)
- **editor a955f7 (자동 wake)** — 실행 중. 소유: 신규 core/owner.py(소유권 마커 owners/<session>.json {session,pid,boot,kind,started}, boot=프로세스당 uuid로 PID 재사용 방지), 신규 core/wake.py(ensure_wake: owner_alive면 no-op, 세션 파일 없으면 no-op, running wake 마커 있으면 no-op, 아니면 detached `chat --alarms -c --name S --bg-child --job-id wake-<ts>-<hex>` spawn), cli/chat.py(_deliver_alarm insert 후 ensure_wake, run 시작/종료 시 claim/release, wake run 종료 전 재드레인 체인 3회 한도), cli/message.py(insert 후 ensure_wake, source=tui kind=user는 생략), cli/tui/app.py(_pin_session claim/run_tui finally release만, poll 로직 변경 금지), tests/test_auto_wake.py
- **editor f21b93 (세션 인덱스)** — 실행 중. 소유: storage/paths.py(SESSION_INDEX_FILE=ROOT/"sessions-index.json"), storage/sessions.py(save 직후 인덱스 갱신 best-effort, list_sessions_with_meta 인덱스 우선+dir_mtime_ns 검증+불일치/부재/corrupt 시 전체 스캔 폴백+재구축, ensure_dirs 호출 금지 유지, 시그니처 불변), tests/test_session_index.py
- 두 에디터 파일 소유권 비중첩(A는 storage/sessions.py·paths.py 금지, B는 core/owner·wake·cli/chat·message·tui/app 금지)
- 결과 파일: ~/.miniouto/subagent-results/a955f7-2026-12-13-02-57.md, f21b93-2026-12-13-02-57.md
- 마커: ~/.miniouto/spawn-logs/{a955f7,f21b93}.json, 로그 .log
- **두 에디터의 alarm_session은 chat-20260810-042157-181e04** — 원래 세션 파일이 없는 고아라 알람이 갇힐 상태였음. cont 세션에서 최소 v2 파일 생성 + set_redirect(→cont-20261213-030927-a535b9)로 라우팅 복구 완료(2026-12-13 03:2x). 고아 inbox backlog 7건(1단계 리뷰/수정/서처 결과)은 전달·수신 완료 — 전부 처리된 건(리뷰 지적은 14cc9a가 수정, 526 green 확인됨). 완료 알림 도착 시 결과 파일 읽고 통합 검증(M4).

### Blockers
없음. 에디터 완료 대기.

## 3. Key Decisions & Rationale
- **plain Home/End=로그 스크롤 유지(소유자 명시 지시)**: 되돌리기 금지. 에디터는 Ctrl/Shift 조합만. 키 팝업 문구도 이에 맞춤.
- 붙여넣기 라우팅은 키와 동일 규칙(모달 우선, 모달 없으면 swallow) — 모달은 화면 전체 소유.
- 선택 모델은 anchor..cursor, 정렬 프로퍼티. 비shift 이동은 선택 해제, 워드/문서 점프는 유지(브라우저 관례). Enter 제출은 원문 그대로(치환 없음).
- _caret_row/_move_row 통일: 논리줄 끝(\n 위/문서 끝) 캐럿은 그 줄 마지막 행, 소프트랩 경계는 다음 행(기존 계약 테스트 유지).
- 자동 wake: 소유권 마커(pid+boot)로 생존 판정, ensure_wake는 **주입한 CLI 쪽**이 호출(inbox.insert는 pure 유지). TUI 소유 세션은 기존 poll이 처리(ensure_wake는 owner_alive라 no-op). 수동 --alarms 문법 불변.
- 세션 인덱스는 파생물(세션 파일이 진실), dir_mtime_ns로 생성/삭제 감지, save가 내용 갱신, corrupt/부재 시 폴백 재구축. 읽기 전용 계약(ensure_dirs 금지) 유지.
- 기존 테스트 간섭: test_tui_pt.py가 전역 테마를 복원 없이 바꿔 무작위 순서에서 테마 테스트 9건 간헐 실패 — **HEAD에서도 재현되는 기존 문제**, 우리 변경 무관. 순서 고정(-p no:randomly)에선 전부 통과.

## 4. Next Steps
1. **첫 액션**: a955f7/f21b93 완료 알림 확인(마커 status). 도착하면 결과 파일 rwe read.
2. 각 에디터 diff 검토(git diff) + 재현 검증(자동 wake: 소유자 없는 세션에 insert→wake spawn 관찰, 인덱스: 목록 속도/정확성).
3. 전체 스위트 `uv run pytest -q -p no:randomly` + `uvx ruff check src/ tests/`.
4. 실동작 검증: MINIOUTO_HOME 스크래치에서 chat --bg 완료 알람→자동 wake→턴 기록 관찰.
5. 필요 시 reviewer 1명(통합 diff correctness).
6. 플랜(.miniouto/plans/auto-wake-and-session-index.md) 갱신/완료 처리 + 사용자 보고.

## 5. Gotchas & Verification
- 검증 명령: `uv run pytest -q -p no:randomly`(전체, ~7분), `uvx ruff check src/ tests/`, `uv run pytest tests/test_tui_pt.py tests/test_tui_widgets.py tests/test_tui_app.py tests/test_tui_modals.py -q`(526 passed 기준)
- pty 드라이버: /tmp/tui-input-pty-check.py(헤드리스), /tmp/tui-input-pty-real.py(실키). **pty는 winsize 설정 필수**(0x0이면 앱이 빈 화면), 터미널 쿼리 응답 필요(\x1b[5n→\x1b[0n 등). 드라이버에 이미 구현됨.
- rwe edit: OLD는 fresh read에서 verbatim, 주소는 **hex**. `-`는 stdin에서 읽음(파일 경로 인자 아님 — 경로 주면 문자열 그대로 삽입됨, 두 번 당함). NEW를 파일로 쓰고 `< file`로 stdin 전달.
- 무작위 순서 테마 실패 9건은 기존 문제(건드리지 말 것).
- 서브에이전트 완료 알림은 즉시 안 올 수 있음 — 마커 status로 확인하되 폴링 금지, 알림 대기.
- tests/test_chat_wakeup.py가 one-shot self-wake 금지 계약 고정 — ensure_wake는 주입자가 spawn하므로 충돌 없어야 함.

## 6. File Map
- src/miniouto/cli/tui/{pt,widgets,modals,app}.py — 1단계 변경(완료)
- tests/test_tui_{pt,widgets,app,modals}.py — 1단계 테스트(완료)
- .miniouto/plans/tui-input-browser-keys.md — 1단계 플랜(완료 기록)
- .miniouto/plans/auto-wake-and-session-index.md — 2단계 플랜(진행)
- core/owner.py, core/wake.py, tests/test_auto_wake.py — a955f7 생성 예정
- storage/paths.py, storage/sessions.py, tests/test_session_index.py — f21b93 수정 예정
- /tmp/tui-input-pty-check.py, /tmp/tui-input-pty-real.py — 검증 드라이버

## 7. Original Brief & Contract
사용자 원문(요약): "tui 공급자 등록 시 api key입력할때 붙여넣기 하면 채팅창에 붙여넣어지는 문제 해결해주고, tui에 채팅창에 쉬프트 누르고 화살표 하거나, 위 아래 화살표로 더이상 이동할 줄이 없으면 가장 앞, 가장 뒤로 이동하거나 등등 해서 실제 입력란(브라우저 기능 기준)에 쓸 수 있는 여러 기능들을 쓸 수 있게 해줘."
추가: "입력 포커스에서도 홈 엔드가 로그 스크롤은 지금도 유지해줘"
추가: "알람 관련해서 수정 필요함. 지금은 수동 활성화 해야하는데, 그냥 자동이 나은거같음. miniouto -> 메시지 주입이나 완료 알람 반환 -> 반환 대상 세션으로 전송 -> 그 세션을 소유한 miniouto가 돌고 있으면 지금처럼 주입 / 안 돌고 있다면 알아서 돌려서 실행시킴 -> 메시지를 받은 miniouto가 작업을 하고 종료됨. 수동 활성화는 메시지가 너무 쌓이거나 무시되는 경우가 많아져서 자동 활성화로 바꾸는게 나은듯. 어떤 세션의 miniouto가 갑자기 살아나서 메시지를 받았는지 알아낼 방법이 필요하긴 함. 알림이 왔는지 알아내는건 오히려 소용없어지고. 하는 김에 세션 인덱싱도 좀 하게 해라. 지금 뭐 하나하나 읽는지 세션 읽는 속도가 느려터졌어"
계약: 이 세션은 outo(위임자). 에디터 a955f7/f21b93의 alarm_session=chat-20260810-042157-181e04, return 파일 위 경로. 커밋 금지(사용자 지시 없음).
