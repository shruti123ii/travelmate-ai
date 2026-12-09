"""Look and feel of the Streamlit app: styles, the photo hero, destination cards, trip cards and the
itinerary timeline. All text that comes from APIs or the model is escaped before it goes into HTML."""
import base64
import mimetypes
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import quote

from travelmate import config, links

ASSETS = config.PROJECT_ROOT / "assets"
# Colour palette (meadow green, mustard cream, olive, outer space, crimson)
# Ocean palette: deep ocean, sandy beige, seafoam, ocean teal, dark teal (names kept from the first theme)
MEADOW, CREAM, OLIVE, SPACE, CRIMSON = "#0D2B45", "#DCC8AA", "#6BA7A0", "#1E5A6E", "#2F6F80"
DAY_COLOURS = ["#E9A86A", "#8FD18F", "#DCC8AA", "#7CC3E0", "#E58A8A", "#C9A2E8", "#C3D46E"]  # map pins, bright on a dark map


def day_colour(day: int) -> str:
    return DAY_COLOURS[(max(int(day), 1) - 1) % len(DAY_COLOURS)]
ACCENT = CREAM

# Popular trips shown in the hero. Add a photo named <slug>.jpg to assets/destinations/ to show it;
# without a photo the card uses a colour gradient instead.
DESTINATIONS = [
    {"slug": "paris", "name": "Paris", "country": "France", "query": "Paris, Ile-de-France, France",
     "emoji": "🗼", "colors": ("#1E5A6E", "#2F6F80")},
    {"slug": "goa", "name": "Goa", "country": "India", "query": "Panaji, Goa, India",
     "emoji": "🏖️", "colors": ("#DCC8AA", "#6BA7A0")},
    {"slug": "manali", "name": "Manali", "country": "India", "query": "Manali, Himachal Pradesh, India",
     "emoji": "🏔️", "colors": ("#B7D4E6", "#1E5A6E")},
    {"slug": "dubai", "name": "Dubai", "country": "UAE", "query": "Dubai, United Arab Emirates",
     "emoji": "🏜️", "colors": ("#DCC8AA", "#2F6F80")},
    {"slug": "bali", "name": "Bali", "country": "Indonesia", "query": "Denpasar, Bali, Indonesia",
     "emoji": "🌴", "colors": ("#6BA7A0", "#0D2B45")},
    {"slug": "tokyo", "name": "Tokyo", "country": "Japan", "query": "Tokyo, Japan",
     "emoji": "🏯", "colors": ("#2F6F80", "#1E5A6E")},
    {"slug": "london", "name": "London", "country": "UK", "query": "London, United Kingdom",
     "emoji": "🎡", "colors": ("#1E5A6E", "#0D2B45")},
    {"slug": "kerala", "name": "Kerala", "country": "India", "query": "Kochi, Kerala, India",
     "emoji": "🛶", "colors": ("#6BA7A0", "#1E5A6E")},
    {"slug": "singapore", "name": "Singapore", "country": "Singapore", "query": "Singapore",
     "emoji": "🌆", "colors": ("#2F6F80", "#6BA7A0")},
    {"slug": "jaipur", "name": "Jaipur", "country": "India", "query": "Jaipur, Rajasthan, India",
     "emoji": "🏰", "colors": ("#DCC8AA", "#2F6F80")},
    {"slug": "maldives", "name": "Maldives", "country": "Maldives", "query": "Male, Maldives",
     "emoji": "🏝️", "colors": ("#B7D4E6", "#0D2B45")},
    {"slug": "new-york", "name": "New York", "country": "USA", "query": "New York, United States",
     "emoji": "🗽", "colors": ("#1E5A6E", "#2F6F80")},
    {"slug": "rome", "name": "Rome", "country": "Italy", "query": "Rome, Lazio, Italy",
     "emoji": "🏛️", "colors": ("#DCC8AA", "#1E5A6E")},
]


def _compact(html: str) -> str:
    """Streamlit's markdown treats indented lines as code, so send HTML as one line."""
    return " ".join(line.strip() for line in html.splitlines() if line.strip())


def _image_uri(path: Path) -> str | None:
    """Cached by file name and modification time, so photos are read once, not on every click."""
    for candidate in (path, path.with_suffix(".png"), path.with_suffix(".webp"), path.with_suffix(".jpeg")):
        if candidate.exists():
            return _encode(str(candidate), candidate.stat().st_mtime)
    return None


