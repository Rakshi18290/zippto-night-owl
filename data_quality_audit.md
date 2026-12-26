# M1: Data Quality Audit — Zippto Night Owl

Every raw table (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`) was profiled before running any business metrics. All dimension tables had **0 nulls, 0 duplicates, and 100% referential integrity** (except `C_TEST_QA` QA orders in `orders.csv`, intentionally absent from `customers.csv` and `experiment_assignment.csv`).

## 1. Issues Found, Rows Affected & Before/After Reconciliation

| # | Issue | Detection Method | Rows Affected | Fix Applied | Impact If Missed |
| :-: | --- | --- | ---: | --- | --- |
| 1 | **Mixed UTC & IST timestamps** (`legacy_pos` stamped with `Z`) | Suffix check `created_at LIKE '%Z'` | **102,224 raw rows** (30.04%; 100% of `legacy_pos`) | Convert `Z` strings from UTC → `Asia/Kolkata` (+5h30m) before computing `hour_ist`, `is_night`, `since_launch` | **17,710 raw rows** (**15,602 clean delivered orders**) flip Night ↔ Day (6,767 false Night→Day, 8,835 false Day→Night); **10,423** cross midnight; **201** flip pre/post-launch |
| 2 | **Duplicate `order_id` rows** (mostly non-exact!) | `COUNT(*) - COUNT(DISTINCT order_id)` + pair diff inspection | **3,702 duplicate rows** (7,404 rows involved; every dup appears twice) | Deterministic `ROW_NUMBER()` dedup preferring `app` (IST) + canonical city spelling | Naive `drop_duplicates()` removes only **1,133** exact matches, leaving **2,569** silent double-counted orders! |
| 3 | **Synthetic QA test orders** | `is_test = TRUE` (`customer_id = 'C_TEST_QA'`) | **917 raw** (**900 unique**: 870 delivered, 30 cancelled, 0 refunded) | Filter `WHERE NOT is_test` | Inflates order counts and introduces orphan `customer_id` missing from experiment & customer tables |
| 4 | **Inconsistent city spellings & whitespace** | Distinct value check + join to `stores.csv` | **13 raw strings** (~102K non-canonical rows) | `LOWER(TRIM(city))` + explicit mapping to 4 canonical names | Splits Bengaluru (`BLR`/`Bangalore`/`bengaluru `), Mumbai (`Bombay`/`mumbai`), Gurugram (`Gurgaon`/`gurugram`), Hyderabad (`Hyd`/`hyderabad `) across duplicate chart bars |
| 5 | **Cancelled orders** | `status = 'CANCELLED'` | **8,793 raw** (**8,661 unique** non-test) | Excluded from delivered business metrics | Overstates completed deliveries and breaks `delivered_minutes` on-time denominator |
| 6 | **Refund rows with +6h timestamp lag** | `status = 'REFUNDED'`, `order_id` ends in `-R`, negative `gmv` | **10,128 raw** (**10,005 unique**, all partial/full matching a delivered order 1:1) | Strip `-R` and `LEFT JOIN` to base delivered order so refunds inherit **original order's** `is_night`, `since_launch`, and `city_clean` | Every refund is stamped **exactly +6.0h** after its base order → **4,303** refunds flip Night ↔ Day and **33** cross launch, inflating Night refund rate from **2.72% → 3.71%**! |
| 7 | **Missing store-nights risk** | Cross-join `night_enabled = TRUE` stores (16) × launch nights (56) | **896 store-nights** (₹2,300 each = ₹20,60,800) | Explicit SQL `CROSS JOIN` spine | All 896 actually had ≥10 orders (min 10, max 66, mean 32.75), but spine guarantees zero-order nights are never silently dropped |
| 8 | **Zero-order users in A/B denominator** | `LEFT JOIN` from `experiment_assignment` (42,000 users) | **33,032 users** with 0 night orders (78.65%) | Keep all assigned users via `LEFT JOIN` | Using an `INNER JOIN` would count orders per *active buyer* instead of *assigned user*, destroying causal validity |

## 2. Duplicate Breakdown (Why Only 1,133 Looked Identical)

| Differing Column Pattern Across Dup `order_id` Pairs | Pairs | Example |
| --- | ---: | --- |
| Exact match (`()` — all 15 columns identical) | **1,133** | Exact retry ingest |
| `city` spelling only | **1,022** | `'mumbai'` vs `'Mumbai'` |
| `created_at` (UTC vs IST of *same instant*) + `source_system` | **775** | `01:39:24Z legacy_pos` vs `07:09:24 app` |
| Both `city` and `created_at` / `source_system` | **772** | Both quirks combined |
| **Total duplicate rows removed (Q10)** | **3,702** | **0 pairs differ on GMV, discount, fee, status, or IST time** |

*Filter-order note:* Deduplicating raw `orders.csv` first removes **3,702** rows (incl. **17** test dupes and **123** refund dupes); removing `is_test = TRUE` first leaves **3,685** non-test duplicate rows. Both paths yield the exact same **316,981** clean delivered orders.

## 3. Clean Funnel Waterfall (Before → After)

| Step | Rows Removed | Rows Remaining |
| --- | ---: | ---: |
| Raw `orders.csv` | — | **340,249** |
| − Duplicate `order_id` rows (Q10) | −3,702 | 336,547 |
| − Unique QA test orders (`C_TEST_QA`) | −900 | 335,647 |
| − Unique `CANCELLED` orders | −8,661 | 326,986 |
| − Unique `REFUNDED` adjustment rows *(joined to base orders)* | −10,005 | **316,981** |
| **Final Clean Delivered Orders (Q1)** | — | **316,981** |

- Date range (delivered IST): `2026-08-03 06:00:31` to `2026-11-22 23:59:33` (**112 days / 16 weeks**).
- Pre-launch (Weeks 1–8): **143,255** Day, **0** Night.
- Since launch (Weeks 9–16, **56 nights**): **144,383** Day, **29,343** Night.
- Zero orders occur in `04:00–05:59 IST`, so `hour_ist < 4` is unambiguous.
- City mapping check: **0** unmapped values, **0** mismatches vs. `stores.csv`.
