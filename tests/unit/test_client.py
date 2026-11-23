from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import pytest
import requests

from ocg_card_db.client import FetchError, OfficialDbClient
from ocg_card_db.rate_limit import RateLimiter
from tests.conftest import load_fixture

LIST = load_fixture("list_page.html")
EXPIRED = load_fixture("session_expired.html")
FORM = "<html>form</html>"


@dataclass
class FakeResponse:
    status_code: int = 200
    text: str = LIST


@dataclass
class FakeSession:
    responses: list[FakeResponse | Exception]
    calls: list[dict[str, str]] = field(default_factory=list)

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        headers: Mapping[str, str],
        timeout: float,
    ) -> FakeResponse:
        self.calls.append(dict(params))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class CountingLimiter(RateLimiter):
    def __init__(self) -> None:
        super().__init__(3.0, clock=lambda: 0.0, sleep=lambda _: None)
        self.waits = 0

    def wait(self) -> None:
        self.waits += 1


@dataclass
class Harness:
    sessions: list[FakeSession]
    limiter: CountingLimiter
    sleeps: list[float]
    client: OfficialDbClient

    @property
    def calls(self) -> list[dict[str, str]]:
        return [c for s in self.sessions for c in s.calls]


def make(*per_session: Sequence[FakeResponse | Exception]) -> Harness:
    sessions = [FakeSession(list(r)) for r in per_session]
    pending = list(sessions)
    limiter = CountingLimiter()
    sleeps: list[float] = []
    client = OfficialDbClient(
        limiter, session_factory=lambda: pending.pop(0), max_retries=3, sleep=sleeps.append
    )
    return Harness(sessions, limiter, sleeps, client)


def kind(call: dict[str, str]) -> str:
    if call.get("wname") == "CardSearch":
        return "form"
    return f"sess{call['sess']}:p{call['page']}"


def test_request_sequence_for_pages_1_and_2() -> None:
    h = make([FakeResponse(text=FORM), FakeResponse(), FakeResponse()])
    assert h.client.fetch_page(1) == LIST
    assert h.client.fetch_page(2) == LIST
    assert [kind(c) for c in h.calls] == ["form", "sess1:p1", "sess2:p2"]
    assert h.calls[1]["sort"] == "21" and h.calls[1]["rp"] == "100"


def test_starting_from_page_2_starts_search_first() -> None:
    h = make([FakeResponse(text=FORM), FakeResponse(), FakeResponse()])
    h.client.fetch_page(2)
    assert [kind(c) for c in h.calls] == ["form", "sess1:p1", "sess2:p2"]


def test_every_request_goes_through_rate_limiter() -> None:
    h = make([FakeResponse(text=FORM), FakeResponse(), FakeResponse()])
    h.client.fetch_page(1)
    h.client.fetch_page(2)
    assert h.limiter.waits == len(h.calls) == 3


@pytest.mark.parametrize(
    "failure",
    [FakeResponse(status_code=503), FakeResponse(status_code=429), requests.Timeout("slow")],
)
def test_retries_transient_failures(failure: FakeResponse | Exception) -> None:
    h = make([FakeResponse(text=FORM), failure, FakeResponse()])
    assert h.client.fetch_page(1) == LIST
    assert h.sleeps == [3.0]


def test_gives_up_after_max_retries() -> None:
    h = make([FakeResponse(text=FORM)] + [FakeResponse(status_code=500)] * 4)
    with pytest.raises(FetchError) as exc:
        h.client.fetch_page(1)
    assert exc.value.page == 1
    assert "ページ 1" in str(exc.value)
    assert h.sleeps == [3.0, 6.0, 12.0]


def test_client_error_is_not_retried() -> None:
    h = make([FakeResponse(text=FORM), FakeResponse(status_code=404)])
    with pytest.raises(FetchError):
        h.client.fetch_page(1)
    assert h.sleeps == []


def test_session_expiry_recreates_session_and_refetches_page() -> None:
    first = [FakeResponse(text=FORM), FakeResponse(), FakeResponse(text=EXPIRED)]
    second = [FakeResponse(text=FORM), FakeResponse(), FakeResponse()]
    h = make(first, second)
    h.client.fetch_page(1)
    assert h.client.fetch_page(2) == LIST
    assert [kind(c) for c in h.sessions[1].calls] == ["form", "sess1:p1", "sess2:p2"]
