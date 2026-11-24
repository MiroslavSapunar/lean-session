import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import transcript  # noqa: E402


FIXTURES = ROOT / "tests" / "fixtures"


def test_fixtures_have_valid_json_except_deliberate_noise_line():
    for path in FIXTURES.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("this is deliberately"):
                continue
            assert isinstance(json.loads(line), dict)


def test_parse_extracts_all_basic_fields():
    result = transcript.parse(str(FIXTURES / "basic.jsonl"))
    assert result == {
        "user_prompts": ["First invented request", "Second invented request"],
        "files_touched": ["src/alpha.py", "README.synthetic.md", "notes/demo.ipynb"],
        "open_tasks": ["Finish invented parser", "Check invented tests"],
        "last_assistant": "Synthetic final assistant answer.",
        "last_timestamp": 1735787049.0,
    }


def test_parse_excludes_noise_and_handles_missing_file():
    result = transcript.parse(str(FIXTURES / "noise.jsonl"))
    assert result["user_prompts"] == ["Keep this invented human request"]
    assert result["last_assistant"] == "Visible invented assistant text"
    assert result["last_timestamp"] == 1735862406.0
    assert transcript.parse(str(FIXTURES / "does-not-exist.jsonl")) == {
        "user_prompts": [], "files_touched": [], "open_tasks": [],
        "last_assistant": "", "last_timestamp": None,
    }


def test_prompt_count_and_text_trimming():
    long_prompt = "p" * 550
    long_answer = "a" * 1600
    entries = [
        {"type": "user", "message": {"content": "one"}},
        {"type": "user", "message": {"content": long_prompt}},
        {"type": "user", "message": {"content": "three"}},
        {"type": "assistant", "message": {"content": long_answer}},
    ]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "long.jsonl"
        path.write_text("\n".join(json.dumps(entry) for entry in entries), encoding="utf-8")
        result = transcript.parse(str(path), n_prompts=2)
        assert result["user_prompts"] == ["p" * 500, "three"]
        assert len(result["last_assistant"]) == 1500
        assert transcript.parse(str(path), n_prompts=0)["user_prompts"] == []


def test_excerpt_omits_results_and_keeps_the_most_recent_tail():
    path = FIXTURES / "basic.jsonl"
    full = transcript.excerpt(str(path), max_chars=2000)
    assert "USER: First invented request" in full
    assert "ASSISTANT: Synthetic final assistant answer." in full
    assert "TOOL: Edit src/alpha.py" in full
    assert "TOOL: Write README.synthetic.md" in full
    assert "tool_result" not in full

    tail = transcript.excerpt(str(path), max_chars=80)
    assert len(tail) <= 80
    assert "Synthetic final assistant answer." in tail
    assert "First invented request" not in tail
    assert transcript.excerpt(str(FIXTURES / "does-not-exist.jsonl")) == ""


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
    print("all transcript tests passed")