@lru_cache(maxsize=32)
def _encode(path_text: str, _mtime: float) -> str | None:
    path = Path(path_text)
    """A local image as a data URI (so it works without a web server), or None if it is too big."""
    if path.stat().st_size > 6_000_000:
        return None
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _money(amount, currency: str) -> str:
    try:
        return f"{escape(str(currency))} {float(amount):,.0f}"
    except (TypeError, ValueError):
        return "-"


# ------------------------------------------------------------------ global styles
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Poppins:wght@300;400;500;600&display=swap');
:root { --accent: ACCENT; --meadow: #0D2B45; --olive: #6BA7A0; --space: #1E5A6E; --crimson: #2F6F80;
   --ink: #E6F0F6; --muted: #B7D4E6; --hi: #DCC8AA; --card: rgba(13,43,69,.78); --panel: rgba(13,43,69,.72);
   --line: rgba(220,200,170,.22); --on-dark: #EEF5F9;
   --display: 'Bebas Neue', 'Oswald', 'Anton', Impact, 'Arial Narrow', 'Liberation Sans Narrow', sans-serif; }
.stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp li, .stApp button { font-family: 'Poppins', 'Segoe UI', sans-serif; }
.stApp { background: PAGE_BG; color: var(--ink); }
.stApp [data-testid="stCaptionContainer"], .stApp .stMarkdown p { text-shadow: 0 1px 8px rgba(0,0,0,.55); }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stAppDeployButton"], [data-testid="stMainMenu"], #MainMenu, footer { display: none !important; }
/* the button that re-opens a collapsed sidebar: make it easy to find */
[data-testid="stExpandSidebarButton"] { visibility: visible !important; background: var(--accent) !important;
   color: var(--meadow) !important; border-radius: 999px; box-shadow: 0 4px 18px rgba(0,0,0,.5); }
[data-testid="stExpandSidebarButton"] * { color: var(--meadow) !important; fill: var(--meadow) !important; }
.block-container { padding: 0 3rem 3rem; max-width: none; }
h1, h2, h3 { font-family: var(--display) !important; letter-spacing: 1px; font-weight: 400 !important; }

/* sidebar form */
[data-testid="stSidebar"] { background: rgba(8,28,46,.94); backdrop-filter: blur(12px); border-right: 1px solid var(--line); }
[data-testid="stSidebar"] h2 { font-size: 2rem; color: var(--ink); margin-bottom: 0; }
.tm-side-sub { color: var(--muted); font-size: .8rem; margin: -.3rem 0 1rem; }
[data-testid="stSidebar"] .stButton > button[kind="primary"] { background: var(--accent); color: var(--meadow) !important;
   border: none; border-radius: 999px; font-weight: 600; letter-spacing: .5px; text-transform: uppercase; }
