# Style 본문 → 내장 skills 분리 + 상세화

## Goal
시스템 프롬프트에 모든 상세 지침을 담지 않고 작업별 skill로 분리(lazy-load).
각 style별 내장 skill 번들을 miniouto가 시드: ~/.miniouto/skills/<style>-skills/skills/<name>/SKILL.md.
짧게 적힌 지침은 상세 작업 지침이 필요한 곳이면 전부 섬세하게 확장.

## Scope
- In: default_style/*.md 5종 재작성(트리거+유지/분리), default_style/skills/<style>/ 하위 SKILL.md 번들(신규),
  storage/paths.py 시딩(번들 skills force-refresh), 테스트, docs(styles/skills/storage) + AGENTS.md 갱신.
- Out: rwe 지침 분리(실시간 상용 — style 유지), context-handoff 분리(알람 계약이 이미 텍스트에 있음 — 유지),
  위임 스케일 판단/원칙 분리(style 유지 — 상세 메커니즘만 skill), core/runtime.py 토큰 확장 변경(불필요 — {skills:} 재사용),
  버전 범프, 커밋(별도 지시 시).

## Key decisions
- D1 레이아웃: 소스는 src/miniouto/default_style/skills/<style>/<skill>/SKILL.md (패키지 동봉, 기존 wheel packages로 포함).
  시드는 ensure_dirs가 ~/.miniouto/skills/<style>-skills/skills/로 force-refresh(번들 style과 동일 정책: 내용 다를 때만 쓰기).
  사용자 추가 skill은 같은 루트에 공존(번들 이름만 갱신).
- D2 참조: 각 style 본문의 {skills:...}에 ~/.miniouto/skills/<style>-skills/skills 를 첫 루트로 추가(기존 로컬/글로벌 루트 유지).
  outo와 모든 role 본문에 동일 적용.
- D3 유지(모든 style 공통): identity, AGENTS.md 규칙+{file:AGENTS.md}, size ladder/coverage/질문 정책,
  위임 원칙+스케일 판단, 하드블록, 루프 동작/커뮤니케이션, rwe 전체, context-handoff 전체.
- D4 분리+상세화(outo 공통): web-research(다중 엔진/Computer 검색/동적 로딩/결과 읽기까지 완성),
  computer-gui, delegation-mechanics(커맨드 해부/bg 워크플로/병렬/브리프 6섹션/재시도), verification(실서피스 검증 절차).
- D5 role별 맞춤 skill: 각 role 본문은 lean identity+규칙 유지, 상세 작업 지침을 role skill로:
  file-picker→file-discovery, code-searcher→code-search, directory-lister→repo-mapping,
  researcher(-web/-docs)→web-research(+docs-research), thinker/deep-thinker→design-analysis,
  plan-architect→plan-authoring, context-pruner→context-pruning, commander→validation-command,
  editor→implementation-craft, reviewer/code-reviewer→code-review, spec-checker→spec-checking,
  validator→verification, doc-writer→doc-writing, doc-reviewer→doc-review.
  같은 성격의 skill은 style 간 이름 통일하되 내용은 그 style의 규율에 맞게.
- D6 트리거: 각 유지 섹션 말미(또는 해당 지점)에 "이 상황엔 <skill> SKILL.md를 읽고 진행" 명시.
  role 본문에도 "작업 시작 시 <role-skill>을 읽어라" 명시. 카탈로그만 있고 트리거 없으면 안 읽음(사용자 지시).
- D7 coding.md/default.md는 미니멀 철학 — 최소 분리(web-research만, coding은 delegation 상세도 축약 유지).
  판단: coding.md는 이미 43줄로 충분히 작아 분리 실익 없음 → skills 번들 없이现状 유지하되 web-research만 추가?
  → 결정: coding/default도 web-research + computer-guidance(default만) 최소 번들. coding은 web-research 1개.
- D8 SKILL.md 규격: frontmatter name+description(트리거가 보이는 description — "언제 읽어야 하는지" 포함),
  본문 markdown. name은 디렉터리명과 일치. hidden 아님.

## Steps
- [x] M1 시딩 인프라(9fc666): 완료·부모 검증됨(9 passed, ruff clean, 변이 검증). 번들 부재 시 no-op,
  내용 다를 때만 쓰기, 사용자 추가 보존, supporting 파일 동기화.
- [x] M2 coding-work(da2b7c): 완료·부모 검증됨. 번들 11개 1692줄. outo 48677→49147(+470자 —
  트리거가 옮긴 분량보다 김, 카탈로그 3.6KB 매 턴 주입. 실익은 117KB 상세 lazy-load).
  rwe/context/hard-blocks byte-identical 확인. 트리거 13곳. 118 passed.
  에디터 해석 수용: Background runs 결정표는 테스트가 본문에 요구하므로 유지(병렬/브리프/재시도만 skill).
  researcher role은 전용 skill 없이 web-research 트리거(브리프 목록에 없었음 — 수용).
  플랜 완료조건 "프롬프트 길이 감소"는 이 style에서 미충족 — 유지 우선 지시의 필연, 보고에 명시.
- [x] M3 coding-pro(a5f801): 완료·부모 검증됨. 번들 9개 1614줄. outo 428→361줄(−711자, 유지 목록이
  84%라 축소폭 작음 — 설계상 필연, 에디터 정직 보고). rwe/context byte-identical 확인.
  트리거 섹션별 명시(web/computer/delegation/verification+5 role). 38+17 passed.
  에디터 발견: 브라우저가 실제 프로필 읽음(sandbox 아님) → computer-gui에 반영.
  축소폭 판단: 유지 목록 재검토는 별도 결정 사항(사용자 지시대로 유지 우선).
- [x] M4 coding-ultra(ae0480): 완료·부모 검증됨. 번들 21개 2762줄. outo 733→540줄(−26.3%),
  69443→62741B(−9.7%). 유지 섹션 21개 byte-identical 확인(rwe/context/hard-blocks/Background runs).
  16 role 트리거. 127 passed. 44개 번들 전부 규격 준수(name=dir, desc 한 줄).
  에디터 ~/.miniouto 일시 변경 보고→복구 확인(이후 ensure_dirs 재시드, 정상).
- [x] M5 coding/default(c83144): 완료·부모 검증됨. web-research 359줄(실측 엔진 폴백 반영),
  computer-gui 228줄. 본문 최소 변경+트리거. 양립 불가 테스트(test_style_guidance 리터럴)는
  부모가 PROJECT_LOCAL_SKILLS를 suffix 검사로 수정(의도 유지: 프로젝트 로컬이 글로벌보다 먼저).
  default.md의 틀린 문구(Only you have this tool) 부모가 수정. 120 passed.
  시딩+카탈로그 실측: 번들 첫 순서 노출 확인. coding outo 4476→4665(트리거 추가), default 10487→10303.
- [x] M6 부모: 통합 검증 완료. 전체 스위트 1891 passed, 5 skipped, 1 failed(기존 환경 의존
  esc-esc flaky — HEAD detached 재현 확정, 무관). ruff clean. 44개 번들 규격 준수.
  유지 섹션 byte-identical 확인. 시딩/카탈로그 실측. 관련 스위트 179 passed.
  outo_raw: default 10487, coding 4476, coding-work 48677, coding-pro 37881, coding-ultra 68809.
- [x] M7 문서 갱신(d7f18e + 부모 마무리): AGENTS.md/docs 5종 + 부모가 stale 서술 정리
  (17 roles→16, 번들 예외 모르는 skills-live-outside 서술 5곳 갱신). 커밋 안 됨(지시 없음).
- [x] M8 중복 정리(819957, 사용자 지적): 전수 대조로 A유형(report 템플릿 본문+skill 양쪽) 11건 발견→
  skill에서 제거, 본문 단독 보유(계약). D유형 coding-ultra L4 전략 3줄 본문에서 제거.
  coding-pro DDG 줄은 테스트 고정 리터럴이라 유지. 재대조 A=0. 186 passed, ruff clean.
  남은 중복은 허용 유형: 위임 커맨드 리터럴(self-contained), Background runs 행동 규범(매 턴 필요),
  공유 하드룰 한 줄, roster 설명. 탐지기 27건은 대부분 휴리스틱 오탐(실질 1줄).
  보호 섹션 byte-identical 재확인.
- [x] M9 페르소나 제거(9d267b + 부모, 사용자 지적): 13개 skill 첫 문단의 role identity 복제 제거
  (coding-work 7, coding-pro 5, coding-ultra deep-analysis 1) → 작업 설명 한 줄로 교체.
  부모가 coding-ultra 추가 4건(implementation-craft/design-analysis/code-review/spec-checking) 직접 정리.
  최종 전수: 페르소나 진술 0건, A유형 중복 0건. 120 passed, ruff clean.
  남은 you are 용법은 일반 영어(looking for/driving/done 등) — 페르소나 아님.
- [x] M10 agent-communication 스킬(56b0c9, 사용자 요청): 3개 style에 신규 301줄씩.
  위임 통신/동등 에이전트 간/서브에이전트 간/외부 에이전트/공통 규율 8섹션.
  delegation-mechanics 참조 트리거+본문 트리거 추가. 번들 47개. 120 passed, ruff clean.
  오염 스캔: 검출 2건은 의도된 rwe hex 예시(오염 아님) 확인. 에디터 자체 실수 복구 검증.
- [x] M11 skill 품질 리뷰(34fe96)+수정(60474b+부모): major 5+minor 다수+nit 수정, 회귀 테스트 16개,
  변이 검증 18/18. 부모가 잔여 3건 직접 수정(coding-work web-research /tmp, pro thinker ask 명확화,
  ultra validation-command/test-verification 문체 통일)+테스트에 coding-work 추가.
  이동 품질 양호(트리거→skill 전부 일치, 누락 지침 없음). 202 passed, ruff clean, 페르소나 0, 오염 0.
  번들 47개 수치 문서 갱신 완료.
- [x] M12 self-injection 섹션(8c1c20, 사용자 요청): agent-communication §9 추가(75줄, 3개 style 동일).
  타이밍 규칙/cron/폭주 함정(MAX_REWAKE_CHAIN=3, 4연속)/토큰 의존/알람 관계/확인.
  에디터가 부모 브리프 오류 발견·실측 수정: 자기 턴 Bash insert는 마지막 도구 호출이어도
  최종 LLM 호출 직전 BEFORE_LLM_CALL이 드레인 → 같은 턴에 붙음. 깨우려면 턴 밖 주체
  (nohup/--bg 자식/cron)에 insert 위임해야 함. 부모가 coreouto agent.py 루프로 재확인.
  토큰 의존: 스킬은 확장 안 됨, {this_session} 리터럴+본문에서 복사 명시(§9.4). 136 passed.
- [x] M13 git-commit-craft(0288b4+부모): 커밋 실행 절차 스킬 3개 style 228줄. 하드블록 본문 유지+트리거.
  문서 수치 47→50 갱신. 커밋 569b491.
- [ ] M14 작업 스킬 5개 신규(사용자 요청): deep-research/experimentation/debugging/performance-analysis/migration-upgrade.
  coding-work(558899) 완료·검증됨(633줄, 번들 18개, 쓰레기 복구 확인, 보호 섹션 byte-identical).
  coding-pro(a3019a) 완료·검증됨(723줄, 번들 16개, 커맨드 실측, 보호 섹션 byte-identical).
  coding-ultra(b31a99) 완료·검증됨(916줄, 번들 28개, 레이어 트리거, 커맨드 실측·오류 수정).
  부모가 ultra/debugging bare git stash 경고 문구 수정. 총 65개 번들(work 18/pro 16/ultra 28/coding 1/default 2).
  문서 수치 부모 일괄 갱신 완료(65개, 784714B/11055줄). 202 passed, ruff clean, 삭제 0줄.
  전체 스위트 최종 실행 중(/tmp/full-suite-skills3.log). 커밋 대기.

## Verification
- uv run pytest (전체), uvx ruff check src/ tests/
- 실측: 각 style의 outo 프롬프트 조립(expand_prompt_tokens) 전후 길이 비교 — 본문 축소 확인.
- 시딩 실측: 스크래치 MINIOUTO_HOME에서 ensure_dirs → ~/.miniouto/skills/<style>-skills/skills/ 생성 확인.
- 카탈로그 실측: {skills:...} 확장에 번들 skill들이 name+description으로 나타나는지.

## Definition of done
5개 style이 트리거+유지 본문으로 재작성, role별 skill 번들 시드, 카탈로그에 번들 노출,
rwe/context/위임판단은 본문 유지, 전체 스위트 green, 프롬프트 길이 실측 감소.

## Blocked-stop
시딩이 사용자 커스텀 skill을 덮어쓰면 설계 재검토(번들 이름만 갱신해야 함).