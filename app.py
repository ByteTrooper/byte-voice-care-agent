"""FastAPI server: serves the Byte web UI and a chat endpoint backed by the ADK Runner."""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import httpx
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel, Field

from byte_care import clinic
from byte_care.agent import EMERGENCY_WORDS, make_agent, root_agent


CLINIC_TZ = ZoneInfo("Asia/Kolkata")


def _now() -> dt.datetime:
    return dt.datetime.now(CLINIC_TZ)


APP_NAME = "byte_care"
app = FastAPI(title="Byte voice-care agent")
sessions = InMemorySessionService()
runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=sessions)


def _use_safe_runner() -> None:
    """If the model rejects the low-latency settings, fall back to plain defaults once."""
    global runner
    runner = Runner(agent=make_agent(False), app_name=APP_NAME, session_service=sessions)


# Latency trick: answers to plain clinic-fact questions never need the model.
_FAQ = [
    (("hour", "opening time", "closing time", "open on", "when are you open", "what time do you open"),
     "We are open Monday to Saturday, nine in the morning to five in the evening, and closed on Sunday."),
    (("address", "where are you", "located", "location"),
     f"We are at {clinic.CLINIC['address']}."),
    (("what services", "which services", "what do you offer", "which languages", "what languages"),
     "We offer general physician, pediatrics, dermatology and lab tests. I can talk in English, Hindi, Telugu, Kannada and Tamil."),
]


def _faq(text: str) -> str | None:
    t = text.lower()
    if len(t) > 80 or any(w in t for w in ("book", "cancel", "appointment", "slot")):
        return None
    for keys, ans in _FAQ:
        if any(k in t for k in keys):
            return ans
    return None


URGENT_REPLY = "This sounds like an emergency. Please call 112 right now. I am alerting our staff."
STATIC = Path(__file__).parent / "static"


class ChatIn(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1, max_length=600)


async def _ensure_session(sid: str | None) -> str:
    sid = sid or uuid.uuid4().hex[:12]
    user = "demo-caller"
    if not await sessions.get_session(app_name=APP_NAME, user_id=user, session_id=sid):
        await sessions.create_session(
            app_name=APP_NAME, user_id=user, session_id=sid,
            state={"today": _now().date().isoformat(), "weekday": _now().strftime("%A")},
        )
    return sid


def _urgent(text: str) -> bool:
    return any(w in text.lower() for w in EMERGENCY_WORDS)


async def _events(sid: str, text: str):
    """Yield ('early'|'tool'|'delta', value) as soon as each is known."""
    cached = _faq(text)
    if cached:
        yield "cached", cached
        return
    if _urgent(text):
        yield "early", URGENT_REPLY
    for attempt in (0, 1):
        got_any = False
        try:
            async for item in _run(sid, text):
                got_any = True
                yield item
            return
        except Exception as e:
            if attempt == 0 and not got_any and "INVALID_ARGUMENT" in str(e):
                _use_safe_runner()
                continue
            raise


async def _run(sid: str, text: str):
    msg = types.Content(role="user", parts=[types.Part(text=text)])
    streamed = False
    async for ev in runner.run_async(
        user_id="demo-caller", session_id=sid, new_message=msg,
        run_config=RunConfig(streaming_mode=StreamingMode.NONE),  # SSE mode returned empty text after tool calls in this ADK version
    ):
        parts = ev.content.parts if ev.content and ev.content.parts else []
        for p in parts:
            if p.function_call:
                yield "tool", p.function_call.name
            elif p.text and ev.partial:
                streamed = True
                yield "delta", p.text
            elif p.text and ev.is_final_response():
                if not streamed:
                    yield "delta", p.text
                streamed = False


@app.post("/api/chat")
async def chat(body: ChatIn):
    sid = await _ensure_session(body.session_id)
    t0 = time.perf_counter()
    reply, tools = "", []
    try:
        async for kind, val in _events(sid, body.text):
            if kind == "tool":
                tools.append(val)
            elif kind == "cached":
                reply, tools = val, ["faq-cache"]
            elif kind == "delta":
                reply += val
    except Exception as e:  # surface quota errors politely
        raise HTTPException(status_code=503, detail=f"Model busy, try again ({type(e).__name__}: {str(e)[:120]}).")
    ms = round((time.perf_counter() - t0) * 1000)
    return {"session_id": sid, "reply": reply.strip(), "tools": tools, "latency_ms": ms, "urgent": _urgent(body.text)}


