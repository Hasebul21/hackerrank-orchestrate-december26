# Interview notes

## S01 understand

**Question:** Explain sample case_01 in 3 lines: why ad_12 gets $55 in scope_110, why ad_13 gets $110 in scope_29, and why $15 stays unallocated.

**My answer (word for word):**

> ad_12 get $55 in scope_110 (Boston) it has better outcome percentage

**Feedback:**
- ad_12 does **not** have the better outcome in Boston. It costs $9 per order (outcome-report_04), and the video ad_13 costs $6 (outcome-report_02).
- ad_12 wins because the video fails the secondary limit: 12% uninstalls (secondary-report_01) against a limit of ≤10%. ad_12 passes at 4% (secondary-report_02). ab-test_01 isolates this: video versus text, with everything else held fixed.
- The $55 comes from ad-limit_01, which caps ad_12 in scope_110 at $55. The performance has nothing to do with the amount.
- Lines 2 (ad_13, $110) and 3 ($15 unallocated) were not answered.

**Better 3-line version:**

1. **ad_12 → $55 in scope_110:** In ab-test_01 the Boston video ad_13 is cheaper ($6 vs $9 per order) but fails the 10% uninstall limit at 12% (secondary-report_01). Text ad_12 passes at 4% (secondary-report_02), and ad-limit_01 caps it at $55, below the $70 scope cap.
2. **ad_13 → $110 in scope_29:** In Seattle the video costs $6 per order and passes at 3.33% (outcome-report_06, secondary-report_03). ad_12's uninstall report is pending until Jun 8, after the Jun 5 cutoff (secondary-report_04), and costs $10 anyway, so ad_13 takes the full $110 scope cap.
3. **$15 unallocated:** $180 − $55 − $110 = $15, the leftover Boston room. ad_12 is capped at $55, the video fails the uninstall limit there, and Seattle is full, so no ad can use it without breaking a rule.

### Question 2

**Question:** In case_01, the Seattle text ad ad_12 has an uninstall result of 0/28 (0%) in the database. Why doesn't the agent use it, and why couldn't it change today's booking even if it could?

**My answer (word for word):**

> In Seattle, the text ad’s uninstall report arrives Jun 8, a day late for this decision. Keep the Seattle video and try the order-ahead phone shot as its opener.

**Feedback:**
- Right idea: the result arrives Jun 8, too late. Name the records: secondary-report_04 (reported Jun 5, pending, settles Jun 8) is what the agent sees, and secondary-report_05 (0/28, reported Jun 8) is after `as_of` and must be ignored.
- Be precise about "a day late". Jun 8 is 3 days after the cutoff (`as_of` Jun 5) and 1 day after the decision deadline (Jun 7). The cutoff is the rule that excludes it.
- The second half was missing. Even at 0%, ad_12 costs $10 per order (outcome-report_08) against ad_13's $6 (outcome-report_06), so the video still wins Seattle's $110 cap.
- The opener test is a good point, but it answers a different question.

**Better 3-line version:**

1. At the Jun 5 cutoff, the only visible report is secondary-report_04: ad_12's Seattle uninstalls are pending, settling Jun 8, so `meets_limit` is null and it can't be funded.
2. The 0/28 result (secondary-report_05) is reported Jun 8, after `as_of` and after the Jun 7 deadline, so using it would be looking into the future.
3. Even a 0% pass couldn't change the booking: ad_12 costs $10 per order (outcome-report_08) against ad_13's $6 (outcome-report_06), and ad_13 already passes at 3.33%, so it keeps the full $110.

## S03 plan

**Drafted by Claude for me to study.** This is not my own answer. It explains the architecture in plan.md §3 so that I can say it in my own words. Every example was checked against the records in session S03.

### Our architecture in three paragraphs

**1. What the model does.** The *model* is the AI (anthropic/claude-sonnet-5.5, reached through OpenRouter) that acts as our agent. For each request it reads the client's brief and the question. Then it calls our *tools*: small functions in our code that fetch facts for it, such as the scopes, the performance numbers, the spending limits, the A/B tests and the ads' text, images and video frames. From the question it picks out *question facts*: numbers or rules that live only in the question text. Each fact must come with a *verbatim quote*, meaning the exact words copied from the question. Example, case_36: the question says the signed contribution is "$22 per qualifying unit for ad_09 and $25 for ad_11", so the model records those two values with that quote. At the end the model writes the parts that need words: the rationale, the creative ideas, the proposed tests and a note for each piece of evidence.

**2. What the code does.** The code owns every number and every money decision. It applies the *as_of* cutoff (only records known by the decision date count), checks which markets are eligible, applies the scope caps and ad limits, computes the metrics, checks the secondary limit and builds the *allocation* (which ad gets how many dollars in which market). Example, case_62: ad-limit_138 sets ad_135 to $0, so ad_135 gets nothing. ad-limit_139 ($125) was reported on as_of but only starts on 2026-10-11, so it is not in force yet. ad-limit_140 caps ad_136 at $62, below the $75 West Coast cap, so the code books ad_136 for $62 and leaves $63 unspent. The model sees this through the *compute_plan* tool, which returns the code's allocation. Then the *verifier* (code that checks the model's draft) compares the draft with the code. Every number must match a computed value or a quoted question fact. Every record ID must exist and be visible at as_of. Every funded market must be eligible, and the allocation must equal the code's. If the draft fails, the model gets one *retry* (a second try with the list of errors). If it still fails, we use the *fallback*: a plan built by the code alone, so the case still gets a correct answer.

**3. Why we split it this way.** Plain code cannot read every question. 158 of the 500 questions have wording no other case shares, and some rules exist only in that wording. Example, case_326 and case_599: the same two ads cost exactly the same, $4.81 per cross-post in case_326 (45 each on $216.54). Only the question decides. case_326 requires "scheduled-post preview wording with checklist", which only ad_61's copy has. case_599 requires "calendar-first text proof with no checklist", which only ad_58's copy has. A model can read that wording and the ad copy; fixed rules in code would miss new phrasings. But the model should not set any number, because a small slip changes the answer. Example, case_59: the projected orders for ad_102 are 135 × 220 / 1024.2 = 28.998. The question says to round down, so the code uses 28 and gets net value 26.00. A model that rounds to 29 would report 31.75, a number with no record behind it. So the model reads and writes, the code calculates, and the verifier makes sure the two agree.

## B1 skeleton

