import os
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests wipe their database, so they never fall back to DATABASE_URL.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///test.db")

import pytest

import database
import seed
import services
from models import Base


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(database.engine)
    seed.seed_database()
    yield


@pytest.fixture
def db():
    with database.SessionLocal() as session:
        yield session


@pytest.fixture
def tomorrow():
    return (services.now().date() + timedelta(days=1)).isoformat()
