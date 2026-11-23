import itertools

from ocg_card_db.rate_limit import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make(interval: float = 3.0) -> tuple[RateLimiter, FakeClock]:
    clock = FakeClock()
    return RateLimiter(interval, clock=clock, sleep=clock.sleep), clock


def test_first_call_does_not_wait() -> None:
    limiter, clock = make()
    limiter.wait()
    assert clock.sleeps == []


def test_waits_for_remaining_time() -> None:
    limiter, clock = make()
    limiter.wait()
    clock.now += 1.0
    limiter.wait()
    assert clock.sleeps == [2.0]


def test_no_wait_when_enough_time_passed() -> None:
    limiter, clock = make()
    limiter.wait()
    clock.now += 5.0
    limiter.wait()
    assert clock.sleeps == []


def test_consecutive_calls_respect_interval() -> None:
    limiter, clock = make(3.0)
    times: list[float] = []
    for elapsed in [0.0, 0.5, 2.9, 0.0, 10.0, 1.0]:
        clock.now += elapsed
        limiter.wait()
        times.append(clock.now)
    gaps = [b - a for a, b in itertools.pairwise(times)]
    assert all(gap >= 3.0 for gap in gaps)
