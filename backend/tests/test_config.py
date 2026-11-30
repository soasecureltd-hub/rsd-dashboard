"""Production safety checks on Settings."""
import pytest

from app.config import Settings

SECRET = "x" * 40


def test_sqlite_refused_in_production():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(DATABASE_URL="sqlite:///./rsd.db", DEBUG=False, JWT_SECRET_KEY=SECRET, _env_file=None)


def test_sqlite_allowed_in_debug():
    assert Settings(DATABASE_URL="sqlite:///./rsd.db", DEBUG=True, JWT_SECRET_KEY=SECRET, _env_file=None).DEBUG


def test_postgres_allowed_in_production():
    s = Settings(DATABASE_URL="postgresql://u:p@h:5432/db", DEBUG=False, JWT_SECRET_KEY=SECRET, _env_file=None)
    assert s.DATABASE_URL.startswith("postgresql")
