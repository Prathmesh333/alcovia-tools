# Alcovia assistant tools

> **Experimental branch.** Parallel FAQ retrieval tied the current service on the blind evaluation. We kept [main](https://github.com/Prathmesh333/alcovia-tools/tree/main) unchanged. [Compare all eight methods](#faq-evaluation).

[Assignment](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [Original data](https://github.com/gaurav-alcovia/sde-intern-take-home/tree/main/data) · [Eight example calls](data/sample_calls.json) · [FAQ results](#faq-evaluation) · [Tests](tests) · [MiniLM experiment](https://github.com/Prathmesh333/alcovia-tools/pull/1)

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

## FAQ evaluation

We froze the parallel matcher at [1fd3014](https://github.com/Prathmesh333/alcovia-tools/commit/1fd3014) before writing [60 new questions](benchmarks/parallel_blind.tsv). We committed the questions and expected results before running the comparison. The same author designed the experiment and the questions. These are local stress tests.

**Decision.** The parallel method improved the reviewed score by three cases. It tied revised lexical search on the blind set and finished behind MiniLM alone. We required a win on both sets, passing tests and no additional incorrect or unsafe results.

| Method | Reviewed (336) | Blind (60) | Blind correct policies | Blind partial | Blind incorrect |
|---|---:|---:|---:|---:|---:|
| Parallel lexical + MiniLM | 286 | 24 | 1 | 0 | 0 |
| Revised lexical | 283 | 24 | 1 | 0 | 0 |
| Original lexical | 199 | 24 | 1 | 0 | 0 |
| MiniLM alone | 225 | 36 | 26 | 13 | 1 |
| Full-precision hybrid | 229 | 28 | 7 | 2 | 0 |
| 8-bit hybrid | 208 | 25 | 2 | 0 | 0 |
| MiniLM with term checks | 210 | 24 | 1 | 0 | 0 |
| MiniLM with natural language inference | 218 | 25 | 2 | 0 | 0 |

The [grader](benchmarks/compare.py) counts correct policy matches, appropriate refusals and clarification requests for multiple topics. Partial matches earn no credit. It checks every result against the latest policy visible to the caller. All methods passed all 20 service checks. No method returned an unsafe record.

The reviewed set combines [276 earlier cases](benchmarks/previous.tsv) with [60 follow-up questions](benchmarks/fresh.tsv). We changed two expectations after manual review. We used F019 for school access to progress reports and F015 for whether both children receive the sibling discount. We kept the original expectations for five ambiguous cases.

### What the parallel method does

The diagram above describes the earlier experiment. This branch runs lexical ranking and local MiniLM inference concurrently for non-exact queries up to 240 characters. Both use the same current, role-filtered records. An exact match bypasses the model. Longer queries use lexical search alone.

The lexical result or clarification takes priority. If lexical search finds no match, the service combines MiniLM similarity (80%) with term coverage (20%). It requires a score of at least 0.62 and a lead of at least 0.07 over the runner-up. The winning policy must also cover the remaining query terms and time constraints.

**Why the blind score was low.** This set tests paraphrases, comparisons and proposed values outside policy limits. The parallel method retrieved only one of 36 expected policies. It declined all 20 unsupported or restricted requests and asked for clarification on three of four multi-topic questions.

For example, a parent asked whether ten hours of notice was enough to reschedule. F017 gives the twelve-hour minimum. The matcher rejected the question because it required evidence for the proposed value. A future version should distinguish a value to compare from a condition that the policy must support.

### Reproduce the comparison

Use a full Git clone with the experiment branches available. The [runner](benchmarks/parallel.py) reads each frozen retrieval implementation from Git and uses the same service and benchmark files for all methods.

Run these commands in Bash. The first command exports the pinned model downloader from the earlier experiment. The downloader verifies the model files and stores them in the user cache. The comparison writes a new CSV file. Choose a different output name if the file exists.

```sh
git show 32ab263:model_files.py | uv run --locked --extra semantic python -
uv run --locked --extra semantic python -m benchmarks.parallel comparison.csv
```

To run only this branch's experimental service, download the two MiniLM files and enable parallel retrieval.

```sh
uv run --locked --extra semantic python model_files.py
FAQ_MODE=parallel uv run --locked --extra semantic uvicorn main:app
```

## Run the tests

The default service uses lexical search. After downloading MiniLM, run the second command to test the parallel path. Both modes use temporary action logs.

```sh
uv run --locked python -m pytest -q
FAQ_MODE=parallel uv run --locked --extra semantic python -m pytest -q
```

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