[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover { filter: brightness(1.06); }

/* hero: centred title over a photo, destinations in a curved row of tilted cards */
.tm-hero { position: relative; overflow: hidden; min-height: 100vh; min-height: 100dvh; margin: 0 -3rem;
   padding: 70px 0 130px; display: flex; flex-direction: column; justify-content: center;
   background: HERO_BG; background-size: cover; background-position: center; HERO_BLUR
   border-bottom: 1px solid var(--line); box-shadow: 0 30px 60px rgba(0,0,0,.45); }
.tm-hero::before { content: ""; position: absolute; inset: 0; background: HERO_SHADE; }
.tm-hero > * { position: relative; }
.tm-nav { position: absolute !important; top: 22px; left: 50%; transform: translateX(-50%); z-index: 2;
   display: flex; align-items: center; gap: 30px; width: max-content; padding: 8px 10px 8px 20px;
   border-radius: 999px; background: rgba(13,43,69,.45); border: 1px solid rgba(220,200,170,.35);
   backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
.tm-logo { font-family: var(--display); font-size: 1.35rem; letter-spacing: 2px; color: #fff; }
.tm-logo span { color: var(--accent); }
.tm-links { display: flex; gap: 26px; font-size: .86rem; color: #fff; }
.tm-links a { color: rgba(255,255,255,.88) !important; text-decoration: none !important; }
.tm-links a:hover { color: var(--accent) !important; }
.tm-nav-note { font-size: .76rem; font-weight: 600; color: var(--meadow); background: var(--accent);
   border-radius: 999px; padding: 7px 16px; }
.tm-copy { text-align: center; max-width: 780px; margin: 30px auto 0; padding: 0 24px; }
.tm-kicker { color: var(--accent); font-size: .8rem; letter-spacing: 3px; text-transform: uppercase; }
.tm-title { font-family: var(--display); color: #fff; font-size: 4.4rem; line-height: 1; margin: 14px 0 16px; letter-spacing: 1px;
   text-shadow: 0 4px 30px rgba(0,0,0,.45); }
.tm-title span { color: var(--accent); }
.tm-lead { color: rgba(255,255,255,.85); font-size: .9rem; line-height: 1.65; max-width: 620px; margin: 0 auto; }
.tm-cta { display: inline-flex; align-items: center; gap: 12px; margin-top: 22px; color: #fff; font-size: 1rem;
   padding-bottom: 6px; border-bottom: 1px solid var(--accent); }
.tm-dot { width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--accent); }
/* the ring: every card sits on the inside of one big circle around the viewer */
.tm-arc { position: relative; height: 340px; margin-top: 4vh; perspective: 1000px; perspective-origin: 50% 45%; }
.tm-ring { position: absolute; left: 50%; top: 50%; width: 0; height: 0; transform-style: preserve-3d; }
.tm-card { position: absolute; width: 168px; height: 228px; left: -84px; top: -114px; border-radius: 16px; overflow: hidden;
   background-size: cover; background-position: center; border: 1px solid rgba(255,255,255,.35);
   box-shadow: 0 18px 40px rgba(0,0,0,.55); backface-visibility: hidden; }
.tm-card::after { content: ""; position: absolute; inset: 0; border-radius: 16px;
   background: linear-gradient(115deg, rgba(255,255,255,.18) 0%, transparent 35%); pointer-events: none; }
.tm-card .tm-emoji { position: absolute; top: 40%; left: 50%; transform: translate(-50%,-50%); font-size: 3.2rem;
   filter: drop-shadow(0 6px 14px rgba(0,0,0,.45)); }
.tm-card .tm-label { position: absolute; left: 0; right: 0; bottom: 0; padding: 34px 12px 12px;
   background: linear-gradient(transparent, rgba(0,0,0,.8)); color: #fff; }
.tm-card .tm-label b { display: block; font-family: var(--display); font-size: 1.25rem; letter-spacing: 1px; font-weight: 400; }
.tm-card .tm-label small { opacity: .8; font-size: .68rem; }
.tm-card.tm-active { border: 2px solid var(--accent); box-shadow: 0 0 0 4px rgba(220,200,170,.25), 0 18px 40px rgba(0,0,0,.6); }
.tm-counter { position: absolute; right: 36px; bottom: 30px; font-family: var(--display); font-size: 2.2rem; color: var(--accent); }
.tm-counter small { font-size: 1rem; color: rgba(255,255,255,.6); }

/* hero controls (real Streamlit buttons pulled up into the hero) */
.st-key-hero_controls { margin-top: -105px; margin-bottom: 60px; position: relative; z-index: 5; }
.st-key-hero_controls [data-testid="stHorizontalBlock"] { gap: 12px; align-items: center; flex-wrap: nowrap; justify-content: center; }
.st-key-hero_controls [data-testid="stColumn"] { width: auto !important; flex: 0 0 auto !important; min-width: 0 !important; }
.st-key-hero_controls .stButton > button { border-radius: 999px; border: 1px solid var(--accent);
   background: rgba(8,28,46,.55); color: var(--accent); min-height: 46px; }
.st-key-hero_controls .stButton > button:hover { background: var(--olive); color: var(--ink); }
.st-key-hero_prev button, .st-key-hero_next button { width: 46px; padding: 0; }
.st-key-hero_prev button p, .st-key-hero_next button p { font-size: 1.6rem !important; line-height: 1; margin-top: -3px; }
.st-key-hero_pick button { background: var(--accent) !important; color: var(--meadow) !important; border: none !important;
   font-weight: 600; padding: 0 20px; }

/* sections */
.tm-section { display: flex; align-items: baseline; gap: 14px; margin: 8px 0 14px; }
.tm-section .tm-h { font-family: var(--display); font-size: 2.4rem; color: var(--ink); line-height: 1.1; letter-spacing: 1px; }
.tm-section span { color: var(--muted); font-size: .85rem; }
.tm-steps { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 8px; }
.tm-step { background: var(--card); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); box-shadow: 0 10px 30px rgba(0,0,0,.35); border: 1px solid var(--line); border-radius: 18px; padding: 18px; }
.tm-step b { font-family: var(--display); font-size: 2rem; color: var(--hi); font-weight: 400; }
.tm-step p { margin: 4px 0 0; font-size: .82rem; color: var(--muted); }
.tm-step h4 { margin: 2px 0 0; font-size: 1rem; color: var(--ink); font-family: 'Poppins', sans-serif; }

/* source badges */
.tm-badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 18px; }
.tm-badge { border: 1px solid var(--line); background: rgba(13,43,69,.7); border-radius: 999px; padding: 5px 13px;
   font-size: .75rem; color: var(--ink); }
.tm-badge b { color: var(--hi); font-weight: 600; }

/* trip overview cards */
.tm-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 4px 0 18px; }
.tm-tile { background: var(--card); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); box-shadow: 0 10px 30px rgba(0,0,0,.35);
   border: 1px solid var(--line); border-radius: 20px; padding: 18px 18px 16px; }
