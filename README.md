# Alcovia assistant tools

Eight FastAPI tools let teens, parents and coaches check progress, find policies, move sessions and request help. [Assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [Sample calls](data/sample_calls.json)

## Run and test

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, start one worker.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) for argument schemas. Send each sample's `request` to `POST /tools/<tool_name>`. The host app authenticates the caller and supplies `caller_id` and `role`.

Run `uv run --locked python -m pytest -q` in a second terminal. Tests use temporary logs. **Local evaluation only.** Unauthenticated `POST /reset` clears the action log and restores the synthetic data.

## Decisions from the data

- **Privacy.** Teens see their own records. The student's record and the adult's roster must agree. P004 has two children, so the assistant must clarify ambiguous names. Session summaries exclude private notes, including instructions embedded in S010.
- **Time and history.** [meta.json](data/meta.json) fixes the clock in India Standard Time. S006 is past despite its scheduled status. We count duplicate S057 once and preserve conflicting roadmap and progress entries for ST002.
- **Rescheduling.** The newest visible policy F017 requires 12 hours' notice before the current start. All callers share three changes per student in the month of the request. Moves require active enrollment and cannot overlap the student's or mentor's other bookings or the winter break. One worker serializes changes and replays `actions_log.jsonl` after restart.
- **FAQ search.** The default uses lexical search over the latest policies the caller can see. It can miss paraphrases. MiniLM reranking tied the default on 60 new questions and requires extra downloads.

[MiniLM](https://github.com/Prathmesh333/alcovia-tools/pull/1) · [Parallel retrieval](https://github.com/Prathmesh333/alcovia-tools/pull/2) · [Reranker setup and nine-method comparison](https://github.com/Prathmesh333/alcovia-tools/pull/3)