@app.post("/api/stream")
async def stream(body: ChatIn):
    """Server-sent events: tool, delta (reply text as it is generated), done."""
    sid = await _ensure_session(body.session_id)

    async def gen():
        t0 = time.perf_counter()
        first, tools = None, []
        yield f"data: {json.dumps({'type': 'start', 'session_id': sid, 'urgent': _urgent(body.text)})}\n\n"
        try:
            async for kind, val in _events(sid, body.text):
                if kind == "tool":
                    tools.append(val)
                    yield f"data: {json.dumps({'type': 'tool', 'name': val})}\n\n"
                elif kind == "early":
                    yield f"data: {json.dumps({'type': 'early', 'text': val})}\n\n"
                else:
                    if kind == "cached":
                        tools.append("faq-cache")
                    if first is None:
                        first = round((time.perf_counter() - t0) * 1000)
                    yield f"data: {json.dumps({'type': 'delta', 'text': val})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': f'Model busy, try again ({type(e).__name__}).'})}\n\n"
            return
        total = round((time.perf_counter() - t0) * 1000)
        yield f"data: {json.dumps({'type': 'done', 'tools': tools, 'first_ms': first, 'latency_ms': total})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"cache-control": "no-cache", "x-accel-buffering": "no"})


@app.post("/api/warm")
async def warm():
    """Called when the page opens: warms the model connection so the first real reply is fast."""
    sid = await _ensure_session("warm-" + uuid.uuid4().hex[:6])
    t0 = time.perf_counter()
    try:
        async for _ in _events(sid, "hi"):
            pass
    except Exception:
        pass
    return {"ok": True, "ms": round((time.perf_counter() - t0) * 1000)}


# Optional Fish Audio S3 Pro voice. The key lives only in the FISH_API_KEY secret, never in the repo.
FISH_URL = "https://api.fish.audio/v1/tts"
_tts_calls: list[float] = []
TTS_PER_HOUR = 120  # protects the free credits from abuse of this public demo


INDIAN_VOICE = os.environ.get("FISH_VOICE_ID", "b67de7cfa4c6404ba5fb913b564b77dc")  # community voice: young Indian-accent female


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    voice: str = "indian"  # "indian" or "default"


@app.post("/api/tts")
async def tts(body: TtsIn):
    key = os.environ.get("FISH_API_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Fish voice is not configured.")
    now = time.time()
    _tts_calls[:] = [t for t in _tts_calls if now - t < 3600]
    if len(_tts_calls) >= TTS_PER_HOUR:
        raise HTTPException(status_code=429, detail="Voice limit reached, try again later.")
    _tts_calls.append(now)
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(
                FISH_URL,
                headers={"Authorization": f"Bearer {key}", "model": os.environ.get("FISH_MODEL", "s3-pro-free"), "content-type": "application/json"},
                json={"text": body.text, "format": "mp3", "latency": "balanced",
                      **({"reference_id": INDIAN_VOICE} if body.voice == "indian" else {})},
            )
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Voice service unreachable ({type(e).__name__}).")
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Voice service error {r.status_code}.")
    return Response(content=r.content, media_type="audio/mpeg", headers={"cache-control": "no-store"})


@app.get("/api/health")
def health():
    return {"ok": True, "fish_voice": bool(os.environ.get("FISH_API_KEY"))}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


if __name__ == "__main__":  # used by hosts that run `python app.py` (e.g. Hugging Face Spaces)
    import os

    import uvicorn

    try:
        # This Space is on ZeroGPU hardware, which only starts if it sees a Gradio app with a
        # @spaces.GPU function. Byte needs no GPU (Gemini does the thinking), so launch a tiny
        # placeholder Gradio app on a side port to satisfy that check.
        import gradio as gr
        import spaces

        @spaces.GPU
        def _no_gpu_needed(x: str) -> str:
            return x

        with gr.Blocks() as _placeholder:
            gr.Interface(_no_gpu_needed, "text", "text")
        _placeholder.launch(server_port=7861, prevent_thread_lock=True, quiet=True)
    except ImportError:
        pass

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 7860)))
