from pathlib import Path
from typing import Any

import psycopg
import pytest

from ocg_card_db import cli, sync
from ocg_card_db.models import SyncResult
from tests.unit.fakes import InMemoryCardRepository

URL = "postgresql://example/db"


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    """Replace DB, client and sync.run with fakes and record how they were used.

    Runs in an empty temporary directory so the repository's own .env is not picked up.
    """
    monkeypatch.chdir(tmp_path)
    record: dict[str, Any] = {"clients": 0, "result": SyncResult(stop_reason="completed")}

    def fake_connect(url: str) -> InMemoryCardRepository:
        record["url"] = url
        return InMemoryCardRepository()

    def fake_client(interval: float) -> object:
        record["clients"] += 1
        record["interval"] = interval
        return object()

    def fake_run(*args: Any, **kwargs: Any) -> SyncResult:
        record["run_kwargs"] = kwargs
        result = record["result"]
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, SyncResult)
        return result

    monkeypatch.setattr(cli, "connect_repository", fake_connect)
    monkeypatch.setattr(cli, "create_client", fake_client)
    monkeypatch.setattr(sync, "run", fake_run)
    monkeypatch.setenv("DATABASE_URL", URL)
    return record


def test_interval_below_minimum_is_usage_error(calls: dict[str, Any]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["fetch", "--interval", "0.5"])
    assert exc.value.code == 2
    assert calls["clients"] == 0


def test_max_pages_must_be_positive(calls: dict[str, Any]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["fetch", "--max-pages", "0"])
    assert exc.value.code == 2


def test_missing_database_url_is_usage_error(
    calls: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL")
    assert cli.main(["fetch"]) == 2
    assert calls["clients"] == 0


def test_missing_database_url_message_mentions_env_and_option(
    calls: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL")
    cli.main(["fetch"])
    err = capsys.readouterr().err
    assert "DATABASE_URL" in err
    assert "--database-url" in err


def test_database_url_from_env(calls: dict[str, Any]) -> None:
    assert cli.main(["fetch", "--no-progress"]) == 0
    assert calls["url"] == URL


def test_database_url_from_dotenv_file(
    calls: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL")
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://from-dotenv/db\n", encoding="utf-8")
    assert cli.main(["fetch", "--no-progress"]) == 0
    assert calls["url"] == "postgresql://from-dotenv/db"


def test_dotenv_found_in_parent_directory(
    calls: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL")
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://parent/db\n", encoding="utf-8")
    child = tmp_path / "sub"
    child.mkdir()
    monkeypatch.chdir(child)
    assert cli.main(["fetch", "--no-progress"]) == 0
    assert calls["url"] == "postgresql://parent/db"


def test_env_variable_takes_precedence_over_dotenv(calls: dict[str, Any], tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://from-dotenv/db\n", encoding="utf-8")
    assert cli.main(["fetch", "--no-progress"]) == 0
    assert calls["url"] == URL


def test_database_url_option_overrides_env(calls: dict[str, Any]) -> None:
    assert cli.main(["fetch", "--database-url", "postgresql://other/db"]) == 0
    assert calls["url"] == "postgresql://other/db"


def test_db_unavailable_exits_3_without_touching_official_db(
    calls: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(url: str) -> InMemoryCardRepository:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(cli, "connect_repository", refuse)
    assert cli.main(["fetch"]) == 3
    assert calls["clients"] == 0


def test_defaults_are_passed_through(calls: dict[str, Any]) -> None:
    assert cli.main(["fetch", "--no-progress"]) == 0
    assert calls["interval"] == 3.0
    assert calls["run_kwargs"]["full"] is False
    assert calls["run_kwargs"]["max_pages"] is None


def test_full_and_options_are_passed_through(calls: dict[str, Any]) -> None:
    assert cli.main(["fetch", "--full", "--interval", "1.5", "--max-pages", "4"]) == 0
    assert calls["interval"] == 1.5
    assert calls["run_kwargs"]["full"] is True
    assert calls["run_kwargs"]["max_pages"] == 4


def test_summary_format(calls: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:
    calls["result"] = SyncResult(
        inserted=87, unchanged=13, pages_fetched=2, stop_reason="reached_existing"
    )
    assert cli.main(["fetch", "--no-progress"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [
        "停止理由: reached_existing (既存カードに到達)",
        "取得ページ数: 2",
        "新規: 87 / 更新: 0 / 変更なし: 13 / 重複スキップ: 0",
    ]


def test_error_exits_1_with_message(
    calls: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    calls["result"] = SyncResult(stop_reason="error", error="ページ 3: HTTP 500")
    assert cli.main(["fetch"]) == 1
    assert "エラー: ページ 3: HTTP 500" in capsys.readouterr().out


def test_interrupt_exits_130_and_prints_summary(
    calls: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    calls["result"] = SyncResult(inserted=100, pages_fetched=1, stop_reason="interrupted")
    assert cli.main(["fetch"]) == 130
    assert "停止理由: interrupted" in capsys.readouterr().out
