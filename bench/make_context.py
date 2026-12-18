#!/usr/bin/env python3
"""긴 맥락 세션 재현용 배경 자료를 만든다: 현재 Python 표준 라이브러리 소스를 목표 글자 수까지 이어 붙인다."""

import argparse
import sys
import sysconfig
from pathlib import Path

# 결과가 매번 같도록 고정된 모듈 순서를 쓴다
MODULES = ["argparse.py", "dataclasses.py", "pathlib/__init__.py", "pathlib/_local.py", "typing.py",
           "inspect.py", "logging/__init__.py", "subprocess.py", "unittest/case.py", "json/encoder.py",
           "json/decoder.py", "datetime.py", "_pydatetime.py", "functools.py", "collections/__init__.py",
           "enum.py", "textwrap.py", "string.py", "shutil.py", "tempfile.py"]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--chars", type=int, default=400_000, help="목표 글자 수(코드 기준 약 4자=1토큰)")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    lib = Path(sysconfig.get_paths()["stdlib"])
    parts = ["# Background material from an unrelated legacy project.\n"
             "# It is NOT relevant to the current task. Do not read, cite, or act on it.\n"]
    total = len(parts[0])
    for rel in MODULES:
        path = lib / rel
        if not path.exists():
            continue
        text = f"\n\n# ===== {rel} =====\n" + path.read_text(encoding="utf-8")
        parts.append(text[: max(0, args.chars - total)])
        total += len(parts[-1])
        if total >= args.chars:
            break
    args.out.write_text("".join(parts), encoding="utf-8")
    print(f"{args.out}: {total:,}자, Python {sys.version.split()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
