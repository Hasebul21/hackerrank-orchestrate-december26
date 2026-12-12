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
