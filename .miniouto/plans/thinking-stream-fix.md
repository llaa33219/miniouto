# thinking 라이브 스트리밍 복원

## 진단 (실측 확정)
- 증상1 (끝나야 반영): CLI emit_stream_delta가 thinking 델타 무시 (core/events.py:12b, kind != STREAM_TEXT return). 완성 thinking도 ON_ITERATION까지 지연 → TUI는 세션 테일로만 받아 끝에 일괄 등장. 실측: 10.82초에 일괄.
- 증상2 (아예 안 보임): TUI 라이브 thinking 경로 단절 — _apply_stream_thinking (app.py:2011) 존재하나 호출자 없음 (TUIEventSink 미인스턴스화).

## 수정 (e63742 위임)
- CLI: thinking 델타를 'outo:thinking: <delta>' 구조화 레인으로 stdout 출력, 완성 이벤트 중복 억제
- TUI: 'outo:thinking:' 델타 줄 파싱 → _apply_stream_thinking 라이브 표시 (● 마커), 완성 시 finalize
- [x] 1차 수정 완료 (e63742, 커밋 eee01e2): 라이브 스트리밍 복원. 1617 pass.
- [ ] 2차 수정 실행 중 (be3abb) ← 대기. 잔여 결함 2건 (실측·계측 확정):
  A. 조기 줄바꿈: 델타 프레이밍이 조각마다 개행 추가 → 재조립 시 가짜 개행 누적 → 단어 중간 줄바꿈. 완성 후 전문 교체로 정상화 (증상 2+3).
  B. 중복/소실: pump 커서가 이벤트 있는 running 턴을 지나침 → 두 번째 메시지 thinking 이벤트 미전달 → 라이브 행 canonical 마킹 없이 스윕 삭제. 도구 턴 실측: PUMP (0,0)→(1,0) 후 두 번째 행 소실.
- [ ] 수정 실행 중 (e63742) ← 대기
- [ ] 검증 (스위트 + scratch 라이브 관측)
