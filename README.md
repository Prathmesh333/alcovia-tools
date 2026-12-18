# Alcovia assistant tools

[Assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [Original data](https://github.com/gaurav-alcovia/sde-intern-take-home/tree/main/data) · [Eight example calls](data/sample_calls.json) · [Tests](tests) · [MiniLM experiment](https://github.com/Prathmesh333/alcovia-tools/pull/1)

**“Can we move Thursday’s session?”** A parent needs the right student, an available slot and the current policy. This FastAPI service gives the assistant eight tools to check records and take action. The host authenticates the caller. The service checks permissions on every call.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, start one worker with the locked dependencies.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) for descriptions and argument schemas. In a second Bash terminal, ask which rescheduling policy applies.

```sh
curl -s http://127.0.0.1:8000/tools/search_faqs -H 'Content-Type: application/json' \
  -d '{"caller_id":"P004","role":"parent","args":{"query":"How do I reschedule a session?"}}'
```

**Expected result** — `data.results[0].faq_id` is `F017`. The [FAQ data](data/faqs.json) contains the same question twice. F017 replaces F002’s 24-hour notice and two monthly moves with **12 hours and three moves per student per month**.

## Architecture

For each `POST /tools/<tool_name>`, [FastAPI](main.py) checks the request format. The [service](service.py) verifies the caller and validates the [tool arguments](contract.py). It checks booking ownership before revealing availability.

<details>
<summary><strong>Follow a family’s request through the tools</strong> · Access rules, data conflicts and booking limits</summary>


| Parent’s request | Tool sequence and safeguards |
|---|---|
| “Which child?” | `list_students` returns only linked students. Parent and coach links must agree in both rosters. Teens see only themselves. Ask if several names match. |
| “What changed?” | Compare `get_roadmap` with `get_progress`. L057 conflicts with ST002’s roadmap. Keep both dated records so the caller can see the discrepancy. |
| “When is the session?” | `list_sessions` uses the [fixed clock](data/meta.json). S006 is already past. Identical copies of S057 appear once. Private notes, including the instruction in S010, stay out of responses. |
| “Can we move it?” | `reschedule_session` takes the session ID and a new time with a UTC offset. Check notice against the current start. Count moves in the request month. Reject student or mentor overlaps and the December 30–January 3 break (F016). |
| “Can someone help?” | `escalate_to_coach` creates a task for the assigned coach. `log_feedback` records a comment. Neither sends a message. |

</details>

**Why one worker?** A lock prevents two requests from claiming the same slot. The service saves successful actions to `actions_log.jsonl` before it reports success. Both parents see the new time. Startup replays the log to restore bookings and quotas.

## How FAQ retrieval works

`search_faqs` uses separate indexes for coaches and other callers. Only coaches can search internal policies. [Lexical search](faq.py) checks exact questions first, then ranks policies by key terms, word rarity and spelling similarity. The dashed path shows where the experimental hybrid adds MiniLM.

```mermaid
flowchart LR
    visible["<b>Visible FAQs</b><br/>Latest revisions"] --> rank["<b>Lexical search</b><br/>Check key terms"]
    rank -->|Clear match| answer(["Return policy"])
    rank -->|Close scores| ask(["Ask for detail"])
    rank -->|No match| miss(["No answer"])
    rank -.->|Eligible misses| model["<b>MiniLM · PR #1</b><br/>Vector similarity<br/>+ word coverage"]
    model -.->|Strong match| answer
    model -.->|Near tie| ask
    model -.->|Weak match| miss

    classDef source fill:#173252,stroke:#6288B5,color:#FFFFFF
    classDef search fill:#DBEAFE,stroke:#3975C6,color:#123E77
    classDef found fill:#D1FAED,stroke:#13846C,color:#064F42
    classDef clarify fill:#FFF1CC,stroke:#BC7900,color:#623C00
    classDef absent fill:#FFE4E7,stroke:#C94F68,color:#81243B
    classDef trial fill:#EDE5FF,stroke:#8555CD,color:#4C2681,stroke-dasharray:5 3
    class visible source
    class rank search
    class answer found
    class ask clarify
    class miss absent
    class model trial
    linkStyle default stroke:#788BA4,stroke-width:2px
```

**Why keep lexical search?** The full-precision hybrid improved the local score from **73 to 79 out of 100**. It found the mentor change policy for “Can I get a new mentor assigned?” But it also applied a one-on-one session length to group mentoring and a sibling discount to cousins. The [assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md#4-non-negotiables) requires the tool to decline unsupported answers.

[Draft PR #1](https://github.com/Prathmesh333/alcovia-tools/pull/1) includes the MiniLM implementation and reproduction steps. The submitted service requires no model download.

<details>
<summary><strong>Compare all four approaches</strong> · Accuracy, regressions and response time</summary>


| Local evaluation | Existing tests | New cases | FAQ latency (95th percentile) |
|---|---:|---:|---:|
| **Lexical · main** | **161/161** | **73/100** | **2.93 ms** |
| MiniLM alone | 125/161 | 74/100 | 7.43 ms |
| Full-precision hybrid | 158/161 | 79/100 | 7.52 ms |
| 8-bit hybrid | 161/161 | 73/100 | 6.11 ms |

The 100 local cases cover 80 FAQ questions and 20 service checks. Timings come from three warm passes on the same machine. The 8-bit hybrid matched the baseline scores at more than twice the latency. It also used stricter filters, so the comparison cannot isolate the effect of quantization.

</details>

## Verify the behavior

Run `uv run --locked python -m pytest -q`. Add `-k shared_family` to follow [one booking across two parents and a reset](tests/test_actions.py). Tests use temporary logs.

<details>
<summary><strong>Handle errors and reset local data</strong></summary>

Check `ok` before reporting success. On failure, read `error.code` and `error.message`. Stop on `forbidden`, correct `invalid_request`, ask for detail on `needs_clarification` and report missing evidence on `not_found`.

**Local testing only** — The unauthenticated `POST /reset` endpoint clears the action log and restores the original synthetic data.

</details>
