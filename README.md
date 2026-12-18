# Alcovia assistant tools

Run `uv run --locked uvicorn main:app` from the repository root. [uv](https://docs.astral.sh/uv/) installs the locked dependencies. The service uses Python 3.11 or later and one worker.

Open [GET /tools](http://127.0.0.1:8000/tools) for the eight descriptions and argument schemas. Send a [sample request](data/sample_calls.json) to `POST /tools/<tool_name>`. Use `POST /reset` to restore the source records and clear `actions_log.jsonl`.

## Verify the service

Run `uv run --locked python -m pytest -q`. Tests use temporary logs. Add `-k shared_family` to run the booking example alone.

| Check | Implementation | Evidence |
|---|---|---|
| Tool schemas and sample responses | [contract.py](contract.py), [main.py](main.py) | [Examples and access checks](tests/test_contract.py) |
| Booking conflicts, log replay and reset | [service.py](service.py) | [Action sequences](tests/test_actions.py) |
| Policy versions and audience | [faq.py](faq.py) | [Search cases](tests/test_faq.py) |

## Data decisions and assumptions

- The host authenticates the caller. The service checks the role and both sides of each relationship. Unknown and inaccessible targets return the same refusal. Only coaches can read internal FAQs. All roles receive the family summary. The service excludes internal notes, including the instruction in S010.
- P006 and P007 share access to ST008. Either parent can move S044. Both see the change. A paused student retains access to records, feedback and coach tasks.
- The service uses the fixed clock in `meta.json`. It converts UTC to India Standard Time and reads slash dates as day/month/year. S006 is past despite its status. S057 appears once. Omit the session filter to include cancellations.
- ST015 has no roadmap and no progress entries. The service returns `not_found` for the plan and an empty list for progress. L057 contradicts ST002’s roadmap. Each tool preserves its source.
- Search selects the latest visible policy for each question. F017 and F018 replace F002 and F003. Search uses terms and phrases. It can miss unfamiliar wording.
- F017 requires 12 hours of notice before the current start. Each successful move counts toward three changes per student per request month. New times must be in the future. Student and mentor bookings can touch but cannot overlap. F016 blocks new bookings from Dec 30 through Jan 3. Existing S068 remains visible.
- A lock protects changes and reset. The service replays the local log at startup. Keep the log private. The test reset endpoint has no authentication. Run the service locally.
