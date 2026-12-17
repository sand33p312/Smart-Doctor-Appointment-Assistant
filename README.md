# Smart Doctor Appointment Assistant

Book doctor appointments by chatting. A Gemini agent works as an
[MCP](https://modelcontextprotocol.io) client: it discovers the clinic's tools
from an MCP server at run time and calls them to check slots and book.

**Stack:** React (Vite), FastAPI, PostgreSQL, SQLAlchemy, MCP Python SDK, Gemini API

## How it works

```
React app ──► FastAPI /chat ──► agent (MCP client) ◄──► Gemini
                                      │ tools/list, tools/call
                                      ▼
                                 MCP server ──► booking logic ──► PostgreSQL
React form and dashboard ──► FastAPI /book, /doctor/report ──► booking logic
```

| File | Job |
|---|---|
| `mcp_server.py` | MCP server: tool definitions |
| `agent.py` | MCP client and the tool-calling loop (up to 6 rounds per message) |
| `services.py` | Booking and report rules |
| `main.py` | HTTP API, roles, chat sessions |

The web app connects to the MCP server in process. The same server also runs
standalone over stdio, so other MCP clients can use it.

## Tools

| Tool | Patient | Doctor |
|---|:-:|:-:|
| `list_doctors` | ✓ | ✓ |
| `recommend_specialization` | ✓ | ✓ |
| `get_available_slots` | ✓ | ✓ |
| `book_appointment` | ✓ | ✓ |
| `get_day_schedule` | | ✓ |
| `count_patients_by_symptom` | | ✓ |

## Design points

- **No double booking:** a unique index lets the database reject a second active
  booking for the same doctor and time, even when requests arrive together.
- **Patient data:** doctor tools exist only on the doctor server. A patient chat
  cannot call them, whatever the prompt says.
- **Errors reach the model:** booking problems are returned as MCP tool errors,
  so the assistant can explain them and suggest another time.

## Run it

Needs Python 3.10+, Node 20.19+ and PostgreSQL.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in your values
python seed.py              # WARNING: deletes existing data
uvicorn main:app --reload
```

```bash
cd doctor-assistant
npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

### Use the MCP server from another client

```bash
python mcp_server.py                 # patient tools, over stdio
python mcp_server.py --role doctor   # all tools
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

18 tests cover booking rules, 8 simultaneous requests for one slot, the MCP
server over stdio, tool access by role, and the agent loop. A scripted fake
stands in for Gemini, so they need no API key. They use SQLite by default; set
`TEST_DATABASE_URL` to run them on PostgreSQL (the database is wiped).

## Limitations

- Calendar, email and Slack are simulated (they print to the log).
- Doctor access is one shared key, not user accounts.
- Patients are not verified: anyone can book with any email address.
- Chat history is kept in memory and is lost on restart.
- All doctors share the same daily slots, and there is no cancel or reschedule.