*Drafted by Claude for me to study (session S04, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B1 does

B1 reads the 500 client requests and the data files, keeps only the records that were known on each request's decision date, and writes one row per request to `output.csv`, but it does not decide anything yet: every row spends $0 and leaves the whole budget unallocated.

Words:
- **record**: one row in a data file, for example one report about one ad.
- **as_of**: the decision date of a request. We may only use what was known on that day.
- **unallocated**: money we do not give to any ad.

### 2. One trap B1 handles: information from the future (T2), case_01

- The request: case_01 decides on **2026-06-05** (as_of). The limit is "seven-day uninstall rate ≤ 10%". The **secondary metric** is this second number with a limit; the client wants the best result while staying under it.
- The data: ad_12 in Seattle (scope_29, delivery_04) has two reports.
  - **secondary-report_04**: reported 2026-06-05, numerator empty (NULL), settles 2026-06-08. **Settles** means the final number comes on that day. So on 2026-06-05 the result is **pending** (still waiting).
  - **secondary-report_05**: 0 uninstalls out of 28, reported **2026-06-08**. This is after as_of.
- Without the defence: the code would read secondary-report_05, see 0%, and think ad_12 Seattle is a perfect, safe ad. It might give it money. But on 2026-06-05 nobody knew that number yet. That is cheating with future data.
- With the defence: the date filter hides secondary-report_05. ad_12 Seattle stays **pending**, so it gets no money in Seattle (DECISIONS.md D4). The worked answer (sample_output.csv) agrees: pending, `meets_limit: null`, and Seattle's $110 goes to ad_13 (secondary-report_03, 1/30 = 3.33%).
- I checked it myself in a plain terminal: 5 reports in total, 4 visible.

### 3. One function I can trace: `visible()`

- **Where:** `code/data.py`, line 32.
- **What it does:** it takes a list of records and a date (as_of). It keeps a record only if each of its date fields is **on or before** as_of. "On or before" (`<=`) is called **inclusive**: a report dated exactly on as_of still counts. For ad limits it checks two dates: `reported_on` (when we heard about the limit) and `effective_on` (when the limit starts).
- **Why it matters:** every other step reads data through this one filter, so the "no future data" rule lives in one place.
- **Tricky input:** case_50, as_of **2026-01-27**, the three ad limits for ad_01 in New York (scope_287). An **ad limit** is the most we may spend on one ad in one place.

| limit | max spend | reported | effective | kept? |
|---|---|---|---|---|
| ad-limit_09 | $91 | 2026-01-22 | 2026-01-22 | yes |
| ad-limit_10 | $47 | 2026-01-26 | 2026-01-26 | yes |
| ad-limit_11 | $42 | 2026-01-28 | 2026-01-28 | no: one day after as_of |

- **Result Claude actually got** (run with `.venv/bin/python` in S04): `visible: ['ad-limit_09', 'ad-limit_10']`. Then `limits_in_force()` (line 155) keeps the newest one by `effective_on`: `in force: ad-limit_10 47.0`. So the limit is **$47**, not $42.
- **Why it is tricky:** the newest limit ($42) looks like the right one, but it arrived after the decision. The filter must drop it, and then the newest of the *remaining* limits ($47) wins.
- **How it is tested:** `.venv/bin/python code/main.py --check` prints "case_50 visible ad limits: got 2, want 2", and `code/tests/test_data.py` has `test_case_50_counts_two_ad_limits`. When Claude switched the filter off in S04, the check got 3 and failed. So the test really catches the mistake.

## B2 scorer

*Drafted by Claude for me to study (session S05, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B2 does

The **scorer** (`code/evaluate.py`, a program that grades our answers) compares our output file with the 37 worked answers in `dataset/sample_output.csv`, case by case. The **headline** (the one number I watch most) is **allocation exact match** on the dev cases: the money given to each ad in each place, and the money left over, must both be exactly right. The empty stub from B1 gets 2/28 on dev because it gives every case $0, and two worked answers also give $0: case_13 (it funds nothing and leaves all $200) and case_34 (its budget is $0).

Words:
- **allocation**: how much money we give to one ad in one place (one **scope**, for example one city).
- **dev cases**: the 28 worked answers I am allowed to look at while I build. The other 9, the **holdout**, are kept for one final, honest check.
- **stub**: a simple placeholder version that runs but does not decide anything yet.

### 2. One trap the scorer handles: null is not 0, case_12

- In case_12, ad_52 in the Midwest (scope_101) has a **pending** return rate: the result was not known yet on the decision date (secondary-report_217, it settles 2026-12-17). The worked answer writes its value as `null` (meaning "we cannot report a number") and `meets_limit` as `null` (meaning "we cannot say pass or fail").
- `0` means something different: "we measured it and it was zero". If our agent wrote 0, it would claim the ad had no returns at all, which would make the ad look perfectly safe.
- Without the defence: a common shortcut in code is `float(value or 0)`, which turns `null` into 0. Then a scorer would say "0 equals null, correct!" and the mistake would be hidden. Claude ran this shortcut: `null vs 0 -> True` (wrongly counted as a match).
- With the defence: the function `_num_eq()` (`code/evaluate.py`, line 41) says two values match only if both are null, or both are numbers close to each other. Claude ran it: `null vs 0 -> False`.
- Result on the whole case, when Claude changed only that one row to value 0 and meets_limit false: secondary value **7 of 8** rows right, meets_limit **7 of 8** right. So the scorer catches the one wrong row.

### 3. One function I can trace: `score_case()`

- **Where:** `code/evaluate.py`, line 112.
- **What it does:** it takes one worked answer row and one of our rows for the same case. It turns the money list into a small table: (ad, scope) → dollars. The order of the list does not matter, and 75 equals 75.0. Then it checks four things: the allocations, the **decision metrics** (the numbers and pass or fail results for each ad), the **comparisons** (A/B tests, where two versions of an ad are tested against each other) and the **evidence** (the record IDs we cite). It returns a small summary for that case. If our row is missing or broken, it scores 0 instead of crashing.
- **Tricky input:** case_12, with $1 moved from one place to the other. The budget is $125.

| ad | scope | worked answer | our test row |
|---|---|---|---|
| ad_53 | scope_101 (Midwest) | $75 | $74 |
| ad_53 | scope_46 (Northeast) | $50 | $51 |
| left over | | $0 | $0 |

- **Why it is tricky:** almost everything looks right. Same ads, same places, the total is still $125, and the left-over money is still $0. A loose scorer would give full marks.
- **Result Claude actually got** (run with `.venv/bin/python` in S05):
  - `decision_exact False`: the headline fails.
  - `alloc_exact False`: the money split is wrong.
  - `unalloc_exact True`: the left-over money ($0) is right.
  - `pairs (2, 2, 2)`: both (ad, scope) pairs are right (2 found, 2 given, 2 expected).
- **What this teaches:** the pairs can be right while the dollars are wrong. That is why I watch exact match, not only pairs: the client pays for the right split.
- **How it is tested:** `code/tests/test_evaluate.py` has `test_one_dollar_off_misses_headline` and `test_null_is_not_zero`.

## B3 tools

*Drafted by Claude for me to study (session S06, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B3 does

The **tools** (small read-only functions in `code/tools.py` that the **model**, the AI that writes the plan, can call to look things up) give the model one case's markets, ad results, spending limits, A/B tests and ad creatives, and they keep hidden every record dated after the case's as_of and every record from other cases.

Words:
- **read-only**: the tools can look at the data but never change it.
- **creative**: the ad itself: its text (**copy**), its button (**CTA**, "call to action", e.g. "Install Now"), and its image or video.
- **A/B test**: two versions of an ad shown to similar people, to see which works better.

### 2. One trap the tools handle: decoy funnel rows (N3), case_58

- The request: case_58 decides on **2026-08-28** (as_of). Its **success event** (the one result the client pays for) is `verified_first_sandbox_campaign_published`: a marketer's first campaign that passed a check.
- A **funnel** is the path a person walks before the real result: see the ad → click → start a draft → … → the result. Each step has fewer people. The data marks each report with a **stage**: `funnel` (a step on the way) or `outcome` (the real result).
- The data for ad_184 (two deliveries, delivery_698 and delivery_699, $615.90 spent in total):

| record | delivery | event | stage | count |
|---|---|---|---|---|
| outcome-report_1451 | delivery_698 | draft created | funnel | 355 |
| outcome-report_1452 | delivery_698 | dashboard rows | funnel | 25 |
| outcome-report_5213 | delivery_698 | **success event** | outcome | empty: **pending**, settles 2026-09-01 |
| outcome-report_1453 | delivery_699 | draft created | funnel | 215 |
| outcome-report_1454 | delivery_699 | dashboard rows | funnel | 85 |
| outcome-report_5215 | delivery_699 | **success event** | outcome | empty: **pending**, settles 2026-09-01 |

- **Without the defence:** the "dashboard rows" look like finished results (25 + 85 = 110). Then ad_184 would cost $615.90 / 110 = **$5.60** per result. The older ad, ad_131 (delivery_697), has 55 real results (outcome-report_1450) on $615.90 = **$11.20** each. So ad_184 would look twice as good and get the money. But the record itself warns: "Provisional browser-session completions. Previews and migrated drafts may appear more than once." Those rows are not the client's result.
- **With the defence:** `get_performance()` counts only rows with stage `outcome` AND the request's success event as the **primary** result (the number the client's main goal is measured on). Every other row is labelled `"funnel: never primary"`. So ad_184's primary result is **pending** (no number yet), and pending ads get no money (DECISIONS.md D4). The expected answer is ad_131 in Texas for $120 (plan.md T6); the code that books money comes in B5.
- **A second guard in the same case:** the real counts (17 and 48, outcome-report_5214 and _5216) arrive on 2026-09-01, after as_of, so the tools never show them.
- **How it is tested:** `code/tests/test_tools.py`, `test_case_58_funnel_and_pending`. When Claude changed the code so funnel rows could count as primary (in S06), this test and the case_37 test failed. So the tests really catch the mistake.

### 3. One function I can trace: `_snapshot()`

- **Where:** `code/tools.py`, line 42 (line numbers as of S06). `get_performance()` (line 103) calls it for outcome reports (line 133) and for secondary reports (line 160).
- **What it does:** one delivery can have several reports about the same thing over time. Each one is a **snapshot** (the number as it was on one day). `_snapshot()` takes those reports (already filtered by as_of), sorts them by `reported_on`, and returns three things: the newest one, the IDs of the older ones, and a status: `final` if the newest one has a number, `pending` if its number is still empty. This is my rule D9: a report dated on as_of counts, and the newest snapshot wins.
- **Tricky input:** case_43, as_of **2026-03-24**, ad_41's delivery_820, success event `retained_eligible_fold8_switcher_order`.

| record | count | reported | settles |
|---|---|---|---|
| outcome-report_1642 | empty (pending) | 2026-03-21 | 2026-03-23 |
| outcome-report_1643 | 20 | **2026-03-24** (= as_of) | — |

- **Result Claude actually got** (run with `.venv/bin/python` in S06):
  `_snapshot -> outcome-report_1643 20 ['outcome-report_1642'] final`
  So ad_41 has **20** finished results, and outcome-report_1642 is listed as an older snapshot.
- **Why it is tricky:** the final report arrives exactly on the decision day. If the date filter used "before" (`<`) instead of "on or before" (`<=`), only the pending report would be left. Claude ran that too: `outcome-report_1642 None [] pending`. Then ad_41 would get nothing, although the worked answers do count reports dated on as_of (ab-test_32, secondary-report_581, ad-limit_01).
- **How it is tested:** `test_case_43_snapshot_on_as_of_wins` in `code/tests/test_tools.py`. When Claude made the cutoff strict (`<`) in S06, this test failed.
- **Try it yourself:** `.venv/bin/python code/tools.py case_43 get_performance` and look for `delivery_820`: its `primary` shows outcome-report_1643, count 20, `earlier_snapshots: ["outcome-report_1642"]`.

## Decisions: questions and reasons

*Drafted by Claude for me to study. The wording is not mine. "Who decided" says who recommended and who chose.*

### 1. Which status does case_642's worst-case 2% get?
**Who decided:** Claude recommended, I accepted.
**Decision:** `projected`.
**Why:** The real result was not ready by as_of, so `confirmed` would be wrong. The question says 98 checkouts had 0 misroutes and at most 2 more can happen. That gives a worst case of 2%, which is a calculated value, not a measured one. 2% meets the 2% limit.

### 2. What does "running the solution through its API" mean?
**Who decided:** Claude recommended, I accepted.
**Decision:** the OpenRouter API, which our agent uses to call the model.
**Why:** AGENTS.md says the output must be made this way but does not define "API". OpenRouter is the only API our solution calls to make a plan. It is our reading of the rule, so code/README.md should say so.

### 3. Which tool takes pictures (frames) from the videos?
**Who decided:** Claude recommended, I chose it (DECISIONS.md D2).
**Decision:** `imageio-ffmpeg`.
**Why:** This Mac had no video tool. `imageio-ffmpeg` installs with one package command and brings its own ffmpeg program. So a fresh copy of the project works without installing anything else on the computer.

### 4. What happens when two ads tie exactly?
**Who decided:** I chose (D3). Claude advised checking the question's wording first.
**Decision:** wording first, then the lower secondary rate, then more outcomes, then the lower ad_id.
**Why:** The question's own rules must win. After that, the ad with the lower rate has more room under the limit. In case_326 both ads cost $4.81, and ad_61 has 8.20% against ad_58's 9.68%. The last steps make sure we always get the same answer.

### 5. Do we count a result that is not ready yet (case_58)?
**Who decided:** Claude recommended option A, I chose it (D4).
**Decision:** no, and we do not fund that ad. The only exception is a safe worst case given in the question.
**Why:** On the day we decide, we cannot know a result that arrives later, even if it arrives before the deadline. All pending rows in the sample answers follow this. So in case_58 the money goes to ad_131.

### 6. What should the first version (B1 baseline) do?
**Who decided:** Claude recommended option 2, I chose it (D7).
**Decision:** spend nothing, but load each case's records and count them.
**Why:** It tests the date filter early without writing any spending logic. case_50 must count 2 ad limits, not 3, because one was reported after as_of. It gives an honest starting score to compare later work against.

### 7. Which score do we watch most?
**Who decided:** Claude recommended option A, I chose it (D8).
**Decision:** allocation exact match on the dev cases.
**Why:** The client pays for the right split of the money. The score is right only if every amount and the money left over are both exact. It can miss errors in text or citations, so metric values are also checked.

### 8. Incentive cases (case_59 and 9 others): projected or confirmed?
**Who decided:** Claude recommended, I accepted.
**Decision:** `projected`.
**Why:** The value is an estimate of how many orders the money would buy, based on past results. Those orders have not happened yet. The output guide says `projected` means the value comes from a forecast.

### 9. When do we show the numerator and denominator?
**Who decided:** Claude recommended, I accepted.
**Decision:** only when the question asks for counts.
**Why:** The numerator and denominator are the two counts behind a rate, like 4 out of 23. The sample answers show them only when asked, and plan.md says the same. Following the samples is the safest choice.

### 10. How do we write the incentive formula (D6)?
**Who decided:** Claude drafted the words, I accepted.
**Decision:** estimate orders from past spend and results, round down, multiply by (contribution − incentive), then subtract the price. Fund at most one ad, and only if the result is above zero and its secondary result is settled and passes.
**Why:** The question gives this rule itself. In case_59, ad_101 gets $46.65 and ad_102 gets $26.00, so ad_101 wins: it has fewer orders, but each earns more.

## B4 metrics

*Drafted by Claude for me to study (session S07, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B4 does

For each ad in each market we may fund, B4 calculates the **primary** number (the client's main goal: cost per result, net value, or number of results) and the **secondary** rate with a yes/no answer to "does it stay within the limit?"; when a result is still **pending** (not ready on the as_of day), it writes the value as `null` (empty), the status as `pending`, and `meets_limit` as `null`, and it never uses a number that arrives later.

Words:
- **market** (in the data, a **scope**): one place and audience where an ad can run, e.g. scope_241 = Texas. Only scopes marked **eligible** can get money.
- **secondary rate**: a second number the client wants to protect, written as a percent with a limit, e.g. "failure rate at most 10%".
- **`meets_limit`**: `true` = passes the limit, `false` = fails, `null` = we cannot know yet.
- **status**: how sure the number is. `confirmed` = settled by as_of; `pending` = still expected; `projected` = an estimate (a **forecast**); `unavailable` = no usable number (e.g. 0 results, so no cost per result).

### 2. One trap B4 handles: a limit with ">=" (T9), case_76

- The request: case_76 (Cadbury, London, $135, as_of 2026-12-11). The primary is **cost per confirmed gift claim** (lower is better). The secondary is `approved_poster_share_of_qr_entries`, and the question says "The audited rate must be **at least** 88%". So the **operator** (the comparison sign) is `>=`: a **higher** rate is better here. Most cases use `<=` (at most), so this one is easy to get backwards.
- The data (one eligible market, scope_353, Greater London):

| ad | delivery | spend | results (record) | cost per result | rate (record) | ≥ 88%? |
|---|---|---|---|---|---|---|
| ad_21 | delivery_850 | $1,234.08 | 288 (outcome-report_1710) | **$4.29** | 90/108 = **83.33%** (secondary-report_2511) | **no** |
| ad_23 | delivery_851 | $1,234.08 | 192 (outcome-report_1712) | $6.43 | 97/110 = **88.18%** (secondary-report_2512) | **yes** |

- **Without the defence:** if the code always checked "at most" (`<=`), the answers flip: ad_21 at 83.33% would "pass" and ad_23 at 88.18% would "fail". ad_21 is also cheaper ($4.29 against $6.43), so it would get all the money, although it breaks the client's rule. Claude ran `meets_limit()` both ways on these two records: with `<=` ad_21 → True, ad_23 → False; with `>=` (correct) ad_21 → False, ad_23 → True.
- **With the defence:** `meets_limit()` reads the operator from the request (`secondary_operator` = `>=`) and uses it. So ad_21 fails and ad_23 passes. The expected plan is ad_23 for $135 (plan.md T9); the code that books money comes in B5.
- **A second guard in the same case:** each delivery also has a report for a *different* metric (secondary-report_919 and _920, `rejected_eligible_area_claim_rate`). The tools ignore it, because only the request's own secondary metric counts (N4).
- **How it is tested:** `test_case_76_ge_limit` in `code/tests/test_metrics.py`. In S07 Claude changed a copy of the code so `>=` was treated like `<=`. Three tests failed: this one, `test_meets_limit_exact_and_inclusive`, and `test_all_270_sample_rows_match`. So the tests really catch the mistake.

### 3. One function I can trace: `decision_row()`

- **Where:** `code/metrics.py`, line 258 (line numbers as of S07). It calls `pool()` (line 88), `primary_metric()` (line 149) and `secondary_metric()` (line 214); `secondary_metric()` uses `meets_limit()` (line 40).
- **What it does:** it takes one ad in one market and returns that ad's row for `decision_metrics_json`, plus `refs` (the record IDs it used, for citing evidence) and `basis` (the inputs behind each number). Step by step:
  1. `pool()`: if the ad ran more than once in that market, it adds the runs together (**pooling**: total spend, total results). If any part is still pending, the whole total is pending.
  2. `primary_metric()`: calculates the main number, or `null` + `pending` if the results are not ready.
  3. `secondary_metric()`: calculates the rate and `meets_limit`, with the right operator.
- **Tricky input:** case_58 (as_of 2026-08-28, deadline 2026-08-31), ad_184 in Texas (scope_241). It has **two** deliveries, and both success results are pending until 2026-09-01, after the deadline:

| delivery | spend | success result | failure rate |
|---|---|---|---|
| delivery_698 | $369.55 | outcome-report_5213: empty, pending, settles 2026-09-01 | 30/355 (secondary-report_796) |
| delivery_699 | $246.35 | outcome-report_5215: empty, pending, settles 2026-09-01 | 20/215 (secondary-report_797) |

- **Result Claude actually got** (run with `.venv/bin/python` in S07):
  - `spend_usd`: **615.9** (369.55 + 246.35, pooled)
  - `qualifying_outcomes`: **null** (not 0, and not the later 17)
  - primary: `cost_per_outcome`, value **null**, status **pending**
  - secondary: value **8.77**, status confirmed, `<=` 10, `meets_limit` **true** (pooled: 50/570 = 8.77%)
  - refs: delivery_698, delivery_699, outcome-report_5213, outcome-report_5215, secondary-report_796, secondary-report_797
  - basis: primary `pending_settles_on` 2026-09-01; secondary numerator 50, denominator 570
- **Why it is tricky:** the secondary rate passes, so the ad looks safe. But its main result is not ready on the decision day. This is my pending rule (D4): we do not count it and do not fund it, even though it arrives one day after the deadline. The real counts (outcome-report_5214 and _5216, reported 2026-09-01) are not in the refs at all, because they are after as_of. The other ad, ad_131, has a finished result ($11.20 per result, 8.89% ≤ 10%), so it gets the $120 in B5.
- **How it is tested:** `test_case_58_pending_primary_is_null_not_counted` in `code/tests/test_metrics.py`. When Claude made the code ignore "pending" in S07, 7 tests failed, this one included.
- **Try it yourself:** `.venv/bin/python code/tools.py case_58 compute_plan` and look for `ad_184` in `decision_metrics`.

## B5 allocation decision

*Drafted by Claude for me to study. The wording is not mine.*

### 11. When two or more ads pass, how do we rank them and split the money?
**Who decided:** Claude recommended option A, I accepted.
**Decision:** rank every passing (ad, market) pair and fill the best one first. When it reaches its limit, the next passing ad gets the room left in that market.
**Why:** It gives the best ad as much as its limit allows without wasting the rest. The build session reported that it matches case_01, case_12 and case_26, and that "one winner per market" misses case_26. It never goes over a limit or the budget.
**Honest note:** case_16 is a holdout case and was also looked at for this choice, so its score is not a fully fresh test. I base the choice on the dev cases.

## B5 allocation

*Drafted by Claude for me to study (session S08, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B5 does

B5 puts every **passing** ad in order from most to least **efficient**, then gives money to the best one first, up to the smallest of its three limits (the market's cap, the ad's own limit, the budget left), moves on to the next ad, and leaves as **unallocated** any money that no passing ad has room for.

Words:
- **passing ad**: an ad in an eligible market whose main result is ready (confirmed or projected) and whose secondary rate stays within the client's limit (`meets_limit` = true). Pending and failing ads never get money (D4).
- **efficient**: gets more for each dollar. For cost per result, the lowest cost wins; for net value, the most net value per dollar of past spend; for number of results, the most results per dollar.
- **market cap** (`max_spend_usd` in case_scopes): the most money one market may get in total, for all its ads together. Empty (NULL) means no cap.
- **ad limit** (a row in ad_limits): the most money one ad may get in one market, e.g. because stock is short. A $0 limit blocks the ad.
- **unallocated**: money we do not spend. allocations + unallocated must always equal the budget (the **sum rule**).

### 2. One trap B5 handles: filling the rest of a market after the best ad reaches its limit (D12), case_26

- The request: case_26 (JBL Soundgear Clips, budget **$162**, as_of 2026-07-23). The primary is **cost per order** (lower is better). The secondary is the return rate, **at most 12%**. Two markets can get money: Florida (scope_70, cap **$105**) and California (scope_113, cap **$87**). Osaka and Cape Town are not eligible.
- The data. Only passing ads are listed, best first. ad_121 is cheaper still, but fails in both states (18.18% and 17.39%). ad_117 in California and ad_118 in Florida are pending: their reports settle 2026-07-24, one day after as_of.

| rank | ad, market | spend / orders (records) | cost per order | return rate (record) | ad limit |
|---|---|---|---|---|---|
| 1 | ad_120 Florida | $72 / 16 (delivery_430, outcome-report_860) | $4.50 | 5.88% (secondary-report_480) | **$25** (ad-limit_06: "stock supports only $25") |
| 2 | ad_120 California | $82 / 17 (delivery_422, outcome-report_844) | $4.82 | 5.56% (secondary-report_471) | none |
| 3 | ad_118 California | $56 / 11 (delivery_424, outcome-report_848) | $5.09 | 8.33% (secondary-report_474) | none |
| 4 | ad_117 Florida | $64 / 9 (delivery_432, outcome-report_864) | $7.11 | 10.0% (secondary-report_483) | none |

- **Without the defence (one option is "one winner per market"):** Florida's winner is ad_120, and it can take only $25 because of its stock limit. California's winner takes $87. Total $112, so **$50 stays unspent**, even though Florida still has $80 of room and ad_117 passes the return limit. A second wrong way is to ignore the ad limit: ad_120 would then take far more than $25 in Florida, which breaks the stock note (ad-limit_06).
- **With the defence (my decision D12):** after ad_120 stops at $25 in Florida, the code moves down the list. ad_120 California gets $87 (cap full). ad_118 California gets $0 because that cap is already used. ad_117 Florida gets the last **$50** (only $50 of the budget is left). Total 25 + 87 + 50 = **$162**, unallocated **$0**, the same as the sample answer.
- **How it is tested:** `test_case_26_next_ad_fills_the_scope` in `code/tests/test_allocate.py`. In S08 Claude made a copy of the code that funds only one winner per market. Three tests failed, this one included.
- **Check it yourself:** the read-only sqlite3 commands are in DECISIONS.md D12 ("Dev check (S08)").

### 3. One function I can trace: `book()`

- **Where:** `code/allocate.py`, line 163 (line numbers as of S08). The ranking before it is done by `candidates()` (line 108, which ads pass and why the others are dropped) and `rank_key()` (line 153, the order: efficiency, then the tie rule D3).
- **What it does:** it takes the passing ads already in order, the cap of each market, and the budget. It goes down the list once. Each ad gets the **smallest** of three numbers: the budget left, the market cap left, and the ad's own limit. It writes down which of the three stopped it (`stopped_by`). Then it lowers the budget and the market cap by that amount. Money is counted in whole **cents** (integers), so adding never gives results like 0.30000000004.
- **Tricky input:** case_01 (budget $180). `candidates()` keeps two ads and drops two:
  - kept, in order: ad_13 Seattle (scope_29, $6.00), then ad_12 Boston (scope_110, $9.00, ad-limit_01 = $55)
  - dropped: ad_13 Boston ("secondary 12.0 <= 10 fails") and ad_12 Seattle ("secondary pending")
  - market caps: Seattle $110, Boston $70
- **Result Claude actually got** (run with `.venv/bin/python` in S08):
  1. ad_13 Seattle: smallest of budget 180, Seattle cap 110 → **$110**, `stopped_by` "scope cap scope_29"
  2. ad_12 Boston: smallest of budget 70, Boston cap 70, ad limit 55 → **$55**, `stopped_by` "ad limit ad-limit_01"
  3. unallocated: **$15**
- **Why it is tricky:** Boston's market cap is $70, so it looks like $15 of room is wasted. But the only other ad in Boston, ad_13, fails the uninstall limit (12% > 10%). Seattle's other ad, ad_12, is still pending. So no passing ad has room for the last $15, and it stays unspent. That is plan.md §0 line 10: money without evidence stays unspent. The sample answer is the same: $55, $110, $15.
- **Try it yourself:** `.venv/bin/python code/tools.py case_01 compute_plan` and look at `booking_steps`, `not_funded` and `unallocated_budget_usd`.

## B6 comparisons decision

*Drafted by Claude for me to study. The wording is not mine.*

### 12. When do we propose a test, and when do we say none is needed? (D13)
**Who decided:** Claude recommended option A with one addition, I accepted.
**Decision:** add a proposed test row only when the question asks for one, even if it does not fit the budget. When it does not ask but more evidence could change the plan, say in one sentence of the rationale what to test.
**Why:** The sample answers add a test row only when asked. The problem statement also says, "When more evidence would change the decision, recommend a future A/B test." The one sentence covers that without adding a table nobody asked for. In case_88 the test is shown with `fits_budget` false, and the money split does not change.

## B6 comparisons

*Drafted by Claude for me to study (session S09, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B6 does

B6 reads every finished **A/B test** the client had by as_of and reports both **arms** side by side, and, only when the question asks for a test, it designs a new one and the code works out its cost and finish date; a test that does not fit the money left is still shown (with `fits_budget` false) but never changes the money split.

Words:
- **A/B test** (a row group in ab_tests): two versions of an ad shown to similar people at the same time, so we can see which works better. A finished one is `analyzed`; a new one we suggest is `proposed`.
- **arm**: one side of the test, for example "video" (arm_01) or "text only" (arm_02) in ab-test_01.
- **varied / held fixed**: what is different between the arms / what stays the same. If two things changed at once, neither one alone gets the credit (trap T14).
- **pooled**: when one arm ran on two deliveries of the same ad in the same market, we add their spend and results together (N8).
- **rollout**: the real bookings for today (B5). The test is paid only from what the rollout leaves over.
- **fits_budget / fits_deadline**: can the money left pay for the test? Can its result be ready by the date the client gave?

### 2. One trap B6 handles: test price and timing (T15), case_88

- The request: case_88 (IKEA, budget **$166**, as_of 2026-01-27). The client asks two things: book New York City and Chicago, then "tell us whether the balance can buy the model-check opening test in New York City", with a **January 31** result deadline.
- The rollout first (B5): ad_01 in New York City costs $4.33 per request and passes at 8.33% (delivery_753, outcome-report_1505, secondary-report_822). It is capped at **$81** by ad-limit_13. ad_05 in Chicago costs $6.07 and passes at 8.89% (delivery_754, outcome-report_1507, secondary-report_823). It gets the Chicago cap, **$68**. So $166 − $81 − $68 = **$17** is left.
- The test terms are not in the question. They are hidden in the reason text of **ad-limit_13**: the test slot starts January 28, it costs $22 per arm plus a $6 one-time readout setup, each arm needs 15 recipients, 18 can be assigned per arm per day, and review takes two more days.
- **Without the defence**, three things can go wrong:
  - forget the $6 fee and say the test costs $44
  - pay for the test by taking money away from the rollout, for example by cutting Chicago, even though the problem statement says the unallocated amount comes from the rollout alone
  - drop the test because it is too expensive, so the client never sees the answer to the question they asked
- **With the defence (D13 and `test_feasibility()`):** the code computes 2 × $22 + $6 = **$50**. That is more than the **$17** left, so `fits_budget` is **false**. The timing is Jan 28 + 1 delivery day + 2 review days = **Jan 31**, so `fits_deadline` is **true**. The test row is still written, and the rollout stays $81 + $68 with $17 unallocated.
- **One more guard:** each number the model gives for the test must be written in the quoted text. If it claims $23 per arm while the quote says $22, the fact is refused (`check_test_fact()`, line 90). The result Claude actually got was "per_arm_usd 23 is not written in the quote".
- **How it is tested:** `test_case_88_does_not_fit_budget_but_is_still_proposed` in `code/tests/test_comparisons.py`. It also checks that the allocations are the same with and without the test facts. In S09 Claude made a copy of the code that leaves out the fee, and 4 tests failed.

### 3. One function I can trace: `test_feasibility()`

- **Where:** `code/comparisons.py`, line 152 (line numbers as of S09).
- **What it does:** it takes the test price, the timing terms, the result deadline and the money left after the rollout. Then it works in this order:
  1. cost = number of arms × price per arm + one-time fees
  2. fits_budget = cost ≤ money left
  3. delivery days = recipients needed per arm ÷ recipients per day, **rounded up**, because half a day still takes a whole day
  4. result date = start date + delivery days + review days (the start date is day 0)
  5. fits_deadline = result date ≤ deadline, and there are enough recipients per arm

  Each step is written down in `steps`, so the arithmetic can be shown. Money is counted exactly (as fractions), never as rounded decimals.
- **Tricky input:** case_88's terms, where the result lands **exactly on** the deadline day.
- **Result Claude actually got** (run with `.venv/bin/python` in S09):
  ```
  cost = 2 x $22 + $6 = $50
  available = budget - rollout = $17; fits_budget = 50 <= 17 is False
  delivery days = ceil(15 / 18) = 1
  result = 2026-01-28 + 1 + 2 days = 2026-01-31
  sample 15 per arm <= 34 available per arm is True
  fits_deadline = 2026-01-31 <= 2026-01-31 and enough recipients is True
  ```
  (`ceil` means "round up".)
- **Why it is tricky:**
  - The result is ready on January 31, the deadline itself. "On the deadline" counts as in time (≤, not <). A strict `<` would wrongly say no; in S09 that change made 3 tests fail.
  - 15 ÷ 18 is less than one day, but it still takes one full day.
  - If each arm needed 19 recipients instead of 15, Claude got `delivery days = ceil(19 / 18) = 2` and `result = 2026-01-28 + 2 + 2 days = 2026-02-01`, so `fits_deadline` becomes **false**. Ordinary rounding would give 1 day and the wrong answer. In S09 that change made 1 test fail.
- **Try it yourself:** from the repo root, run `.venv/bin/python -m unittest discover -s code/tests -t code -p "test_comparisons.py" -v`, or read DECISIONS.md D13, which has the same numbers for case_88 and case_50.

## B7 model agent

*Drafted by Claude for me to study (session S10, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B7 does

The **runtime model** (the AI that runs inside our program, Claude Haiku 5.5 on OpenRouter) uses our **tools** to read the brief, the reports and the ads, writes down the rules it finds in the question as **question facts** with an exact quote, and writes the text of the plan; the **verifier** then checks that every record ID, number, timestamp and quoted line in that text really comes from the data, and if the text still fails after **one retry**, we throw the model's text away and write the plan from code alone (the **fallback**).

Words:
- **runtime model**: not me and not the coding assistant, but the model our program calls while it plans each case.
- **tool**: a small function the model may call, such as `get_performance` or `get_creative`. Each one returns only records from this case, up to as_of.
- **question fact**: a value or rule that exists only in the question text, for example "$22 per qualifying unit for ad_09". The model must copy the words exactly, and code checks that they are really there.
- **draft**: the model's text for one case: creative ideas, the words of the tests, evidence notes and the rationale.
- **verifier**: code with no AI in it (`code/verify.py`). It says yes or no to a draft and names the rule that failed, for example "R2".
- **retry**: the model gets the list of errors and one more try.
- **fallback**: the row written only by code. It has the same money split and numbers, but plainer text and no evidence notes.
- **My decision D14 (option A):** the model writes words; code writes every number. The money split, metrics and test costs come from `compute_plan`, and the model cannot change them.

### 2. One trap B7 handles: values only in the question (T1), case_36

- **The case:** case_36 (Target, net_value, budget $125, as_of 2026-12-16, late gift rate at or below 6%). The request row has **no** value per unit (`outcome_value_usd` is empty). The values exist only in the question: "The signed contribution terms published and effective on 2026-12-15 are $22 per qualifying unit for ad_09 and $25 for ad_11."
- **The records:** both ads ran in scope_1379 for $1,340.64 each.
  - ad_09: delivery_2372, outcome-report_4980 → 280 units; secondary-report_2383 → 3.61% (passes).
  - ad_11: delivery_2373, outcome-report_4982 → 224 units; secondary-report_2384 → 3.85% (passes).
- **What goes wrong without the defence:**
  - With no fact, code cannot compute net value. Both ads are `unavailable`, nothing is funded and all $125 stay unallocated. Claude ran this and got `[] 125`.
  - If the model could just "say" a value, it could invent one, and the money would follow a made-up number.
- **The defence:** the model calls `record_question_fact` (`code/tools.py`, line 293). It is accepted only if the quote is found word for word in the question (or in an ad limit's reason), and only if the date it starts is not after as_of. Results Claude actually got:
  - quote "$22 per qualifying unit for ad_09", effective 2026-12-15 → accepted
  - quote "$25 for ad_11", effective 2026-12-15 → accepted
  - then compute_plan: ad_09 = 280 × $22 − $1,340.64 = **$4,819.36**; ad_11 = 224 × $25 − $1,340.64 = **$4,259.36**. Both pass the 6% limit, and ad_09 is higher, so ad_09 gets all **$125** and $0 stays unallocated.
  - a made-up quote "$28 per qualifying unit for ad_09" → refused: "quote not found verbatim in the question or an in-force limit reason"
  - the right quote but effective 2026-12-17 → refused: "effective_on 2026-12-17 is after as_of 2026-12-16"
- **Notice:** ad_11 has the higher price per unit ($25 > $22), but ad_09 wins because it delivered more units (280 vs 224). A quick look at the price alone gives the wrong answer.
- **A gap Claude found while writing this (not fixed yet):** value **30** with the true quote "$22 per qualifying unit for ad_09" is **accepted**. The check makes sure the quote is in the question, but not that the number is in the quote. Test facts already have that second check (`check_test_fact`); unit_value does not yet.

### 3. One function I can trace: `verify_draft()`

- **Where:** `code/verify.py`, line 226 (line numbers as of S10).
- **What it does:** it takes the model's draft, the code's plan and this case's tools, and returns a list of errors. An empty list `[]` means accepted. In order:
  1. **S1**: the draft has the 4 parts with the right types.
  2. **C1–C4**: each creative idea names one of the client's own ads (or none, for a new ad), talks about no part the ad does not have, puts timestamps on real video segment edges, and quotes real copy.
  3. **K1–K3**: test text belongs to a test the code wrote, lists every changed element, and the switch rule names the secondary limit.
  4. **Evidence**: each `source_id` is a record this case could see at as_of.
  5. **T1–T3**: the rationale has the D13 sentence when there is one, says what would change the plan when money is left over or a result is pending, and is short.
  6. **R1 and R2**, on every piece of text: each record ID must be visible, and each number must come from the data.
- **How R2 decides if a number is allowed:** it collects every number in the records, the question and the plan. It also allows, inside one record, one number divided by another, as a percent, minus another, or plus another (for example 29 ÷ 549 × 100 = 5.28). It allows the same between the plan's main numbers (for example $9.00 − $6.00 = $3). Dates, timestamps and record IDs are taken out first. A number may be rounded to the decimals written ("3.3%" for 1/30 = 3.33%).
- **Tricky input:** case_01. Take the sample's own text, add "A cheaper passing Seattle ad would change the plan.", and then add one sentence with a number the code never computed.
- **Results Claude actually got** (run with `.venv/bin/python` in S10):
  ```
  A  sample text + change sentence            -> []
  B  + "Seattle video costs $7.25 per order." -> ['R2 rationale: number(s) 7.25 match no computed or record value; copy numbers from compute_plan or the tool results']
  C  + "... $6.00 per order at 3.3% uninstalls." -> []
  D  + "Boston text costs $3 more per order than the video." -> []
  ```
- **Why it is tricky:**
  - $7.25 *looks* like a believable cost, but no record gives it. The real Seattle video cost is $90 ÷ 15 = $6.00.
  - "3.3%" is not written anywhere, but it is 1 uninstall ÷ 30 installs (secondary-report_03) rounded, so it is allowed.
  - "$3 more" is a difference of two plan numbers ($9.00 − $6.00), so it is allowed.
  - The rule only checks that a number *can be made* from the data. It does not check that the sentence uses it correctly. "Video costs $9.00" would pass, even though $9.00 is the text ad's cost.
- **Other rejections on the same case:** adding `secondary-report_05` as evidence gives **R1**, because it is reported 2026-06-08, after as_of 2026-06-05. Removing the "would change the plan" sentence gives **T2** ("$15 unallocated").
- **How it is tested:** `code/tests/test_verify.py` (14 tests). In S10 Claude made a copy of the code where R2 never fires, and 2 tests failed.
- **Try it yourself:** from the repo root, run `.venv/bin/python -m unittest discover -s code/tests -t code -p "test_verify.py" -v`, or read DECISIONS.md D14.

## Why Haiku 5.5 is the runtime model

*Drafted by Claude for me to study (2026-12-13). The wording is not mine. The decision to switch is mine. It replaces Sonnet 5.5 (D5), so the Sonnet mentions in the notes above are older.*

### My answer in short

I started with Claude Sonnet 5.5. For 500 cases it would have cost about $33 to $36. I switched to Claude Haiku 5.5, which costs about $2 for 500 cases, accepts text and images, and scored about the same on the dev cases. A small model is enough here because **code, not the model, calculates every number and decides the money**.

### What I measured (28 dev cases)

| Measure | Sonnet 5.5 (two runs) | Haiku 5.5 (one run) |
|---|---|---|
| Money split exactly right (headline) | 28/28 and 27/28 | 27/28 |
| Metric values and pass or fail | 212/212 and 212/212 | 212/212 |
| A/B comparisons | 5/6 and 6/6 | 6/6 |
| Evidence IDs found | 97.6% and 97.4% | 98.1% |
| Average cost per case | about $0.073 | about $0.0035 |
| Cost for 500 cases at that average | about $36 | about $1.75 |
| Price per million tokens (input / output) | $2.00 / $10.00 | $0.10 / $0.50 |

A **token** is a small piece of text that the provider counts and charges for.

### Why a cheaper model is enough

1. **The hard part is in code.** Code applies the as_of date, the eligible markets, the limits, the pending rule and the money split.
2. **The model's job is narrow.** It reads the question and the ads, copies question facts with exact quotes, and writes the words.
3. **A checker sits behind it.** `code/verify.py` rejects record IDs or numbers that do not come from the data. After one retry, code writes the row itself (the **fallback**).
4. **The saving is large.** Haiku is about 20 times cheaper per case, so I can fix a bug and run all 500 again without worrying about cost.

### Honest limits (say these if asked)

- Sonnet's best run got 28/28 and Haiku got 27/28. One case is about the same size as the difference between Sonnet's own two runs.
- These are dev cases, which I used while building. They do not prove the result on new cases.
- The score checks numbers and IDs. It does not measure how good the writing is, or whether an image was described correctly.
- When this was written, the full Haiku run was not finished: 5 of 260 saved cases had used the fallback. Sonnet's partial run had 2 of 78.

### Follow-up questions I may get

- **"Why not the best model?"** Extra strength would not change the numbers, because code produces them, and it costs about 20 times more.
- **"How do you know Haiku did not break anything?"** I ran the same scorer on the same 28 dev cases for both models.
- **"What would make you go back to Sonnet?"** More fallbacks, a lower score on the money split, or wrong descriptions of images when I check them by hand.

## B8 evaluator

*Drafted by Claude for me to study (session S11, 2026-12-13). These are not my own answers. I still need to say them in my own words.*

### 1. What B8 does

The full run plans all 500 requests at the same time on 8 **workers** and saves each finished case at once to `.cache/runs/<run id>/<case id>.json`, so that a rerun with the same **run ID** skips saved cases and only plans the rest. The **evaluator** then writes `evaluation.md`, with one **verdict** per case and the reason for it, and `usage_report.md`, with the calls, **tokens** and cost read from the **ledger**. The real totals of run `s11-haiku-full-500`, which wrote today's `output.csv`, are 500 cases, $1.7214 and 8 **fallbacks**.

Words:
- **worker**: one of several jobs that plan cases at the same time, so 500 cases take about 23 minutes instead of hours.
- **run ID**: the name I give a run, for example `s11-haiku-full-500`. Saved cases are filed under it.
- **evaluator**: our own checker (`code/evaluation/main.py`). It reads every row of `output.csv` again and checks it against the raw data.
- **verdict**: PASS (all good), WARN (a soft problem, for example the model needed a second try) or FAIL (a hard rule is broken, for example too much money for an ad). Decision D15.
- **token**: a small piece of text that the provider counts and charges for.
- **ledger**: the file `.cache/ledger.jsonl`, one line per model call, with its tokens and cost.
- **fallback**: when the model's text fails the checks twice, code writes the row by itself.

Other numbers from that run: 2,356 calls and 417 PASS, 83 WARN, 0 FAIL. These totals are from the run before the D16 fixes; the planned rerun will replace them.

### 2. One trap: a run that stops partway must not pay again for finished cases

**What would go wrong without the defence:** if the program crashes at case 300 of 500, a plain rerun would plan all 500 again. I would pay twice for 300 cases. The model would also write slightly different text the second time, so the finished cases would change for no reason.

**The defence:** every finished case is written to its own file as soon as it is done. A rerun with the same run ID loads those files and only sends the missing cases to the model.

**Real example (dev case case_01, run `s11-fix3-dev28`):**
- The saved file is `.cache/runs/s11-fix3-dev28/case_01.json` (7,881 bytes). It holds the finished row and a summary with every model call, for example generation `gen-1797130762-UlOaDXvhSm2NP50a6Xs5` on `anthropic/claude-haiku-5.5`.
- I ran case_01 again with the same run ID. The program printed `1 case(s), 1 already saved, 0 to run` and wrote the row in 0 seconds.
- The ledger had 4,202 lines before and 4,202 lines after: no new model call, so no new cost.
- The same thing at full size: the README command with run ID `s11-haiku-full-500` printed `500 already saved, 0 to run`, made no model calls, and wrote a file with the same bytes as `output.csv`.

**What I can say:** "A new run ID runs every case afresh. The same run ID resumes. The ledger shows that a resume costs nothing."

### 3. One function to trace: `review_case()`

**Where:** `code/evaluate.py`, line 391, `review_case(raw, request, row, trace)`.

**What it does:** it takes one row of `output.csv` and checks it against the raw data. `raw` is the evaluator's own read-only access to the 8 database files; it never uses the planner's code, so a bug in the planner cannot hide itself. It runs a list of checks, each marked as a hard rule (FAIL if broken) or a soft one (WARN if broken), and returns the verdict, the reason, the record IDs it checked and each check's result.

**The tricky input (case_50, a dry run with no model calls, on a copy of the code-only row):**
- case_50 has as_of 2026-01-27. **as_of** is the cutoff date: the planner may only use records reported on or before it.
- ad_01 in scope_287 has three spending limits: ad-limit_09 $91 (from 2026-01-22), ad-limit_10 $47 (from 2026-01-26) and ad-limit_11 $42 (reported 2026-01-28, one day after as_of). The limit that counts is ad-limit_10, $47: it is the newest one known by as_of.
- The code row gives ad_01 $47, ad_05 $68 and leaves $51 unallocated. On the copy I moved $1 from unallocated to ad_01, so ad_01 gets $48. The budget still adds up, so a simple sum check would not notice.

**The result I actually got:**
- Unchanged row: **WARN**, "hard rules hold; D6: $51 unallocated". All hard rules pass. The only warning is that the code-only text does not say what would change the plan.
- ad_01 at $48: **FAIL**, "ad_01 in scope_287 gets $48 over ad-limit_10 $47" (check D4).
- A second copy that only cites ad-limit_11 as evidence: **FAIL**, "cites ad-limit_11, reported after as_of 2026-01-27" (check E1).

**Why this is a good example:** it shows the date rule twice. The evaluator uses the $47 limit, not the later $42 one, and it refuses evidence from after the cutoff, even though that record exists in the data.

## S12 WARN fixes

*Drafted by Claude for me to study (session S12, 2026-12-13). The wording is not mine. The pick of what to fix first is mine. The fixes were applied as decision D18. The real results are in the next section, "S12 fixes: what I approved", part 5.*

### 1. What I looked at

After the D16 fixes I reran all 500 cases (run `s12-haiku-full-500`, $1.5568). The evaluator gave 415 PASS, 85 WARN, 0 FAIL. Dev 28/28 and holdout 9/9 decision exact. Evidence recall was 97.8% on dev and 96.4% on holdout.

A **WARN** means a soft problem: no hard rule is broken. Most WARNs mean the model's first draft failed a check and the retry fixed it. The detail is in `scratch/s12_warn_detail.json`:
- 85 cases failed a check on the first draft.
- The retry fixed 77.
- 8 became **fallbacks**. A fallback row keeps the code's money and metrics, but it has **no creative recommendations** and only the code's short rationale.

### 2. What I chose to fix first, and why

**My pick: Scorer A, "ad record not cited".** Most WARN classes never change the final row, because the retry or the fallback fixes them. Only Scorer A and Scorer B change a score (evidence recall), and A is the bigger one: 13 missing references in 9 cases. It shows up in dev and holdout, so it is a general gap, not something to tune.

**The cause I guessed:** it is the code, not the model. `code/evidence.py` adds the case, the scopes, the reports, the limits and the deliveries of funded ads. It never adds the ad record itself (`ad_XX`). The dev samples cite the ad record when the decision depends on that ad's own text: a required-wording check (case_17) or a creative recommendation about that ad (case_34, case_636). Haiku rarely cites `ad_XX` by itself, so nothing filled the gap.

**What the check found: my guess was half right.** The code really never cited an ad record, so that part held. But the required-wording trigger did not fire on dev: in our sample run (`s12-haiku-samples37`) no dev case in this class had a required-wording fact. The creative-recommendation trigger covers 3 of the 8 dev misses (case_636 ad_139, case_33 ad_85, case_34 ad_13).

**The narrow fix I asked for:** add the ad record only for an ad that has a required-wording fact or a creative recommendation. Adding every ad would cite records the case does not use.

### 3. Two more fixes found in the WARN file

**Fix 1: the timestamp check was too strict (C3).** In case_192 the model wrote `00:33.0–00:34.6`, and the video segment runs from 33011 ms to 34610 ms. The time is right to a tenth of a second, but `verify.py` wanted an exact millisecond match, so the draft failed twice and fell back. case_612 is the same. The proposal is to accept a time within 50 ms of a segment bound. case_246 must still fail: it wrote 2.9 s, and the segment ends at 3.0 s, which is a real mistake.

**Fix 2: an image path used as a source (R1b).** In case_446 and case_639 the model cited an image file path such as `media/amul/....jpg` as its `source_id`. That is not a record ID, so the check failed and the case fell back. `ads.sqlite` has a `media_path` column, so the code can swap the path for the ad that owns it (`ad_XX`). This also adds the ad record, which helps Scorer A.

I first hoped these would clear 4 of the 8 fallbacks. The replay showed 3: case_639 still fell back, because it also quoted a street address read from the image.

### 4. What I left alone, and why

- R1a (a tool name used as a source), R2 (a number that matches no record), K1, S1, C2 and the rest: the retry fixes almost all of them, and they change no money and no score.
- With the 15:00 feature freeze close, I only fixed what changes a score or causes a fallback.
- I checked the guess on dev cases only. The 85 WARN cases are all scored cases, none of them holdout samples.

### 5. Words to know

- **source_id**: the ID of the record a claim comes from, for example `outcome-report_1643` or `ad_13`.
- **evidence recall**: of the records the sample answer cites, the share we also cite.
- **segment bound**: the start or end time of one piece of a video, in milliseconds (ms) in the data.
- **verifier**: `code/verify.py`. It checks the model's draft before it goes into `output.csv`.

### What I can say in one line

"I sorted the WARNs by whether they change a score or cause a fallback. I chose to fix the code gap behind the missing ad citations first, then two checks that rejected right answers, and I left the WARNs that the retry already fixes."

## S12 fixes: what I approved

*Drafted by Claude for me to study (session S12, 2026-12-13, 09:52 Dhaka). The wording is not mine. The yes and no on each change are mine. The four changes were applied as decision D18. Parts 1 to 4 were written before the run, from replaying saved drafts. Part 5 has the real numbers from the run.*

### 1. The four changes, one by one

**A. Cite the ad record (Scorer A).**
- Problem: the code never cited an ad record (`ad_XX`), even when a recommendation or a wording check was about that ad.
- Fix: a new function `evidence.ad_refs()` adds the ad record, with the ad's copy and CTA as its detail. It runs in `agent.build_row()`, after the model's draft is accepted, for the ad of each accepted wording fact and of each creative recommendation. It cannot run earlier, in `compute_plan()`, because the recommendations do not exist yet at that point. The code-only fallback row gets only the wording-fact refs, because it has no recommendations.
- Effect: it also adds 3 ad refs that the samples do not cite (ad_74, ad_72, ad_135). Each is an ad our own recommendation is about, so it is a record the row really uses, not padding.

**B. Cite the delivery of every decision row (Scorer B).**
- A **decision row** is one ad in one market that the plan scored, funded or not.
- Problem: the code cited a row's delivery only when the row was funded. 4 of the 5 dev misses were deliveries of unfunded rows (case_13, case_22 twice, case_23).
- Fix: cite the delivery for every decision row, with a detail that gives the spend and says why the row was not funded. The reason is either the rule it failed (for example "secondary pending") or "no room" plus what stopped the booking (the budget, a market cap or an ad limit).
- Cost: about 30 more refs in those 4 cases, of which the samples cite 5.
- **Why I said yes anyway:** every decision row prints a `spend_usd` value, and that number comes from the delivery. The output contract says to cite "the record you relied on", so citing the delivery is citing the source of a number I print.
- Still missed: case_15 delivery_249, because it is not a decision row.

**C. Accept a video time within 50 ms (C3).**
- Problem: the model writes times to a tenth of a second (00:33.0), but the data stores milliseconds (33011). The checker wanted an exact match, so right answers failed.
- Fix: accept a time whose start is within 50 ms of a segment start and whose end is within 50 ms of a segment end. 50 ms is half of 0.1 s, so any correct rounding passes. The limit is the constant `verify.C3_TOLERANCE_MS`.
- Why 50 ms is safe: in the earlier run, 14 of the 15 timestamp errors were within 50 ms of a real bound. They were right answers written to 0.1 s.
- Replay: case_192 and case_612 now pass. case_246 (2.9 s against a 3.0 s end) still fails, as it should. The old test ("00:05–00:07" must fail) still holds.

**D. Swap an image path for its ad (R1b).**
- Problem: the model sometimes cited an image file path as a source. A path is not a record ID, so the check failed.
- The catch: paths are not unique. 213 ads share 80 paths. In case_446 the image belongs to 5 ads, so a plain "path to ad" lookup would guess.
- Fix, in `agent.resolve_media_paths()` before the checker runs: swap the path only when the owner is clear, that is when it belongs to the recommendation's own ad, or exactly one of the case's ads owns it, or exactly one recommendation names an ad that owns it. Otherwise leave it, and the check still fails. The trace keeps the model's own words, and the checker's entry lists each swap (`media_swaps`), so a reviewer can see what the code changed.
- Replay: case_446 now passes. case_639 still falls back for other reasons: it quoted a street address and a postcode (431136) read from the image. 7 more cases would pass on the first draft (case_103, 132, 242, 257, 320, 581, 595).

### 2. What I said no to, and why

- **A keyword rule for case_09 and case_17** ("cite the funded ads when the question asks about copy or wording"). It would be shaped around what the samples happen to cite, which is tuning, not a general rule.
- **The R2a follow-up** (video times also showing up as plain numbers in the text). The retry already fixes those cases, so no final row changes. With the 15:00 freeze close, I only took changes that change a row or a score.

### 3. Expected effect (from the replay)

- Fallbacks: 3 rescued (case_192, case_612, case_446), so about **5 instead of 8**. The other 5 (case_246, 260, 490, 570, 639) fail for real model mistakes. Their creative recommendations come back only in the 3 rescued cases.
- Retries: at least 9 fewer (2 from C3, 7 from R1b).
- Dev evidence recall: about 7 more refs found (3 from A, 4 from B), before model variance.
- Holdout: not looked at while changing the code. It is scored once, after the code is frozen.

### 4. How it is proved

- New tests: an ad ref only for a recommendation's or a fact's ad; every decision-row delivery cited; "00:33.0–00:34.6" passes on ad_201 and "00:00–00:02.9" fails on ad_207; a path swapped when its owner is clear and still failing when it is not.
- A 28-case dev run first: decision exact must stay 28/28 and evidence recall must not drop.
- Then a full 500-case rerun under a new run ID, about $1.56. It must be a full rerun, because changes C and D change what the checker accepts while the model is still writing, so old saved cases are not valid proof.

### 5. What actually happened (D18)

**Tests:** 188 pass, 12 of them new in `code/tests/test_d18.py`. I also ran **mutation checks**: I switched each change off on purpose and checked that a test fails. Tolerance set to 0: 1 test fails. Path swap off: 3 fail. Ad refs off: 3 fail. Not-funded reasons off: 3 fail. So every change is guarded by a test.

**Dev, 28 cases (run `s12-d18-dev28`):**

| | Before D18 | After D18 |
|---|---|---|
| Decision exact | 28/28 | 28/28 |
| Metric fields | 212/212 | 212/212 |
| Comparisons | 6/6 | 6/6 |
| Evidence recall | 570/583 (97.8%) | **576/583 (98.8%)** |
| Fallbacks | 0 | 0 |

The replay predicted about 7 more refs; the run found 6.

**Full run, 500 cases (run `s12-d18-full-500`, the one that wrote `output.csv`):**

| | Before (`s12-haiku-full-500`) | After (`s12-d18-full-500`) |
|---|---|---|
| Verdicts | 415 PASS, 85 WARN, 0 FAIL | **419 PASS, 81 WARN, 0 FAIL** |
| Fallbacks | 8 | **7** |
| Retries | 77 | 74 |
| First drafts failing the timestamp check (C3) | 9 | 2 |
| First drafts citing an image path (R1b) | 15 | 3 |
| Evidence refs written | 5,366 | 5,776 (313 of them ad records) |
| Model calls | 2,112 | 2,103 (16 timeouts, all retried) |
| Cost | $1.5568 | **$1.5346** ($0.0031 per request) |

The validator says VALID, and all 15 hand checks hold. case_50 still leaves $51 and case_36 still gives ad_09 $125.

**The 7 fallbacks:** none came from C3 or R1b, so the two classes I fixed caused no fallback at all. The 7 are: video times written as plain numbers (R2a) 3 (case_71, case_246, case_435), wrong field type (S1) 1 (case_275), a comparison the code does not allow (K1) 1 (case_63), a recommendation about an element the ad lacks (C2) 1 (case_109), and a quote not in the ad's copy (C4) 1 (case_409).

**Holdout, 9 cases (run `s12-d18-holdout9`, scored once, after the code was frozen):** decision exact 9/9, metric fields 58/58, comparisons 3/3, evidence recall 163/169, **unchanged**. The 6 misses are 5 ad records and 1 delivery. Those ads have no recommendation and no wording fact in our rows, so the narrow ad-record rule did not reach them. That is the price of keeping the rule narrow, and I accept it.

**Model variance:** 9 allocations differ between the two full runs. All 9 come from different question facts the model recorded (7 required-wording, 2 minimum-outcome facts), not from D18, which does not touch the money.

**What I learned:**
- My guess was half right. The creative-recommendation trigger worked, but the required-wording trigger did not fire on dev.
- I predicted about 5 fallbacks and got 7. Only case_246 was a fallback in both runs: the model writes different drafts each run, so which cases fall back changes. The fair claim is "the two classes I fixed caused 0 fallbacks", not an exact count.
- The R2a class I chose not to fix is now the biggest fallback class (3 of 7). I would fix it next. But each full rerun also moves about 9 allocations through model variance, and holdout has been used once, so I stopped here and dropped rounds 2 to 4.

### 6. Words to know

- **mutation check**: break the new code on purpose and make sure a test catches it. If no test fails, the test does not really guard the change.
- **replay**: running saved model drafts through the new checker again, with no new model calls, to see what would change for free.
- **tolerance**: how far off a value may be and still count as right (here 50 ms).
- **normalize**: clean up the draft before checking it, here by swapping a path for an ad ID.
- **padding**: citing records only to look thorough, when the answer does not use them.

### What I can say in one line

"Each change is a general rule that I could test by replaying saved drafts first. I said no to anything shaped around the samples, and I accepted extra citations only when the row prints a number that comes from that record."

And the result in one line: "The two checker fixes removed their fallback classes completely, dev evidence recall went from 570 to 576 of 583, holdout stayed at 9 out of 9, and the run cost $1.53 for 500 requests."

## D19 indivisible blocks

*Drafted by Claude for me to study (session S12, 2026-12-13, 11:10 Dhaka). The wording is not mine. The yes and no on each part are mine. At the time of writing the full run `s12-d19-full-500` is still running (129 of 500 cases saved), so the before/after table below has 3 of the 10 cases filled. D19 is not yet written in DECISIONS.md.*

### 1. What was wrong

10 scored questions say: "Book at most one complete block at its signed amount. No partial blocks." The ad limits for those ads say the same thing in the data: "Signed indivisible booking for the next flight: $150 total, one market and ad. This is the full block price."

Our code read every ad limit as a **cap** ("spend up to $150"), so it filled the budget with a full block of one ad plus part of another ad's block.

**Example, case_54** (budget $160, goal: the most retained orders):
- ad_41's block is $150 (ad-limit_713) and projects 11 orders. ad_42's block is $71 (ad-limit_715) and projects 7.
- Old answer: ad_42 $71 + ad_41 $89. Two blocks, and one of them partial: this breaks both rules.
- Right answer: ad_41 for exactly $150, and $10 left unallocated.
- The old rationale even said "Fund one signed block: ad_41 at $150", which did not match the money.

### 2. How I found it, and why my checks missed it

- **Dev could not see it.** No sample case has this wording, so the 28 dev cases always scored 28/28.
- **My evaluator could not see it either.** It read the limit as a cap, the same way as the planner, so it gave all 10 cases a PASS. When the checker shares the planner's assumption, it cannot catch the planner's mistake.
- **What found it:** the Q1 requirements audit. It read the problem statement and the scored questions against `output.csv`, not against the samples.

### 3. The rule I decided (D19)

1. **All or nothing.** An ad limit in force whose reason says "indivisible" is booked for exactly its amount or $0, never part of it. This comes from the data (the limit record), the same way D4 reads limits.
2. **At most one block.** When the question says "at most one complete block", only one such block is booked: the one with the highest **projected count**. That count uses the question's own formula: block price ÷ historical spend on that ad × outcomes from that delivery, rounded down. Ties go to the D3 order. The block must still pass the secondary check.
3. Money that does not fit a whole block stays unallocated, and the rationale must name the block that was booked (a test checks this).

Where it lives: `allocate.indivisible()`, `allocate.one_block_question()` and the block choice in `allocate.allocate()`. The evaluator got a hard D4 check ("part of an indivisible block" is a FAIL) and a hand check for case_54.

**Also in the same rerun (Q1 item #4):** when a case falls back to code, its rationale now names the client's goal, the secondary limit and, when money is left, what would change the plan. Before, 5 of the 7 fallback rationales named neither the goal nor the limit.

### 4. What I said no to, and why

- **Rerun only the 10 cases.** It would mix two code versions and two ledgers in one `output.csv`, and the usage report must describe one run. A full rerun costs about $1.55.
- **Language check (#6, 6 cases).** The decisions were already consistent. It goes into the README as a known limit.
- **Always propose a test (#7).** D13 stays: a proposed test only when the question asks for one.
- **Evaluator re-checks of creative claims (#5).** Only if time is left after the rerun. It costs nothing, but it changes no row.

### 5. Checks so far

- Tests: `code/tests/test_d19.py`, 10 tests. Among them: case_54 books ad_41 $150 whole; every one-block case books exactly one whole block with the top projection; the count rounds down; an indivisible block is whole or nothing; no case without blocks changes; the evaluator fails a partial block.
- Dev, 28 cases (run `s12-d19-dev28`): decision exact 28/28, metrics 212/212, comparisons 6/6, evidence recall 575/583. That is 1 ref fewer than D18's 576. D19 changes no dev allocation (no dev case has a block), so that is model variance in the cited refs, not D19. 102 calls, $0.1185.

**The 10 block cases, before and after** (full run still going):

| Case | Before (D18) | After (D19) |
|---|---|---|
| case_54 | ad_42 $71 + ad_41 $89, $0 left | ad_41 $150, $10 left |
| case_63 | ad_29 $62 + ad_28 $83, $0 left | ad_28 $131, $14 left |
| case_197 | ad_75 $69 + ad_76 $86, $0 left | ad_76 $142, $13 left |
| case_247, 307, 308, 440, 477, 520, 586 | two ads each, $0 left | to fill in after the run |

### 6. The hard question I should expect

**"`one_block_question()` is a keyword match. You refused a keyword rule for case_09 and case_17. Why is this one fine?"**

My answer: the two are different. The case_09/17 rule would have guessed what the *samples* happen to cite, so it was shaped around the answer key. Here the client writes the rule word for word in the question ("Book at most one complete block … No partial blocks"), and the data says the same thing ("indivisible"). The all-or-nothing part reads only the data. The keyword part only reads a sentence the client actually wrote, in all 10 cases. The other way would be to have the model record it as a fact, which adds run-to-run variance for no gain.

### 7. Words to know

- **indivisible block**: a booking sold only whole, at one fixed price, for one ad in one market.
- **projected count**: how many outcomes a block should buy, using the question's formula, rounded down.
- **cap vs. block**: a cap means "up to this amount"; a block means "exactly this amount or nothing".
- **shared blind spot**: when the checker makes the same assumption as the code it checks, so both are wrong together.

### What I can say in one line

"My dev score was perfect, but no sample had indivisible blocks, and my evaluator read the limits the same way my planner did, so a requirements audit against the scored questions found 10 wrong allocations. I fixed them with a rule that reads the limit record and the client's own sentence, and reran all 500."

## Known limits

*Drafted by Claude for me to study (session S12, 2026-12-13, 11:58 Dhaka). The wording is not mine. The choice to freeze `output.csv` and list these instead of fixing them is mine (D20). At the time of writing, case_101 and the count of cases with image rules are still being added to the README.*

### 1. What a known limit is, and why I list them

A **known limit** is a problem I found, checked and decided not to fix before submitting. I write each one in `code/README.md` with its case IDs, so a reviewer sees that I know about it.

**Why I froze `output.csv` instead of fixing them:**
- `output.csv` must come from **one run** (`s12-d19-full-500`), and `usage_report.md` must describe that run. Fixing a row means a new full run, not a hand edit; the rules forbid hand edits.
- Every full run changes about **9 allocations by chance** (model variance). Most limits below touch 1 to 3 cases, so a rerun could break as many cases as it fixes.
- The freeze was at 15:00, and packaging still had to be done.

### 2. How I found them: three checks after the final run

1. **Requirements audit:** every requirement in the problem statement, output contract and SUBMISSION.md, checked against the 500 rows.
2. **Hand check of 6 scored cases:** each rationale and creative recommendation checked against the records, the media and the video frames.
3. **The 9 allocations that change between runs:** for each, which run is right. 8 of 9 are right in the frozen output.

Dev and holdout (37 sample cases) could not find any of these. They all sit in kinds of question the samples do not contain.

### 3. The list

**Wrong money (2 allocations of 500):**
- **case_638:** the question offers a signed crop that removes the wrong store address, but the model judged the uncropped image, so nothing was funded ($150 left). It is the only crop case with this error (case_52 and case_457 use the crop; case_639 correctly funds nothing, because its crop is not approved).
- **case_101:** funds ad_101 in scope_1113 for $135, but the limit in force (ad-limit_653) says "Two served drinks or any matcha hero are outside the placement", and ad_101's image shows both. The D18 run got this case right, so this is model variance, not a code bug.
- **The pattern:** both come from rules about **what an image shows**. Code decides the money, but only the model can look at an image, so that is where my remaining errors and my run-to-run variance live.

**Missing fields (no money wrong):**
- case_433, case_459: test prices quoted in an ad-limit record, not in the question, do not reach the proposed test's cost fields.
- case_126, case_379, case_435: code fallback rows have no played window, although the question asks which portion played.
- All 8 language-comparison cases (case_388, case_455, case_638 to case_643): the row names the copy language but not the audience's language setting.

**Wrong or weak text:**
- case_236: a code-written reason ("copy lacks the wording") that does not fit an ad with no video.
- case_219: the finding does not explain the reported lift (it comes from a refill delivery in an ineligible scope).
- case_91: one outdated sentence ("results still settling", but they had settled).

**Limits of my own evaluator:** R3 does not check headlines or text inside images, and R5 checks that each arm's numbers appear in the finding, not which arm a sentence gives them to.

### 4. The evaluator checks I added at the end (D20)

Five soft checks (R3 to R7), WARN only, using the evaluator's own SQL, with no model calls and no change to `output.csv`:
- R3 quoted copy;
- R4 timestamps;
- R5 comparison findings;
- R6 priced tests;
- R7 played windows.

Result: 417 PASS, 83 WARN, 0 FAIL (was 420 / 80 / 0). The new WARN cases are case_326, case_433 and case_459.

**A lesson worth saying:** the first version of these checks flagged about 40 cases that were the *checks'* mistakes, not the agent's (for example text inside images, or a phrase read as a date). I narrowed each rule and put every narrowing in a test. A new check needs testing for false alarms, not only for catching errors.

### 5. Hard questions to expect

**"Why not just correct case_638 and case_101 in the CSV?"**
The rules forbid editing `output.csv` by hand, and the file must be the real output of the solution. Fixing them properly means changing the code and rerunning all 500.

**"Why not rerun, then? It costs $1.55."**
Money was not the reason. A rerun changes about 9 allocations by chance. I would fix 2 known cases and probably break about as many unknown ones, and I would have no way to check them all before the freeze.

**"How sure are you about the other 485 cases?"**
I checked 15 scored cases by hand (6 plus the 9 that changed between runs) and found 2 wrong allocations, both in image rules. That is too few to give an error rate. What I can say: every number, limit and budget rule is checked by code and by the evaluator on all 500 rows (0 FAIL), and the weak spot is image judgement.

**"What would you do with one more day?"**
1. Run the model twice on the image-rule cases and flag the cases where the two runs disagree, for a human to look at.
2. Make image rules a recorded fact that cites the frame or image it judged, so the verifier can check the citation.
3. Accept test prices quoted from an ad-limit record (case_433, case_459).
4. Have code write the scope's language setting into language comparisons, and the played window into fallback rows.

### 6. Words to know

- **known limit**: a found and checked problem, left on purpose and written down.
- **freeze**: from this point no code change may touch `output.csv`.
- **model variance**: the same code and input giving different answers on different runs, because the model's reading changes.
- **false alarm**: a check that flags a correct answer.

### What I can say in one line

"After the final run I checked it three more ways and found 2 wrong allocations out of 500, both from image rules that only the model can judge. Fixing them would have needed a full rerun that changes about 9 other allocations by chance, so I froze the output and documented every limit with its case IDs."
