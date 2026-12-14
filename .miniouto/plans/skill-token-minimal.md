# 스킬 토큰 미니멀리즘 복원

## Goal
사용자 지시: 토큰은 지정 디렉토리 스킬만 나열. 암묵적 번들 추가/섹션 헤더 반환 금지(미니멀리즘 위반 복원).
1. {skills:DIR} = 하나의 디렉토리만. 여러 개 동시 할당은 비권장, 여러 개면 앞이 우선.
2. {miniouto-home} 중첩 토큰 = 동적 MINIOUTO_HOME 경로. {skills:{miniouto-home}/skills/...}로 경로 문제 해결.
3. 카탈로그는 순수 목록만(#/## 헤더 금지). 섹션 구조는 style 본문에 문단으로 명시, 각 문단에 토큰 따로.

## Key decisions
- D1 {miniouto-home} → str(paths.ROOT). expand_prompt_tokens에서 skills 패스 **전에** 치환
  (plain replace). 그러면 {skills:{miniouto-home}/...}가 {skills:/abs/...}가 되어 기존 파서 처리.
  중첩 파싱 불필요. {miniouto-home}은 어디든 쓸 수 있는 일반 경로 토큰.
- D2 _resolve_skill_roots: 자동 번들 포함 제거. arg 없으면 default_roots(기존). arg 있으면 지정 루트만.
  여러 개(쉼표)는 허용하되 앞이 우선(기존 순서 유지), 비권장은 문서/주석에.
- D3 _skills_catalog: 섹션 헤더(_SKILL_SECTIONS) 제거. 순수 목록 "- name: description"만.
  헤더 "# Available Skills" + 읽기 지침은 유지(카탈로그 안내). 경로 접미사: 단일 루트면 없음,
  여러 루트면 출처 표시(기존 동작 복원). style_bundle_root/_SKILL_SECTIONS 삭제 또는 미사용.
- D4 style 본문: Skills 섹션을 Style/Project/Global 문단으로 명시하고 각 문단에 토큰 따로:
  Style: {skills:{miniouto-home}/skills/<style>-skills/skills}
  Project: {skills:./skills} 와 {skills:./.agents/skills} (또는 하나)
  Global: {skills:~/.agents/skills}
  각 문단이 섹션 제목/설명을 본문에 직접 보유. 토큰은 목록만 반환.
- D5 get_skill/skill show 번들 검색은 유지(이름으로 접근 — 별개 기능, 미니멀리즘과 무관).
- D6 테스트: 토큰 단일 디렉토리, {miniouto-home} 치환, 카탈로그 헤더 없음, 본문 섹션 구조.

## Steps
- [x] M1 인프라(89e6cb): 완료·부모 검증됨(224 passed). {miniouto-home} 동적 치환(file stash 후 skills 전),
  자동 번들/섹션 헤더/우선순위 안내문 제거, 순수 목록만. style_bundle_root/_SKILL_SECTIONS 삭제.
  주의: M2 전까지 번들 스킬 카탈로그에서 빠짐 — M2 전 커밋 금지.
- [x] M2 본문 전체 완료: coding/default 부모 직접, ultra(b882be)/work(b7dde9)/pro(098f53) 에디터.
  전 style 병합 토큰 0, {miniouto-home} 사용, 섹션 문단+단일 루트 토큰 구조.
  실측: 본문이 섹션 제목 보유, 토큰은 순수 목록만, MINIOUTO_HOME 추종.
- [ ] M3 테스트 갱신: 부모가 PROJECT_LOCAL_SKILLS 단언을 단일 루트 토큰 순서 단언으로 갱신(통과).
  work 에디터가 test_coding_work_skills_paragraphs.py 8개 추가. 241 passed, ruff clean.
  전체 스위트 실행 중(/tmp/full-suite-minimal.log). 문서 에디터 8a4f57 실행 중.
- [ ] M4 문서 갱신 + 커밋

## Verification
- uv run pytest 전체, ruff
- 실측: {skills:DIR} 단일 목록, {miniouto-home} 동적, 카탈로그 #헤더 없음, 본문 섹션 문단

## Definition of done
토큰 단일 디렉토리+순수 목록, {miniouto-home} 동적, 본문 섹션 명시, 암묵적 동작 0, 스위트 green.