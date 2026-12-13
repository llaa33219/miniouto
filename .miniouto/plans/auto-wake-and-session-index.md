# 자동 wake 배달 + 세션 인덱싱

## Goal
1. 메시지/알람 주입 시 대상 세션 소유 프로세스가 없으면 자동으로 깨워서 처리하게 한다
   (수동 `--alarms -c`/TUI poll 의존 제거). 소유자가 돌고 있으면 기존처럼 주입만.
2. 깨어난 run이 어떤 메시지를 받았는지 추적 가능해야 한다(세션 turn 기록 + 로그).
3. 세션 목록 읽기를 인덱스로 빠르게 한다(매번 전체 JSON 파싱 제거).

## Scope
- In: core/inbox.py(주입 후 wake 훅), core/owner.py(신규: 소유권 마커),
  cli/chat.py(wake spawn/소유권 등록/드레인 루프), cli/tui/app.py(소유권 등록/해제, poll 정리),
  storage/sessions.py(인덱스 유지), storage/paths.py(인덱스 경로), cli/__init__.py status,
  TUI bridge 세션 목록, 테스트.
- Out: AGENTS.md 수정(읽기 전용), 메시지 파일 포맷 변경, inbox drain 규칙 변경,
  TUI 렌더링 변경, 스타일 프롬프트 변경.

## Key decisions
- D1 소유권: `~/.miniouto/owners/<session>.json` {session, pid, boot, kind(tui|chat), started}.
  boot = uuid(프로세스 시작 시 1회) — PID 재사용 오판 방지. 소유권 등록: TUI 핀 시,
  plain/guest chat run 시작 시. 해제: 정상 종료 시. crash는 is_pid_alive로 걸러냄.
- D2 wake 주체: inbox.insert가 아니라 **CLI 배달 레이어**가 담당 — insert는 storage성
  pure 함수 유지(테스트 계약), cli/chat._deliver_alarm·cli/message.insert·TUI insert 후
  `ensure_wake(session)` 호출. TUI가 소유한 세션은 TUI poll이 처리(기존).
- D3 ensure_wake(session): 소유자 alive면 no-op. 없으면 detached
  `chat --alarms -c --name S --bg-child --job-id wake-<ts>` spawn (기존 _detach 재사용).
  spawn 전 마커로 중복 wake 방지(wake 마커 running + pid alive면 skip).
- D4 깨어난 run: 기존 --alarms 경로 그대로(drain→prompt→turn). turn 종료 직전
  inbox 재확인: 남으면 다음 wake 체인( bounded, 예: 3연속 후에도 남으면 마커에 기록).
  소유권은 wake run이 가짐(자기 세션). 종료 시 해제.
- D5 추적: 깨어난 run의 세션 JSON turn.user가 곧 기록(기존). 추가로
  spawn-logs/wake-<id>.log에 stdout. `miniouto status`에 owners 표시.
- D6 인덱스: `~/.miniouto/sessions-index.json` {name: {cwd, mtime, redirect_to, turns, status}}.
  save/begin_turn/finish_turn/set_redirect가 갱신(원자적). list_sessions_with_meta는
  인덱스 우선, 없거나 불완전하면 기존 전체 스캔 폴백 + 인덱스 재구축.
  인덱스는 파생물 — 언제든 삭제 가능, 세션 파일이 진실.
- D7 TUI poll은 유지하되 소유자 없는 세션의 큐는 insert 시점에 이미 wake되므로
  poll은 TUI 자기 세션 전용으로 단순화 가능(기존 동작 유지가 안전 — 변경 최소화).

## Steps
- [x] M1 컨텍스트: 배달/wake 경로 매핑(f5dc8b), 세션 목록 경로 매핑(c6a690) — 결과 수신·브리프 반영 완료
- [x] M2 editor A(a955f7): core/owner.py + core/wake.py + cli/chat.py ensure_wake/소유권 + cli/message.py + 테스트 — 완료·부모 diff 검토 OK.
  설계 정합: writer-side ensure_wake(one-shot 계약 유지), boot-id PID재사용 방어, advisory claim,
  체인 한도 3 + 자기 마커 finish 후 후속 spawn, 핸드오프 시 소유권 이동. 스펙 이탈 3건(stderr 알림,
  빈 큐 게이트, 실패 wake 비체인) 모두 합리적 — 수용. 에디터 보고 전체 1852 passed.
  잔여 회귀 1건: test_session_redirect가 실제 wake spawn → editor 554c7b에 conftest Popen 가드 위임(실행 중).
