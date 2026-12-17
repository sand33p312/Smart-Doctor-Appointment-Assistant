import asyncio
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_server import build_server

PATIENT = {"list_doctors", "recommend_specialization", "get_available_slots", "book_appointment"}
DOCTOR = PATIENT | {"get_day_schedule", "count_patients_by_symptom"}


def names(result):
    return {t.name for t in result.tools}


def test_tools_depend_on_role():
    async def go():
        async with Client(build_server("patient")) as patient:
            assert names(await patient.list_tools()) == PATIENT
            try:
                result = await patient.call_tool("get_day_schedule", {"doctor_name": "Ahuja"})
                assert result.is_error
            except Exception as error:  # the SDK may raise instead
                assert "get_day_schedule" in str(error)
        async with Client(build_server("doctor")) as doctor:
            assert names(await doctor.list_tools()) == DOCTOR

    asyncio.run(go())


def test_stdio_server_in_a_separate_process():
    """A real client talking to the real server over a pipe."""
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(root / "mcp_server.py"), "--role", "patient"],
        env=dict(os.environ),
        cwd=str(root),
    )

    async def go():
        async with Client(stdio_client(params)) as client:
            assert names(await client.list_tools()) == PATIENT
            result = await client.call_tool("book_appointment", {
                "doctor_name": "Ahuja", "patient_email": "a@example.com",
                "date": "tomorrow", "time": "12:00",
            })
            assert not result.is_error, result.content
            again = await client.call_tool("book_appointment", {
                "doctor_name": "Ahuja", "patient_email": "b@example.com",
                "date": "tomorrow", "time": "12:00",
            })
            assert again.is_error
            assert "not available" in again.content[0].text

    asyncio.run(go())
