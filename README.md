# Alcovia assistant tools

## MiniLM experiment

This branch compares four retrieval modes. The default remains `lexical`. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the repository root.

```sh
uv run --locked --extra semantic python model_files.py
uv run --locked --extra semantic python -m benchmarks.compare
```

The first command downloads a pinned [MiniLM model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) and tokenizer into the user cache. The files use about 114 MB. Set `FAQ_MODELS` to select another folder. The service uses local CPU inference. The quantized model targets x86 CPUs with AVX2.

Set `FAQ_MODE` before startup to select a mode. Use `uv run --locked --extra semantic uvicorn main:app` for model runs. Missing model files or dependencies trigger lexical fallback. Set `FAQ_REQUIRE_MODEL=1` to fail startup instead. The benchmark requires the selected model.

| Mode | Retrieval | Existing tests | Earlier checks | New cases | FAQ p95 |
|---|---|---:|---:|---:|---:|
| lexical | Original word and spelling scores | 161/161 | 260/260 | 73/100 | 2.93 ms |
| semantic | Full precision, cosine similarity | 125/161 | 225/260 | 74/100 | 7.43 ms |
| hybrid | Lexical first, then full precision with word coverage | 158/161 | 257/260 | 79/100 | 7.52 ms |
| quantized | Lexical first, then 8-bit inference with stricter evidence checks | 161/161 | 260/260 | 73/100 | 6.11 ms |

The [benchmark](benchmarks/compare.py) runs 20 service checks and [80 FAQ cases](benchmarks/questions.txt). It scores each case once. The latency column shows the 95th percentile of three warm passes through FastAPI TestClient on the evaluation machine. The earlier external suites ran separately.

For 44 answerable questions, the four modes retrieved 17, 39, 25 and 17 correct policies respectively. For the other 36 questions, the service should decline or ask for clarification. The full-precision hybrid incorrectly applied individual session duration to group mentoring and sibling discounts to cousins. The quantized hybrid produced no additional correct answers. Retain the lexical baseline.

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
