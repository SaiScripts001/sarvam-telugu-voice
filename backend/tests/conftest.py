"""Make `pytest backend/tests` work from the demo root, and keep the
in-memory usage limiter and session-key access state isolated
between tests."""

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(autouse=True)
def reset_usage_limits():
    from app import main
    from app.services import access

    main.reset_usage_limits()
    access.reset_access_state()
    yield
    main.reset_usage_limits()
    access.reset_access_state()
