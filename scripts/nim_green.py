#!/usr/bin/env python3
"""NVIDIA NIM을 TDD의 GREEN 단계 전용 워커로 쓰는 스크립트.

흐름:
  1) 테스트를 먼저 실행해 실패(RED) 상태인지 확인한다.
  2) 테스트·명세·구현 파일을 NIM에 보내 "최소 구현"을 받는다.
  3) 허용된 구현 파일에만 쓰고 테스트를 다시 실행한다.
  4) 실패하면 실패 출력을 붙여 다시 요청한다(최대 N회).
  5) 결과를 JSON으로 표준 출력에 내보낸다. 진행 로그는 표준 에러로 보낸다.

종료 코드: 0=GREEN 성공, 1=시도 횟수 안에 실패, 2=사용 오류·RED 아님, 3=API 오류
"""

from __future__ import annotations

import argparse
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

BASE_URL = os.environ.get("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")
DEFAULT_MODEL = os.environ.get("NIM_MODEL", "moonshotai/kimi-k3.1-pro")
DEFAULT_RPM = int(os.environ.get("NIM_RPM", "40"))  # build.nvidia.com 계정 화면 기준 기본 한도
# 모델마다 실제 한도가 다르다는 사용 후기가 있어, 호출 간격은 최소 2초를 보장한다
MIN_INTERVAL_FLOOR = 2.0
# 여러 실행이 함께 쓰는 마지막 호출 시각 파일
THROTTLE_FILE = Path(os.environ.get("NIM_THROTTLE_FILE", Path.home() / ".cache" / "nim-green" / "last_call"))
DEFAULT_MIN_INTERVAL = float(os.environ.get("NIM_MIN_INTERVAL", str(MIN_INTERVAL_FLOOR)))

# 테스트로 간주해 절대 수정하지 못하게 할 파일 이름 패턴
TEST_PATTERNS = ("test_*.py", "*_test.py", "conftest.py")
# 외부 서비스로 보내면 안 되는 파일 이름 패턴
SECRET_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "*.p12",
    "credentials*", "secrets*", "*.secret",
)
OUTPUT_TAIL_CHARS = 6000  # NIM과 결과 보고에 넣을 테스트 출력의 최대 길이

SYSTEM_PROMPT = """You are the GREEN-phase worker in a strict TDD loop.
Your only job: write the MINIMAL production code that makes the failing tests pass.

Rules:
- Never modify, delete, or create test files. You may only write the files listed as "writable".
- Do not add features, options, or abstractions the tests do not require.
- Follow the spec excerpt when the tests leave a choice open.
- Keep the existing public names that the tests import.
- Return the COMPLETE content of every file you change (not a diff).

Respond with exactly one JSON object inside a ```json fenced block, and nothing else:
```json
{"files": [{"path": "<writable path>", "content": "<full file content>"}],
 "notes": "<one short sentence>"}
```"""


class GreenError(Exception):
    """사용 오류나 안전 규칙 위반을 알리는 예외."""


# ---------------------------------------------------------------------------
# 경로·파일 안전 검사 (순수 함수: 단위 테스트 대상)
# ---------------------------------------------------------------------------

def is_test_path(rel_path: str) -> bool:
    """테스트 파일이거나 tests/ 폴더 안의 파일이면 True."""
    p = Path(rel_path)
    if any(fnmatch.fnmatch(p.name, pat) for pat in TEST_PATTERNS):
        return True
    return "tests" in p.parts[:-1] or "test" in p.parts[:-1]


def is_secret_path(rel_path: str) -> bool:
    """비밀정보가 들어 있을 법한 파일이면 True."""
    name = Path(rel_path).name
    return any(fnmatch.fnmatch(name, pat) for pat in SECRET_PATTERNS)


def resolve_inside(root: Path, rel_path: str) -> Path:
    """root 안쪽 경로로 바꾼다. 바깥을 가리키면 오류."""
    candidate = (root / rel_path).resolve()
    if candidate != root and root not in candidate.parents:
        raise GreenError(f"작업 폴더 밖의 경로입니다: {rel_path}")
    return candidate


