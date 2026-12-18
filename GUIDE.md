# Service guide

[Start the service](README.md) · [Request examples](data/sample_calls.json) · [Test suite](tests)

## Follow a request

A parent asks to move a session. The assistant needs a student ID, a session ID and a specific time. The service checks the caller on every call. A previous search never grants access to a later action.

1. Call `list_students` with the parent’s identity. If several students match, ask the parent to select one.
2. Call `list_sessions` with the selected student ID and `status` set to `upcoming`.
3. Ask for the session or the time if either is unclear.
4. Call `reschedule_session` with the session ID and the requested time.
5. Check `ok` before you report a change. If the service rejects the time, ask for another time.

The host supplies `caller_id` and `role` outside `args`. The service assumes the host verified the identity. A person with direct access to the local endpoint can supply any identity. Keep the service local.

## Tool reference

Send JSON to `POST /tools/<tool_name>`. Use `Content-Type: application/json`. Each entry in `GET /tools` contains a name, a description and a JSON Schema in `parameters`. The schema describes `args` only. Use an empty object when you need no arguments.

| Tool | Required arguments | Optional arguments | Result inside `data` |
|---|---|---|---|
| `list_students` | None | `name` | `students` in ID order |
| `get_roadmap` | `student_id` | None | `student_id`, `updated_at`, `goals` with milestones |
| `list_sessions` | `student_id` | `status` | `sessions` in time order |
| `get_progress` | `student_id` | `from`, `to` | `entries` in date order |
| `search_faqs` | `query` | None | `results` with one policy |
| `reschedule_session` | `session_id`, `new_datetime` | None | Updated `session` |
| `escalate_to_coach` | `student_id`, `reason`, `summary` | None | `task` with the assigned coach and a unique task ID |
| `log_feedback` | `student_id`, `text` | None | `feedback` with a unique feedback ID |

The [request models](contract.py) define the schemas and validate the arguments. The [HTTP layer](main.py) rejects duplicate JSON fields. Otherwise, a second caller ID could replace the first one.

## Reproduce a booking change

Use a fresh test instance. The following example changes a booking. Keep the server running between calls. The commands use Bash and curl.

**Read the booking as the first parent.**

```sh
curl -s http://127.0.0.1:8000/tools/list_sessions -H 'Content-Type: application/json' -d '{"caller_id":"P006","role":"parent","args":{"student_id":"ST008","status":"upcoming"}}'
```

S044 starts on December 27 at 17:00 India Standard Time (IST). P006 and P007 both have access to ST008.

**Try an occupied time.**

```sh
curl -s http://127.0.0.1:8000/tools/reschedule_session -H 'Content-Type: application/json' -d '{"caller_id":"P006","role":"parent","args":{"session_id":"S044","new_datetime":"2026-12-26T16:15:00+05:30"}}'
```

The mentor has another booking. The response excludes the other student’s identity. The action log stays unchanged.

```json
{"ok":false,"error":{"code":"invalid_request","message":"This time is unavailable. Select another time."}}
```

**Try the exact end of the other booking.**

```sh
curl -s http://127.0.0.1:8000/tools/reschedule_session -H 'Content-Type: application/json' -d '{"caller_id":"P006","role":"parent","args":{"session_id":"S044","new_datetime":"2026-12-26T16:45:00+05:30"}}'
```

The service accepts the time. The two sessions share a boundary and do not overlap.

**Read the booking as the second parent.**

```sh
curl -s http://127.0.0.1:8000/tools/list_sessions -H 'Content-Type: application/json' -d '{"caller_id":"P007","role":"parent","args":{"student_id":"ST008","status":"upcoming"}}'
```

Expect one S044 entry at the new time. The log contains one action.

**Reset only the test instance.** This operation deletes all logged actions, including feedback and coach tasks.

```sh
curl -s -X POST http://127.0.0.1:8000/reset
```

The next read returns the original booking. The monthly count returns to zero.

