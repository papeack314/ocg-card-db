"""Progress display and final summary output."""

import sys
from types import TracebackType
from typing import Self, TextIO

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

from ocg_card_db.models import StopReason, SyncResult

STOP_REASON_LABELS: dict[StopReason, str] = {
    "completed": "全件完了",
    "reached_existing": "既存カードに到達",
    "page_limit": "上限ページ数に到達",
    "error": "エラー",
    "interrupted": "利用者による中断",
}


class RichProgress:
    """Progress bar on stderr: pages done/total, cards, percentage, elapsed and ETA."""

    def __init__(self, console: Console | None = None) -> None:
        self._progress = Progress(
            TextColumn("[bold]取得中"),
            BarColumn(),
            MofNCompleteColumn(),
            TextColumn("ページ"),
            TextColumn("{task.fields[cards]}"),
            TextColumn("{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            TextColumn("残り"),
            TimeRemainingColumn(),
            console=console or Console(stderr=True),
        )
        self._task: TaskID | None = None

    def __enter__(self) -> Self:
        self._progress.start()
        self._task = self._progress.add_task("fetch", total=None, cards="")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._progress.stop()

    def update(
        self,
        *,
        page: int,
        total_pages: int | None,
        cards: int,
        total_cards: int | None,
        result: SyncResult,
    ) -> None:
        if self._task is None:
            return
        card_label = f"{cards}/{total_cards} 件" if total_cards is not None else f"{cards} 件"
        self._progress.update(self._task, completed=page, total=total_pages, cards=card_label)


class LineProgress:
    """Plain one-line-per-page progress for non-terminal output."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream or sys.stderr

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass

    def update(
        self,
        *,
        page: int,
        total_pages: int | None,
        cards: int,
        total_cards: int | None,
        result: SyncResult,
    ) -> None:
        pages = f"{page}/{total_pages}" if total_pages is not None else str(page)
        count = f"{cards}/{total_cards}" if total_cards is not None else str(cards)
        print(
            f"ページ {pages}: {count} 件 (新規 {result.inserted}, 更新 {result.updated})",
            file=self._stream,
            flush=True,
        )


def format_summary(result: SyncResult) -> str:
    lines = [
        f"停止理由: {result.stop_reason} ({STOP_REASON_LABELS[result.stop_reason]})",
        f"取得ページ数: {result.pages_fetched}",
        f"新規: {result.inserted} / 更新: {result.updated} / 変更なし: {result.unchanged}"
        f" / 重複スキップ: {result.skipped_duplicates}",
    ]
    if result.error:
        lines.append(f"エラー: {result.error}")
    return "\n".join(lines)


def print_summary(result: SyncResult, stream: TextIO | None = None) -> None:
    print(format_summary(result), file=stream or sys.stdout)
