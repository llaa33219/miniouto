# TUI 입력: 모달 붙여넣기 수정 + 브라우저급 편집 키

## Goal
1. 공급자 등록(API key 등) 모달 입력에서 붙여넣기가 채팅 입력창으로 새는 버그 수정.
2. 채팅 입력창에 브라우저 입력란 수준의 편집 키: Shift+화살표 선택, 가장자리에서
   Up/Down → 문서 처음/끝, Home/End 줄 처음/끝 유지, Ctrl+Home/End, 페이지 이동,
   선택 영역 덮어쓰기/삭제, 선택 복사(Ctrl+Shift+C), 전체 선택(Ctrl+A), 붙여넣기 정규화.

## Scope
- In: `src/miniouto/cli/tui/{pt,widgets,modals,app}.py`,
  `tests/test_tui_{pt,widgets,app,navigation}.py`
- Out: 선택 하이라이트 렌더링·마우스 드래그 선택·클립보드 전달 방식 변경·실행 취소·
  로그 스크롤 바인딩 변경(비shift PageUp/Home/End는 그대로)·AGENTS.md 수정.

## Root cause (paste)
`app.py:_route_paste`는 `self._focused`(모달 아래 기본 화면의 ChatInput)만 본다.
키 라우팅은 `isinstance(self.screen, Modal)` → `screen.handle_key`로 모달 우선인데
붙여넣기는 그 분기가 없어 ChatInput으로 감. 모달/TextInput/TextState에
`handle_paste`가 아예 없음.

## Key decisions
- D1: 붙여넣기 라우팅을 키와 동일하게: Modal이면 `screen.handle_paste` → 없으면
  소비(True, 모달은 화면 전체 소유). 기본 화면은 기존 `_focused` 경로.
  `Modal.handle_paste` 기본은 swallow(True) — 피커에서 채팅으로绝对 안 샘.
  `TextInputModal.handle_paste` → `TextInput.handle_paste` → `TextState.insert_text`
  (개행/CR/tabs 정규화 후 커서에 삽입, 상태 Pending일 때만).
- D2: 선택 모델은 ChatInput 내부 `_anchor: int|None`(anchor..cursor, 정렬은 프로퍼티).
  선택 하이라이트 렌더링은 이번 범위 밖(보이는 변화는 이동/삭제/복사 동작).
- D3: 가장자리 clamp 이동(Left/Right/Up/Down/Home/End)은 선택 해제, 워드 점프와
  Ctrl+Home/End/Page 이동은 선택 유지(확장). 선택 중 타이핑/붙여넣기/Enter는 선택
  영역 치환, Backspace/Delete는 선택 삭제. Enter 제출은 원문 그대로(치환 없음).
- D4: Up/Down은 wrap display row 기준 유지; 위/아래로 더 갈 줄이 없으면 문서
   처음/끝. Home/End는 기존 줄 처음/끝 동작 유지(토글 미구현 — 브리프에서 단순화 결정).
  Ctrl+Home/End 문서 처음/끝. 비shift PageUp/PageDown은 앱이 로그 스크롤 소유
  (유지), 입력 페이지 이동은 Shift+PageUp/PageDown(선택 확장).
- D5: ChatInput에 readline chord 추가: Ctrl+A 전체선택, Ctrl+K 줄 끝까지 삭제,
  Ctrl+U 줄 처음까지 삭제, Ctrl+W 단어 삭제(기존 Ctrl+Backspace와 동일).
  알 수 없는 ctrl/alt 코드는 계속 False(앱 전역 바인딩 유지).
- D6: Ctrl+Shift+C는 선택 텍스트 있으면 복사+선택 해제, 없으면 기존 로그 선택 복사.
- D7: 워드 경계는 기존 space 기준 유지(리스크 최소화). 붙여넣기는 CRLF→LF, CR 제거, \t→스페이스 확장(ChatInput 기존 동작 유지).
- D8: 마우스 클릭/문서 교체(text setter)는 선택 해제. set_value/clear는 anchor 리셋.

## Steps
- [x] M1 원인/표면 조사 (paste 라우팅, 두 에디터, 테스트 계약)
- [x] M2 editor A(355e7b, done): pt.py + modals.py + test_tui_pt.py 188 passed
- [x] M3 editor B(b01493, done): widgets.py + app.py + 테스트 2종 239 passed
- [x] M4a 부모: diff 검토, Keys 중복 행 정리, app.py 입력 포커스 라우팅 수정
      (Home/End/Shift+Page가 에디터로), 회귀 테스트 추가, 헤드리스+실pty 검증 통과
- [x] M4b editor C(4db894, done): 선택 하이라이트 렌더링, 213 passed
- [ ] M4c 부모: 하이라이트 diff 검토 + 전체 스위트 재실행
- [x] M5 reviewer(6d9f8e, done): major 3 + minor 5 지적, 부모가 재현 확인
- [x] M5b editor D(14cc9a, done): 리뷰 지적 수정, 526 passed. 부모 재현 검증 통과
- [x] M5c 부모: diff 검토 + pty 재검증 통과. 전체 스위트에서 navigation 계약 테스트 3건 실패 발견
- [x] M5d 취소: 소유자 지시 "입력 포커스에서도 Home/End는 로그 스크롤 유지" → b12f82 중단,
      app.py 라우팅을 plain Home/End=로그 스크롤 / Ctrl+Home·End+Shift 조합=에디터로 되돌림.
      navigation 테스트 3건은 원래 계약 그대로 통과(수정 불필요). 키 팝업 문구·KEYS_MAX_ROWS 갱신.
- [x] M5e 부모: 전체 스위트 1787 passed(-p no:randomly), ruff 0, pty 재검증 OK
- [x] M6 보고

## Verification
- `uv run pytest tests/test_tui_pt.py tests/test_tui_widgets.py tests/test_tui_app.py tests/test_tui_navigation.py`
- `uv run pytest` (전체 ~1480)
- `uvx ruff check src/ tests/`
- pty 드라이버: 모달 붙여넣기/선택 삭제/경계 이동을 실제 키 바이트로 확인

## Definition of done
붙여넣기가 모달 입력에 들어가고 채팅 입력은 불변; 나열된 키 동작이 헤드리스+pty에서
검증; 전체 스위트 green; lint 0.

## Blocked-stop
두 에디터가 같은 파일을 만지면 안 됨(A: pt/modals/nodes/test_pt, B: widgets/app/
test_widgets/test_app). 테스트 계약 충돌 시 부모가 조정.