## Interpret errors

A successful response contains `ok: true` and `data`. A rejected tool call contains `ok: false` and an `error` object. Handled tool errors normally use HTTP 200. Check the response body.

| Code | Meaning | Next action |
|---|---|---|
| `forbidden` | The service cannot grant access to this caller or target. | Stop. Do not try other private IDs. |
| `not_found` | The tool, authorized record or supported policy is missing. | Explain what is missing. Do not invent a result. |
| `invalid_request` | The arguments or the requested action fail a check. | Read the message. Correct the input or request a valid time. |
| `needs_clarification` | The policy question has competing matches. | Ask for one topic. |

An HTTP 503 indicates a storage failure. Check the private action log before you repeat an action. The API has no request ID for duplicate detection. Two successful feedback calls create two records.

## Why these rules apply

### Access and record quality

[Service logic](service.py) builds indexes from the source files at startup. A teen can access only their own record. A parent or coach needs a link in both rosters. The service checks session ownership before it checks availability. Unknown and inaccessible target IDs produce the same refusal.

Name searches ignore case and repeated spaces. Coach C02 sees two matches for Aarav. Parent P003 sees only ST003. The service returns approved fields for each tool. It never substitutes a private note for a missing family summary.

The service uses December 21, 2026 at 10:00 IST from [meta.json](data/meta.json). It converts UTC timestamps to IST. The upcoming filter includes future scheduled sessions. The past filter includes earlier sessions and sessions that start at the fixed time. Both filters exclude cancellations. Omit the filter to include cancelled sessions.

Progress bounds use YYYY-MM-DD and include both endpoints. Either bound can stand alone. The loader reads dates such as 17/12/2026 as day, month and year. It converts the stored reference in L010 to ST003. Caller IDs remain case-sensitive.

ST015 has no roadmap and no progress entries. A missing plan returns `not_found`. A search with no entries returns an empty list. ST002’s December 1 plan marks the prototype complete. The December 18 entry L057 says it remains pending. Compare both sources before you describe the current status.

### Policy search

[FAQ search](faq.py) filters by audience before it selects the latest version of each question. Only coaches can see internal policies. An exact question takes priority. Otherwise, search compares phrases and topic words. A match on “move” alone cannot establish that the caller means a booking.

Search can miss unfamiliar phrasing or misinterpret a question. The service returns the stored answer without rewriting it. A policy search never creates an action.

### Changes and storage

F017 sets the notice period and monthly limit. The service measures notice from the fixed time to the current booking. It requires a future destination and counts each successful move in the month of the request. All callers share the student’s count. A paused student can still read records, give feedback and request help.

Use an explicit UTC offset or Z. The service checks the entire session against the student’s schedule and the mentor’s schedule. F016 blocks new bookings from December 30 through January 3 inclusive. S068 remains visible because the source already contains it.

One worker holds a lock while it checks and records each action. This prevents two requests from claiming the same slot. The service writes one JSON line before it publishes a change. At startup it replays booking changes and counts. The log stores coach tasks and feedback locally. No tool sends a message.

Keep the log private. If startup reports an incomplete event, preserve the file and inspect the last line before recovery. Multiple workers would need shared transactional storage.

## Review the evidence

| Run from the project root | What the tests check |
|---|---|
| `uv run --locked python -m pytest -q tests/test_contract.py` | Sample responses, schemas, field privacy, 495 caller and student pairs, 2,244 caller and session pairs |
| `uv run --locked python -m pytest -q tests/test_actions.py` | Concurrent requests, notice limits, failed writes and reset |
| `uv run --locked python -m pytest -q tests/test_faq.py` | Policy versions, internal questions and paraphrases |
| `uv run --locked python -m pytest -q tests/test_evaluator.py` | Duplicate fields, inconsistent links, unsupported questions and changes across restarts |

These are local tests. The assignment provider’s private checks are unavailable.