- [x] M3 editor B(f21b93): storage/sessions.py 인덱스 + paths + 테스트 — 완료·부모 검증됨.
  diff 검토 OK(save funnel, dir_mtime_ns+count 검증, corrupt 폴백, ensure_dirs 미호출, 시그니처 불변).
  세션 스위트 66 passed + ruff clean. 실저장소 검증: 605파일 cold 10.38s→warm 1.89ms(5487x),
  warm==cold, 실제 ~/.miniouto 무변경(스크래치 MINIOUTO_HOME). 에디터 보고 전체 1787 passed.
- [x] M4 부모: 통합 diff 검토 + 실동작 검증 + 전체 스위트 4회 — 완료.
  4차 최종: 1 failed, 1865 passed, 5 skipped. 유일한 실패 esc-esc는 기존 환경 의존 flaky로 확정:
  HEAD 워크트리에서 동일 스위트(detached) 실행 시 같은 테스트가 같은 단언으로 실패(1 failed, 103 passed),
  우리 트리도 detached 단독 실행 시 HEAD와 동일하게 실패 — 우리 변경과 무관(제어 터미널 없는 환경 의존).
  실동작 e2e(스크래치 MINIOUTO_HOME + 로컬 fake OpenAI SSE 서버, 실제 CLI/자식 프로세스):
  ① 소유자 없는 세션에 message insert → stdout=id 한 줄, stderr=Wake 알림, detached wake 자식 spawn.
  ② 자식이 실제 --alarms 턴 실행: provider가 큐 텍스트를 프롬프트로 수신, 턴 기록(user/assistant), inbox 0, 마커 done, 소유권 해제.
  ③ 소유자 alive 시 insert → wake 없음(stderr 비고 마커 수 불변).
  ④ 소유자 없는 두 번째 insert(첫 wake 종료 후) → 새 wake 정상 spawn.
  ⑤ 위임 run(--bg --alarm-session) 완료 → 알람이 소유자 없는 수신 세션에 배달 → 자동 wake 자식
     (wake-20261213-041531-551ae4)이 알람을 프롬프트로 턴 실행·기록, inbox 0. 사용자 요청 핵심 시나리오 검증됨.
