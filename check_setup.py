"""Run this to verify the project is set up correctly: python check_setup.py"""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).parent
all_ok = True


def report(passed: bool, message: str) -> None:
    global all_ok
    print(("[PASS] " if passed else "[FAIL] ") + message)
    if not passed:
        all_ok = False


# 1. Python version
report(sys.version_info >= (3, 10), f"Python {sys.version.split()[0]} (need 3.10 or newer)")

# 2. Packages
for package, pip_name in [("groq", "groq"), ("streamlit", "streamlit"),
                          ("dotenv", "python-dotenv"), ("requests", "requests")]:
    try:
        importlib.import_module(package)
        report(True, f"Package '{pip_name}' is installed")
    except ImportError:
        report(False, f"Package '{pip_name}' is missing -> run: pip install -r requirements.txt")

# 3. Files and folders
required = [
    ".env", ".gitignore", "requirements.txt", "app.py",
    "travelmate/config.py", "travelmate/llm.py", "travelmate/agent.py",
    "travelmate/budget.py", "travelmate/itinerary.py",
    "travelmate/tools/flights.py", "travelmate/tools/hotels.py",
    "travelmate/tools/places.py", "travelmate/tools/weather.py",
    "travelmate/__init__.py", "travelmate/tools/__init__.py", "travelmate/tools/duffel.py",
    "travelmate/tools/liteapi.py",
]
missing = [p for p in required if not (ROOT / p).exists()]
report(not missing, "All project files exist" if not missing else f"Missing files: {missing}")

# 4. .env is ignored by Git
gitignore = (ROOT / ".gitignore").read_text() if (ROOT / ".gitignore").exists() else ""
report(".env" in gitignore.splitlines(), ".env is listed in .gitignore")

# 5. API key present (we never print the key itself)
try:
    from travelmate import config
    report(config.groq_key_is_set(), "GROQ_API_KEY found in .env" if config.groq_key_is_set()
           else "GROQ_API_KEY not set -> edit the .env file")
except Exception as exc:
    report(False, f"Could not load config: {exc}")

# 6. Optional: Duffel test mode (Phase 10). Missing is fine; a live token is not.
try:
    status = config.duffel_status()
    if status == "test":
        print("[INFO] Duffel TEST token found: flights use Duffel test mode"
              + (" and hotels use Duffel Stays." if config.DUFFEL_STAYS_ENABLED else "; hotels use sample data."))
    elif status == "missing":
        print("[INFO] No DUFFEL_ACCESS_TOKEN: flights use sample data (that's fine).")
    else:
        report(False, "DUFFEL_ACCESS_TOKEN is a LIVE token. Use a test token (duffel_test_...) instead.")
except Exception as exc:
    report(False, f"Could not check the Duffel settings: {exc}")

# 7. Optional: LiteAPI sandbox for hotels.
try:
    status = config.liteapi_status()
    if status == "test":
        print("[INFO] LiteAPI SANDBOX key found"
              + (" (Duffel Stays is on, so it is used for hotels instead)." if config.hotel_provider() == "duffel"
                 else ": hotels use the LiteAPI sandbox."))
    elif status == "missing":
        print("[INFO] No LITEAPI_KEY: hotels use sample data unless Duffel Stays is on (that's fine).")
    else:
        report(False, "LITEAPI_KEY is a PRODUCTION key. Use a sandbox key (sand_...) instead.")
except Exception as exc:
    report(False, f"Could not check the LiteAPI settings: {exc}")

print()
print("Setup looks good." if all_ok else "Fix the [FAIL] items above, then run this again.")