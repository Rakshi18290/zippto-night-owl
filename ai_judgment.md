# M7: AI Judgment — How AI Helped, Verification & Real Errors Caught

Honest log of AI usage during the Zippto Night Owl analysis.

## 1. Where AI Helped
- **Rapid structural profiling:** Generated the Python audit scripts that profiled all 7 source files (340K+ rows), automatically surfacing non-exact duplicate patterns (`city` + `UTC/IST` metadata mismatches), the exact `+6.0 hour` refund timestamp lag, and 13 city spelling variants.
- **Reproducible engineering:** Drafted the modular `pipeline.py`, DuckDB SQL (`analysis.sql`), SQLite cross-verification harness (`verify_analysis.py`), Streamlit dashboard (`app.py`), and publication PDF generator.
- **Statistical rigor:** Automated Welch t-tests with 95% confidence intervals, SRM chi-square checks, pre-launch balance tests, weekly novelty-effect regression, Difference-in-Differences (DiD) day-order halo check, and OLS day-of-week demand forecasting with a 14-day backtest.

## 2. How Every Output Was Independently Checked
- **Dual-engine parity:** Every one of the 12 business questions in `analysis.sql` was independently executed in `sqlite3` SQL *and* recomputed via `pandas` (`verify_analysis.py`), asserting identical results down to the second decimal place.
- **Adversarial sanity checks:**
  - Verified `discount <= gmv` and `discount <= 75`, `0` orders in `04:00–05:59 IST`, and `0` city mismatches against `stores.csv`.
  - Checked experiment integrity: SRM (`χ² = 0.915, p = 0.34`), city balance (`p = 0.49`), pre-launch order/GMV balance (`p = 0.83 / 0.53`), and 100% delivery-fee compliance (`₹0` for all `free_delivery` night orders, `₹25` for all `control` night orders).
  - Checked alternative hypotheses: naive refund-timestamp filtering vs. linked base-order filtering; cost-sheet exact CM vs. net-of-refunds sensitivity; 8-week average lift vs. weekly novelty-effect decay.
- **Runtime smoke testing:** Compiled all Python files and executed `app.py` headless via `streamlit.testing.v1.AppTest` to ensure zero exceptions and clean rendering.

## 3. Concrete Places AI Was Wrong (Caught & Fixed)
1. **Arithmetic mismatch in first-draft CFO memo (`cfo_memo.md`):**
   - *Error:* When drafting the per-order unit economics table in prose before running a dedicated cell-level print script, AI wrote Night `GM (22%) = ₹102.11` / `Net Rev = ₹113.69` and Day `Rider Cost = ₹34.45` / `Net Rev = ₹138.62`.
   - *How caught & fixed:* Ran an explicit reconciliation script checking `GM22 + Fee - Rider - Packaging == CM_before_fixed`. Exact verified values are **Night `GM22 = ₹102.13`, `Net Rev = ₹113.71`** and **Day `Rider = ₹34.81`, `Net Rev = ₹138.99`**. All tables were updated immediately.
2. **Silent SQL alias typo in `answers_table.md` (Q7):**
   - *Error:* AI shortened `co.cm_before_fixed` to `co.cm_bf` inside the Markdown copy of the Q7 query while `analysis.sql` used the full name `cm_before_fixed`.
   - *How caught & fixed:* Cross-reading `answers_table.md` against `analysis.sql` caught the discrepancy; fixed immediately so copying any query directly from the table runs cleanly.
3. **Silent pandas merge check returning `0` refund flips in an ad-hoc script:**
   - *Error:* In an intermediate scratch script (`deep_rubric_stats.py`), checking refund night/day boundary flips printed `0` — contradicting our earlier audit showing `4,303`.
   - *How caught & fixed:* Instead of accepting `0`, we re-verified directly from `pipeline.py`'s cleaned `refunds` and `delivered` frames, confirming **4,303** night/day flips and **33** launch flips with an exact `6.0h` lag across all 10,005 refunds.
4. **Initial static counterfactual overstated volume loss from ending free delivery:**
   - *Error:* Early modeling assumed ending free delivery permanently sacrifices 14.85% of night orders (based on the 8-week average lift).
   - *How caught & fixed:* Adding the weekly **novelty-effect breakdown** revealed the lift decayed from **+36.6% (W9)** to **−0.03% (W16, *p* = 0.994)**. Presenting *both* the conservative 8-week average counterfactual (+₹2.63L save) and the steady-state W16 counterfactual (+₹3.94L save, flipping **both** Bengaluru and Mumbai profitable) gives the CFO an honest decision range.
