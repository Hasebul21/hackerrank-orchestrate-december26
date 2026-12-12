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
