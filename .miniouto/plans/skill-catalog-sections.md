# 스킬 카탈로그 섹션 분리 + 하드코딩 경로 제거

## Goal
1. 카탈로그를 스타일/프로젝트/전역 3섹션으로 분리 나열 (우선순위: 스타일 > 프로젝트 > 전역).
2. 하드코딩 경로 제거 — 카탈로그는 이름만, style/스킬 본문은 이름만 참조.
3. {skills} 토큰이 현재 style 번들 루트를 자동 포함 (본문 하드코딩 불필요).
4. skill show/get_skill이 번들 루트도 검색.

## Key decisions
- D1 {skills} 토큰: expand_prompt_tokens가 style을 _replace_skills_token 클로저에 전달.
  _resolve_skill_roots(arg, style): 번들 루트(STYLE_SKILLS_DIR/<style>-skills/skills)를 첫 루트로 자동 포함.
  bare {skills} = 번들 + 기본 2루트. {skills:dirs} = 번들 + 지정 루트. 번들 루트 없으면 스킵.
  style 본문은 {skills} 또는 {skills:./skills,./.agents/skills,~/.agents/skills}로 경로 하드코딩 제거.
- D2 _skills_catalog(roots): 루트를 유형 분류 — STYLE_SKILLS_DIR 하위=style, INVOCATION_CWD 하위=project,
  나머지(글로벌)=global. 섹션 헤더에 실제 경로 한 번만, 항목은 "- name: description" (경로 접미사 제거).
  섹션 순서: style, project, global. 빈 섹션 생략. 같은 이름이 여러 루트에 있으면 각 섹션에 나열.
- D3 style 본문/스킬의 ~/.miniouto/skills/... 하드코딩 64곳 → 이름만 참조로 변경.
  트리거는 "read the `X` skill" 형태. 경로가 필요하면 섹션 헤더가 알려줌.
- D4 get_skill/skill show: 번들 루트도 검색 (현재 style 컨텍스트 없으므로 모든 번들 루트 검색 또는
 STYLE_SKILLS_DIR 하위 전부). 우선순위: 스타일 번들 > 프로젝트 > 전역.
- D5 테스트: 카탈로그 섹션 분리/순서/이름만, 토큰 자동 번들 포함, 경로 하드코딩 0건, skill show 번들 검색.

## Steps
- [x] M1+M2 인프라(9df3ba): 완료·부모 검증됨(221 passed). 카탈로그 3섹션(Style/Project/Global,
  이름만, 헤더에 경로), 토큰 자동 번들 포함(style 클로저), get_skill/skill show 번들 검색.
  skill list는 기본 루트만 유지(계약). MINIOUTO_HOME 추종 실측 확인.
- [x] M2 get_skill/skill show 번들 검색(9df3ba 겸용): 완료.
- [ ] M3 하드코딩 제거: coding/default 부모 직접 완료(각 2곳→0).
  coding-pro(5fe607) 완료(9곳→0, 189 passed). coding-ultra(6108aa) 완료(20곳+스킬 1→0, 189 passed).
  coding-work(6a2462) 완료(33출현→0, 189 passed). 전 style 하드코딩 0건 확인.
  첫 시도 f8c43c는 브리프 셸 이스케이프 손상으로 중단→파일 기반 재릴리스.
- [x] M3 하드코딩 제거 전체 완료: 64곳→0. 221 passed.
- [ ] M4 부모 통합 검증: 전체 스위트 실행 중(/tmp/full-suite-catalog.log). 문서 에디터 dd2de3 실행 중.
- [ ] M5 문서 갱신 + 커밋

## Verification
- uv run pytest 전체, ruff
- 실측: 카탈로그 3섹션 분리, 이름만, MINIOUTO_HOME 변경 시 경로 추종
- 하드코딩 grep 0건

## Definition of done
카탈로그 섹션 분리+이름만, 본문 하드코딩 0, 토큰 자동 번들, skill show 번들 검색, 스위트 green.