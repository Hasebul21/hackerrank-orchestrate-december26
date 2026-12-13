# Campaign budget agent

Recommends which ads to fund, where to run them and how to split each client's budget, one plan per row of `dataset/marketing_requests.csv`, written to `output.csv` at the repository root.

## Setup

Python 3.9. From the repository root, with [uv](https://docs.astral.sh/uv/):

```sh
uv venv --python 3.9 .venv
uv pip install --python .venv/bin/python -r code/requirements.txt
```

Without uv (this venv includes pip):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r code/requirements.txt
```

Any python3 of version 3.9 or newer works; check with python3 -V.

The only dependency is `imageio-ffmpeg==0.6.0`, which bundles its own ffmpeg for video frames, so nothing needs a system install. Calls to OpenRouter use the standard library.

API key and model: the simplest way is to export both in the shell, `export OPENROUTER_API_KEY=<your key>` and `export OPENROUTER_MODEL=anthropic/claude-haiku-5.5` (DECISIONS.md D17). Instead, a `.env` file is read from the folder above `main.py`: in this repository that is the repository root (copy `code/.env.example` to `.env` there and set the key; its model ID is already `anthropic/claude-haiku-5.5`); from an unzipped `code.zip` it is the folder that contains the unzipped folder. A value already set in the shell wins over `.env`.

## Reproduce output.csv

One command, from the repository root:

```sh
OPENROUTER_MODEL=anthropic/claude-haiku-5.5 .venv/bin/python code/main.py --agent --workers 8 --run-id <new run id>
```

It reads `dataset/`, runs the agent on every request with Claude Haiku 5.5 through OpenRouter, and writes `output.csv` at the repository root. The command names the model because a value already set in the shell wins over `.env`. The first line of the run prints the model in use. Each finished case is saved in `.cache/runs/<run id>/`, so the same command with the same run ID resumes after a crash without paying again for finished cases. A new run ID runs every case afresh. Without `--agent`, the command writes the code-only plan and calls no model. Both default paths are resolved from `main.py`'s own folder, so the command also works from `code/` (`../.venv/bin/python main.py`). From an extracted `code.zip` (which has no `dataset/`), pass the kickoff inputs: `--dataset <path to dataset>` (see "Running from code.zip" below). Options: `--out <file>`, `--cases case_50,case_62` (scored or sample IDs), `--check` (date-filter self-checks).

Checks, all with the project interpreter:

```sh
.venv/bin/python code/validate.py        # output.csv against the published contract
.venv/bin/python -m unittest discover -s code/tests -t code   # tests, no network
.venv/bin/python code/llm.py --ping      # one OpenRouter call, logged to .cache/ledger.jsonl
```

Status (build step B8): `output.csv` comes from run `s12-d19-full-500` with model `anthropic/claude-haiku-5.5` (500 requests, 2,080 model calls, $1.5470; see `evaluation/usage_report.md`). It was run as the command above with `--run-id s12-d19-full-500`, first in four `--cases` chunks of 125, then once without `--cases`, which found all 500 cases saved and wrote `output.csv`. `validate.py`: VALID. Evaluator: 417 PASS, 83 WARN, 0 FAIL (after the D20 evaluator checks).

## Running from code.zip

`code.zip` holds the contents of `code/` at its root, with no `dataset/`, `.venv` or `.cache/`. From the unzipped folder, with Python 3.9:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export OPENROUTER_API_KEY=<your key>
export OPENROUTER_MODEL=anthropic/claude-haiku-5.5
mkdir -p <out folder>
.venv/bin/python main.py --agent --workers 8 --run-id <new run id> \
  --dataset <path to dataset> --out <out folder>/output.csv \
  --runs-dir <runs folder> --traces <traces folder>
.venv/bin/python validate.py --output <out folder>/output.csv --requests <path to dataset>/marketing_requests.csv
```

- `--dataset`: the kickoff `dataset/` folder (required: the zip has none).
- `--out`: the output CSV. Its folder must already exist; the run does not create it.
- `--runs-dir` (optional): where each finished case is saved, one folder per run ID. The default is `../.cache/runs/`. The same run ID with the same folder resumes and calls the model only for cases not saved yet.
- `--traces` (optional): where the agent traces go. The default is `traces/` in the unzipped folder, which already holds the 500 traces of the submitted run and would be overwritten case by case.
- The call ledger (`../.cache/ledger.jsonl`) and the video frames (`../.cache/frames/`) are always written in the folder above the unzipped folder; no flag moves them.

## How comparison results are used

Code in `comparisons.py`; rules in DECISIONS.md D13.

- **Which comparisons count.** Only `ab_tests` rows on the case's own deliveries that were reported on or before `as_of` (`data.visible()`, inclusive cutoff). Each visible comparison becomes one `analyzed` row (`analyze()`).
- **How the arms are read.** `pool_arm()` reads each arm exactly like a decision row: the latest outcome and secondary report on or before `as_of`, and a pending result stays pending. An arm's deliveries are pooled when they are the same ad in the same scope (case_58: delivery_698 + delivery_699). A delivery in a scope the other arm did not run in is left out and named in the finding (ab-test_52: delivery_623). `varied` lists every element that changed. A test that changed more than one element credits none of them.
- **When a result changes the allocation.** Never through the comparison row itself. `Tools.compute_plan()` books money from the decision rows (one ad in one scope), and every arm delivery is also a decision-row delivery (196 of 196 arms in the scored and sample cases). So a completed test moves money only through those rows, by the same pass/fail and ranking rules (D12). Example, case_01 (as_of 2026-06-05), ab-test_01 in Boston:
  - arm_01, ad_13 with video: $6.00 per order, but its uninstall rate of 12% (3/25) misses the ≤ 10% limit, so it gets $0 in Boston.
  - arm_02, ad_12 text only: $9.00 per order and 4% (1/25), so it is booked $55 (ad-limit_01).
  - Only the attachment changed, so the difference is credited to it.
- **When the agent proposes a test (D13).** It proposes one only when the question asks for one. The model records this as a `test_requested` fact; the code-only run uses keywords. The row is written even when it does not fit (case_88: a $50 test with $17 left gives `fits_budget` false), and it never changes the allocation or the unallocated amount. `test_feasibility()` computes:
  - cost: arms × price per arm + one-time fee;
  - available: the unallocated budget;
  - timing: from the start date, sample size, daily rate and review days, all quoted from the question.

  When the question does not ask for a test but a pending result could still change the booking, the rationale gets one sentence on what to test instead (case_26: ad_118 in Florida).

## How the evaluator reviews decisions

From the repository root, after a full run:

```sh
.venv/bin/python code/evaluation/main.py --run-id s12-d19-full-500 --samples <samples.csv>
```

`--samples` is optional. It is an agent output for the 37 sample cases (`code/main.py --agent --cases <the 37 sample IDs> --out <samples.csv>`), scored against `dataset/sample_output.csv`. The command writes two files: `evaluation/evaluation.md`, with one verdict per scored case and its reason, the records checked and the steps, and `evaluation/usage_report.md`, from the ledger lines of that run ID.

It re-reads `output.csv` and checks every case with its own read-only SQL on the dataset (`evaluate.Raw`, `evaluate.review_case()`). It never calls the planner's `data.py`, `metrics.py` or `allocate.py`, so a bug in the planner is not checked by the same bug. Verdicts follow DECISIONS.md D15:

- **FAIL**, a hard rule breaks:
  - C1: the row parses.
  - E1: no cited record was reported after `as_of`.
  - E2: every cited ID belongs to the case.
  - D1: allocations plus unallocated equal the budget.
  - D2: only eligible scopes and client ads.
  - D3: scope caps.
  - D4: the ad limit in force (reported and effective by `as_of`); an indivisible block is funded exactly or not at all (DECISIONS.md D19).
  - D5: every funded ad has a settled primary and a settled secondary within the limit, or a question-given worst case that meets it.
- **WARN**, only a soft check flags:
  - E3: the trace shows the brief, scopes, performance, limits and `compute_plan` tools were called.
  - R1: each confirmed metric and `meets_limit` is recomputed from the raw rows.
  - R2: a proposed test's rule names the limit, and `available_for_test_usd` equals the unallocated budget.
  - R3-R7, added after the final run (DECISIONS.md D20): R3, a quoted copy line is in the copy or CTA of that ad or an ad the row cites; R4, each end of a cited time window is within 50 ms of a segment bound of that ad; R5, an analyzed finding gives each arm's outcomes or cost per outcome and its secondary rate or counts, recomputed from the raw rows; R6, a test priced by a fact, the question or an ad-limit record carries its cost fields, and `fits_deadline` when the question gives a result date; R7, a question about the portion that played gets a start-end window.
  - D6: unallocated money comes with what would change the plan.
  - V1: the verifier accepted the first draft.
- **PASS** otherwise.

It also re-checks 16 hand-traced scored cases (`evaluate.HAND_CHECKS`), such as case_50 (ad-limit_10 $47, not ad-limit_11, reported after `as_of`; $51 left), case_642/643 (question worst case 2% passes, 3% fails), case_36 (ad_09 at $22 per unit) and case_54 (one indivisible block: ad_41 $150 projects 11 orders against 7 for ad_42; $10 left).

Run `s12-d19-full-500`: 417 PASS, 83 WARN, 0 FAIL, hand checks 16 of 16. The WARNs: V1 80 (73 accepted on the verifier retry, 7 code fallbacks), R3 1 (case_326), R6 2 (case_433, case_459), R7 3 (case_126, case_379, case_435, all also code fallbacks). R4 (19 cases) and R5 (96 arms) flag nothing. Before D20 the same output scored 420 PASS, 80 WARN. The samples score as follows:

| Split | Decision exact | Metric fields | Comparisons | Evidence recall |
|---|---|---|---|---|
| Dev | 28/28 | 212/212 | 6/6 | 575/583 |
| Holdout (scored only after the code froze) | 9/9 | 58/58 | 3/3 | 165/169 |

## Model cost and nondeterminism

Runtime model `anthropic/claude-haiku-5.5` through OpenRouter (DECISIONS.md D17), called with `temperature: 0`. Every call is logged to `.cache/ledger.jsonl`; `evaluation/usage_report.md` is built from it.

**Cost of run `s12-d19-full-500`:**

| | Total (500 requests) | Per request |
|---|---|---|
| Model calls | 2,080 (0 failed) | 4.16 |
| Input tokens | 19,753,841 | 39,508 |
| Output tokens | 1,926,261 | 3,853 |
| Cost | $1.5470 (OpenRouter reports the same) | $0.0031 |

**Prompt caching.** Each call marks two cache breakpoints (5-minute TTL): the end of the system prompt, which is the same for every case, and the last message. Cache reads were 83.0% of input tokens, at $0.01 per million against $0.10 for uncached input.

**What is fixed.** Code computes every number:
- the metrics, pass/fail and pending status;
- the allocation and the unallocated amount;
- comparison values, test cost and timing;
- the refs the code adds to the evidence.

Given the same question facts, the plan is the same on every run.

**What can change between runs:**
- *Question facts.* The model reads them from the question (required wording, minimum outcomes, a per-unit value, a question-given bound, test terms). Each fact needs a verbatim quote, and the tools refuse a number that is not written in it.
- *Text.* The rationale, creative recommendations, comparison wording and the evidence refs the model cites.

Two full runs with the same allocation code (`s12-haiku-full-500` and `s12-d18-full-500`) differed in 9 of 500 allocations, all from question facts the model recorded (7 required_wording, 2 min_outcomes). Between `s12-d18-full-500` and `s12-d19-full-500`, 11 of the 490 allocations D19 does not touch differed, again all from question facts (required_wording in 10, min_outcomes in 2). A rerun with the same run ID reuses the saved cases in `.cache/runs/<run id>/` and costs nothing.

**Verifier and fallback.** `verify.verify_draft()` checks each draft before it is used:
- every cited ID is visible at `as_of`;
- every number in the text comes from a record or the plan;
- quotes, timestamps and creative claims match the ad;
- comparison rows map onto the code's;
- the required rationale sentences are present.

A rejected draft gets one retry with the errors. When the second draft is also rejected, or there is no draft in 12 turns, the row falls back to the code's plan. That plan keeps the question facts the code accepted, but it has no creative recommendations, and its code-written rationale names the client's goal, the secondary limit and, when money is left, what would change the plan (D19). In this run 73 cases were accepted on the retry and 7 fell back, all after two rejected drafts: case_41, case_126, case_184, case_192, case_379, case_435 and case_490.

## Known limits

The next three were found by the requirements audit after the final run. They are left on purpose, so that `output.csv` stays the output of one run (`s12-d19-full-500`); fixing them changes the CSV and needs a new full run.

- **Test prices quoted from an ad-limit record (case_433, case_459).** When a test's slot prices are in an ad-limit record's reason (ad-limit_697/698, ad-limit_700/701) and not in the question, the price facts the model records do not reach the proposed test, so `estimated_cost_usd`, `available_for_test_usd` and `fits_budget` are missing. In case_433 `fits_deadline` is also null, while the rationale says the $22 accelerated slot fits and reports by Feb 25. Evaluator R6 flags both. Prices in the question, or in an ad-limit record the model's facts quote correctly (case_50, case_88, case_138, case_426), are complete.
- **Fallback rows without the played window (case_126, case_379, case_435).** These three rows come from the code fallback (the verifier rejected two drafts). The fallback writes no creative recommendation and no start-end window, although each question asks which portion played. Evaluator R7 flags all three; in the 9 other such questions the window is given.
- **Language comparisons.** The prompt tells the model to check both the copy language and the scope's language setting (`get_scopes` returns it, e.g. te-IN in case_640), but no code or evaluator check enforces it. In all 8 scored language-comparison cases (case_388, case_455, case_638-643) the comparison row names the copy language but not the audience's language setting; case_455, case_640, case_642 and case_643 name it only in a scope's evidence ref, and case_388, case_638, case_639 and case_641 not at all.

The next five were found by a hand check of scored cases after the final run (6 cases, plus case_101 from comparing the two S12 full runs before D19) (each rationale and creative recommendation checked against the records, media and frames). They are left for the same reason:

- **case_638 (crop not used).** The model recorded the wording rule against the uncropped image, although the question offers a signed crop that removes the other address before the deadline, so nothing was funded. 1 allocation; the only crop case with this error (case_52 and case_457 fund an ad with the 76% crop; case_639 correctly funds nothing because its crop is not approved).
- **case_236 (wrong not-funded reason).** The code-written reason "copy lacks the wording" does not fit ad_12, an ad with no video; its copy is the same as ad_13's, and the approval asks for a pickup-time choice in the video itself.
- **case_219 (reported lift not explained).** The analyzed finding does not explain the reported lift: it comes from the refill delivery_541 in the ineligible scope_139, which the finding leaves out without saying why.
- **case_91 (outdated sentence).** One outdated "results still settling" sentence: the rationale says to revisit once the ad_58 and ad_61 results settle, but all three results are already settled.
- **case_101 (image rule misread).** It funds ad_101 in scope_1113, but ad-limit_653 (in force) says two served drinks or any matcha hero are outside the placement, and ad_101's image shows both; ad_102 (one Da Hong Pao cup with cap) fits. The `s12-d18-full-500` run got this case right: an image rule depends on the model reading the image, which varies between runs. 40 scored cases have an in-force ad limit whose reason restricts what the image or video may show (for example "outside the placement", "excluded from this placement", "must show"); counted with the latest in-force limit per ad and scope, without stock approvals that only name a SKU or colorway. 2 hand-checked errors come from this kind of rule: case_101 (ad-limit rule) and case_638 (the same kind of rule, stated in the question with a signed crop, so not among the 40).

- **Evaluator depth.** R3-R7 (D20) re-check quoted copy, window bounds, analyzed findings, priced tests and playback windows with the evaluator's own SQL. R3 does not check image headlines or on-screen text (not in the ads table); R5 checks that each arm's numbers appear in the finding, not which arm a sentence attributes them to.
- **Model variance.** The question facts and the text can differ between runs (see above); every number and the allocation for given facts come from code.
- **Proposed tests.** A proposed row is written only when the question asks for a test (DECISIONS.md D13); otherwise one rationale sentence says what to test.

## Interpretation: "running the solution through its API"

AGENTS.md (step 3) and SUBMISSION.md ("Run your solution through its API using the supplied release inputs") ask for `output.csv` to be generated by running the solution through its API. Neither AGENTS.md nor problem_statement.md defines which API is meant.

**This is an interpretation, not a stated rule.** We read "its API" as the OpenRouter API that serves the solution's runtime model. `output.csv` is produced only by a full run of this solution, in which the agent calls `anthropic/claude-haiku-5.5` through OpenRouter (model ID from `OPENROUTER_MODEL`, key from `OPENROUTER_API_KEY`, both in the git-ignored `.env`). The CSV is never edited by hand; if a row is wrong, the code is fixed and the run repeated.