.tm-tile .tm-tag { font-size: .7rem; text-transform: uppercase; letter-spacing: 1.2px; color: var(--muted); }
.tm-tile .tm-big { font-family: var(--display); font-size: 2.1rem; color: var(--ink); line-height: 1.05; margin-top: 6px; }
.tm-tile .tm-sub { color: var(--muted); font-size: .8rem; margin-top: 4px; }
.tm-tile .tm-price { color: var(--hi); font-weight: 600; margin-top: 10px; font-size: .95rem; }
.tm-book { display: inline-block; margin-top: 10px; font-size: .78rem; font-weight: 600; color: var(--accent) !important;
   border: 1px solid var(--accent); border-radius: 999px; padding: 3px 12px; text-decoration: none !important; }
.tm-book:hover { background: var(--accent); color: var(--meadow) !important; }
.tm-split { margin-top: 12px; font-size: .74rem; color: var(--muted); }
.tm-split div { display: flex; justify-content: space-between; gap: 8px; padding: 2px 0; }
.tm-split b { color: var(--ink); font-weight: 600; white-space: nowrap; }
.tm-bar { height: 8px; background: rgba(220,200,170,.15); border-radius: 99px; margin-top: 12px; overflow: hidden; }
.tm-bar i { display: block; height: 100%; border-radius: 99px; }

/* timeline */
.tm-day { display: grid; grid-template-columns: 120px 1fr; gap: 22px; margin-bottom: 18px; }
.tm-daylabel b { display: block; font-family: var(--display); font-size: 2.4rem; color: var(--hi); line-height: 1; font-weight: 400; }
.tm-daylabel span { color: var(--muted); font-size: .8rem; }
.tm-stops { border-left: 2px solid rgba(220,200,170,.35); padding-left: 22px; }
.tm-stop { position: relative; padding: 9px 14px; margin-bottom: 8px; background: var(--card); border: 1px solid var(--line); border-radius: 12px; backdrop-filter: blur(8px); }
.tm-stop::before { content: ""; position: absolute; left: -30px; top: 15px; width: 12px; height: 12px;
   border-radius: 50%; background: var(--accent); border: 2px solid var(--meadow); }
.tm-stop .tm-time { color: var(--hi); font-weight: 600; font-size: .82rem; margin-right: 10px; }
.tm-stop .tm-place { color: var(--ink); font-weight: 600; }
.tm-maplink { margin-left: 8px; font-size: .72rem; font-weight: 600; color: var(--accent) !important;
  text-decoration: none; white-space: nowrap; }
.tm-maplink:hover { text-decoration: underline; }
.tm-stop .tm-addr { display: block; color: var(--muted); font-size: .74rem; margin-top: 2px; }
.tm-weather { color: var(--hi); font-size: .78rem; margin: 0 0 8px; }

