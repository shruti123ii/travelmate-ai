"""Central place for settings. Other files import values from here."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = the folder that contains the "travelmate" folder
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Read the .env file and make its values available to os.getenv()
load_dotenv(PROJECT_ROOT / ".env")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
GEOAPIFY_API_KEY = os.getenv("GEOAPIFY_API_KEY", "").strip()

# Safety limits for the agent (used in Phase 4)
MAX_AGENT_STEPS = 15     # most tool-calling rounds per request
MAX_TOOL_CALLS = 30        # most total tool calls per request


def groq_key_is_set() -> bool:
    """True if a real-looking key is present (not empty, not the placeholder)."""
    return bool(GROQ_API_KEY) and "paste_your" not in GROQ_API_KEY and "your_groq" not in GROQ_API_KEY


def require_groq_key() -> str:
    """Return the key or stop with a clear, friendly message."""
    if not groq_key_is_set():
        raise RuntimeError(
            "GROQ_API_KEY is missing. Open the .env file in the project root and "
            "add: GROQ_API_KEY=your_key"
        )
    return GROQ_API_KEY