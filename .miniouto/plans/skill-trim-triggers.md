# 본문 지침 축약 + 스킬 참조 보강 + ./skills 제거

## Goal (사용자 지시)
1. Web search 섹션 curl 지침 제거 → web-research/deep-research 스킬 참조만.
2. working set 섹션 상세 플랜 형식 → 간단히 + plan-authoring 스킬 참조.
3. plan-authoring 스킬 신규 (coding-work/pro, ultra엔 있음).
4. 각 섹션에 스킬 이름 트리거 보강.
5. Project skills에서 {skills:./skills} 제거 (./.agents/skills 유지).

## Steps
- [x] coding/default ./skills 제거 (부모 직접).
- [x] work/pro/ultra 에디터 완료: 웹검색 축약+working set 축약+plan-authoring 신규(work/pro)+트리거 보강.
- [x] 전 style ./skills 제거(부모): 토큰 0건, Project 제목 복원(ultra), 테스트 갱신.
  curl 지침 완전 제거(테스트 의도를 스킬 참조로 갱신). 문서 수치 67개 갱신. 240 passed, ruff clean.
- [ ] 전체 스위트 실행 중(/tmp/full-suite-trim.log). 커밋 대기.

## Verification
- uv run pytest 전체, ruff
- 웹검색/working set 본문에 상세 지침 없음(스킬 참조만), plan-authoring 존재, ./skills 토큰 0

## Definition of done
본문은 원칙+스킬 이름 트리거만, 상세는 스킬, ./skills 제거, 스위트 green.