from pathlib import Path
from typing import Any

import yaml

COMPOSE = Path(__file__).resolve().parents[2] / "compose.yaml"


def load() -> dict[str, Any]:
    data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_db_uses_named_volume_for_data() -> None:
    data = load()
    assert "pgdata" in data["volumes"]
    assert "pgdata:/var/lib/postgresql/data" in data["services"]["db"]["volumes"]


def test_port_is_bound_to_localhost_only() -> None:
    ports = load()["services"]["db"]["ports"]
    assert ports and all(str(p).startswith("127.0.0.1:") for p in ports)


def test_healthcheck_is_defined() -> None:
    assert "pg_isready" in " ".join(load()["services"]["db"]["healthcheck"]["test"])
