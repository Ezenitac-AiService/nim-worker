# nim-worker

SDD + TDD 개발에서 **판단은 Claude, 코드 작성은 NVIDIA NIM 워커**에게 맡기는 Claude Code 스킬의 기술 실증(PoC)입니다.

> 상태: 기술 실증 단계. 계획 승인, 본 구현 보류 중. 자세한 내용은 [PLAN.md](PLAN.md)를 보세요.

## 구성

| 경로 | 내용 |
|---|---|
| [PLAN.md](PLAN.md) | 계획서: 측정 결과, 확정 설계, 비판 검토 후 수정 사항, REFACTOR 워커화, aider 대비 가치 검토 |
| [SKILL.md](SKILL.md) | Claude Code 스킬 정의(초안, 확정 설계와 일부 어긋남) |
| [reference.md](reference.md) | 옵션, 안전장치, API 키 관리 참고(초안) |
| `scripts/nim_green.py` | GREEN 워커: RED 확인 → NIM 호출 → 테스트 반복, 테스트 파일 보호, 호출 간격 2초 공유 |
| `tests/test_safety.py` | 안전 규칙 단위 테스트 |
| `examples/cart-kata/` | 장바구니 연습 문제(명세, 테스트 9개, NIM이 작성한 구현) |

## 빠르게 해 보기

```bash
pip install openai pytest
export NVIDIA_API_KEY=...   # build.nvidia.com에서 발급. 저장소에 넣지 마세요
python3 -m pytest -q tests
```

연습 문제로 GREEN 단계를 실행하려면 `examples/cart-kata/src/cart.py`를 지우고 다음을 실행합니다.

```bash
cd examples/cart-kata
python3 ../../scripts/nim_green.py --test tests/test_cart.py --write src/cart.py --spec spec.md --cmd "python3 -m pytest -q"
```

주의: NIM은 외부 서비스입니다. 보내는 코드는 NVIDIA 서버로 전송됩니다.
