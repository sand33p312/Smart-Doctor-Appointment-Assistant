"""Booking and reporting logic. Knows nothing about HTTP, MCP or the LLM."""

import os
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import Appointment, Doctor, Patient

CLINIC_TZ = ZoneInfo(os.getenv("CLINIC_TIMEZONE", "Asia/Kolkata"))
ANY_DOCTOR = {"any", "any doctor", "anyone"}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

SYMPTOM_MAP = {
    "chest pain": "Cardiologist",
    "heart": "Cardiologist",
    "skin": "Dermatologist",
    "rash": "Dermatologist",
    "child": "Pediatrician",
    "kid": "Pediatrician",
    "fever": "General Physician",
    "cough": "General Physician",
    "headache": "General Physician",
}


class BookingError(ValueError):
    """A problem the user can fix. The message is safe to show them."""


def now() -> datetime:
    return datetime.now(CLINIC_TZ).replace(tzinfo=None)


def parse_date(value: str) -> date:
    word = value.strip().lower()
    if word in ("today", "tomorrow", "yesterday"):
        offset = {"yesterday": -1, "today": 0, "tomorrow": 1}[word]
        return now().date() + timedelta(days=offset)
    try:
        return date.fromisoformat(word)
    except ValueError:
        raise BookingError(f"Use a date like YYYY-MM-DD, not '{value}'.")


def parse_time(value: str) -> time:
    cleaned = value.strip().upper().replace(".", "").replace(" ", "")
    for fmt in ("%H:%M", "%I:%M%p", "%I%p"):
        try:
            return datetime.strptime(cleaned, fmt).time()
        except ValueError:
            pass
    raise BookingError(f"Use a time like 17:00 or 5 PM, not '{value}'.")


def find_doctor(db: Session, name: str) -> Doctor:
    """Match 'Ahuja', 'Dr. Ahuja' or 'Dr. Ravi Ahuja'."""
    words = re.sub(r"\b(dr|doctor)\b\.?", " ", name.lower()).split()
    matches = [
        d for d in db.query(Doctor).order_by(Doctor.id)
        if words and all(w in d.name.lower().split() for w in words)
    ]
    if not matches:
        raise BookingError(f"No doctor called '{name}'.")
    if len(matches) > 1:
        names = ", ".join(d.name for d in matches)
        raise BookingError(f"'{name}' matches several doctors: {names}.")
    return matches[0]


def list_doctors(db: Session) -> list[dict]:
    return [
        {"id": d.id, "name": d.name, "specialization": d.specialization}
        for d in db.query(Doctor).order_by(Doctor.id)
    ]


def recommend_specialization(symptom: str) -> str:
    text = symptom.lower()
    for key, specialization in SYMPTOM_MAP.items():
        if re.search(rf"\b{key}s?\b", text):
            return specialization
    return "General Physician"


def _booked_times(db: Session, doctor_id: int, day: date) -> set[time]:
    start = datetime.combine(day, time.min)
    rows = db.query(Appointment.datetime).filter(
        Appointment.doctor_id == doctor_id,
        Appointment.status == "booked",
        Appointment.datetime >= start,
        Appointment.datetime < start + timedelta(days=1),
    )
    return {r.datetime.time() for r in rows}


def _free_slots(db: Session, doctor: Doctor, day: date) -> list[str]:
    slots = doctor.availability if isinstance(doctor.availability, list) else []
    booked = _booked_times(db, doctor.id, day)
    current = now()
    return [
        s for s in slots
        if parse_time(s) not in booked and datetime.combine(day, parse_time(s)) > current
    ]


def available_slots(db: Session, doctor_name: str, day: str) -> dict:
    doctor = find_doctor(db, doctor_name)
    target = parse_date(day)
    return {
        "doctor": doctor.name,
        "date": target.isoformat(),
        "free_slots": _free_slots(db, doctor, target),
    }


def book_appointment(
    db: Session,
    doctor_name: str,
    patient_email: str,
    day: str,
    at: str,
    symptoms: str | None = None,
) -> dict:
    email = patient_email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise BookingError("That email address does not look valid.")
    target = datetime.combine(parse_date(day), parse_time(at))
    if target <= now():
        raise BookingError("That time has already passed.")
    slot = target.strftime("%H:%M")

    # A second attempt runs only if another request won a race with this one.
    for _ in range(5):
        if doctor_name.strip().lower() in ANY_DOCTOR:
            candidates = db.query(Doctor).order_by(Doctor.id).all()
        else:
            candidates = [find_doctor(db, doctor_name)]
        doctor = next(
            (d for d in candidates if slot in _free_slots(db, d, target.date())), None
        )
        if doctor is None:
            raise BookingError(f"{slot} on {target.date()} is not available.")
        try:
            patient = db.query(Patient).filter_by(email=email).first()
            if patient is None:
                patient = Patient(name=email.split("@")[0], email=email)
                db.add(patient)
                db.flush()
            db.add(Appointment(
                doctor_id=doctor.id,
                patient_id=patient.id,
                datetime=target,
                status="booked",
                symptoms=(symptoms or "").strip() or None,
            ))
            db.commit()
        except IntegrityError:
            db.rollback()
            continue

        # Calendar and email are simulated, and run only after the commit.
        _mock("calendar", f"{doctor.name} at {target.isoformat()}")
        _mock("email", f"confirmation to {email}")
        return {"doctor": doctor.name, "date": target.date().isoformat(), "time": slot}

    raise BookingError("That slot was just taken. Please pick another.")


def day_schedule(db: Session, doctor_name: str, day: str = "today") -> dict:
    doctor = find_doctor(db, doctor_name)
    target = parse_date(day)
    start = datetime.combine(target, time.min)
    rows = (
        db.query(Appointment, Patient)
        .join(Patient, Patient.id == Appointment.patient_id)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.status != "cancelled",
            Appointment.datetime >= start,
            Appointment.datetime < start + timedelta(days=1),
        )
        .order_by(Appointment.datetime)
    )
    return {
        "doctor": doctor.name,
        "date": target.isoformat(),
        "appointments": [
            {"time": a.datetime.strftime("%H:%M"), "patient": p.email, "symptoms": a.symptoms}
            for a, p in rows
        ],
    }


def count_by_symptom(db: Session, doctor_name: str, symptom: str) -> dict:
    doctor = find_doctor(db, doctor_name)
    term = symptom.strip()
    if not term:
        raise BookingError("Name a symptom to search for.")
    count = (
        db.query(Appointment.patient_id)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.status != "cancelled",
            Appointment.symptoms.ilike(f"%{term}%", escape="\\"),
        )
        .distinct()
        .count()
    )
    return {"doctor": doctor.name, "symptom": term, "patients": count}


def _mock(service: str, message: str) -> None:
    """Stand-in for a real integration."""
    print(f"[mock {service}] {message}")


def send_report_to_slack(report: dict) -> None:
    _mock("slack", f"report for {report['doctor']}")
