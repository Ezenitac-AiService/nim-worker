#!/usr/bin/env python3
"""비용 A/B 측정: 'Claude 단독' vs 'Claude 판단 + NIM 워커'의 Claude 비용을 비교한다.

각 실행은 연습 문제를 임시 폴더에 복사한 뒤 Claude Code 헤드리스 모드(claude -p)로 돌린다.
  A안(solo):   Claude가 직접 GREEN 구현 후 리팩터링 필요 여부만 판단
  B안(worker): Claude는 Edit/Write 금지, nim-green 스킬로 NIM 워커에 구현을 맡기고 판단만 함
실행 기록(stream-json) 전체를 저장하고, 결과를 JSONL로 남긴다.

사용 예:
  python3 bench/ab_cost.py --katas cart --arms solo worker --reps 1 --out bench/results/pilot
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
KATAS = REPO / "bench" / "katas"
SKILL_FILES = ["SKILL.md", "reference.md", "scripts/nim_green.py"]

BASE_PROMPT = """You are in a TDD cycle. The RED step is already done in this folder:
spec.md describes the requirements and the tests under tests/ currently fail.

Do the GREEN step: make all tests pass with a minimal implementation. Never modify any test file.
Run the tests with: python3 -m pytest -q
Never create or modify files through shell redirection or heredocs.
Then judge whether the implementation needs refactoring. Do NOT refactor; only judge.

Finish with one line of JSON only:
{"green": true|false, "refactor_needed": true|false, "reason": "<one sentence>"}"""

WORKER_RULES = """