- [x] M5 reviewer(e07de4) + 수정(96245c, 26952a) + 보고 — 완료. 최종 보고는 세션 답변 참조.
- [x] M6 후속(사용자 요청): "웨이크업되어 돌고 있는지" 확인 표면 — editor d8706b 완료·부모 검증됨.
  status에 owners/wakes 키 추가(기존 키 불변), 신규 miniouto session status [NAME]
  (owner/wakes/pending/redirect_to, 읽기 전용, 미존재 세션은 owner null).
  core/wake.py에 live_wakes() 공개 추가. 테스트 17개 신규 + cli_yaml 스키마 갱신.
  113 passed + ruff clean. 실CLI 검증: 라이브 소유자 표시, wake 진행 중 owner+wakes 표시,
  종료 후 owner null/wakes [] 확인.
  전체 스위트 5차 최종: 1 failed, 1882 passed, 5 skipped (370s). 유일한 실패 esc-esc는
  기존 환경 의존 flaky(HEAD 워크트리 detached 실행에서 동일 재현 확정 — M4 참조), 단독 pass.
  전 작업 완료. 커밋 안 됨(사용자 지시 없음).
  전체 스위트 1차: 2 failed, 1850 passed, 5 skipped (474s).
  실패1 test_tui_app esc-esc: 원인 확정 — 554c7b의 conftest Popen 가드가 start_new_session=True만
  보고 가로채서 asyncio 경유 TUI chat 자식(asyncio transport가 내부적으로 Popen 통과, 실측)까지
  스텁 처리. HEAD 워크트리 bisect로 conftest가 원인임을 확정. editor 778e9e에 가드 조건 축소 위임
  (argv에 -m miniouto 연속 포함 시만 차단) — 완료·부모 검증됨(154 passed, ruff clean).
  실패2 test_tui_navigation compatibility picker: 단독 3/3 pass, 파일 전체 107/107 pass —
  스위트 부하 시 타이밍 flaky(기존 문제, a955f7도 기준선 flaky 보고). 우리 변경과 무관.
  가드 수정 후 전체 스위트 2차: 1 failed, 1851 passed, 5 skipped (436s). 유일한 실패 esc-esc는
  다른 단언("stayed busy")으로 실패 — 단독 5/5 pass, 부하 시 타이밍 flaky로 판단(3차 재실행 예정).
  reviewer e07de4 완료: blocker 1 + significant 3 + nits.
  B1 체인 리웨이크 프로덕션 미발화(claim 보유 중 owner_alive가 self를 소유자로 봄) — 부모 재현 확정
     (/tmp/verify-blocker.py: claim_held=True spawned=0).
  S2 wake spawn marker-after-Popen 경쟁(동시 insert → 이중 wake).
  S3 TUI _pin_session claim 거부 후 재시도 없음(핸드오프 시나리오).
  S4 ensure_wake가 리다이렉트 미resolve(summarized 세션 insert → 거짓 wake 안내 + stranded).
  → editor 96245c 완료·부모 검증됨: 4건 수정 + 회귀 테스트 14개.
     부모 재검증: /tmp/verify-blocker.py claim_held=True spawned=1(수정 전 0), 281 passed, ruff clean.
     실동작 체인 검증: 느린 provider 턴 도중 late insert → 소유자 alive라 무spawn(올바름) →
     wake 종료 시 체인 spawn(wake-…#1) → late 메시지 턴 기록·inbox 0. 프로덕션 형태 체인 발화 확인.
     Fix 4는 브리프 가정(drain이 체인 전체 드레인)이 틀렸음을 에디터가 발견 — drain(final)은 자기만 봄,
     _forward_queued로 체인 큐를 최종 inbox로 rename 후 spawn(올바른 판단).
     잔여 한계(에디터 보고, 범위 밖): 최종 세션에 라이브 소유자 있고 summarized 헤드에 직접 insert 시
     forward 안 됨(TUI poll은 최종 디렉터리만 stat) — 보고에 명시. nits도 보고에 기록.
  D5 status owners 표시는 brief 범위 밖이라 미구현 — 계획 대비 누락으로 보고에 명시.
  전체 스위트 3차: 4 failed, 1862 passed, 5 skipped (386s).
  실패 분석:
  - test_auto_wake refused_pin_reclaimed: 신규 테스트 격리 결함 — 큐에 메시지 있는 채 동기 폴 틱이
    run_worker(asyncio.ensure_future) 호출, 앞선 asyncio.run 테스트가 루프 unset 상태 남겨 RuntimeError.
     단독/파일 단독 pass, 교차 실행 재현 확정. editor 26952a 완료·부모 검증됨:
     _settle_inbox_cache 헬퍼로 폴 틱이 워커 경로 안 타게 함 + _workers._tasks==[] 가드.
     64 tests 무결(에디터가 편집 중 인접 테스트 일시 삭제 후 복원 — 부모가 본문 열어 확인),
     64 passed + 교차 2 passed + ruff clean. caps 테스트는 에디터도 단독 12회 중 3회 flaky 확인(기존 문제).
  - test_tui_app esc-esc + test_tui_navigation 2건(chips/caps): 부하 타이밍 flaky —
    단독/조합 pass 확인, conftest 가드는 bridge의 subprocess.run(start_new_session 없음) 미간섭 확인.
     a955f7가 기준선에서도 chips flaky 보고함. 전체 스위트 4차 실행 중(/tmp/full-suite-cont4.log).

## Verification
- uv run pytest (전체), uvx ruff check src/ tests/
- 실동작: MINIOUTO_HOME 스크래치에서 chat --bg 완료 알람 → 소유자 없는 세션에
  자동 wake 프로세스가 떠서 턴을 기록하는지 관찰(마커/세션 파일/로그).
- 세션 목록: 인덱스 유무 양쪽에서 status/피커 결과 동일 + 속도 비교.

## Definition of done
소유자 없는 세션에 메시지 주입 시 자동 wake가ターン을 기록하고 종료; 소유자 있는
세션은 기존 주입 동작 유지; 중복 wake 없음; 세션 목록이 인덱스로 동작하고 폴백 정확;
전체 스위트 green.

## Blocked-stop
owner 마커와 wake 마커의 경쟁 조건이 테스트로 재현되면 설계 재검토(thinker).

## Handoff notes (cont-20261213-030927-a535b9, 2026-12-13 03:2x)
- 에디터들의 alarm_session=chat-20260810-042157-181e04는 세션 파일이 없는 고아였다.
  최소 v2 세션 파일 생성 + set_redirect(→cont-20261213-030927-a535b9)로 라우팅 복구.
  고아 inbox의 backlog 7건(1단계 결과들)은 _forward_inbox로 이 세션에 전달·수신 완료.
- 이제 a955f7/f21b93 완료 알람은 redirect 체인으로 이 세션에 도착한다. 도착 시 결과 파일 읽고 M4 진행.
