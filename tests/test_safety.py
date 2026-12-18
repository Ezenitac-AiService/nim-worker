"""nim_green.py의 안전 규칙(순수 함수)을 검사한다. API는 호출하지 않는다."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nim_green as ng  # noqa: E402


@pytest.mark.parametrize("path", ["tests/test_cart.py", "test_cart.py", "src/cart_test.py",
                                  "conftest.py", "tests/helpers.py", "pkg/test/util.py"])
def test_test_paths_are_detected(path):
    assert ng.is_test_path(path)


@pytest.mark.parametrize("path", ["src/cart.py", "cart.py", "src/testing_utils.py"])
def test_non_test_paths_are_allowed(path):
    assert not ng.is_test_path(path)


@pytest.mark.parametrize("path", [".env", ".env.local", "certs/server.pem", "id_rsa", "config/secrets.py"])
def test_secret_paths_are_detected(path):
    assert ng.is_secret_path(path)


def test_resolve_inside_blocks_escape(tmp_path):
    with pytest.raises(ng.GreenError):
        ng.resolve_inside(tmp_path, "../outside.py")
    assert ng.resolve_inside(tmp_path, "src/a.py") == tmp_path / "src" / "a.py"


def test_parse_fenced_json_with_think_block():
    reply = '<think>{"files": "bad"}</think>\n```json\n{"files": [{"path": "a.py", "content": "x = 1\\n"}]}\n```'
    data = ng.parse_model_reply(reply)
    assert data["files"][0]["path"] == "a.py"


def test_parse_bare_json():
    assert ng.parse_model_reply('Here: {"files": []} done')["files"] == []


def test_parse_rejects_garbage():
    with pytest.raises(ng.GreenError):
        ng.parse_model_reply("no json here")


def test_validate_rejects_test_file():
    with pytest.raises(ng.GreenError, match="테스트"):
        ng.validate_files([{"path": "tests/test_a.py", "content": ""}], {"src/a.py"})


def test_validate_rejects_unlisted_file():
    with pytest.raises(ng.GreenError, match="허용 목록"):
        ng.validate_files([{"path": "src/b.py", "content": ""}], {"src/a.py"})


def test_validate_rejects_empty_and_normalizes_dot_slash():
    with pytest.raises(ng.GreenError):
        ng.validate_files([], {"src/a.py"})
    assert ng.validate_files([{"path": "./src/a.py", "content": "y"}], {"src/a.py"}) == [("src/a.py", "y")]


def test_check_inputs_rejects_test_as_writable(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("")
    with pytest.raises(ng.GreenError):
        ng.check_inputs(tmp_path, ["tests/test_a.py"], ["tests/test_a.py"], [])


def test_not_red_stops_before_api(tmp_path, monkeypatch):
    # 테스트가 이미 통과하면 API 키 없이도 not_red로 끝나야 한다(NIM을 부르지 않음)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    code = ng.main(["--root", str(tmp_path), "--test", "test_ok.py", "--write", "impl.py",
                    "--cmd", f"{sys.executable} -m pytest -q test_ok.py"])
    assert code == 2


@pytest.mark.parametrize("rpm, min_interval, expected", [
    (40, 2.0, 2.0),    # 40회/분이면 1.5초지만 최소 2초가 적용된다
    (40, 0.5, 2.0),    # 2초보다 짧게 지정해도 2초
    (10, 2.0, 6.0),    # 한도가 낮으면 한도 기준 간격이 더 길다
    (40, 3.0, 3.0),    # 더 길게 지정하는 것은 허용
])
def test_call_interval_never_below_two_seconds(rpm, min_interval, expected):
    assert ng.call_interval(rpm, min_interval) == expected


def test_brief_output_includes_changed_file_content(tmp_path):
    # 성공 시 결과 한 줄 + 바뀐 파일 내용만 담아, 호출하는 쪽이 파일을 다시 열 필요가 없게 한다
    (tmp_path / "impl.py").write_text("x = 1\n")
    out = ng.brief_output({"status": "green", "attempts": 1, "model": "m", "changed_files": ["impl.py"],
                           "last_test_output": "9 passed", "usage": {"calls": 1}}, tmp_path)
    first, rest = out.split("\n", 1)
    assert json.loads(first) == {"status": "green", "attempts": 1, "model": "m", "changed_files": ["impl.py"]}
    assert "--- impl.py\nx = 1" in rest
    assert "9 passed" not in out
