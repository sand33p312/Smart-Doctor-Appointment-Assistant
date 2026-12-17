"""Reset the demo data. This DELETES all doctors, patients and appointments."""

from database import SessionLocal, init_db
from models import Appointment, Doctor, Patient

SLOTS = ["09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00", "17:00", "18:00"]

DOCTORS = [
    ("Dr. Ravi Ahuja", "Cardiologist"),
    ("Dr. Priya Sharma", "Dermatologist"),
    ("Dr. Anil Kumar", "Pediatrician"),
    ("Dr. Sunita Desai", "General Physician"),
]


def seed_database():
    init_db()
    with SessionLocal.begin() as db:
        # Appointments first, because they point at the other two tables.
        for model in (Appointment, Patient, Doctor):
            db.query(model).delete()
        db.add_all(
            Doctor(name=name, specialization=spec, availability=SLOTS)
            for name, spec in DOCTORS
        )
    print(f"Seeded {len(DOCTORS)} doctors.")


if __name__ == "__main__":
    seed_database()
