from pathlib import Path
from typing import Any

import psycopg
import pytest

from ocg_card_db import cli, public_decks, sync
from ocg_card_db.cli import CardsData
from ocg_card_db.models import SyncResult
from ocg_card_db.search import Card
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


# ---------------------------------------------------------------- cards (003)


@pytest.fixture
def cards_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> CardsData:
    """Replace the local database read of the ``cards`` commands with fictional data."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.delenv(public_decks.HIDE_ENV, raising=False)
    cards = [
        Card(1, "架空の蘇生", card_type="魔法", text="", spell_trap_type="通常"),
        Card(2, "架空の壺", card_type="魔法", text="", spell_trap_type="通常"),
    ]
    data = CardsData(
        cards=cards,
        adoption={1: public_decks.Adoption(main=2, by_category=(("架空", 2),))},
        trends=[(1, "架空", [1, 2])],
        deck_cards={
            public_decks.DeckRef("a", 1): public_decks.DeckCards(
                "架空", {"main": frozenset({1, 2}), "extra": frozenset(), "side": frozenset()}
            )
        },
    )
    monkeypatch.setattr(cli, "load_cards_data", lambda url, command: data)
    return data


def test_hidden_card_shows_no_adoption_silently(
    cards_data: CardsData, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["cards", "show", "架空の蘇生"]) == 0
    assert "[採用例: 2 メイン (架空 2)]" in capsys.readouterr().out
    monkeypatch.setenv(public_decks.HIDE_ENV, "架空の蘇生、存在しない")
    assert cli.main(["cards", "show", "架空の蘇生"]) == 0
    captured = capsys.readouterr()
    assert "[採用例なし]" in captured.out
    assert "隠" not in captured.out and public_decks.HIDE_ENV not in captured.out
    assert "存在しない" in captured.err


def test_hidden_card_is_removed_from_trends_and_cooccur(
    cards_data: CardsData, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(public_decks.HIDE_ENV, "架空の蘇生")
    assert cli.main(["cards", "trends"]) == 0
    assert "架空の蘇生" not in capsys.readouterr().out
    assert cli.main(["cards", "cooccur", "架空の壺"]) == 0
    out = capsys.readouterr().out
    assert "架空の壺 を含む公開デッキ: 1 件" in out
    assert "架空の蘇生" not in out.split("\n", 1)[1]


def test_cooccur_output_and_options(
    cards_data: CardsData, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["cards", "cooccur", "架空の蘇生", "--section", "main"]) == 0
    assert "- 架空の壺 1/1 (架空 1)" in capsys.readouterr().out
    assert cli.main(["cards", "cooccur", "架空の蘇生", "--section", "extra"]) == 0
    assert "を含む公開デッキ: 0 件" in capsys.readouterr().out
    assert cli.main(["cards", "cooccur", "存在しない"]) == 2
    args = cli.build_parser().parse_args(["cards", "cooccur", "架空の壺"])
    assert args.limit == 30 and args.section is None
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["cards", "cooccur", "架空の壺", "--section", "deck"])


def test_cooccur_without_collected_decks(
    cards_data: CardsData, capsys: pytest.CaptureFixture[str]
) -> None:
    cards_data.deck_cards = {}
    assert cli.main(["cards", "cooccur", "架空の壺"]) == 2
    assert "decks fetch" in capsys.readouterr().out
