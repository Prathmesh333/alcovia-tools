# Alcovia assistant tools

This FastAPI service lets teens, parents and coaches check student progress, find program policies and manage sessions. It runs locally on synthetic data. No tool sends a message.

## Run and test

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Run this command from the repository root. uv selects Python 3.11 or later and installs the locked dependencies.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) for tool descriptions and argument schemas. In a second terminal, try this request with Bash and curl.

```sh
curl -s http://127.0.0.1:8000/tools/list_students -H 'Content-Type: application/json' -d '{"caller_id":"P004","role":"parent","args":{}}'
```

Expect `ok: true` and two students in `data.students`, ST005 and ST006.

Run `uv run --locked python -m pytest -q` for the [full test suite](tests). Tests use temporary logs. Add `-k shared_family` to verify that both parents see a booking change.

## Choose a tool

Send JSON to `POST /tools/<tool_name>`. The host supplies the authenticated `caller_id` and `role`. Put tool arguments in `args`. See the [eight request and response examples](data/sample_calls.json).

| Goal | Tools |
|---|---|
| Identify a student | Use `list_students` to search by name. Ask which student if several match. |
| Check progress | Compare `get_roadmap` with `get_progress`. Progress dates are optional and inclusive. |
| Move a booking | Find the session ID with `list_sessions`. Call `reschedule_session` with the requested time and UTC offset. |
| Check a policy | Ask `search_faqs` one question at a time. |
| Request help or leave feedback | `escalate_to_coach` creates a task. `log_feedback` records a comment. |

Check `ok` before reporting success. If it is false, read `error.code` and `error.message`. Stop on `forbidden`. Ask for more detail on `needs_clarification`.

## Data and decisions

- **Access.** Teens see their own records. Parent and coach links must agree in both rosters. Responses exclude internal notes, including the instruction in S010.
- **Records.** The clock in [meta.json](data/meta.json) puts S006 in the past despite its scheduled status. Identical copies of S057 appear once. L057 contradicts ST002’s roadmap, so each tool preserves its dated record.
- **Policies.** Search indexes the latest visible questions and answers. Only coaches see internal FAQs. Exact questions take priority. Otherwise, search checks key details, tolerates minor spelling errors and gives rare words more weight. Close matches can trigger a clarification request.
- **Scheduling.** F017 requires 12 hours of notice before the current start. Each successful move counts toward the student’s limit of three in the request month. Student and mentor bookings can touch but cannot overlap. F016 blocks new times from December 30 through January 3.

Use one local worker so all requests share the same booking state. The service replays successful actions from `actions_log.jsonl` at startup. **The unauthenticated test endpoint `POST /reset` clears the log and restores the original data.**