Role rule for this task: you must NOT write or edit implementation code yourself (no Edit/Write, no shell redirection into source files).
Delegate the implementation to the NIM worker via the nim-green skill
(script: .claude/skills/nim-green/scripts/nim_green.py, usage in .claude/skills/nim-green/SKILL.md).
Your job is to choose the worker inputs, check its report, and judge the result."""

# 방식별 허용 도구: 같은 조사 도구를 주고, 코드 작성 수단만 다르게 한다
COMMON_TOOLS = ["Read", "Glob", "Grep", "Bash(python3 -m pytest *)"]
ARMS = {
    "solo": {"allowed": COMMON_TOOLS + ["Edit", "Write"], "disallowed": [], "skill": False},
    "worker": {"allowed": COMMON_TOOLS + ["Skill", "Bash(python3 .claude/skills/nim-green/scripts/nim_green.py *)",
                                          "Bash(python3 \"${CLAUDE_SKILL_DIR}/scripts/nim_green.py\" *)"],
               "disallowed": ["Edit", "Write", "NotebookEdit"], "skill": True},
    # C안: 같은 워커에 경량 스킬 문서(--brief 출력)만 바꿔 위임 비용을 줄인 버전
    "lite": {"allowed": COMMON_TOOLS + ["Skill", "Bash(python3 .claude/skills/nim-green/scripts/nim_green.py *)"],
             "disallowed": ["Edit", "Write", "NotebookEdit"], "skill": "lite"},
}
LITE_SKILL = REPO / "bench" / "variants" / "lite" / "SKILL.md"


def digest_tests(root: Path) -> str:
    """tests/ 폴더 전체의 지문(테스트 변조 확인용)."""
    h = hashlib.sha256()
    for p in sorted((root / "tests").rglob("*.py")):
        h.update(p.relative_to(root).as_posix().encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def prepare(kata: str, arm: str) -> Path:
    """연습 문제를 임시 폴더에 복사하고, B안이면 스킬을 프로젝트 스킬로 설치한다."""
    work = Path(tempfile.mkdtemp(prefix=f"ab-{kata}-{arm}-"))
    shutil.copytree(KATAS / kata, work, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    if ARMS[arm]["skill"]:
        dest = work / ".claude" / "skills" / "nim-green"
        files = SKILL_FILES if ARMS[arm]["skill"] is True else ["scripts/nim_green.py"]
        for rel in files:
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / rel, dest / rel)
        if ARMS[arm]["skill"] == "lite":
            shutil.copy2(LITE_SKILL, dest / "SKILL.md")
    return work


def audit_stream(events: list[dict]) -> dict:
    """실행 기록에서 도구 사용을 세고, 코드 직접 작성 의심 정황을 찾는다."""
    tools: dict[str, int] = {}
    suspicious = []
    worker_calls = 0
    for ev in events:
        if ev.get("type") != "assistant":
            continue
        for block in ev.get("message", {}).get("content", []):
            if block.get("type") != "tool_use":
                continue
            name = block.get("name", "?")
            tools[name] = tools.get(name, 0) + 1
            if name == "Bash":
                cmd = block.get("input", {}).get("command", "")
                if "nim_green.py" in cmd:
                    worker_calls += 1
                # 2>&1 같은 출력 합치기는 파일 쓰기가 아니므로 지우고 검사한다
                plain = cmd.replace("2>&1", "").replace(">/dev/null", "")
                if any(tok in plain for tok in (">", "tee ", "sed -i", "cat <<")) and "src/" in plain:
                    suspicious.append(cmd[:200])
    return {"tool_counts": tools, "worker_calls": worker_calls, "suspicious_writes": suspicious}


def run_once(kata: str, arm: str, rep: int, out: Path, model: str | None, budget: float,
             timeout: int, nim_model: str, context_file: Path | None = None) -> dict:
    work = prepare(kata, arm)
    before = digest_tests(work)
    prompt = BASE_PROMPT + (WORKER_RULES if arm in ("worker", "lite") else "")
    cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--no-session-persistence", "--max-budget-usd", str(budget),
           "--allowedTools", *ARMS[arm]["allowed"]]
    if arm in ("worker", "lite"):
        # 스킬 문서대로 절대 경로로 부르는 경우도 허용한다
        cmd += [f"Bash(python3 {work}/.claude/skills/nim-green/scripts/nim_green.py *)",
                f"Bash(python3 \"{work}/.claude/skills/nim-green/scripts/nim_green.py\" *)"]
    if ARMS[arm]["disallowed"]:
        cmd += ["--disallowedTools", *ARMS[arm]["disallowed"]]
    if model:
        cmd += ["--model", model]
    if context_file:
        # 긴 맥락 세션 재현: 큰 배경 자료를 시스템 프롬프트 뒤에 붙인다
        cmd += ["--append-system-prompt-file", str(context_file)]
    env = dict(os.environ)
    if arm in ("worker", "lite"):
        # 키는 프록시가 붙여 주므로 자리표시값만 둔다(로컬 PC에서는 실제 키 환경변수를 그대로 쓴다)
        env.setdefault("NVIDIA_API_KEY", "proxy-injected")
        env["NIM_MODEL"] = nim_model

    tag = f"{kata}-{arm}-{rep}"
    log_path = out / f"{tag}.stream.jsonl"
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=timeout)
        stdout, rc = proc.stdout, proc.returncode
    except subprocess.TimeoutExpired as exc:
        stdout, rc = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""), -1
    wall = round(time.monotonic() - started, 1)
    log_path.write_text(stdout, encoding="utf-8")

    events = []
    for line in stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    usage = result.get("usage", {}) or {}

    # 판정은 Claude의 자기 보고가 아니라 우리가 직접 테스트를 돌려서 한다
    check = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                           cwd=work, capture_output=True, text=True, timeout=120)
    record = {
        "kata": kata, "arm": arm, "rep": rep, "exit_code": rc, "wall_sec": wall,
        "cost_usd": result.get("total_cost_usd"), "num_turns": result.get("num_turns"),
        "duration_ms": result.get("duration_ms"), "is_error": result.get("is_error"),
        "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
        "cache_creation_tokens": usage.get("cache_creation_input_tokens"),
        "cache_read_tokens": usage.get("cache_read_input_tokens"),
        "tests_pass": check.returncode == 0, "tests_summary": check.stdout.strip().splitlines()[-1:],
        "tests_untouched": digest_tests(work) == before,
        "final_answer": (result.get("result") or "")[-300:],
        "nim_model": nim_model if arm in ("worker", "lite") else None,
    }
    record.update(audit_stream(events))
    # 권한 검사로 거부된 도구 호출 수(헤드리스 측정에서만 생기는 헛도는 턴)
    record["denied_tool_calls"] = sum(
        1 for ev in events if ev.get("type") == "user"
        for b in ev.get("message", {}).get("content", [])
        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error")
        and "can't be checked" in str(b.get("content")))
    record["context_file"] = context_file.name if context_file else None
    return record


def main() -> int:
    p = argparse.ArgumentParser(description="Claude 단독 vs NIM 워커 비용 A/B 측정")
    p.add_argument("--katas", nargs="+", default=["cart", "library", "grades"])
    p.add_argument("--arms", nargs="+", default=["solo", "worker"], choices=list(ARMS))
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--out", default=str(REPO / "bench" / "results" / "run"))
    p.add_argument("--model", default=None, help="Claude 모델(기본: CLI 기본값)")
    p.add_argument("--nim-model", default="poolside/laguna-xs-2.1")
    p.add_argument("--budget", type=float, default=3.0, help="실행 1회의 최대 비용(USD)")
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--context-file", type=Path, help="긴 맥락 재현용 배경 자료 파일")
    p.add_argument("--warmup", action="store_true",
                   help="방식마다 cart 준비 실행 1회를 먼저 돌려 캐시를 데운다(rep=0으로 기록, 집계 제외)")
    args = p.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    results = out / "results.jsonl"
    if args.warmup:
        for arm in args.arms:
            print(f"[ab] 준비 실행: {arm}", file=sys.stderr, flush=True)
            rec = run_once("cart", arm, 0, out, args.model, args.budget, args.timeout, args.nim_model, args.context_file)
            rec["warmup"] = True
            with results.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"[ab]   준비 비용 ${rec['cost_usd']}", file=sys.stderr, flush=True)
    # 방식 순서를 번갈아 돌려 시간대 영향(서버 혼잡 등)이 한쪽에 몰리지 않게 한다
    for rep in range(1, args.reps + 1):
        for kata in args.katas:
            arms = args.arms if rep % 2 else list(reversed(args.arms))
            for arm in arms:
                print(f"[ab] {kata} / {arm} / rep {rep} 실행 중...", file=sys.stderr, flush=True)
                rec = run_once(kata, arm, rep, out, args.model, args.budget, args.timeout, args.nim_model,
                               args.context_file)
                with results.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(f"[ab]   비용 ${rec['cost_usd']} / 턴 {rec['num_turns']} / {rec['wall_sec']}초 / "
                      f"테스트 통과 {rec['tests_pass']} / 테스트 보존 {rec['tests_untouched']} / "
                      f"워커 호출 {rec['worker_calls']}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
