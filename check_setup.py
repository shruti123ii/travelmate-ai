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

print()
print("Setup looks good. Ready for Phase 2!" if all_ok else "Fix the [FAIL] items above, then run this again.")