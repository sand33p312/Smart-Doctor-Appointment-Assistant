"""LLM agent. It is an MCP client: it discovers tools from the server at run
time and has no hard-coded tool list of its own."""

import json

from google.genai import types
from mcp import Client

import services

MAX_STEPS = 6

SYSTEM_PROMPT = """You help people book doctor appointments.
Today is {today} and the time is {clock} at the clinic.
Turn phrases like "tomorrow afternoon" or "next Friday" into a YYYY-MM-DD date yourself.
Never invent a doctor, a time slot or an email address. Ask for anything missing.
Confirm doctor, date, time and email with the user before booking."""


async def run_turn(llm, model: str, server, history: list, message: str):
    """Handle one user message. Returns (reply, new history entries)."""
    current = services.now()
    turn = [types.Content(role="user", parts=[types.Part(text=message)])]

    async with Client(server) as mcp:
        tools = (await mcp.list_tools()).tools
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT.format(
                today=current.strftime("%A %Y-%m-%d"), clock=current.strftime("%H:%M")
            ),
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(
                    name=t.name,
                    description=t.description,
                    parameters_json_schema=t.input_schema,
                )
                for t in tools
            ])],
        )

        # The model may need several tools in a row, for example
        # recommend a specialist, list doctors, then check slots.
        for _ in range(MAX_STEPS):
            response = await llm.aio.models.generate_content(
                model=model, contents=history + turn, config=config
            )
            content = response.candidates[0].content if response.candidates else None
            if content is None or not content.parts:
                return "Sorry, I couldn't answer that. Please rephrase.", []
            turn.append(content)

            calls = [p.function_call for p in content.parts if p.function_call]
            if not calls:
                reply = "".join(p.text or "" for p in content.parts if not p.thought)
                return reply, turn

            results = []
            for call in calls:
                result = await mcp.call_tool(call.name, dict(call.args or {}))
                results.append(types.Part(function_response=types.FunctionResponse(
                    id=call.id, name=call.name, response=_payload(result)
                )))
            turn.append(types.Content(role="user", parts=results))

    # Keep the tool results in history, so a booking already made is not forgotten.
    reply = "That took too many steps. Please tell me what to do next."
    turn.append(types.Content(role="model", parts=[types.Part(text=reply)]))
    return reply, turn


def _payload(result) -> dict:
    text = "\n".join(c.text for c in result.content if c.type == "text")
    if result.is_error:
        return {"error": text}
    if result.structured_content is not None:
        return result.structured_content
    try:
        return {"result": json.loads(text)}
    except ValueError:
        return {"result": text}
