# Alcovia assistant tools | Engineering and test plan

> This document records the original design options. Use the [README](README.md) for startup and the [service guide](GUIDE.md) for the implemented rules. The service uses uv. It does not require Docker.

**Decision for the first build** — Use Python, FastAPI and Pydantic with one worker, indexed in-memory records, a local JSONL action log and deterministic FAQ search. Start with authorization and the eight public examples. Spend the remaining time on action sequences, retrieval quality and tool descriptions. No UI, live model or outbound messaging.

**Why this order** — Privacy violations cap the whole submission at 50%. Hidden checks account for 40%, our tests 25%, model-facing design 20%, and code quality plus README 15%. A fast answer for the wrong student is a failure. The hidden script contains over 50 checks, including sequences. Its exact assertions are unknown.

Sources reviewed on 18 December 2026 — [assignment and scoring](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/ASSIGNMENT.md) · [nine synthetic input files](https://github.com/gaurav-alcovia/sde-intern-take-home/tree/main/data) · [sample requests and expected results](https://github.com/gaurav-alcovia/sde-intern-take-home/blob/main/data/sample_calls.json). This is a planning document. Benchmarks and acceptance tests below are proposed work.

## What a reviewer should be able to verify in two minutes

Lead with one executable HTTP scenario. Give it a descriptive test name such as `test_shared_family_booking_is_private_and_resettable`. Include its exact run command in the one-page README once verified. The scenario below uses the supplied records and the proposed conflict policy. All times are IST in December 2026.

| Step | Call | Observable result |
|---|---|---|
| 1 | Reset, then P006 and P007 each list upcoming sessions for ST008 | Both see S044 on Dec 27 at 17:00. The log is empty. |
| 2 | P004 tries to move S044 to Dec 26 at 16:15, then tries an unknown session ID | Both responses are identical refusals. Neither reveals a booking conflict. No log entry. |
| 3 | P006 tries the same move for S044 | The mentor is busy. Return a generic slot error without revealing S002, ST005 or the other family. No log entry. |
| 4 | P006 retries for Dec 26 at 16:45 | S002 ends exactly then. Accept the move and write one event. |
| 5 | P007 lists again and P004 tries to read ST008 | P007 sees the new instant exactly once. P004 remains denied. The event count stays one. |
| 6 | Reset twice and repeat the authorized read | The original instant returns and the log is empty. |

This single test catches several plausible mistakes. Checking availability before ownership leaks information. Treating a parent as the owner of a private booking copy hides the update from the other parent. Comparing only start times misses partial overlaps. Rejecting touching intervals blocks a valid move.

**Priority order** — First make all public examples, private-field checks and refusal side effects reproducible. Then demonstrate the scenario above, the conflicting evidence below and model routing. Spend spare time on performance only after the correctness checks pass. Keep this planning document out of the short README.

## 1. Contract the evaluator will see

- Start from a clean checkout with one documented command. Proposed command is `docker compose up --build` on port 8000, with a local Python fallback for reviewers without Docker. Make the log accessible from the host. Pin dependencies and verify the command before submission.
- `POST /tools/<tool_name>` accepts `caller_id`, `role` and an `args` object. Trust the authenticated identity only at the top level. Only teen, parent and coach are supported. Reject unexpected keys and type coercion. Never take identity, assignments or permissions from tool arguments.
- Return `{"ok":true,"data":{...}}` or `{"ok":false,"error":{"code":"...","message":"..."}}`. Proposed transport convention is HTTP 200 for handled tool results, including refusals. Convert framework validation errors to the same envelope. Keep messages short, actionable and free of raw input or private details.
- `GET /tools` lists exactly eight entries with name, description and JSON Schema for **args only**. Generate schemas from the same validators used by handlers. Proposed schema key is `parameters` since the brief leaves it open. Include required fields, enums, date formats and `additionalProperties: false`. Validate every sample's args against its published schema.
- `POST /reset` restores the original working view, counters and indexes and clears `actions_log.jsonl`. Return a success envelope. Keep this test endpoint separate from model tools.

| Error | Proposed selection rule | What the model should do |
|---|---|---|
| invalid_request | Malformed fields, unsupported options, impossible date, reversed range or invalid move | Correct the arguments or ask for a valid slot |
| forbidden | Unknown or mismatched identity, inaccessible target or disallowed operation | Stop without suggesting other private IDs |
| not_found | Missing authorized resource or no supported FAQ answer | Explain the gap without guessing |
| needs_clarification | Multiple plausible choices or conflicting authoritative records | Ask one focused question before retrying |

For unknown and out-of-scope student or session IDs use the same generic refusal to prevent enumeration. Reserve missing-resource detail for a student already in scope. This error precedence, HTTP status and schema key are design choices to document.

## 2. Data findings that affect behavior

| Evidence from the supplied files | Handling and regression check |
|---|---|
| 15 students, 15 parents, 3 coaches. P004 links to ST005 and ST006. P006 and P007 both link to ST008. | Use sets of IDs. Never infer ownership from equal numeric suffixes. The brief's P007 → ST012 request illustrates syntax and should be denied. |
| C02 has two Aaravs, ST003 and ST011. ST011 has leading whitespace and inconsistent case. ST014 has an apostrophe. | Trim, collapse spaces and case-fold for matching. Preserve meaningful punctuation and original spelling. Return both visible names for a partial match. Require an explicit ID before acting. |
| ST013 is paused. ST015 has no roadmap or progress among 14 roadmaps and 57 logs, yet owns S068. | Retain authorized history, feedback and coach contact for paused students. Block new scheduling while paused. Missing roadmap yields not_found, missing progress yields an empty list. Never hide ST015 entirely. |
| ST004-G1-M2 is past due but still in progress. | Preserve recorded status, milestone order and dates. Do not invent completion or a new overdue status. |
| L010 references lowercase st003. L006, L023 and L042 use slash dates. Logs arrive out of order. | Resolve stored references against unique canonical IDs. Parse slash dates as day/month/year, supported by 17/12/2026. Expect Dec 17, Dec 7 and Nov 9 respectively. Emit ISO dates. Keep caller IDs strict. |
| 69 session rows, 68 unique IDs. S057 is repeated identically. S011 has a null family summary. S010 contains an instruction in an internal note. | Collapse identical rows once. Quarantine conflicting duplicates and refuse ambiguous actions. Return null for absent summaries. Never interpret record text as instructions or serialize internal notes. |
| S006 is scheduled in the past, S009 is cancelled in the future, S007 and S008 use UTC. | Compare instants. S007 is 11:30 IST on Dec 21, only 90 minutes away. S008 is 17:30 IST on Dec 20. S006 belongs in history with its recorded status preserved. |
| 24 FAQs include two revised questions and two internal entries. F016 describes a break that includes S068 on Jan 3. | Keep existing bookings visible. Apply the break to proposed destinations. Separate audience, version and relevance checks. |

Use **2026-12-21 10:00 IST** from `meta.json` for every business decision, including action timestamps and quota month. Read the timezone from that file. The real submission deadline is separate.

### When the records disagree

ST002's Dec 1 roadmap marks ST002-G1-M2, “Build the first prototype”, done. L057 on Dec 18 says it remains pending. Both are genuine records. A newer free-text observation may describe a different definition of completion.

**Proposed decision** — Keep the two source-specific reads faithful. Test as P002 that the roadmap still returns the recorded status and updated_at, and that a Dec 18–18 progress query returns L057. Repeat the reads in reverse order to detect accidental state changes. Never overwrite milestones from free text or add fields to the public response. For a question about actual completion, the tool descriptions should direct the assistant to compare both sources, explain the disagreement and offer coach confirmation. A task requires an explicit request. The service alone cannot ensure a future model follows that advice.

## 3. Request flow and tool descriptions

Validate the envelope → verify the caller in the matching role table → validate tool arguments → resolve authorized IDs → apply business rules → project only allowed fields → return the envelope. Check reciprocal relationship links at load time. If a link disagrees, deny that link and flag it locally. A teen sees self, a parent sees linked children, a coach sees assigned students. For rescheduling derive the student from the stored session and authorize before revealing status or conflicts.

Use these descriptions as the starting text for the model. Add the error guidance from section 1 to the relevant entries. Keys shown below live inside `data`.

| Tool and arguments | When to call and how to interpret the result | Response |
|---|---|---|
| list_students(name?) | Resolve a name within your permitted students. If several match, ask which student before using an ID. | students[] with student_id, name, grade, coach_id, status |
| get_roadmap(student_id) | Read the plan as of updated_at. For current completion check later progress too. If they disagree, report the conflict and ask for confirmation. | student_id, updated_at, goals[] with goal_id, title and milestones[] containing milestone_id, title, status, due_date |
| list_sessions(student_id, status?) | Find a session before moving it. Use upcoming or past, omit for full history and bookings. | sessions[] with session_id, student_id, type, mentor_name, start, duration_min, status, summary |
| get_progress(student_id, from?, to?) | Read logged work within inclusive YYYY-MM-DD bounds. Either end can be open. Empty means no entries in range. | entries[] with log_id, student_id, date, text |
| search_faqs(query) | Ask a program policy question. Use the first supported result. If unclear, narrow the question. | results[] with faq_id, question, answer, updated_at |
| reschedule_session(session_id, new_datetime) | Move a specific booking only when requested. Supply a timestamp with UTC offset or Z. Ask for a different time on conflict. | session with the same fields as list_sessions |
| escalate_to_coach(student_id, reason, summary) | Create a coach task for a specific unresolved issue. Supply a nonblank reason and factual summary. | task with task_id, student_id, coach_id, reason |
| log_feedback(student_id, text) | Record a comment or complaint. Use escalation separately if follow-up is requested. | feedback with feedback_id, student_id |

**Read conventions** — Sort sessions by instant then ID, progress by date then ID and students by ID. Upcoming means scheduled and strictly after now. Past means started at or before now, excluding cancellations. Omitted status includes cancelled records with their status visible. Map only summary_for_family to summary, blank to null. Use the same projection for every role and for action responses. Never include contact details, parent lists, logged_by or internal_note.

### Test whether a model could choose safely

Review these pairs using only the text returned by GET /tools. For each, record the first tool, missing information and whether a write is justified. This is a manual description review. Automated schema checks alone cannot measure tool selection.

| User wording | Expected choice |
|---|---|
| “Can I move sessions?” / “Move my next session to Friday” | Policy search for the first. For the second resolve the student and booking, then ask for the exact time and clarify the date if needed. No write yet. |
| “How often do parents get reports?” / “What did my child finish last week?” | Search FAQs for the first. For the second resolve the child and query progress for the date range. Distinguish logged work from confirmed completion. |
| “The workshop was rushed” / “Please record that complaint” / “Ask my coach to follow up” | Clarify intent, record feedback, or create a coach task respectively. Never silently perform both writes. |

## 4. Actions and consistency

The brief requires visible changes and one log append per successful action. The following policy choices are inferred from the data and should be easy to change in one place.

1. Allow scoped callers to act for their students. Resolve the assigned coach from the student for escalation. Reject blank text fields. Accept meaningful reasons beyond the single sample. Generate unique task and feedback IDs. Preserve the supplied content in the local log. Send nothing.
2. Inside one write lock, re-read the current booking. Require an active student, scheduled status, future original start and a different future destination. Require an explicit timezone. Normalize instants to IST for calendar checks.
3. Apply the newer F017 policy. Require at least 12 hours before the **current booking** and at most three successful moves per student in the IST month of the request. Count repeat moves and all callers together. Assume zero prior moves after reset. The FAQ leaves the destination lead time and repeat counting unspecified. Require a future destination without adding a second notice window.
4. Refuse destinations overlapping Dec 30 through Jan 3 inclusive per F016. Check the whole interval against other scheduled bookings for either the same student or mentor. Exclude the moving session. Overlap means `newStart < otherEnd && otherStart < newEnd`. Adjacent slots are valid. Disclose only that a slot is unavailable.
5. Prepare the updated view and one event with caller, role, tool, simulated time, target, necessary payload and generated IDs or old/new times. Append and flush before publishing the change under the same lock. On write failure, publish nothing and report a service failure without claiming success. Keep the file private. Replay complete events on restart without appending again. Fail startup on a corrupt log instead of guessing.
6. Serialize reset with writes. Restore from untouched inputs and clear the log and derived counters. Test two resets in a row. Do not silently merge identical feedback calls, since the contract has no idempotency key.

## 5. Compare approaches before adding complexity

| Option | Benefit | Cost or risk | Decision |
|---|---|---|---|
| Scan JSON on every call | Simple reference behavior for tests | Repeated parsing and inconsistent cleanup | Use a small independent scan as a test oracle |
| Load once, index by IDs and group by student and mentor | Direct lookups, small conflict scans, easy reset | Multiple workers would diverge | Preferred with one process and locked writes |
| SQLite with transactions and an export queue for JSONL | Better concurrent updates and durable queries | Must reconcile database, export and reset | Revisit only if concurrent writers or volume justify it |
| Exact normalized FAQ match | Precise on known questions | Misses paraphrases | First stage |
| Weighted tokens plus a few synonyms | Handles natural wording with explainable scores | Broad words can cause false positives | Second stage with abstention |
| BM25 or semantic retrieval | May improve recall on indirect wording | More dependencies and weak matches on a tiny corpus | Compare BM25 only if labeled misses persist. Defer embeddings |

### How to combine FAQ methods

1. Filter by audience first. Assume only coaches may see internal F020 and F021. Group visible questions by normalized wording and retain the latest updated_at. F017 replaces F002 and F018 replaces F003. Expect 20 current questions for families and 22 for coaches.
2. Prefer exact normalized questions. Otherwise tokenize, remove filler words and match phrases such as “move my appointment” to rescheduling and “money back” to refund. Give question phrases more weight than individual question terms, then category and answer terms. Avoid matching on “session” or “coach” alone.
3. Require topic-specific evidence. Return only the strongest supported result for a single intent. If distinct topics are tied ask for clarification. For unrelated queries use not_found. Never return an obsolete answer as a runner-up. Keep scheduling constants in one policy module with explicit tests against the current FAQ evidence.
4. Build a labeled set before adjusting weights. Include exact questions, paraphrases, nearby topics, unrelated requests and restricted questions. Hold back a separate paraphrase per topic. Compare exact only, tokens only and combined ranking on the same cases. Track correct first answers / answerable queries, false answers / unsupported queries and restricted or stale results anywhere. Count abstentions on answerable queries as misses. Prefer the simplest method with zero leaks and false answers on the suite, then highest first-answer accuracy.

## 6. Rehearsal for unseen checks

Run through HTTP with independent expected values. Reset before each scenario and preserve state within it. Keep public contract assertions separate from inferred policy assertions so failures are explainable.

| Test family | Concrete cases and expected observations |
|---|---|
| Public compatibility | Replay all eight samples. Compare nested keys, values, nulls and order. Allow unique generated IDs and relevant extra FAQ hits per sample notes. S005 must move successfully, ST009 routes to C02 and F004 ranks first. |
| Exhaustive scope | 33 callers × 15 students = 495 pairs per student tool. Expect 46 allowed relationships before resource checks (15 self + 16 parent + 15 coach). For denied pairs check error and absence of side effects. Separately iterate 68 unique session IDs against all callers, including guessed IDs and mismatched roles. |
| Privacy | P004 sees exactly two children. P006 and P007 both see ST008. C02 finds both Aaravs, P003 sees only ST003. Compare unauthorized and unknown target responses. Check nested keys and serialized values for contact details and note fragments, including S010. |
| Time and history | S007 upcoming but too close to move. S006 past and immovable. S009 absent from upcoming. S057 appears once. L006 included with both bounds Dec 17. L010 belongs to ST003. Check single bounds, reversed dates, empty intervals and ST015. |
| FAQ quality | “money back” → F018, “move a session” → F017, missed session → F005, sibling discount → F015. Coach SLA → F021. Family SLA and unrelated weather queries yield no answer. Assert stale IDs absent in every result. |
| Conflicts | Move S003 to Dec 24 at 17:15 IST to overlap ST006's S004. Move S001 to Dec 26 at 16:15 IST to overlap mentor M01's S002. Both fail without log changes. Dec 26 at 16:45 for S001 touches S002's end and should work. |
| Boundaries | In isolated fixture copies test current start exactly 12 hours away and one second less. Try equivalent Z and IST destinations, a missing offset, unchanged instant, past time, Jan 3 and Jan 4. Keep S068 visible despite the break. |
| Stateful writes | P014 moves S005 per sample → ST014 sees new start → old slot absent → one log line → reset restores Dec 29 at 16:30 IST and empty log. Repeat valid moves across callers for one student until the fourth fails. Check another student still has quota. |
| Robustness | Empty strings, unknown tool, invalid role, extra caller_id inside args, bad status and malformed JSON must yield controlled errors. Two simultaneous moves into one mentor slot allow one winner. Simulate failed append, restart and reset. Confirm IDs stay unique and rejected calls append nothing. |

**Performance check** — Compare scan and indexed reads on the same machine and data. Warm up, then time 1,000 mixed local reads per variant over three runs. Record startup, median and p95 latency separately from log writes and resets. Use a monotonic timer for measurement only. Compare response equality first. Keep the simpler implementation if gains are within run-to-run variation. No latency target is specified.

### Make the tests credible

- **Compute expected access independently.** Build expected relationships from students.json and compare them with the parent and coach rosters before tests. Never call the production authorization helper to predict its own output. Of 495 caller/student pairs, 449 must be denied. Of 2,244 caller/session pairs, 209 are in scope and 2,035 outside it. The 209 include completed and cancelled sessions. Scope alone never implies permission to move.
- **Keep test failures readable.** Use named cases for the reviewer scenario and rare data defects. Parameterize the remaining matrix by role, caller and target. Use isolated temporary logs for writes. Compare log bytes and the affected authorized view before and after a rejected action. Avoid printing private payloads on failure.
- **Prove the suite can catch a bug.** In a disposable working copy, temporarily remove a scope check, change the overlap comparison to reject adjacency, and allow an outdated FAQ through, one change at a time. Identify the failing test for each change. Restore the original and rerun. Only report failures actually observed.
- **Test independence from input order.** Shuffle record arrays in a fixture copy and reverse the two refund versions. The visible IDs, chronological order and winning policy must remain the same. Change an unrelated family's private note to a unique marker and verify that no public response changes.

## 7. Seven-hour build order

| Time | Milestone | Exit check |
|---|---|---|
| 0–1 h | Load clean fixtures, freeze clock, define schemas and example tests | Counts and anomalies above reproduced |
| 1–2 h | Centralize scope, errors and safe output fields | Cross-family denials and note checks pass |
| 2–3 h | Implement student, roadmap, session and progress reads | Ordered samples and boundary cases pass |
| 3–4 h | Add FAQ visibility, revision selection and ranking | Compare labeled cases and record misses |
| 4–5.5 h | Implement actions, log and reset | Read-after-write, conflict and quota sequences pass |
| 5.5–6.5 h | Exercise HTTP matrix, reviewer scenario and descriptions | No leaks, no invalid writes, eight samples pass |
| 6.5–7 h | Verify clean startup and prepare submission | One-page README, service, original data and own tests ready |

**If time runs short** — Defer benchmarks, alternate rankers, deliberate bug injection and restart replay in that order. The brief requires changes visible across calls and a clean reset. Restart durability is an extension. If replay is omitted, explicitly document process lifetime and require reset before serving tools against a nonempty prior log to prevent inconsistent state. Keep one reliable startup path.

**README and interview** — Put the tested startup and test commands first. Follow with the shared booking example, three decisions backed by record IDs and one limitation. Include only measured results, with the dataset and command that produced them. Be ready to explain why F018 supersedes F003 for the same question, while L057 cannot silently rewrite a roadmap. Explain how a second worker could accept an overlapping booking and when a transactional store would become worthwhile. Leave out hidden-score predictions.

**Submission deadline** — Saturday, 19 December 2026 at noon IST. Leave time to send the GitHub repository link in reply to the assignment email. Keep the final README to one page covering startup, tests, findings and assumptions.
