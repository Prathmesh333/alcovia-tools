# Alcovia assistant tools

FastAPI tools for student records, policies and bookings. [Assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [Eight sample calls](data/sample_calls.json)

**Run locally.** Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then start one worker from the repository root.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) for argument schemas. Send a sample’s `request` to `POST /tools/<tool_name>`. Run `uv run --locked python -m pytest -q` in a second terminal. Tests use temporary logs.

**Rescheduling.** Parent `P014` asks to move Kiara’s December 29 session. The assistant finds `ST014` with `list_students`, then calls `list_sessions` with `status: "upcoming"`. If several bookings match, it asks which one to move.

The assistant sends `S005` and `2026-12-28T17:30:00+05:30` to `reschedule_session`. After the move, Kiara and her parent see December 28 at 5:30 PM IST. A rejected move leaves the booking and monthly count unchanged.

## Decisions from the data

- **Privacy.** The host authenticates the caller. Teens see their own records. Both the adult’s roster and the student’s record must confirm access. We discard phone numbers and private notes, including the instruction embedded in S010.
- **Conflicting records.** [meta.json](data/meta.json) fixes the clock. S006 is past despite its scheduled status. We count S057 once. For ST002, the roadmap marks a prototype complete but a later progress entry says it is pending. Both records remain visible.
- **Actions.** F017 supersedes F002. We require 12 hours’ notice before the current start and allow three changes per student in the month of the request. We reject overlaps and winter break dates. One worker writes actions to `actions_log.jsonl` and replays booking changes on restart. Feedback and coach tasks send no messages.
- **FAQ search.** We search the latest policies visible to the caller. Lexical search can miss paraphrases. Our 456 cases include refusals and clarifications. The default needs no model download and passed 332 cases. Optional MiniLM reranking passed 365.

**Local only.** `POST /reset` clears the log and restores synthetic data without authentication.

[MiniLM results](https://github.com/Prathmesh333/alcovia-tools/pull/1) · [Parallel search diagram](https://github.com/Prathmesh333/alcovia-tools/pull/2) · [Reranker setup and nine-method comparison](https://github.com/Prathmesh333/alcovia-tools/pull/3)
