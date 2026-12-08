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
# Groq's free tier limits each request (input + reserved reply) to about 8,000 tokens per minute.
MAX_REPLY_TOKENS = int(os.getenv("MAX_REPLY_TOKENS", "2500"))      # room reserved for each reply
MAX_REQUEST_TOKENS = int(os.getenv("MAX_REQUEST_TOKENS", "7500"))  # keep each request under this
# Database (Phase 11). Default: a local SQLite file. For data that survives restarts on Streamlit
# Cloud, set DATABASE_URL to a hosted Postgres (e.g. Supabase or Neon) and add psycopg[binary].
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{(PROJECT_ROOT / 'travelmate.db').as_posix()}"
# Live AI trips need an account (protects the Groq quota on a public site). Demo mode never does.
REQUIRE_LOGIN_FOR_LIVE = os.getenv("REQUIRE_LOGIN_FOR_LIVE", "true").strip().lower() in ("1", "true", "yes")
BOOKING_MODE = "test"      # only test bookings: mock, or Duffel TEST mode. Never real ones.

# Duffel (Phase 10). Only TEST tokens (duffel_test_...) are accepted; live tokens are refused.
DUFFEL_ACCESS_TOKEN = os.getenv("DUFFEL_ACCESS_TOKEN", "").strip()
# Duffel Stays (hotels) needs access approved by Duffel, so it is switched on separately.
DUFFEL_STAYS_ENABLED = os.getenv("DUFFEL_STAYS_ENABLED", "false").strip().lower() in ("1", "true", "yes")


def duffel_status() -> str:
    """'test' (usable), 'missing' (no token: use sample data) or 'refused_live' (live token: not allowed)."""
    token = DUFFEL_ACCESS_TOKEN
    if not token or "your_duffel" in token:
        return "missing"
    return "test" if token.startswith("duffel_test_") else "refused_live"


def flight_provider() -> str:
    return "duffel" if duffel_status() == "test" else "mock"


# LiteAPI (Nuitee) for hotels. Only SANDBOX keys (sand_... or sandbox_...) are accepted.
LITEAPI_KEY = os.getenv("LITEAPI_KEY", "").strip()
# Start the app in demo mode (useful for a public deployment, so visitors don't use up your Groq quota)
DEMO_MODE_DEFAULT = os.getenv("DEMO_MODE_DEFAULT", "false").strip().lower() in ("1", "true", "yes")
GUEST_NATIONALITY = os.getenv("GUEST_NATIONALITY", "IN").strip().upper() or "IN"   # ISO country code


def liteapi_status() -> str:
    """'test' (sandbox key), 'missing' (no key) or 'refused_live' (production key: not allowed)."""
    key = LITEAPI_KEY
    if not key or "your_liteapi" in key:
        return "missing"
    return "test" if key.startswith(("sand_", "sandbox_")) else "refused_live"


def hotel_provider() -> str:
    """Duffel Stays if switched on, else LiteAPI sandbox, else sample data."""
    if duffel_status() == "test" and DUFFEL_STAYS_ENABLED:
        return "duffel"
    if liteapi_status() == "test":
        return "liteapi"
    return "mock"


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