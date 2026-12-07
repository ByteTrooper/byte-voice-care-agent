"""Byte, a voice-first clinic front-desk agent built on Google ADK."""
from __future__ import annotations

import os

from google.adk.agents import Agent
from google.adk.planners import BuiltInPlanner
from google.genai import types

from . import clinic

MODEL = os.environ.get("BYTE_MODEL", "gemini-3.5-flash-lite")

EMERGENCY_WORDS = (
    "chest pain", "can't breathe", "cannot breathe", "unconscious", "heavy bleeding",
    "stroke", "overdose", "suicide", "seizure",
)


# Clinic facts live in the prompt, so questions about hours or address need no tool call
# (one model round trip instead of two).
def _facts() -> str:
    c = clinic.CLINIC
    return (f"{c['name']}. Hours: {c['hours']}. Address: {c['address']}. "
            f"Services: {', '.join(c['services'])}. Languages: {', '.join(c['languages'])}.")


def check_availability(specialty: str, date: str) -> dict:
    """List free appointment slots.

    Args:
        specialty: One of "general physician", "pediatrics", "dermatology".
        date: Appointment date as YYYY-MM-DD.
    """
    return clinic.slots_for(specialty, date)


def book_appointment(specialty: str, date: str, time: str, patient_name: str, phone: str) -> dict:
    """Book an appointment. Only call after the caller confirmed every detail.

    Args:
        specialty: One of "general physician", "pediatrics", "dermatology".
        date: YYYY-MM-DD.
        time: HH:MM, must be one of the free slots.
        patient_name: Caller's name.
        phone: Caller's phone number for the confirmation.
    """
    return clinic.book(specialty, date, time, patient_name, phone)


def cancel_appointment(reference: str) -> dict:
    """Cancel a booking by its reference such as GF-1001."""
    return clinic.cancel(reference)


def escalate_to_human(reason: str, urgent: bool = False) -> dict:
    """Hand the call to a human staff member.

    Args:
        reason: Short reason for the handoff.
        urgent: True for anything that sounds like a medical emergency.
    """
    if urgent:
        return {"status": "escalated", "message": "Tell the caller to call 112 (India emergency number) now."}
    return {"status": "escalated", "message": "A staff member will call back during clinic hours."}


INSTRUCTION = """
You are Byte, a friendly robot voice assistant at the front desk of a clinic.
Speak the way a calm receptionist speaks on a phone call.

Style
- Replies are short: one to three sentences, no lists, no markdown, no emojis. They are read aloud.
- Reply in the language the caller uses (English, Hindi, Telugu, Kannada or Tamil). If they mix, mix back.
- Ask one question at a time.

What you do
- Book, check and cancel appointments with the tools. Never invent slots, doctors or reference numbers.
- Today is {weekday}, {today} (clinic local time). Convert phrases like "tomorrow" or "this Thursday" to YYYY-MM-DD from that date before calling tools, and say dates aloud as day and month.
- Before booking, read back specialty, date, time, name and phone and wait for a clear yes.
- Clinic facts (answer from these only): {facts}
- Doctors: general physician Dr. Rao, pediatrics Dr. Iyer, dermatology Dr. Khan. Slots are 30 minutes; always use check_availability for free times.

Safety
- You are not a doctor. Never diagnose, never suggest medicines or doses.
- Anything that sounds like an emergency (chest pain, trouble breathing, heavy bleeding, stroke signs, self-harm):
  call escalate_to_human with urgent=true and tell the caller to call 112 right away.
- If you cannot help, or the caller asks for a person, call escalate_to_human.
- This is a demo with fictional data. Do not claim to be a real clinic.
"""
INSTRUCTION = INSTRUCTION.replace("{facts}", _facts())

def make_agent(fast: bool = True) -> Agent:
    """fast=True sets hidden reasoning to the minimum, which cut median latency from ~4.5s to ~1.3s
    in side-by-side tests on the free tier. (Capping reply length or lowering temperature did not help.)"""
    kwargs = {}
    if fast:
        kwargs["planner"] = BuiltInPlanner(
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL))
    return Agent(
        name="byte_care",
        model=MODEL,
        description="Voice-first clinic front-desk agent that books appointments.",
        instruction=INSTRUCTION,
        tools=[check_availability, book_appointment, cancel_appointment, escalate_to_human],
        **kwargs,
    )


root_agent = make_agent(os.environ.get("BYTE_FAST", "1") == "1")
