# 윈도잉 추가 로드 수정

## 진단 (실측 확정)
- 300턴=900행 세션: 초기 first=800, mounted=100 (tail만).
- Home 15회 → first=750 고착, q0 도달 불가. 휠 40회 → 청크 로드 2회뿐.
- 수동 maybe_load_older 20회 → first=0 도달 (로드 로직 자체는 동작).
- 원인: scroll_y=0에서 _set_scroll의 'new != old' 조건 때문에 on_scroll 콜백 미발생 → 추가 로드 트리거 끊김. 한 번에 1청크만 로드.

## 수정 (9e17be 위임)
- 상단(load zone) 도달 시 남은 청크 연속 로드 → 최상단(first=0) 도달 가능
- Home/휠 업 자연스럽게 이전 대화 접근
- 윈도잉 이점 유지 (초기 tail만, evict, 스크롤 보상)

## Working set
- [x] 진단 (실측)
- [ ] 수정 실행 중 (9e17be) ← 대기
- [ ] 검증 (스위트 + scratch 실측)
