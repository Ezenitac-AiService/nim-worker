---
name: nim-green
description: TDD GREEN 단계(실패 테스트를 통과시키는 최소 구현)를 NVIDIA NIM 워커에 맡긴다. RED가 끝난 직후 사용. 테스트 수정·리팩터링에는 쓰지 않는다.
allowed-tools: Bash(python3 .claude/skills/nim-green/scripts/nim_green.py *)
---

# nim-green (경량)

구현 코드는 직접 쓰지 않는다. 테스트 파일은 고치지 않는다. 아래 명령 하나만 실행한다(뒤에 다른 명령을 붙이지 않는다).

```bash
python3 .claude/skills/nim-green/scripts/nim_green.py --brief --spec spec.md --cmd "python3 -m pytest -q" --test <테스트 파일> --write <구현 파일>
```

- `--test`, `--write`는 파일마다 반복한다. 없는 구현 파일도 `--write`로 지정한다.
- 출력 첫 줄이 결과 JSON이다. `green`이면 이어서 바뀐 파일 내용이 나오므로 파일을 다시 열지 말고 그 내용으로 판단한다.
- `failed`, `error`, `api_error`, `not_red`면 사용자에게 보고하고 직접 구현하지 않는다.
