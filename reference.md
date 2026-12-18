# nim-green 참고 자료

## 명령줄 옵션

| 옵션 | 기본값 | 설명 |
|---|---|---|
| `--root` | `.` | 작업 폴더(프로젝트 루트). 모든 경로는 이 폴더 기준이며, 바깥 경로는 거부된다 |
| `--test` | (필수) | 실패 중인 테스트 파일. 여러 번 지정 가능 |
| `--write` | (필수) | NIM이 쓸 수 있는 구현 파일. 여러 번 지정 가능 |
| `--cmd` | (필수) | 테스트 실행 명령. 종료 코드 0이면 통과로 본다 |
| `--context` | 없음 | 읽기 전용 참고 파일 |
| `--spec` / `--spec-text` | 없음 | 명세 발췌(파일 / 문자열) |
| `--model` | `NIM_MODEL` 또는 `moonshotai/kimi-k3.1-pro` | 모델 ID |
| `--max-attempts` | `3` | NIM 호출 최대 횟수 |
| `--rpm` | `NIM_RPM` 또는 `40` | 분당 최대 요청 수 |
| `--min-interval` | `NIM_MIN_INTERVAL` 또는 `2` | 호출 사이 최소 간격(초). 2초 미만은 2초로 처리 |
| `--temperature` | `0.2` | 낮을수록 답이 일정하다 |
| `--max-tokens` | `8192` | 응답 최대 길이 |
| `--api-timeout` | `180` | API 요청 1회 제한 시간(초) |
| `--test-timeout` | `120` | 테스트 실행 1회 제한 시간(초) |
| `--keep-on-fail` | 꺼짐 | 실패해도 마지막 구현을 남긴다(기본은 원래대로 되돌림) |
| `--list-models` | | 쓸 수 있는 모델 ID를 출력하고 끝낸다 |

## 안전장치

- **테스트 보호:** 시작할 때 지정한 테스트와 작업 폴더의 모든 테스트 파일(`test_*.py`, `*_test.py`, `conftest.py`, `tests/`·`test/` 폴더)의 SHA-256 지문을 떠 둔다. 매 시도 후 지문이 바뀌었으면 즉시 멈추고 되돌린다.
- **쓰기 제한:** 모델이 돌려준 파일 중 `--write` 목록에 없거나 테스트 파일인 것이 하나라도 있으면 그 응답 전체를 거부하고 다시 요청한다.
- **외부 전송 차단:** `.env`, `*.pem`, `*.key`, `id_rsa*`, `credentials*`, `secrets*` 등은 입력으로 지정할 수 없다.
- **되돌리기:** 실패, API 오류, 중단 시 `--write` 파일을 시작 전 상태로 되돌린다(새로 만든 파일은 지운다).
- **호출 간격:** 같은 PC의 모든 실행이 `~/.cache/nim-green/last_call` 파일을 잠가 공유하면서 호출 사이를 최소 2초 띄운다. 여러 작업을 동시에 돌려도 간격이 지켜진다. 429 응답은 OpenAI SDK가 `Retry-After`를 따라 최대 5번 재시도한다.
- **RED 확인:** 시작할 때 테스트가 이미 통과하면 NIM을 부르지 않고 `not_red`로 끝난다.

## 결과 JSON

```json
{
  "model": "moonshotai/kimi-k3.1-pro",
  "attempts": 1,
  "changed_files": ["src/cart.py"],
  "test_cmd": "python3 -m pytest -q",
  "status": "green",
  "last_test_output": "9 passed in 0.02s",
  "usage": {"prompt_tokens": 1055, "completion_tokens": 1116, "calls": 1}
}
```

실패하면 `message`가 붙고, 되돌렸으면 `"restored": true`, 테스트 파일 변조가 감지되면 `tampered` 목록이 붙는다.

## NIM에 보내는 내용

1. **시스템 프롬프트(영어):** GREEN 워커 역할, 최소 구현, 테스트 수정 금지, 허용 파일만 작성, 파일 전체 내용을 ` ```json ` 블록 하나로 반환.
2. **첫 요청:** 명세 발췌 → 테스트 파일(읽기 전용) → 참고 파일(읽기 전용) → 쓰기 허용 파일의 현재 내용 → 현재 실패 출력(끝 6,000자) → 쓰기 허용 경로 목록.
3. **재요청:** 직전 응답을 대화에 남기고, 새 실패 출력이나 거부 사유를 붙여 다시 요청한다.

응답 형식:

```json
{"files": [{"path": "src/cart.py", "content": "...파일 전체..."}], "notes": "한 문장 설명"}
```

추론 모델이 붙이는 `<think>...</think>` 구간은 지우고 해석한다.

## API 키 관리

스크립트는 환경변수 `NVIDIA_API_KEY`만 읽는다. 키는 build.nvidia.com의 API Keys 메뉴에서 발급한다.

- **Mac(권장):** 키체인에 저장하고 셸을 열 때 꺼내 쓴다. 키가 평문 파일로 남지 않는다.
  ```bash
  security add-generic-password -a "$USER" -s nvidia-nim -w
  ```
  `~/.zshrc`에 추가:
  ```bash
  export NVIDIA_API_KEY="$(security find-generic-password -s nvidia-nim -w 2>/dev/null)"
  ```
- **Windows / Linux:** 사용자 환경변수로 등록한다. 평문 파일에 둘 수밖에 없다면 권한을 본인만 읽을 수 있게 한다.
- **Claude Code 클라우드 세션:** 환경 설정의 네트워크 비밀값(호스트 `integrate.api.nvidia.com`)에 키를 저장하면 프록시가 요청에 키를 붙인다. 세션 안에서는 `NVIDIA_API_KEY=proxy-injected` 같은 자리표시값만 두면 된다.
- **두면 안 되는 곳:** `SKILL.md`, 스킬 폴더의 `.env`, 프로젝트 저장소. 스킬을 다른 사람에게 나눠 줄 때는 스킬 파일만 배포하고, 키는 각자 설정하게 한다.
- **기간 한정 키:** 만료되면 `api_error`와 함께 401 안내가 나온다. 새 키를 발급해 같은 곳에 바꿔 넣는다.

## 모델 비교

(측정 중)
