import os
import tempfile

# Tests always run offline and never touch the real database.
os.environ["GOOGLE_API_KEY"] = ""
os.environ["USE_DEMO_CATALOG"] = "true"
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
