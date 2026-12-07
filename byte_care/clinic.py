"""Mock clinic back-end. In production this would be a scheduling API or EHR.

Everything here is fictional demo data. No real patient information is stored.
"""
from __future__ import annotations

import datetime as dt
import itertools

CLINIC = {
    "name": "Greenleaf Family Clinic (demo)",
    "hours": "Mon-Sat 9:00-17:00, closed Sunday",
    "address": "12 Example Road, Bengaluru (fictional)",
    "services": ["General physician", "Pediatrics", "Dermatology", "Lab tests"],
    "languages": ["English", "Hindi", "Telugu", "Kannada", "Tamil"],
}

_DOCTORS = {
    "general physician": "Dr. Rao",
    "pediatrics": "Dr. Iyer",
    "dermatology": "Dr. Khan",
}
_SLOTS = ["09:30", "10:30", "11:30", "14:00", "15:30", "16:30"]
_booked: dict[tuple[str, str, str], dict] = {}
_ids = itertools.count(1001)


def _parse_date(date: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(date)
    except ValueError:
        return None


def slots_for(specialty: str, date: str) -> dict:
    spec = specialty.strip().lower()
    doctor = _DOCTORS.get(spec)
    if not doctor:
        return {"status": "error", "message": f"Unknown specialty. Choose from {sorted(_DOCTORS)}."}
    d = _parse_date(date)
    if not d:
        return {"status": "error", "message": "Date must be YYYY-MM-DD."}
    if d.weekday() == 6:
        return {"status": "closed", "message": "The clinic is closed on Sundays."}
    free = [s for s in _SLOTS if (spec, date, s) not in _booked]
    return {"status": "ok", "doctor": doctor, "specialty": spec, "date": date, "free_slots": free}


def book(specialty: str, date: str, time: str, patient_name: str, phone: str) -> dict:
    info = slots_for(specialty, date)
    if info["status"] != "ok":
        return info
    if time not in info["free_slots"]:
        return {"status": "error", "message": "That slot is not free.", "free_slots": info["free_slots"]}
    ref = f"GF-{next(_ids)}"
    spec = specialty.strip().lower()
    _booked[(spec, date, time)] = {"ref": ref, "patient": patient_name, "phone": phone}
    return {"status": "booked", "reference": ref, "doctor": info["doctor"], "date": date, "time": time}


def cancel(reference: str) -> dict:
    for key, v in list(_booked.items()):
        if v["ref"].lower() == reference.strip().lower():
            del _booked[key]
            return {"status": "cancelled", "reference": v["ref"]}
    return {"status": "error", "message": "No booking found with that reference."}
