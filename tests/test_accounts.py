"""User accounts, the database and saved drafts (offline; each test gets its own empty database)."""
import pytest

from travelmate import auth, booking, db, demo, offers
from travelmate.tools import flights

LEAD = {"name": "Asha Verma", "email": "asha@example.com"}


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(booking, "AUDIT_LOG", tmp_path / "audit.log")
    offers.clear()
    booking._DRAFTS.clear()


def _option_id():
    return flights.search_flights("Pune", "Goa", "2026-12-20", 2, "INR")["options"][0]["id"]


# ------------------------------------------------------------------ passwords
def test_passwords_are_hashed_with_a_random_salt():
    h1, h2 = auth.hash_password("goa-trip-2026"), auth.hash_password("goa-trip-2026")
    assert h1 != h2 and "goa-trip-2026" not in h1 and h1.startswith("scrypt$")
    assert auth.verify_password("goa-trip-2026", h1) and not auth.verify_password("goa-trip-2027", h1)


def test_a_damaged_hash_never_matches():
    assert not auth.verify_password("x", "not-a-hash") and not auth.verify_password("x", "md5$1$2$3$aa$bb")


# ------------------------------------------------------------------ sign up and log in
@pytest.mark.parametrize("username, pw, pw2, reason", [
    ("ab", "longenough1", "longenough1", "Username"),
    ("bad name!", "longenough1", "longenough1", "Username"),
    ("asha", "short", "short", "at least 8"),
    ("asha", "longenough1", "different22", "don't match"),
    ("password1", "password1", "password1", "username as your password"),
])
def test_sign_up_rules(username, pw, pw2, reason):
    with pytest.raises(auth.AuthError, match=reason):
        auth.sign_up(username, pw, pw2)


def test_sign_up_then_log_in_ignoring_case_and_spaces():
    user = auth.sign_up("  Asha_V ", "goa-trip-2026", "goa-trip-2026")
    assert user["username"] == "asha_v"
    assert auth.log_in("ASHA_V", "goa-trip-2026")["id"] == user["id"]


def test_usernames_are_unique_regardless_of_case():
    auth.sign_up("asha", "goa-trip-2026", "goa-trip-2026")
    with pytest.raises(auth.AuthError, match="taken"):
        auth.sign_up("ASHA", "other-pass-99", "other-pass-99")


def test_log_in_errors_never_reveal_which_part_was_wrong():
    auth.sign_up("asha", "goa-trip-2026", "goa-trip-2026")
    with pytest.raises(auth.AuthError) as wrong_password:
        auth.log_in("asha", "nope-nope-1")
    with pytest.raises(auth.AuthError) as unknown_user:
        auth.log_in("nobody", "nope-nope-1")
    assert str(wrong_password.value) == str(unknown_user.value) == "Wrong username or password."


# ------------------------------------------------------------------ trips
def test_trips_belong_to_their_owner():
    asha = auth.sign_up("asha", "goa-trip-2026", "goa-trip-2026")["id"]
    ravi = auth.sign_up("ravi", "another-pass-1", "another-pass-1")["id"]
    trip_id = db.save_trip(asha, "Goa · 3 days", {"answer": "plan"})
    assert [t["title"] for t in db.list_trips(asha)] == ["Goa · 3 days"] and db.list_trips(ravi) == []
    assert db.load_trip(ravi, trip_id) is None                     # someone else's trip id gives nothing
    db.delete_trip(ravi, trip_id)                                   # and cannot be deleted by them
    assert db.load_trip(asha, trip_id) == {"answer": "plan"}
    db.update_trip(asha, trip_id, {"answer": "new plan"})
    assert db.load_trip(asha, trip_id) == {"answer": "new plan"}
    db.delete_trip(asha, trip_id)
    assert db.list_trips(asha) == []


def test_a_saved_sample_trip_can_be_booked_again_after_a_restart():
    result = flights.search_flights("Pune", "Goa", "2026-12-20", 2, "INR")
    offers.clear()                                                  # like a restart
    demo.register_sample_options({"search_flights": [result]})
    assert booking.create_draft(result["options"][0]["id"]).status == "pending"


# ------------------------------------------------------------------ drafts in the database
def test_drafts_and_bookings_survive_a_restart():
    asha = auth.sign_up("asha", "goa-trip-2026", "goa-trip-2026")["id"]
    draft = booking.create_draft(_option_id(), user_id=asha)
    booking._DRAFTS.clear()                                         # memory gone, database stays
    assert booking.get_draft(draft.id).user_id == asha
    record = booking.confirm_booking(draft.id, LEAD, user_confirmed=True, user_id=asha)
    booking._DRAFTS.clear()
    stored = booking.get_draft(draft.id)
    assert stored.status == "confirmed" and stored.confirmation_code == record["confirmation_code"]
    assert [d.id for d in booking.list_user_drafts(asha)] == [draft.id]


def test_a_confirmed_draft_stays_confirmed_after_a_restart():
    draft = booking.create_draft(_option_id())
    booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    booking._DRAFTS.clear()
    with pytest.raises(booking.BookingError, match="confirmed"):     # no double booking after a restart
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)


def test_only_the_owner_can_confirm_or_cancel():
    asha = auth.sign_up("asha", "goa-trip-2026", "goa-trip-2026")["id"]
    ravi = auth.sign_up("ravi", "another-pass-1", "another-pass-1")["id"]
    draft = booking.create_draft(_option_id(), user_id=asha)
    with pytest.raises(booking.BookingError, match="another account"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True, user_id=ravi)
    with pytest.raises(booking.BookingError, match="another account"):
        booking.cancel_draft(draft.id, user_id=ravi)
    with pytest.raises(booking.BookingError, match="another account"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)  # logged out: refused too
    assert booking.get_draft(draft.id).status == "pending" and booking.list_user_drafts(ravi) == []


def test_assistant_drafts_are_given_to_the_logged_in_user():
    asha = auth.sign_up("asha", "goa-trip-2026", "goa-trip-2026")["id"]
    draft_id = booking.prepare_booking(_option_id())["draft_id"]   # what the AI tool does
    booking.assign_owner(draft_id, asha)
    booking._DRAFTS.clear()
    assert booking.get_draft(draft_id).user_id == asha


def test_a_database_failure_never_blocks_a_booking(monkeypatch):
    def broken(row):
        raise RuntimeError("disk full")
    monkeypatch.setattr(db, "save_draft", broken)
    draft = booking.create_draft(_option_id())
    assert booking.confirm_booking(draft.id, LEAD, user_confirmed=True)["confirmation_code"].startswith("MOCK-")
    assert "db_error" in booking.AUDIT_LOG.read_text()
