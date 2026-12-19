import os
import tempfile

import pytest

# Tests always run offline and never touch the real database.
os.environ["GOOGLE_API_KEY"] = ""
os.environ["USE_DEMO_CATALOG"] = "true"
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"


@pytest.fixture(autouse=True)
def _reset_rate_limiter_fixture():
    from app.core.security import reset_rate_limiter

    reset_rate_limiter()
    yield
    reset_rate_limiter()
