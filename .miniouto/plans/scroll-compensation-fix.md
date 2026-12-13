# 스크롤 업 중 추가 로드 시 뷰 점프 수정

## 진단 (실측·계측 완전 확정)
- 증상: 휠 업 중 로드 시 보던 행(q271)이 q293으로 점프 (22행 아래로 밀림).
- 원인 체인:
  1. _load_older 보상 scroll_to(y=110) 시 content_height/max_scroll_y가 stale (마운트 직후, 프레임 전) → max=79로 클램프.
  2. 클램프된 79==max → _anchor_released=False (앵커 재고정).
  3. 후속 mount의 check_anchor가 scroll_y를 max(179)로 끌어버림 → 점프.
- 보상 계산 자체는 정확 (added높이합 50씩, 10→60→110). 클램프+앵커 재고정이 문제.

## 수정 (41ed9f 위임)
- 스크롤 업 중 로드: 보던 행 위치 유지 (보상 정확, 콘텐츠 높이 갱신 순서 해결)
- Home 최상단: 기존대로 보상 스킵, 최상단 도달
- evict·배치·펌프 유지

## Working set
- [x] 진단 (실측·계측)
- [ ] 수정 실행 중 (41ed9f) ← 대기
- [ ] 검증 (스위트 + scratch 실측)
