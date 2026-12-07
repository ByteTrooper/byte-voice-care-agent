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


def test_prompt_has_clinic_facts_and_no_info_tool():
    from byte_care import agent

    assert "Greenleaf" in agent.INSTRUCTION and "{facts}" not in agent.INSTRUCTION
    assert "get_clinic_info" not in [t.__name__ for t in agent.root_agent.tools]


def test_faq_cache_skips_model():
    import app

    assert "Monday" in app._faq("What are your clinic hours?")
    assert app._faq("book me an appointment, what are your hours") is None
