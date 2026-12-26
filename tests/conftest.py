"""Shared test fixture isolating caches and watch snapshots across tests."""

import pytest

from app.cache import clear_all_caches
from app.watch import reset_watch_store


@pytest.fixture(autouse=True)
def _reset_runtime_state() -> None:
    clear_all_caches()
    reset_watch_store()
    yield
    clear_all_caches()
    reset_watch_store()
