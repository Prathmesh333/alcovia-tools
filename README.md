# Alcovia assistant tools

[Assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [Original data](https://github.com/gaurav-alcovia/sde-intern-take-home/tree/main/data) · [Eight example calls](data/sample_calls.json) · [Tests](tests) · [MiniLM experiment](https://github.com/Prathmesh333/alcovia-tools/pull/1)

This FastAPI service gives Alcovia’s assistant eight tools to help teens, parents and coaches. The assistant can check a student’s progress, find program policies, reschedule sessions, record feedback and request help from a coach.

The host app authenticates the caller and supplies `caller_id` and `role`. The service uses those values to decide which records the caller can access and which actions they can take.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Run this command from the repository root to start the service with one worker.

```sh
uv run --locked uvicorn main:app
```

Open [GET /tools](http://127.0.0.1:8000/tools) to see the arguments each tool accepts. In a second Bash terminal, look up the rescheduling policy.

```sh
curl -s http://127.0.0.1:8000/tools/search_faqs -H 'Content-Type: application/json' \
  -d '{"caller_id":"P004","role":"parent","args":{"query":"How do I reschedule a session?"}}'
```

The response should contain `F017` in `data.results[0].faq_id`. The [FAQ data](data/faqs.json) contains two versions of this policy. The older version (F002) required 24 hours’ notice and allowed two changes per month. **F017 requires at least 12 hours’ notice and allows three changes per student per month.** This lookup leaves the booking unchanged.

## Architecture

[FastAPI](main.py) checks the format of each `POST /tools/<tool_name>` request. The [service](service.py) checks the caller’s ID and role, then validates the [tool arguments](contract.py). Before it checks availability, the service verifies that the caller can access the booking.

<details>
<summary><strong>How an assistant should handle a rescheduling request</strong></summary>

1. **Identify the student.** In the sample data, parent `P004` has two children, `ST005` and `ST006`. If the parent does not specify a child, the assistant should use `list_students` and ask which child they mean.
2. **Identify the booking.** The assistant calls `list_sessions` with the student ID and `status: "upcoming"`. If several sessions match, the assistant asks the parent to choose one.
3. **Request the change.** If the new date or time is unclear, the assistant asks the parent for it. The assistant sends the session ID and the new date and time, including the UTC offset, to `reschedule_session`.

The session must be at least 12 hours away when the parent requests the change. The service compares the scheduled start time with the [fixed clock](data/meta.json). Each successful change counts toward the student’s limit for the month of the request. All callers share that limit.

The service rejects times that overlap another booking for the student or mentor. It also rejects sessions that overlap the winter break from December 30 through January 3 (F016).

</details>

<details>
<summary><strong>How the service handles access, conflicting records and private notes</strong></summary>

- **Access.** Teens can see only their own records. A parent or coach can access a student’s records only if both the adult’s roster and the student’s record confirm the relationship.
- **Progress.** ST002’s December 1 roadmap marks the first prototype as complete. The December 18 progress entry (L057) says it is still pending. `get_roadmap` and `get_progress` preserve both accounts so the assistant can explain the discrepancy.
- **Sessions.** The start time of S006 has passed, although its status is still `scheduled`. The service lists S006 under `past`, returns the duplicate session S057 only once and excludes private notes such as the instruction in S010.
- **Requests for help.** `escalate_to_coach` creates a task for the assigned coach. `log_feedback` records a comment or complaint. Neither tool sends a message.

</details>

**Why one worker?** Each worker would have its own copy of the schedule in memory. A lock prevents two requests from booking the same mentor at the same time. The service writes each successful action to `actions_log.jsonl` before it reports success. After a restart, it reads the log to restore the schedule and each student’s monthly count.

## How FAQ search works

`search_faqs` keeps the latest version of each question that the caller can see. Only coaches can search internal policies. [Lexical search](faq.py) first checks for an exact match. The matcher groups related word forms, corrects minor spelling errors and gives rare terms more weight. It favors policies that address the question directly. It also checks time expressions. A two-week wait for a mentor change does not establish whether a temporary assignment is available.

The solid arrows show the search on `main`. The dashed arrows show the experiment in [draft PR #1](https://github.com/Prathmesh333/alcovia-tools/pull/1). The hybrid tried MiniLM when lexical search found no match and the question was specific enough. If lexical search requested clarification, the hybrid skipped MiniLM.

```mermaid
flowchart LR
    visible["<b>FAQs for this role</b><br/>Latest versions"] --> rank["<b>Lexical search</b><br/>Check key terms"]
    rank -->|Clear match| answer(["Return policy"])
    rank -->|Close scores| ask(["Ask for clarification"])
    rank -->|No match| miss(["Return not_found"])
    rank -.->|Specific query, no match| model["<b>MiniLM · PR #1</b><br/>Compare meaning<br/>and key terms"]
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

### Why we kept lexical search

On the [60-question evaluation](benchmarks/fresh.tsv), the revised matcher found 22 of 36 expected policies. It declined 20 unsupported or restricted requests and asked for clarification on four multi-topic questions. MiniLM alone found 28 expected policies but returned 14 partial matches and one incorrect result.

<details>
<summary><strong>Compare the seven methods and reproduce the lexical results</strong></summary>

I wrote the 60 questions after freezing the matcher at `13427a6`. The table uses the audited grading rules below. These are local tests. The earlier questions helped guide development.

| Search method | Correct | Partial | Incorrect | Missed | Declined | Clarified |
|---|---:|---:|---:|---:|---:|---:|
| **Revised lexical** | **22** | **0** | **0** | **14** | **20** | **4** |
| Original lexical | 14 | 0 | 0 | 23 | 20 | 3 |
| MiniLM alone | 28 | 14 | 1 | 7 | 10 | 0 |
| Full-precision hybrid | 20 | 3 | 0 | 16 | 18 | 3 |
| 8-bit hybrid | 19 | 0 | 0 | 18 | 20 | 3 |
| MiniLM with term checks | 15 | 0 | 0 | 22 | 20 | 3 |
| MiniLM with natural language inference | 16 | 1 | 0 | 21 | 19 | 3 |

Run `uv run --locked python -m benchmarks.compare` to score this checkout against 336 FAQ questions and 20 service checks. The [benchmark](benchmarks/compare.py) checks every returned record against the current policies visible to the caller. It flags stale or restricted records as unsafe.

A correct first result answers the question. A partial result gives relevant evidence but leaves a requested detail unresolved. An unrelated first result is incorrect. The benchmark counts a refusal on an answerable question as a miss. It accepts a refusal for unsupported or restricted requests.

For a `mixed` request, this benchmark accepts either all requested policies or a request for clarification. Returning `not_found` misses available information. This grading choice exposed two misses in the earlier cases. Alcovia has not published its scoring rules for mixed requests.

Each row lists the set, caller, expected result, related policy IDs and question. A dash means no match. The [earlier cases](benchmarks/previous.tsv) and the 60-question set use the same rules. The [experimental branch](https://github.com/Prathmesh333/alcovia-tools/tree/experiment/minilm-nli) contains the model implementations. This service requires no model download.

</details>

## Run the tests

Run `uv run --locked python -m pytest -q` from the repository root. The tests use temporary action logs.

Add `-k shared_family` to run the [shared booking test](tests/test_actions.py). It checks that both parents see the updated time, another family cannot change the booking and a reset restores the original schedule.

<details>
<summary><strong>How an assistant should handle errors</strong></summary>

Check `ok` before reporting success. If `ok` is false, read `error.code` and `error.message`.

| Error code | Assistant response |
|---|---|
| `forbidden` | Stop the request. |
| `invalid_request` | Check the error message and the arguments before retrying. |
| `needs_clarification` | Ask the caller to clarify the request. |
| `not_found` | Tell the caller which record or policy the service could not find. |

</details>

**Local testing only.** `POST /reset` requires no authentication. It clears the action log and restores the original synthetic data.
