"""FastAPI server: serves the Byte web UI and a chat endpoint backed by the ADK Runner."""
from __future__ import annotations

import datetime as dt
import time
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel, Field

from byte_care.agent import EMERGENCY_WORDS, root_agent


CLINIC_TZ = ZoneInfo("Asia/Kolkata")


def _now() -> dt.datetime:
    return dt.datetime.now(CLINIC_TZ)


APP_NAME = "byte_care"
app = FastAPI(title="Byte voice-care agent")
sessions = InMemorySessionService()
runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=sessions)
STATIC = Path(__file__).parent / "static"


class ChatIn(BaseModel):
    session_id: str | None = None
    text: str = Field(min_length=1, max_length=600)


@app.post("/api/chat")
async def chat(body: ChatIn):
    sid = body.session_id or uuid.uuid4().hex[:12]
    user = "demo-caller"
    if not await sessions.get_session(app_name=APP_NAME, user_id=user, session_id=sid):
        await sessions.create_session(
            app_name=APP_NAME, user_id=user, session_id=sid,
            state={"today": _now().date().isoformat(), "weekday": _now().strftime("%A")},
        )
    msg = types.Content(role="user", parts=[types.Part(text=body.text)])
    t0 = time.perf_counter()
    reply, tools = "", []
    try:
        async for ev in runner.run_async(user_id=user, session_id=sid, new_message=msg):
            for p in (ev.content.parts if ev.content and ev.content.parts else []):
                if p.function_call:
                    tools.append(p.function_call.name)
                if p.text and ev.is_final_response():
                    reply += p.text
    except Exception as e:  # surface quota errors politely
        raise HTTPException(status_code=503, detail=f"Model busy, try again ({type(e).__name__}).")
    ms = round((time.perf_counter() - t0) * 1000)
    urgent = any(w in body.text.lower() for w in EMERGENCY_WORDS)
    return {"session_id": sid, "reply": reply.strip(), "tools": tools, "latency_ms": ms, "urgent": urgent}


@app.get("/api/health")
def health():
    return {"ok": True}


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
