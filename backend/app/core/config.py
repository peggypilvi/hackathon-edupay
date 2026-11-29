import os
from pathlib import Path

FIXTURE_PATH = Path(__file__).resolve().parents[3] / "fixtures" / "demo.json"


def database_url() -> str:
    return os.environ["DATABASE_URL"]
