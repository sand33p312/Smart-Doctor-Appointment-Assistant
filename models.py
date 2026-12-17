from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Doctor(Base):
    __tablename__ = "doctors"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    specialization = Column(String)
    # List of daily slots, e.g. ["09:00", "10:00"].
    availability = Column(JSON)


class Patient(Base):
    __tablename__ = "patients"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True)
    symptoms = Column(String)


class Appointment(Base):
    __tablename__ = "appointments"
    id = Column(Integer, primary_key=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id"))
    patient_id = Column(Integer, ForeignKey("patients.id"))
    datetime = Column(DateTime)  # clinic local time
    status = Column(String)  # booked, cancelled, completed
    symptoms = Column(String)  # reason for this visit

    # The database itself refuses two active bookings for one slot.
    __table_args__ = (
        Index(
            "uq_doctor_slot_booked",
            "doctor_id",
            "datetime",
            unique=True,
            postgresql_where=text("status = 'booked'"),
            sqlite_where=text("status = 'booked'"),
        ),
    )
