# Alcovia assistant tools

## MiniLM with natural language inference

**Decision — Keep this experiment separate.** The new mode passed five more cases than lexical search on the [60 fresh questions](benchmarks/nli_blind.txt). It still missed 24 of 32 answerable questions. Its response time at the 95th percentile rose from 5.44 to 40.37 ms. Small changes in wording also changed whether it returned a policy.

The service first checks visible lexical matches. For unresolved or indirect matches, MiniLM ranks up to three policies. The verifier checks time expressions and word coverage. If neither lexical search nor those checks select a policy, the service can call a quantized [DeBERTa NLI model](https://huggingface.co/Xenova/nli-deberta-v3-xsmall). It scores a proposed claim against the policy question and answer. For open questions, it scores a statement that the policy answers the question. This is a heuristic. A high score does not prove that the policy applies.

### Six methods on the same questions

| Method | Previous /100 | First /64 | Second /40 | Fresh /60 | Correct policy /32 fresh | Fresh p95 |
|---|---:|---:|---:|---:|---:|---:|
| Lexical | 73 | 36 | 23 | 31 | 3 | 5.44 ms |
| MiniLM alone | 74 | 41 | 30 | 39 | 28 | 11.02 ms |
| Full-precision hybrid | 79 | 41 | 28 | 36 | 12 | 10.49 ms |
| 8-bit hybrid | 73 | 38 | 23 | 33 | 5 | 7.81 ms |
| Term verification | 78 | 39 | 25 | 31 | 3 | 11.60 ms |
| Term verification plus NLI | 82 | 39 | 25 | 36 | 8 | 40.37 ms |

I froze the implementation at `af449ab` before writing the fresh cases. I committed the questions and labels at `d02e064` before running the comparison. I wrote these tests myself. The previous 100 cases include 20 service checks. The other three sets test FAQ search only.

### Review the decisions

The [case review](benchmarks/review.csv) contains 244 FAQ questions, the original labels, related policies, source text and all six decisions. A dash in the expected column means that no policy fully answers the request. The benchmark accepts refusal or clarification for these cases, restricted questions and mixed requests. A related policy can still be useful. The benchmark measures whether a single policy answers the question under the caller’s permissions.

- **Temporary mentor.** F010 is relevant. It gives the time to arrange a change. It does not say whether a temporary placement is possible. The NLI model scored the temporary placement claim at 0.985. A separate duration check blocked “for two weeks” but missed “for the next two weeks.” The tool returned F010 verbatim in the latter case. It never generated a promise.
- **Fresh cases 2 and 41.** F012 describes a personal roadmap, while F001 confirms that the program includes one. F015 names the second child as the discount recipient. It does not explicitly exclude the first child. The original labels remain available for comparison.
- **Earlier tests.** F007 describes reports for parents. The test asking how a child receives a report checks topic relevance only. F014 lists cards without naming credit or debit cards. The tests assume that both are included. These interpretations limit what a passing test establishes.

The MiniLM shortlist contained the correct policy for all 32 answerable fresh questions when evaluated separately. This diagnostic includes questions that production logic would resolve before retrieval. The NLI mode passed all 161 original tests, 11 earlier verifier tests, 3 new tests and 260 separate historical checks.

### Reproduce the experiment

Run these commands in Bash from the repository root with [uv](https://docs.astral.sh/uv/getting-started/installation/). The downloader checks the model files against pinned SHA-256 digests. The 8-bit MiniLM comparison requires an AVX2-capable x86 processor.

```sh
uv run --locked --extra semantic python model_files.py
FAQ_MODE=nli FAQ_REQUIRE_MODEL=1 uv run --locked --extra semantic python -m pytest -q
uv run --locked --extra semantic python -m benchmarks.compare benchmarks/nli_blind.txt
FAQ_MODE=nli FAQ_REQUIRE_MODEL=1 uv run --locked --extra semantic uvicorn main:app
```

The comparison prints JSON for all six modes. The 260 external checks ran separately. The following section records the earlier experiment.

## Two-stage FAQ experiment

**Decision — Keep lexical search on main.** The verifier improved the scores on both new sets, but it still accepted an unsupported request. A change that takes two weeks to arrange does not imply that a student can have a replacement mentor for two weeks.

The service uses lexical search by default. In `verified` mode, it keeps exact matches and requests for clarification. For missing or indirect matches, MiniLM retrieves the three closest policies visible to the caller. The verifier checks key terms, quantities and qualifiers against each policy. It rejects weak matches and requests clarification for close scores. A lexical result can still stand if no candidate has stronger support in its question.

| Method | Original tests /161 | Earlier checks /260 | Previous set /100 | [First set](benchmarks/holdout.txt) /64 | [Second set](benchmarks/confirmation.txt) /40 | Wrong policies on new sets | Second set p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Lexical | 161 | 260 | 73 | 36 | 23 | 0 | 4.75 ms |
| MiniLM alone | 125 | 225 | 74 | 41 | 30 | 23 | 9.17 ms |
| Full-precision hybrid | 158 | 257 | 79 | 41 | 28 | 1 | 9.20 ms |
| 8-bit hybrid | 161 | 260 | 73 | 38 | 23 | 0 | 6.70 ms |
| Verified MiniLM | 161 | 260 | 78 | 39 | 25 | 0 | 7.49 ms |

The previous set includes 20 service checks. Both new sets contain only FAQ questions. Each correct policy or appropriate refusal earns one point. Wrong policies exclude missed answers. The timing column shows the 95th percentile across three runs after warm-up.

I wrote each new set after freezing the code. I revised the verifier after separate checks exposed errors with frequency and privacy. The first set scored 39 both before and after that revision. The second set tested the revised code. The temporary mentor example came from a later check outside both sets.

MiniLM placed the expected policy in the top three for all 58 answerable questions across the two new sets. The service returned the correct policy for 18. An additional check that gave the verifier every visible policy with equal scores also produced 39 and 25 points. These results do not establish a benefit from vector ranking on the new sets.

<details>
<summary><strong>Reproduce the comparison on this branch</strong></summary>

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). The first command downloads the pinned MiniLM files. The 8-bit model targets x86 processors with AVX2. Run the commands from the repository root in Bash.

```sh
uv run --locked --extra semantic python model_files.py
FAQ_MODE=verified FAQ_REQUIRE_MODEL=1 uv run --locked --extra semantic python -m pytest -q
uv run --locked --extra semantic python -m benchmarks.compare
uv run --locked --extra semantic python -m benchmarks.compare benchmarks/holdout.txt
uv run --locked --extra semantic python -m benchmarks.compare benchmarks/confirmation.txt
```

The test suite now includes 11 additional verifier tests. The 260 earlier external checks ran separately. The benchmark requires the model files and reports individual decisions as JSON. To run the service with verification enabled, use `FAQ_MODE=verified FAQ_REQUIRE_MODEL=1 uv run --locked --extra semantic uvicorn main:app`. Without the strict setting, missing model files or dependencies trigger lexical search.

</details>

## Service on main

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

`search_faqs` keeps the latest version of each question that the caller can see. Only coaches can search internal policies. [Lexical search](faq.py) first checks for an exact match. Otherwise, it checks for minor spelling errors and ranks policies that cover the key terms. Rare words carry more weight.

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

The full-precision hybrid combined lexical search with MiniLM. It passed **79 of 100 local cases**, compared with **73 for lexical search**. It correctly matched “Can I get a new mentor assigned?” to the policy on changing mentors. It also returned the 45-minute duration for individual sessions when asked about group mentoring. In another case, it applied a sibling discount to a cousin.

Neither policy supported those answers. Lexical search declined both questions and passed all 161 existing tests. The hybrid failed three of those tests. The service runs without a model download.

<details>
<summary><strong>Compare the four search methods</strong></summary>

| Search method | Existing tests passed | Local cases passed | FAQ latency (95th percentile) |
|---|---:|---:|---:|
| **Lexical search on `main`** | **161/161** | **73/100** | **2.93 ms** |
| MiniLM alone | 125/161 | 74/100 | 7.43 ms |
| Full-precision hybrid | 158/161 | 79/100 | 7.52 ms |
| 8-bit hybrid | 161/161 | 73/100 | 6.11 ms |

The local benchmark includes 80 FAQ questions and 20 service checks. We measured response times over three runs on the same machine after warm-up. The 8-bit hybrid matched the lexical search scores but took more than twice as long at the 95th percentile. Its stricter filters also affected which answers it could return.

[PR #1](https://github.com/Prathmesh333/alcovia-tools/pull/1) explains how to reproduce the comparison.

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
