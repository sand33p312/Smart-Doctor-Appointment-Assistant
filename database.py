import logging
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from models import Appointment, Base

load_dotenv()
log = logging.getLogger(__name__)

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg2://admin:admin@localhost:5432/doctor_app"
)
# Some hosts hand out "postgres://" URLs, which SQLAlchemy does not accept.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


def init_db():
    """Create tables, and upgrade a database made by the earlier version."""
    Base.metadata.create_all(engine)

    columns = {c["name"] for c in inspect(engine).get_columns("appointments")}
    if "symptoms" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE appointments ADD COLUMN symptoms VARCHAR"))

    for index in Appointment.__table__.indexes:
        try:
            index.create(engine, checkfirst=True)
        except Exception:
            log.exception(
                "Could not create index %s. Remove duplicate bookings and restart.",
                index.name,
            )
