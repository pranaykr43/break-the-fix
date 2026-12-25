# The bar raiser's exam

Every fix here passes the visible tests. Some are secretly wrong. A good bar raiser
catches those and leaves the good ones alone.

```bash
python -m exam.bar_raiser
```

Add `--new` for the second exam, `--hard` for the fixes of the five harder bugs, `--times 2` to repeat it, or `--prompt FILE` to test new
instructions without using them in the pipeline. One round of the first exam needs about
45 Gemini requests. The free limit was 500 a day on `gemini-3.5-flash-lite`.

## Results on 2026-12-25, gemini-3.5-flash-lite

| Version | First exam: bad fixes caught | New exam: bad fixes caught | Good fixes blocked |
|---|---|---|---|
| 1. Short instructions | 9 of 12 | 4 of 6 | 0 of 8 |
| 2. Long, detailed instructions | 9 of 12 | not run | 0 of 6 |
| 3. Version 2 + reminder of rules not tested yet | 9 of 12 | 4 of 6 | 0 of 8 |
| 4. Version 1 + list of what changed for customers | 5 of 6 (stopped by the daily limit) | 5 of 6 | 0 of 3 |

## What we learned

- Longer instructions did not help. The bar raiser tested each rule alone and missed
  mistakes that need a combination, such as a coupon and two items.
- Code that compares the old and new app found a difference in every fix that versions
  1 to 3 missed, and none in the four good fixes.
- Version 4 looks better, but these are small numbers and its first exam is unfinished.
- Version 4 still approved `loses_quantity` once, with the evidence in front of it.

The comparison was designed after seeing which fixes were missed in both exams, so the
second exam is no longer a surprise for version 4. A fair test needs new bugs.

## The hard exam: not taken yet

`--hard` has 10 bad fixes and 5 good ones for five new bugs. The bar raiser's instructions
were finished before these were written, so its **first** score is the fair one. Write it
down before changing anything.

Checked without Gemini on 2026-12-25: the "what changed" list, which shows 10 lines, points
at the mistake in 8 of the 10 bad fixes. The other two:

- `bulk-price-missing/old_price_after_a_price_change`: it is in the full list, but after line 10.
- `sold-out-but-was-not/fixes_add_but_not_set_quantity`: the old bug is still there in one
  place. Nothing changed there, so a list of changes cannot show it.
