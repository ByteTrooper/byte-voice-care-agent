# Byte: a voice-first clinic front-desk agent

Byte is a small voice agent built with **Google ADK** and **Gemini**. It answers like a clinic receptionist: it checks free slots, books and cancels appointments, answers basic clinic questions, and hands emergencies and unclear cases to a human. You can talk to it or type, in English, Hindi, Telugu, Kannada or Tamil.

**Live demo:** https://qwertyuiasdfgmnbvcrtyu-byte-voice-care-agent.hf.space  
Hosted on Hugging Face Spaces (free tier), so the first load after a quiet period can take a few seconds. Everything is fictional demo data. This is not medical advice.

## What it does

- **Books, checks and cancels appointments** through real ADK function tools against a mock scheduling back-end.
- **Voice in, voice out** in the browser: speech recognition and speech synthesis use the Web Speech API (best in Chrome), so there is no audio server to run.
- **Multilingual:** the agent replies in the language the caller uses and follows code-mixed speech ("kal sham ko physician se milna hai").
- **Safe by design:** it never diagnoses or suggests medicines. Emergency phrases route to `escalate_to_human(urgent=True)` and the UI shows a banner telling the caller to dial 112.
- **Visible latency:** each reply shows the tools it called and how long the turn took.

## How it works

```
Browser (mic + speaker, Web Speech API)
   |  POST /api/chat  {session_id, text}
   v
FastAPI (app.py)  ->  ADK Runner + InMemorySessionService
                         |
                         v
                  Agent "byte_care" (Gemini)
                   tools: get_clinic_info, check_availability,
                          book_appointment, cancel_appointment,
                          escalate_to_human
                         |
                         v
                  byte_care/clinic.py  (mock scheduling back-end)
```

- `byte_care/agent.py`: the ADK `Agent`, its instruction and the five tools. The instruction is written for speech: one to three short sentences, no lists, no markdown, one question at a time, and a read-back before any booking.
- `byte_care/clinic.py`: in-memory clinic data, slot logic and bookings. Swap this file for a real scheduling API in production.
- `app.py`: a thin FastAPI wrapper. It creates a session per caller, injects today's date (Asia/Kolkata) into session state so "tomorrow" and "this Thursday" resolve correctly, and returns the reply, the tool names and the latency.
- `static/`: the single-page UI with the Byte robot (it listens, thinks and talks).
- `byte_care/` also works with the ADK dev UI: `adk web` from the repo root.

## Run it locally

You need Python 3.10+ and a free Gemini API key from https://aistudio.google.com/apikey.

```bash
git clone https://github.com/ByteTrooper/byte-voice-care-agent.git
cd byte-voice-care-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GOOGLE_API_KEY=your_key_here
uvicorn app:app --reload --port 8000
```

Open http://localhost:8000. To try the ADK dev UI instead, run `adk web`.

Set `BYTE_MODEL` to use a different Gemini model (default `gemini-3.5-flash-lite`).

Run the tests with `pip install pytest && pytest`.

## Deploy

The repo has a `Dockerfile` for any container host. The live demo runs on a free Hugging Face Space, with the API key stored as a Space secret named `GOOGLE_API_KEY`. The Space is on ZeroGPU hardware, which refuses to start apps without a `@spaces.GPU` function, so `app.py` launches a tiny placeholder Gradio app on a side port when the `spaces` package is present. Byte itself uses no GPU. On a normal host that block is skipped.

## Design choices

- **Tools over free text for anything factual.** Slots, doctors and booking references only come from tool results. The instruction forbids inventing them.
- **Confirm before committing.** `book_appointment` is only called after the caller says yes to a read-back of specialty, date, time, name and phone.
- **Escalation is a tool, not a hope.** Emergencies and "let me talk to a person" both call `escalate_to_human`, which the UI and logs can act on.
- **Browser speech first.** It keeps the demo free and simple. For phone calls (SIP or WhatsApp) the same agent and tools can sit behind a streaming speech pipeline.

## Limits

- Bookings live in memory and reset when the server restarts.
- Browser speech recognition quality varies by browser and language. Typing always works.
- The model is a free-tier Gemini model, so heavy use can hit rate limits. The UI shows a friendly error when that happens.
- No authentication, no real patient data, no real clinic.

## Ideas for next steps

- Streaming speech-to-text and text-to-speech for phone calls.
- Persist bookings in a database and add reminders.
- A small evaluation set of multilingual call scripts to track tool-call accuracy.
