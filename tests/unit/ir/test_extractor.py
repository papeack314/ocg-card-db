import json
import subprocess
from pathlib import Path
from typing import Any

from ocg_card_db.ir.extractor import (
    BatchItem,
    ClaudeCliExtractor,
    Completed,
    classify_failure,
    describe,
    system_prompt,
)
from ocg_card_db.ir.preprocess import CardInput, preprocess
from ocg_card_db.ir.repository import CardRecord

TEXT = (
    "このカード名の①の効果は１ターンに１度しか使用できない。\n"
    "①：発動できる。カードを１枚ドローする。"
)


def item(cid: int) -> BatchItem:
    card = CardRecord(cid, f"架空{cid}", TEXT, None, "h" * 64, "monster", frozenset({"効果"}))
    return BatchItem(
        card, preprocess(CardInput(cid, card.name, TEXT, monster_types=card.monster_types))
    )


def body(cid: int) -> dict[str, Any]:
    return {
        "cid": cid,
        "effects": [
            {
                "label": "1",
                "kind": "ignition",
                "frequency": {"scope": "name_per_turn"},
                "actions": [{"verb": "draw", "amount": 1}],
            }
        ],
    }


def payload(**overrides: Any) -> str:
    data: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "api_error_status": None,
        "duration_ms": 1500,
        "usage": {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 5},
        "total_cost_usd": 0.01,
        "structured_output": {"cards": [body(1), body(2)]},
    }
    data.update(overrides)
    return json.dumps(data)


class FakeRunner:
    def __init__(self, result: Completed | Exception) -> None:
        self.result = result
        self.calls: list[tuple[list[str], str, float, Path]] = []

    def __call__(self, cmd: list[str], stdin: str, timeout: float, cwd: Path) -> Completed:
        self.calls.append((cmd, stdin, timeout, cwd))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def extractor(result: Completed | Exception) -> tuple[ClaudeCliExtractor, FakeRunner]:
    runner = FakeRunner(result)
    return ClaudeCliExtractor("opus", runner=runner, timeout=30), runner


def test_command_and_prompt() -> None:
    ex, runner = extractor(Completed(0, payload(), ""))
    ex.extract([item(1), item(2)])
    ((cmd, stdin, timeout, cwd),) = runner.calls
    assert cmd[:2] == ["claude", "-p"]
    for flag in ("--output-format", "--json-schema", "--tools", "--safe-mode", "--system-prompt"):
        assert flag in cmd
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--model") + 1] == "opus"
    assert "--no-session-persistence" in cmd
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["properties"]["cards"]
    assert "cids: 1, 2" in stdin and "[1] ①：発動できる。" in stdin
    assert timeout == 30
    assert cwd.name.startswith("ocg-ir-") and not cwd.exists()


def test_success() -> None:
    ex, _ = extractor(Completed(0, payload(), ""))
    result = ex.extract([item(1), item(2)])
    assert result.outcome == "success"
    assert sorted(result.bodies) == [1, 2]
    assert (result.duration_ms, result.input_tokens, result.output_tokens) == (1500, 10, 20)
    assert result.cache_read_tokens == 5 and result.cost_usd_equiv == 0.01


def test_schema_error_and_cid_mismatch() -> None:
    ex, _ = extractor(Completed(0, payload(structured_output={"cards": [{"cid": 1, "x": 1}]}), ""))
    assert ex.extract([item(1)]).outcome == "schema_error"
    ex, _ = extractor(Completed(0, payload(structured_output=None), ""))
    assert ex.extract([item(1)]).outcome == "schema_error"
    ex, _ = extractor(Completed(0, payload(structured_output={"cards": [body(1)]}), ""))
    result = ex.extract([item(1), item(2)])
    assert result.outcome == "cid_mismatch" and list(result.bodies) == [1]


def test_rate_limit_and_overload_stop() -> None:
    limited = payload(is_error=True, subtype="error", api_error_status=429, result="rate limit")
    ex, _ = extractor(Completed(1, limited, ""))
    result = ex.extract([item(1)])
    assert result.outcome == "rate_limited" and result.should_stop
    ex, _ = extractor(Completed(1, "", "API Error: Overloaded"))
    assert ex.extract([item(1)]).outcome == "overloaded"
    assert classify_failure(None, "usage limit reached") == "rate_limited"
    assert classify_failure({"result": "boom"}, "") == "error"


def test_process_errors() -> None:
    ex, _ = extractor(subprocess.TimeoutExpired(["claude"], 30))
    assert ex.extract([item(1)]).error == "timeout"
    ex, _ = extractor(FileNotFoundError("claude"))
    result = ex.extract([item(1)])
    assert result.outcome == "error" and not result.should_stop
    ex, _ = extractor(Completed(0, "not json", ""))
    assert ex.extract([item(1)]).outcome == "error"


def test_describe_and_system_prompt() -> None:
    text = describe(item(3))
    assert "cid 3" in text and "frequency: scope=name_per_turn labels=1" in text
    prompt = system_prompt(["EXAMPLE-A"])
    assert "## Examples" in prompt and "EXAMPLE-A" in prompt and "{examples}" not in prompt
    assert "{examples}" not in system_prompt()
