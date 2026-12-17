import logging
import os
import secrets
from collections import OrderedDict
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from pydantic import BaseModel, Field

load_dotenv()

import agent
import services
from database import SessionLocal, init_db
from mcp_server import build_server

log = logging.getLogger(__name__)

MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
MAX_SESSIONS = 500
MAX_TURNS = 10

ORIGINS = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,"
    "https://smart-doctor-appointment-assistant.vercel.app",
).split(",")

SERVERS = {role: build_server(role) for role in ("patient", "doctor")}
# (role, session id) -> list of turns. In memory, so it resets on restart.
sessions: OrderedDict = OrderedDict()
_llm = None


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Doctor-Key"],
)


def get_llm():
    global _llm
    if _llm is None:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise HTTPException(503, "The chat assistant is not configured.")
        _llm = genai.Client(api_key=key)
    return _llm


def get_db():
    with SessionLocal() as db:
        yield db


def current_role(x_doctor_key: str | None = Header(default=None)) -> str:
    expected = os.getenv("DOCTOR_API_KEY")
    if x_doctor_key is None:
        return "patient"
    if expected and secrets.compare_digest(x_doctor_key.encode(), expected.encode()):
        return "doctor"
    raise HTTPException(401, "Wrong doctor key.")


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=2000)


class BookingRequest(BaseModel):
    doctor_name: str
    date: str
    time: str
    email: str
    symptoms: str | None = Field(default=None, max_length=500)


@app.get("/doctors")
def doctors(db=Depends(get_db)):
    return services.list_doctors(db)


@app.post("/book")
def book(booking: BookingRequest, db=Depends(get_db)):
    try:
        result = services.book_appointment(
            db, booking.doctor_name, booking.email,
            booking.date, booking.time, booking.symptoms,
        )
    except services.BookingError as error:
        raise HTTPException(409, str(error))
    return {"reply": "Booked with {doctor} on {date} at {time}.".format(**result)}


@app.get("/doctor/report")
def doctor_report(
    doctor_name: str,
    date: str = "today",
    symptom: str | None = None,
    role: str = Depends(current_role),
    db=Depends(get_db),
):
    if role != "doctor":
        raise HTTPException(401, "A doctor key is required.")
    try:
        if symptom:
            report = services.count_by_symptom(db, doctor_name, symptom)
        else:
            report = services.day_schedule(db, doctor_name, date)
    except services.BookingError as error:
        raise HTTPException(400, str(error))
    services.send_report_to_slack(report)
    return report


@app.post("/chat")
async def chat(request: ChatRequest, role: str = Depends(current_role)):
    llm = get_llm()
    # Keyed by role too, so doctor history never leaks into a patient chat.
    key = (role, request.session_id)
    turns = sessions.get(key, [])
    history = [content for turn in turns for content in turn]
    try:
        reply, turn = await agent.run_turn(
            llm, MODEL, SERVERS[role], history, request.message
        )
    except Exception:
        log.exception("chat failed")
        raise HTTPException(502, "The assistant is unavailable. Please try again.")
    if turn:
        sessions[key] = (turns + [turn])[-MAX_TURNS:]
        sessions.move_to_end(key)
        while len(sessions) > MAX_SESSIONS:
            sessions.popitem(last=False)
    return {"reply": reply}
