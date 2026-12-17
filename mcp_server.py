"""MCP server exposing the clinic's tools.

The web app connects to it in process. It can also run on its own over stdio,
for use with any MCP client:

    python mcp_server.py                 # patient tools
    python mcp_server.py --role doctor   # patient and doctor tools
"""

import argparse

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import services
from database import SessionLocal, init_db


def build_server(role: str = "patient", session_factory=SessionLocal) -> MCPServer:
    """Doctor tools are registered only for the doctor role, so a patient
    session cannot call them whatever the model is told."""
    server = MCPServer(f"clinic-{role}", log_level="WARNING")

    def run(function, *args):
        with session_factory() as db:
            try:
                return function(db, *args)
            except services.BookingError as error:
                # Only ToolError text reaches the client; other errors are masked.
                raise ToolError(str(error)) from error

    @server.tool()
    def list_doctors() -> list[dict]:
        """List the doctors and their specializations."""
        return run(services.list_doctors)

    @server.tool()
    def recommend_specialization(symptom: str) -> str:
        """Suggest which kind of doctor to see for a symptom."""
        return services.recommend_specialization(symptom)

    @server.tool()
    def get_available_slots(doctor_name: str, date: str) -> dict:
        """Free appointment slots for one doctor. date is YYYY-MM-DD."""
        return run(services.available_slots, doctor_name, date)

    @server.tool()
    def book_appointment(
        doctor_name: str, patient_email: str, date: str, time: str, symptoms: str = ""
    ) -> dict:
        """Book a slot. date is YYYY-MM-DD, time is HH:MM (24-hour).
        Use 'any' as doctor_name if the patient has no preference."""
        return run(services.book_appointment, doctor_name, patient_email, date, time, symptoms)

    if role == "doctor":

        @server.tool()
        def get_day_schedule(doctor_name: str, date: str = "today") -> dict:
            """A doctor's appointments on one day."""
            return run(services.day_schedule, doctor_name, date)

        @server.tool()
        def count_patients_by_symptom(doctor_name: str, symptom: str) -> dict:
            """How many of a doctor's patients reported a symptom."""
            return run(services.count_by_symptom, doctor_name, symptom)

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=["patient", "doctor"], default="patient")
    args = parser.parse_args()
    # stdout carries the protocol over stdio, so send mock logs to stderr.
    services._mock = lambda service, message: __import__("sys").stderr.write(
        f"[mock {service}] {message}\n"
    )
    init_db()
    build_server(args.role).run("stdio")
