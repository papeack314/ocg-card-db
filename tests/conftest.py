from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> str:
    """Return the text of an HTML fixture under tests/fixtures."""
    return (FIXTURES / name).read_text(encoding="utf-8")
