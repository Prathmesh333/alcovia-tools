# Alcovia assistant tools

This local HTTP service gives teens, parents and coaches access to eight tools. It checks each request before it reads student records or changes a booking. It uses synthetic data and sends no messages.

## Run the service

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run the following command. uv selects Python 3.11 or later and installs the locked dependencies.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) to inspect the argument schemas. Try this read-only request in a second terminal with Bash or PowerShell 7.

```sh
curl -s http://127.0.0.1:8000/tools/list_students -H 'Content-Type: application/json' -d '{"caller_id":"P004","role":"parent","args":{}}'
```

Expect two students, ST005 and ST006. The service checks both parent and student records before it returns a name.

## Check the behavior

Run `uv run --locked python -m pytest -q`. Tests use temporary logs. Add `-k shared_family` to see how two parents share one booking.

| Data finding | Decision |
|---|---|
| S010 contains instructions in a private note. | Return only the family summary. Keep internal notes out of every response. |
| S006 has a past start. S057 appears twice. | Use the clock in `meta.json` and show each session once. |
| L057 disagrees with ST002’s roadmap. | Preserve both dated records so the caller can see the conflict. |
| Two policies have older versions. | Select the latest visible answers, F017 and F018. |
| F017 limits changes. | Require 12 hours of notice before the current start. Count three moves per student per request month. |

The host supplies the authenticated identity. Use one worker on a local machine. The service replays `actions_log.jsonl` at startup. **POST /reset clears this log and restores the original bookings.** The test endpoint has no authentication.

[Service guide and examples](GUIDE.md) · [All eight sample calls](data/sample_calls.json) · [Evaluator tests](tests/test_evaluator.py)
