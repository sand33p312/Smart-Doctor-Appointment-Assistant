"""HTTP and agent tests. A scripted fake stands in for Gemini, so no API key
or network is needed. The MCP calls underneath are real."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.genai import types

import main


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.aio = SimpleNamespace(models=self)

    async def generate_content(self, model, contents, config):
        self.requests.append((list(contents), config))
        parts = self.replies.pop(0)
        content = types.Content(role="model", parts=parts)
        return SimpleNamespace(candidates=[SimpleNamespace(content=content)])


def call(name, **args):
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


def say(text):
    return types.Part(text=text)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DOCTOR_API_KEY", "test-key")
    main.sessions.clear()
    with TestClient(main.app) as test_client:
        yield test_client


def test_agent_chains_several_mcp_tools(client, monkeypatch, tomorrow):
    llm = FakeLLM(
        [call("recommend_specialization", symptom="fever")],
        [call("get_available_slots", doctor_name="Desai", date=tomorrow)],
        [call("book_appointment", doctor_name="Desai", patient_email="a@example.com",
              date=tomorrow, time="15:00", symptoms="fever")],
        [say("Booked.")],
    )
    monkeypatch.setattr(main, "_llm", llm)
    response = client.post("/chat", json={"session_id": "s", "message": "I have a fever"})
    assert response.json() == {"reply": "Booked."}

    contents, config = llm.requests[-1]
    results = [p.function_response for c in contents for p in c.parts if p.function_response]
    assert [r.name for r in results] == [
        "recommend_specialization", "get_available_slots", "book_appointment"]
    assert not any("error" in r.response for r in results), results
    declared = {d.name for d in config.tools[0].function_declarations}
    assert "get_day_schedule" not in declared


def test_tool_errors_go_back_to_the_model(client, monkeypatch):
    llm = FakeLLM([call("get_available_slots", doctor_name="Nobody", date="tomorrow")],
                  [say("No such doctor.")])
    monkeypatch.setattr(main, "_llm", llm)
    client.post("/chat", json={"session_id": "s", "message": "hi"})
    result = llm.requests[-1][0][-1].parts[0].function_response
    assert "No doctor called" in result.response["error"]


def test_doctor_report_needs_the_key(client):
    url = "/doctor/report?doctor_name=Ahuja"
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"X-Doctor-Key": "wrong"}).status_code == 401
    assert client.get(url, headers={"X-Doctor-Key": "test-key"}).status_code == 200


def test_form_booking_conflict(client, tomorrow):
    body = {"doctor_name": "Ahuja", "date": tomorrow, "time": "14:00", "email": "a@example.com"}
    assert client.post("/book", json=body).status_code == 200
    assert client.post("/book", json=body).status_code == 409