/* tabs, tables and alerts */
.stTabs [data-baseweb="tab-list"] { gap: 6px; }
.stTabs [role="tab"] { border-radius: 999px !important; padding: 6px 18px !important; background: var(--panel);
   border: 1px solid var(--line); }
.stTabs [role="tab"]:hover { border-color: var(--accent); }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"], .stTabs [role="tablist"] > div:not([role="tab"]) { display: none !important; }
.stTabs [role="tab"][aria-selected="true"] { background: var(--accent) !important; color: var(--meadow) !important; }
.stTabs [role="tab"][aria-selected="true"] p { color: var(--meadow) !important; }
[data-testid="stTabPanel"], .st-key-answer, [data-testid="stExpander"], [data-testid="stForm"] {
   background: var(--panel); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); border-radius: 18px; }
[data-testid="stTabPanel"] { padding: 18px 20px !important; border: 1px solid var(--line); }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none; }
.st-key-answer { background: var(--card); border-radius: 18px; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {
   background: rgba(13,43,69,.8) !important; border: 1px solid var(--line); }
[data-testid="stAlertContentInfo"], [data-testid="stAlertContentInfo"] p, [data-testid="stAlertContentInfo"] strong {
   color: var(--ink) !important; }
.tm-answer { background: var(--panel); border: 1px solid var(--line); border-radius: 20px; padding: 6px 24px; }
@media (max-width: 700px) { .tm-ring { transform: scale(.62); } .tm-arc { height: 250px; } .tm-title { font-size: 2.5rem; } .tm-nav-note { display: none; } .tm-counter { display: none; } }
@media (max-width: 1100px) {
  .block-container { padding: 0 1rem 2rem; } .tm-hero { margin: 0 -1rem; }
  .tm-links { display: none; } .tm-grid, .tm-steps { grid-template-columns: repeat(2, 1fr); }
  .tm-title { font-size: 3.2rem; } .tm-ring { transform: scale(.8); }
}
</style>
"""


_MOUNTAINS = "data:image/svg+xml," + quote(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1200 400' preserveAspectRatio='none'>"
    "<path d='M0 260 L140 150 L260 230 L420 90 L560 210 L700 120 L860 240 L1000 110 L1200 220 L1200 400 L0 400Z' fill='#1E5A6E'/>"
    "<path d='M0 300 L180 200 L330 290 L520 170 L690 280 L850 190 L1040 300 L1200 230 L1200 400 L0 400Z' fill='#1E5A6E'/>"
    "<path d='M0 340 L220 270 L400 330 L600 260 L800 340 L1000 280 L1200 330 L1200 400 L0 400Z' fill='#0D2B45'/>"
    "</svg>")


BACKGROUND_FILES = ("background.jpg", "hero.jpg")    # assets/background.jpg (hero.jpg still works too)


def styles() -> str:
    photo = next((uri for uri in (_image_uri(ASSETS / name) for name in BACKGROUND_FILES) if uri), None)
    if photo:
        # The page shows the photo sharp; the hero is see-through glass that blurs the same photo.
        page_bg = (f"linear-gradient(rgba(8,28,46,.35), rgba(8,28,46,.6)), url('{photo}') center / cover fixed, #0D2B45")
        shade = ("radial-gradient(60% 45% at 50% 38%, rgba(8,28,46,.45) 0%, rgba(8,28,46,.15) 70%), "
                 "linear-gradient(180deg, rgba(8,28,46,.2) 0%, transparent 40%, rgba(8,28,46,.6) 100%)")
        hero_bg, hero_blur = ("rgba(8,28,46,.08)",
                              "backdrop-filter: blur(14px) saturate(1.15); -webkit-backdrop-filter: blur(14px) saturate(1.15);")
    else:
        page_bg = ("radial-gradient(1100px 600px at 90% -10%, rgba(107,167,160,.25) 0%, transparent 60%), "
                   "radial-gradient(900px 600px at 0% 100%, rgba(30,90,110,.45) 0%, transparent 60%), #0D2B45")
        hero_bg, hero_blur = (f"url(\"{_MOUNTAINS}\") bottom / 100% 70% no-repeat, "
                              "radial-gradient(600px 380px at 72% 18%, rgba(220,200,170,.45) 0%, transparent 60%), "
                              "linear-gradient(180deg, #1E5A6E 0%, #2F6F80 50%, #0D2B45 100%)", "")
        shade = ("radial-gradient(70% 55% at 50% 30%, rgba(8,28,46,.55) 0%, rgba(8,28,46,.35) 60%, rgba(8,28,46,.75) 100%), "
                 "linear-gradient(180deg, rgba(8,28,46,.35) 0%, transparent 35%, rgba(8,28,46,.85) 100%)")
    return (CSS.replace("ACCENT", ACCENT).replace("PAGE_BG", page_bg)
            .replace("HERO_BLUR", hero_blur).replace("HERO_SHADE", shade).replace("HERO_BG", hero_bg))


# ------------------------------------------------------------------ hero
ARC_MAX_CARDS = 11     # cards drawn on the ring (odd, so the selected one is in the middle)
RING_RADIUS = 900      # px: size of the circle the cards stand on
RING_STEP = 12         # degrees between neighbouring cards
RING_PUSH = 720        # px: moves the circle towards the viewer, so the side cards come close and look big


def arc_offsets(count: int) -> list[int]:
    """Positions on the ring, from left to right; 0 is the middle (selected) card."""
    visible = min(ARC_MAX_CARDS, count if count % 2 else count - 1)
    half = max(visible, 1) // 2
    return list(range(-half, half + 1))


def _arc_style(offset: int) -> str:
    """Turn the card round the circle, then push it out to the rim. The browser's perspective makes far
    cards (the middle) small and near cards (the sides) big, which gives the feeling of standing inside it."""
    return f"transform:translateZ({RING_PUSH}px) rotateY({-offset * RING_STEP}deg) translateZ({-RING_RADIUS}px);"


def hero(start: int, flight_source: str, hotel_source: str, has_trip: bool = False) -> str:
    n_dest = len(DESTINATIONS)
    cards = []
    for offset in arc_offsets(n_dest):
        d = DESTINATIONS[(start + offset) % n_dest]
        photo = _image_uri(ASSETS / "destinations" / f"{d['slug']}.jpg")
        bg = f"url('{photo}')" if photo else f"linear-gradient(160deg, {d['colors'][0]}, {d['colors'][1]})"
        emoji = "" if photo else f"<div class='tm-emoji'>{d['emoji']}</div>"
        kind = ("tm-active" if offset == 0 else "tm-mid" if abs(offset) == 1 else
                "tm-near" if abs(offset) == 2 else "tm-far")
        cards.append(f"<div class='tm-card {kind}' style=\"background-image:{bg};{_arc_style(offset)}\">{emoji}"
                     f"<div class='tm-label'><b>{escape(d['name'])}</b><small>{escape(d['country'])}</small></div></div>")
    cta = ("Scroll down to see your trip" if has_trip else
           "Pick a destination below, then open the trip form with » at the top left")
    # only links whose section is on the page right now (the anchors live further down)
    links = ('<a href="#trip">Your trip</a><a href="#trip-tabs">Flights, hotels and bookings</a>' if has_trip
             else '<a href="#how">How it works</a>')
    return _compact(f"""
    <div class="tm-hero">
      <div class="tm-nav">
        <div class="tm-logo">TRAVEL<span>MATE</span> AI</div>
        <div class="tm-links">{links}</div>
        <div class="tm-nav-note">Test bookings only</div>
      </div>
      <div class="tm-copy">
        <div class="tm-kicker">Your AI travel planner</div>
        <div class="tm-title">TRAVEL FAR, <span>PLAN SMART</span></div>
        <div class="tm-lead">Tell TravelMate where you want to go. It checks the weather, finds real places,
          compares {escape(flight_source)} flights and {escape(hotel_source)} hotels, builds a day-by-day plan
          and keeps you on budget. Nothing is booked until you approve it.</div>
        <div class="tm-cta"><span class="tm-dot"></span>{cta}</div>
      </div>
      <div class="tm-arc"><div class="tm-ring">{''.join(cards)}</div></div>
      <div class="tm-counter">{start % n_dest + 1:02d}<small> / {n_dest:02d}</small></div>
    </div>""")


def how_it_works() -> str:
    steps = [("01", "Describe your trip", "Destination, dates, travellers, budget and what you love."),
             ("02", "The AI agent searches", "Weather, places, flights and hotels from real APIs."),
             ("03", "Get a full plan", "Day-by-day itinerary and a budget the code calculates."),
             ("04", "You approve bookings", "The AI can only draft. Only you can confirm a test booking.")]
    tiles = "".join(f"<div class='tm-step'><b>{n}</b><h4>{escape(t)}</h4><p>{escape(p)}</p></div>"
                    for n, t, p in steps)
    return _compact(f"<div id='how' class='tm-section'><div class='tm-h'>How it works</div><span>Four steps, one agent</span></div>"
                    f"<div class='tm-steps'>{tiles}</div>")


def section(title: str, subtitle: str = "", anchor: str = "") -> str:
    anchor_attr = f" id='{escape(anchor)}'" if anchor else ""
    return _compact(f"<div{anchor_attr} class='tm-section'><div class='tm-h'>{escape(title)}</div>"
                    f"<span>{escape(subtitle)}</span></div>")


def source_badges(flights: str, hotels: str) -> str:
    items = [("Flights", flights), ("Hotels", hotels), ("Weather", "Open-Meteo"),
             ("Places", "Geoapify / OpenStreetMap"), ("Bookings", "test only")]
    return "<div class='tm-badges'>" + "".join(
        f"<div class='tm-badge'><b>{escape(k)}</b> · {escape(v)}</div>" for k, v in items) + "</div>"


# ------------------------------------------------------------------ trip overview
def _chosen(results: list, amount) -> tuple[dict | None, dict]:
    """The option whose total matches what the budget used (the one the AI picked), and its result."""
    for r in results:
        for o in r.get("options", []):
            if amount is not None and abs(float(o.get("total_price", -1)) - float(amount)) < 0.5:
                return o, r
    return None, {}


def _book_link(url: str | None, site: str) -> str:
    if not url:
        return ""
    return (f"<a class='tm-book' href='{escape(url, quote=True)}' target='_blank' rel='noopener noreferrer'>"
            f"Book on {escape(site)} ↗</a>")


def _budget_split(budget: dict) -> str:
    """Where the total goes: flights both ways, hotel, and the estimated rest."""
    amounts = {i["label"]: float(i["amount"]) for i in budget.get("items", [])}
    flights = amounts.get("Outbound flights", 0) + amounts.get("Return flights", 0)
    hotel = amounts.get("Hotel", 0)
    rest = float(budget.get("total_estimated") or 0) - flights - hotel
    cur = budget.get("currency", "")
    rows = [("Flights (both ways)", flights), ("Hotel", hotel), ("Food, transport, activities (est.)", rest)]
    return "<div class='tm-split'>" + "".join(
        f"<div><span>{escape(label)}</span><b>{_money(value, cur)}</b></div>" for label, value in rows) + "</div>"


def overview(flight_results: list, hotel_results: list, budget: dict | None) -> str:
    amounts = {i["label"]: i["amount"] for i in (budget or {}).get("items", [])}
    out, out_r = _chosen(flight_results[:1], amounts.get("Outbound flights"))
    back, back_r = _chosen(flight_results[1:], amounts.get("Return flights"))
    hotel, hotel_r = _chosen(hotel_results, amounts.get("Hotel"))

    def flight_tile(tag, o, r):
        if not o:
            guessed = amounts.get(f"{tag} flights")
            if guessed and budget:   # the budget used an estimate for this leg
                return (f"<div class='tm-tile'><div class='tm-tag'>{tag} · estimate</div>"
                        f"<div class='tm-big'>{_money(guessed, budget['currency'])}</div>"
                        f"<div class='tm-sub'>Not searched yet, so the budget assumes the same price as "
                        f"the other flight. Ask: \"find my {tag.lower()} flight\".</div></div>")
            return f"<div class='tm-tile'><div class='tm-tag'>{tag}</div><div class='tm-big'>—</div>" \
                   f"<div class='tm-sub'>No flight chosen yet</div></div>"
        arrive = f" → {escape(str(o['arrival_time']))}" if o.get("arrival_time") else ""
        return (f"<div class='tm-tile'><div class='tm-tag'>{tag} · {escape(str(o['date']))}</div>"
                f"<div class='tm-big'>{escape(str(o['origin']).split(',')[0])} → "
                f"{escape(str(o['destination']).split(',')[0])}</div>"
                f"<div class='tm-sub'>{escape(str(o['airline']))} · {escape(str(o['departure_time']))}{arrive}"
                f" · {o.get('stops', 0)} stop(s)</div>"
                f"<div class='tm-price'>{_money(o['total_price'], o['currency'])}</div>"
                f"{_book_link(links.skyscanner_flight(o, r.get('travellers')), 'Skyscanner')}"
                f"</div>")

    if hotel:
        stars = "★" * int(hotel["stars"]) if isinstance(hotel.get("stars"), (int, float)) and hotel["stars"] else ""
        hotel_tile = (f"<div class='tm-tile'><div class='tm-tag'>Hotel · {hotel['nights']} night(s)</div>"
                      f"<div class='tm-big'>{escape(str(hotel['name']))}</div>"
                      f"<div class='tm-sub'>{stars} {hotel['rooms']} room(s) · "
                      f"{_money(hotel['price_per_night_per_room'], hotel['currency'])} per night</div>"
                      f"<div class='tm-price'>{_money(hotel['total_price'], hotel['currency'])}</div>"
                      f"{_book_link(links.booking_hotel(hotel, hotel_r.get('city'), hotel_r.get('check_in'), hotel_r.get('guests')), 'Booking.com')}"
                      f"</div>")
    else:
        hotel_tile = ("<div class='tm-tile'><div class='tm-tag'>Hotel</div><div class='tm-big'>—</div>"
                      "<div class='tm-sub'>No hotel chosen yet</div></div>")

    if budget:
        used = min(float(budget.get("percent_of_budget_used") or 0), 100)
        color = "#8FD18F" if budget.get("within_budget") else "#E58A8A"
        status = "Within budget" if budget.get("within_budget") else "Over budget"
        budget_tile = (f"<div class='tm-tile'><div class='tm-tag'>Budget · {status}</div>"
                       f"<div class='tm-big'>{_money(budget['total_estimated'], budget['currency'])}</div>"
                       f"<div class='tm-sub'>of {_money(budget['budget'], budget['currency'])} · "
                       f"{_money(budget['remaining'], budget['currency'])} left</div>"
                       f"<div class='tm-bar'><i style='width:{used:.0f}%;background:{color}'></i></div>"
                       f"{_budget_split(budget)}</div>")
    else:
        budget_tile = ("<div class='tm-tile'><div class='tm-tag'>Budget</div><div class='tm-big'>—</div>"
                       "<div class='tm-sub'>Not calculated yet</div></div>")
    return _compact(f"<div class='tm-grid'>{flight_tile('Outbound', out, out_r)}{flight_tile('Return', back, back_r)}"
                    f"{hotel_tile}{budget_tile}</div>")


# ------------------------------------------------------------------ itinerary
def _maps_link(url: str | None, text: str, css: str = "tm-maplink") -> str:
    if not url:
        return ""
    return (f"<a class='{css}' href='{escape(url, quote=True)}' target='_blank' "
            f"rel='noopener noreferrer'>{escape(text)}</a>")


def timeline(plan: dict) -> str:
    city = str(plan.get("city") or "")
    days = []
    for day in plan.get("days", []):
        stops = []
        for item in day.get("items", []):
            place = f"<span class='tm-place'>{escape(str(item['place']))}</span> · " if item.get("place") else ""
            address = f"<span class='tm-addr'>{escape(str(item['address']))}</span>" if item.get("address") else ""
            pin = _maps_link(links.google_maps_place(item, city), "📍 Map ↗")
            stops.append(f"<div class='tm-stop'><span class='tm-time'>{escape(str(item.get('time', '')))}</span>"
                         f"{place}{escape(str(item.get('activity', '')))}{pin}{address}</div>")
        weather = (f"<div class='tm-weather'>☔ {escape(str(day['weather_note']))}</div>"
                   if day.get("weather_note") else "")
        route = _maps_link(links.google_maps_day_route(day.get("items", []), city),
                           "🗺️ Day route in Google Maps ↗", "tm-book")
        days.append(f"<div class='tm-day'><div class='tm-daylabel'><b>DAY {int(day.get('day', 0)):02d}</b>"
                    f"<span>{escape(str(day.get('date', '')))}</span></div>"
                    f"<div class='tm-stops'>{weather}{''.join(stops)}{route}</div></div>")
    return _compact("".join(days))
