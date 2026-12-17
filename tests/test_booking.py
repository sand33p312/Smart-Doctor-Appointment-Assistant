from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

import database
import services


def test_book_and_slot_disappears(db, tomorrow):
    result = services.book_appointment(db, "Dr. Ahuja", "a@example.com", tomorrow, "5 PM")
    assert result == {"doctor": "Dr. Ravi Ahuja", "date": tomorrow, "time": "17:00"}
    assert "17:00" not in services.available_slots(db, "Ahuja", tomorrow)["free_slots"]


@pytest.mark.parametrize("day,at,email", [
    ("2000-01-01", "17:00", "a@example.com"),  # past
    ("tomorrow", "03:00", "a@example.com"),    # outside working hours
    ("tomorrow", "17:00", "not-an-email"),
    ("next week", "17:00", "a@example.com"),
])
def test_bad_requests_are_refused(db, day, at, email):
    with pytest.raises(services.BookingError):
        services.book_appointment(db, "Ahuja", email, day, at)


def test_any_doctor_moves_to_the_next_free_one(db, tomorrow):
    first = services.book_appointment(db, "any", "a@example.com", tomorrow, "10:00")
    second = services.book_appointment(db, "any", "b@example.com", tomorrow, "10:00")
    assert first["doctor"] != second["doctor"]


def test_simultaneous_requests_cannot_double_book(tomorrow):
    workers = 8
    barrier = Barrier(workers)

    def attempt(i):
        with database.SessionLocal() as db:
            barrier.wait()
            try:
                services.book_appointment(db, "Ahuja", f"p{i}@example.com", tomorrow, "11:00")
                return "booked"
            except services.BookingError:
                return "refused"

    with ThreadPoolExecutor(workers) as pool:
        outcomes = list(pool.map(attempt, range(workers)))
    assert outcomes.count("booked") == 1


def test_symptom_report_is_per_doctor(db, tomorrow):
    services.book_appointment(db, "Desai", "a@example.com", tomorrow, "09:00", "fever")
    services.book_appointment(db, "Ahuja", "b@example.com", tomorrow, "09:00", "fever")
    assert services.count_by_symptom(db, "Desai", "fever")["patients"] == 1
    assert len(services.day_schedule(db, "Desai", tomorrow)["appointments"]) == 1


@pytest.mark.parametrize("symptom,expected", [
    ("I have chest pain", "Cardiologist"),
    ("a skin rash", "Dermatologist"),
    ("fever", "General Physician"),
    ("kidney ache", "General Physician"),
])
def test_specialization(symptom, expected):
    assert services.recommend_specialization(symptom) == expected
