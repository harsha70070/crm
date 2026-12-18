import os
import sys
import tempfile
from pathlib import Path

# Isolated DB and no external providers for every test run.
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SEED_DEMO_DATA"] = "0"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["TELEPHONY_PROVIDER"] = "demo"
os.environ["ADMIN_TOKEN"] = ""
for k in ("AZURE_SPEECH_KEY", "AZURE_OPENAI_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SARVAM_API_KEY"):
    os.environ[k] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
