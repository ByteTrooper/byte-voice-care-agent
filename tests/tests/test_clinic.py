from byte_care import clinic


def test_sunday_closed():
    assert clinic.slots_for("pediatrics", "2026-12-13")["status"] == "closed"


def test_book_and_cancel():
    r = clinic.book("dermatology", "2026-12-10", "10:30", "Asha", "9000000000")
    assert r["status"] == "booked"
    assert "10:30" not in clinic.slots_for("dermatology", "2026-12-10")["free_slots"]
    assert clinic.book("dermatology", "2026-12-10", "10:30", "B", "1")["status"] == "error"
    assert clinic.cancel(r["reference"])["status"] == "cancelled"
    assert "10:30" in clinic.slots_for("dermatology", "2026-12-10")["free_slots"]


def test_unknown_specialty():
    assert clinic.slots_for("cardiology", "2026-12-10")["status"] == "error"