def to_rel(root: Path, path: Path) -> str:
    """root 기준 상대 경로 문자열(슬래시 구분)."""
    return path.relative_to(root).as_posix()


def file_digest(path: Path) -> str:
    """파일 내용의 SHA-256. 파일이 없으면 'missing'."""
    if not path.exists():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strip_think(text: str) -> str:
    """추론 모델이 붙이는 <think>...</think> 구간을 지운다."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)


def parse_model_reply(text: str) -> dict:
    """모델 응답에서 JSON 객체를 꺼낸다. ```json 블록을 우선하고, 없으면 가장 바깥 중괄호를 쓴다."""
    text = strip_think(text)
    fenced = re.findall(r"```json\s*(.*?)```", text, flags=re.DOTALL)
    candidates = fenced or [text[text.find("{"): text.rfind("}") + 1]]
    for raw in candidates:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and isinstance(data.get("files"), list):
            return data
    raise GreenError("모델 응답에서 {\"files\": [...]} 형식의 JSON을 찾지 못했습니다.")


def validate_files(files: list, writable: set[str]) -> list[tuple[str, str]]:
    """모델이 돌려준 파일 목록을 검사해 (상대경로, 내용) 목록으로 만든다."""
    result = []
    for item in files:
        if not isinstance(item, dict):
            raise GreenError("files 항목이 객체가 아닙니다.")
        path = str(item.get("path", ""))
        if path.startswith("./"):
            path = path[2:]
        content = item.get("content")
        if not isinstance(content, str):
            raise GreenError(f"{path}: content가 문자열이 아닙니다.")
        if is_test_path(path):
            raise GreenError(f"테스트 파일은 수정할 수 없습니다: {path}")
        if path not in writable:
            raise GreenError(f"쓰기 허용 목록에 없는 파일입니다: {path}")
        result.append((path, content))
    if not result:
        raise GreenError("모델이 바꿀 파일을 하나도 돌려주지 않았습니다.")
    return result


def call_interval(rpm: int, min_interval: float) -> float:
    """호출 사이에 둘 간격(초). 분당 한도와 최소 간격 중 큰 값이며, 2초보다 짧아지지 않는다."""
    return max(60.0 / max(rpm, 1), min_interval, MIN_INTERVAL_FLOOR)


def tail(text: str, limit: int = OUTPUT_TAIL_CHARS) -> str:
    """긴 출력은 끝부분만 남긴다(실패 원인은 대개 끝에 있다)."""
    return text if len(text) <= limit else "...(앞부분 생략)...\n" + text[-limit:]


# ---------------------------------------------------------------------------
# 테스트 실행
# ---------------------------------------------------------------------------

@dataclass
class TestRun:
    passed: bool
    output: str


def run_tests(cmd: str, root: Path, timeout: int) -> TestRun:
    """테스트 명령을 셸로 실행한다. 종료 코드 0이면 통과."""
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return TestRun(False, f"테스트가 {timeout}초 안에 끝나지 않았습니다.")
    return TestRun(proc.returncode == 0, proc.stdout + proc.stderr)


# ---------------------------------------------------------------------------
# NIM 호출
# ---------------------------------------------------------------------------

@dataclass
class NimClient:
    model: str
    rpm: int
    timeout: float
    min_interval: float = DEFAULT_MIN_INTERVAL
    usage: dict = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0})

    def __post_init__(self) -> None:
        from openai import OpenAI  # 사용할 때만 불러와 단위 테스트가 SDK 없이도 돌게 한다

        api_key = os.environ.get("NVIDIA_API_KEY")
        if not api_key:
            raise GreenError("환경변수 NVIDIA_API_KEY가 없습니다. build.nvidia.com에서 키를 발급해 설정하세요.")
        # SDK의 자동 재시도는 429·5xx에 지수 백오프를 쓰고 Retry-After 헤더를 따른다
        self._client = OpenAI(base_url=BASE_URL, api_key=api_key, max_retries=5, timeout=self.timeout)

    def _throttle(self) -> None:
        """호출 사이 간격을 지킨다. 같은 PC의 여러 프로세스가 공유 파일로 마지막 호출 시각을 함께 쓴다."""
        gap = call_interval(self.rpm, self.min_interval)
        THROTTLE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(THROTTLE_FILE, "a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)  # 다른 프로세스가 기다리는 동안 순서를 지키게 잠금
            try:
                fh.seek(0)
                raw = fh.read().strip()
                last = float(raw) if raw else 0.0
                wait = last + gap - time.time()
                if wait > 0:
                    time.sleep(wait)
                fh.seek(0)
                fh.truncate()
                fh.write(f"{time.time():.3f}")
                fh.flush()
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def chat(self, messages: list[dict], temperature: float, max_tokens: int) -> str:
        self._throttle()
        resp = self._client.chat.completions.create(
            model=self.model, messages=messages, temperature=temperature, max_tokens=max_tokens,
        )
        if resp.usage:
            self.usage["prompt_tokens"] += resp.usage.prompt_tokens or 0
            self.usage["completion_tokens"] += resp.usage.completion_tokens or 0
        self.usage["calls"] += 1
        return resp.choices[0].message.content or ""

    def list_models(self) -> list[str]:
        self._throttle()
        return sorted(m.id for m in self._client.models.list())


# ---------------------------------------------------------------------------
# 프롬프트 조립
# ---------------------------------------------------------------------------

def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def build_user_prompt(root: Path, tests: list[str], writable: list[str], context: list[str],
                      spec: str, red_output: str) -> str:
    """NIM에 보낼 첫 요청 본문을 만든다."""
    parts = []
    if spec.strip():
        parts.append(f"## Spec excerpt\n{spec.strip()}")
    for rel in tests:
        parts.append(f"## Test file (read-only): {rel}\n```python\n{read_text(root / rel)}\n```")
    for rel in context:
        parts.append(f"## Context file (read-only): {rel}\n```python\n{read_text(root / rel)}\n```")
    for rel in writable:
        body = read_text(root / rel)
        label = "current content" if body else "does not exist yet; create it"
        parts.append(f"## Writable file: {rel} ({label})\n```python\n{body}\n```")
    parts.append(f"## Current failing test output\n```\n{tail(red_output)}\n```")
    parts.append("Writable paths: " + ", ".join(writable))
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# GREEN 반복
# ---------------------------------------------------------------------------

def check_inputs(root: Path, tests: list[str], writable: list[str], context: list[str]) -> None:
    """입력 경로의 안전 규칙을 검사한다."""
    for rel in tests + writable + context:
        resolve_inside(root, rel)
        if is_secret_path(rel):
            raise GreenError(f"비밀정보 파일로 보이는 경로는 외부로 보낼 수 없습니다: {rel}")
    for rel in tests + context:
        if not (root / rel).exists():
            raise GreenError(f"파일이 없습니다: {rel}")
    for rel in writable:
        if is_test_path(rel):
            raise GreenError(f"테스트 파일을 쓰기 대상으로 지정할 수 없습니다: {rel}")


def protected_files(root: Path, tests: list[str]) -> list[Path]:
    """지문을 떠 둘 보호 대상: 지정한 테스트 + 작업 폴더의 모든 테스트 패턴 파일."""
    found = {root / rel for rel in tests}
    for path in root.rglob("*.py"):
        if any(part.startswith(".") or part in {"venv", ".venv", "node_modules", "__pycache__"}
               for part in path.relative_to(root).parts):
            continue
        if is_test_path(to_rel(root, path)):
            found.add(path)
    return sorted(found)


QUIET = False  # --brief일 때 진행 로그를 끈다


def log(msg: str) -> None:
    if not QUIET:
        print(f"[nim-green] {msg}", file=sys.stderr, flush=True)


def brief_output(report: dict, root: Path) -> str:
    """호출하는 Claude가 한 번에 판단할 수 있도록 결과 요약과 바뀐 파일 내용을 짧게 만든다."""
    keys = ("status", "attempts", "model", "changed_files", "message")
    head = {k: report[k] for k in keys if k in report}
    lines = [json.dumps(head, ensure_ascii=False)]
    if report.get("status") == "green":
        for rel in report.get("changed_files", []):
            lines.append(f"--- {rel}\n{read_text(root / rel)}")
    elif report.get("last_test_output"):
        lines.append("--- last test output (tail)\n" + tail(report["last_test_output"], 1500))
    return "\n".join(lines)


def run_green(args: argparse.Namespace) -> tuple[int, dict]:
    root = Path(args.root).resolve()
    tests, writable, context = args.test, args.write, args.context or []
    check_inputs(root, tests, writable, context)
    spec = Path(args.spec).read_text(encoding="utf-8") if args.spec else (args.spec_text or "")

    report: dict = {"model": args.model, "attempts": 0, "changed_files": [], "test_cmd": args.cmd}

    # 1) RED 확인: 이미 통과하면 GREEN 단계를 시작하지 않는다
    red = run_tests(args.cmd, root, args.test_timeout)
    if red.passed:
        report.update(status="not_red", message="테스트가 이미 통과합니다. RED 단계를 먼저 확인하세요.",
                      last_test_output=tail(red.output))
        return 2, report
    log("RED 확인: 테스트가 실패하는 상태입니다.")

    # 2) 보호 대상 지문과 쓰기 대상 원본 보관(실패 시 되돌리기용)
    guard = {p: file_digest(p) for p in protected_files(root, tests)}
    originals = {rel: ((root / rel).read_bytes() if (root / rel).exists() else None) for rel in writable}

    client = NimClient(model=args.model, rpm=args.rpm, timeout=args.api_timeout, min_interval=args.min_interval)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(root, tests, writable, context, spec, red.output)},
    ]
    try:
        return _green_loop(args, root, tests, writable, client, messages, guard, originals, report, red.output)
    except Exception:
        # API 오류 등으로 중간에 멈추면 쓰기 대상 파일을 원래대로 돌려놓는다
        _restore(root, originals)
        raise


def _green_loop(args, root, tests, writable, client, messages, guard, originals, report, last_output):
    """NIM 호출 → 파일 쓰기 → 테스트 실행을 최대 N회 반복한다."""
    writable_set = set(writable)

    for attempt in range(1, args.max_attempts + 1):
        report["attempts"] = attempt
        log(f"시도 {attempt}/{args.max_attempts}: {args.model} 호출 중...")
        reply = client.chat(messages, temperature=args.temperature, max_tokens=args.max_tokens)
        messages.append({"role": "assistant", "content": reply})

        try:
            files = validate_files(parse_model_reply(reply)["files"], writable_set)
        except GreenError as exc:
            log(f"응답 거부: {exc}")
            messages.append({"role": "user", "content": f"Your reply was rejected: {exc}\nFollow the rules and reply again."})
            continue

        for rel, content in files:
            target = resolve_inside(root, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        report["changed_files"] = sorted(set(report["changed_files"]) | {rel for rel, _ in files})

        # 3) 테스트 파일이 바뀌지 않았는지 확인(테스트 실행이 파일을 건드리는 경우까지 대비)
        tampered = [to_rel(root, p) for p, d in guard.items() if file_digest(p) != d]
        if tampered:
            _restore(root, originals)
            report.update(status="error", message=f"테스트 파일이 바뀌었습니다: {tampered}", tampered=tampered)
            return 2, report

        result = run_tests(args.cmd, root, args.test_timeout)
        last_output = result.output
        if result.passed:
            log(f"GREEN 성공 (시도 {attempt}회)")
            report.update(status="green", last_test_output=tail(result.output), usage=client.usage)
            return 0, report

        log("테스트 실패: 실패 출력을 붙여 다시 요청합니다.")
        messages.append({"role": "user", "content":
                         "Tests still fail. Output:\n```\n" + tail(result.output) + "\n```\n"
                         "Fix the writable files. Return complete files in the same JSON format."})

    if not args.keep_on_fail:
        _restore(root, originals)
        report["restored"] = True
    report.update(status="failed", message=f"{args.max_attempts}회 안에 GREEN에 도달하지 못했습니다.",
                  last_test_output=tail(last_output), usage=client.usage)
    return 1, report


def _restore(root: Path, originals: dict[str, bytes | None]) -> None:
    """쓰기 대상 파일을 GREEN 시작 전 상태로 되돌린다."""
    for rel, data in originals.items():
        path = root / rel
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(data)


# ---------------------------------------------------------------------------
# 명령줄
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="NVIDIA NIM으로 TDD GREEN 단계를 수행합니다.")
    p.add_argument("--list-models", action="store_true", help="사용 가능한 모델 ID를 출력하고 끝냅니다.")
    p.add_argument("--root", default=".", help="작업 폴더(프로젝트 루트). 기본: 현재 폴더")
    p.add_argument("--test", action="append", default=[], help="실패 중인 테스트 파일(여러 번 지정 가능)")
    p.add_argument("--write", action="append", default=[], help="NIM이 쓸 수 있는 구현 파일(여러 번 지정 가능)")
    p.add_argument("--context", action="append", help="참고용으로만 보낼 파일(읽기 전용)")
    p.add_argument("--spec", help="명세 발췌가 담긴 파일")
    p.add_argument("--spec-text", help="명세 발췌 문자열")
    p.add_argument("--cmd", help="테스트 실행 명령. 예: 'python -m pytest -q tests/test_cart.py'")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--rpm", type=int, default=DEFAULT_RPM, help="분당 최대 요청 수")
    p.add_argument("--min-interval", type=float, default=DEFAULT_MIN_INTERVAL,
                   help="호출 사이 최소 간격(초). 2초 미만을 주어도 2초가 적용됩니다.")
    p.add_argument("--temperature", type=float, default=0.2)
    p.add_argument("--max-tokens", type=int, default=8192)
    p.add_argument("--api-timeout", type=float, default=180.0, help="API 요청 1회의 제한 시간(초)")
    p.add_argument("--test-timeout", type=int, default=120, help="테스트 실행 1회의 제한 시간(초)")
    p.add_argument("--keep-on-fail", action="store_true", help="실패해도 마지막 구현을 남깁니다(기본은 원래대로 되돌림)")
    p.add_argument("--brief", action="store_true",
                   help="짧게 보고: 진행 로그를 끄고, 결과 한 줄과 바뀐 파일 내용만 출력(호출하는 쪽의 토큰 절약)")
    return p


def main(argv: list[str] | None = None) -> int:
    global QUIET
    args = build_parser().parse_args(argv)
    QUIET = args.brief
    try:
        if args.list_models:
            client = NimClient(model=args.model, rpm=args.rpm, timeout=args.api_timeout, min_interval=args.min_interval)
            print(json.dumps({"models": client.list_models()}, ensure_ascii=False, indent=2))
            return 0
        if not (args.test and args.write and args.cmd):
            raise GreenError("--test, --write, --cmd는 꼭 지정해야 합니다.")
        code, report = run_green(args)
    except GreenError as exc:
        code, report = 2, {"status": "error", "message": str(exc)}
    except Exception as exc:  # API 연결 오류, 인증 오류 등
        message = f"{type(exc).__name__}: {exc}"
        if type(exc).__name__ in {"AuthenticationError", "PermissionDeniedError"}:
            # 기간 한정 키가 만료되었거나 권한이 없는 경우가 대부분이다
            message += " | API 키가 만료되었거나 이 모델에 권한이 없을 수 있습니다. build.nvidia.com에서 키를 다시 발급하세요."
        elif type(exc).__name__ == "NotFoundError":
            message += " | 모델 ID를 확인하세요: --list-models"
        code, report = 3, {"status": "api_error", "message": message}
    if args.brief:
        print(brief_output(report, Path(args.root).resolve()))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
