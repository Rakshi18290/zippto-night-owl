# CFO Memo — Zippto Night Owl Verdict (Weeks 9–16)

**To:** CFO & VP of Growth · **From:** Senior Data Analyst · **Date:** December 26, 2026  
**Subject:** End blanket free delivery immediately; scale Bengaluru, fix Mumbai, consolidate/exit Gurugram & Hyderabad

---

## Decision

**Do NOT shut down Night Owl wholesale — shut down blanket free delivery today.**  
Night Owl currently burns **₹6.32L over 8 weeks** (−₹21.52/order vs. +₹97.17 Day), erasing 4.5% of Day CM. Yet **night delivery itself is fundamentally viable**: variable CM before fixed store cost is **+₹48.71/order** today and **+₹61.99/order** at the ₹25 delivery fee. Ending free delivery plus right-sizing Gurugram and Hyderabad from 4 → 2 hubs turns Night Owl from **−₹6.32L to +₹1.47L–₹2.78L** (a **+₹7.79L to +₹9.09L swing**).

| City | Orders | Orders / SN | Current CM / Ord | Current CM | Conservative *(₹25 fee, 4 stores)* | Steady-State W16 *(0% lift loss, 4 stores)* | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **Bengaluru** | 10,070 | 45.0 | −₹1.77 | −₹17.8K | **+₹75.4K** | **+₹115.7K** | **SCALE** *(profitable at ₹25 fee)* |
| **Mumbai** | 8,973 | 40.1 | −₹9.41 | −₹84.4K | **−₹6.1K** | **+₹38.2K** | **FIX** *(monitor at ₹25; 3 hubs or ₹30 fee backup)* |
| **Gurugram** | 5,239 | 23.4 | −₹50.65 | −₹265.4K | −₹226.5K | −₹194.0K | **KILL / 2-HUB PILOT** *(83.8% of losses w/ HYD)* |
| **Hyderabad** | 5,061 | 22.6 | −₹52.14 | −₹263.9K | −₹210.9K | −₹197.5K | **KILL / 2-HUB PILOT** *(most negative CM/ord)* |
| **Total** | **29,343** | **32.7** | **−₹21.52** | **−₹631.5K** | **−₹368.0K** | **−₹237.7K** | **4→2 hubs in GUR+HYD: +₹1.47L to +₹2.78L** |

---

## Three Pieces of Evidence

1. **The unit-economics problem is the ₹25 fee waiver + store density — not rider cost.**
   At ₹25 delivery fee (`control`), Night orders generate **₹126.99** net revenue − **₹58.00** rider − **₹7.00** packaging = **+₹61.99 variable CM/order**, lowering store breakeven from **47.2 → 37.1 orders/store-night**. **Bengaluru (45.0)** and **Mumbai (40.1)** already clear that bar! Only **Gurugram (23.4)** and **Hyderabad (22.6)** sit well below breakeven, generating **83.8%** of total Night Owl losses (**−₹5.29L**).
2. **Free delivery's +14.85% lift is a textbook novelty effect that collapses to ZERO by Week 16.**
   Randomization is clean (`SRM p = 0.34`, city balance `p = 0.49`, pre-launch order balance `p = 0.83`). Overall lift is **+14.85%** (`0.7467` vs. `0.6501` orders/user, 95% CI `[+0.067, +0.126]`, *p* = 1.66 × 10⁻¹⁰), driven by frequency — **conversion barely budged** (`+0.35pp`, *p* = 0.38) and **AOV was flat** (`+₹0.99`, *p* = 0.71). Critically, weekly lift plunged **−4.26 pp/week** (*R²* = 0.81, *p* = 0.0022): **+36.6% (W9) → +27.2% (W10) → +12.0% (W11) → +7.5% (W15, n.s.) → −0.03% (W16, *p* = 0.994)**. Meanwhile it cost **−₹12.48 var CM/user** (95% CI `[−₹14.16, −₹10.80]`, **−₹2.63L total**).
3. **No habit-compounding or day-time halo — and nights are leaking refunds.**
   Total night orders drifted **−10.3%** from W9 (3,946) to W16 (3,538); our 4-week forecast (MAPE 4.61%) projects **−₹3.76L** more loss across W17–20 under status quo. Difference-in-Differences shows **no day-order halo** (−0.053 orders/user, *p* = 0.089); causal A/B day effect is also null (`+0.95%`, *p* = 0.28). Night on-time is **80.31%** (15m SLA vs. Day 66.58% on 10m), **but refunds are 1.5× higher** (2.72% vs. 1.81% GMV — ₹1.27L leakage).

---

## Key Risks & What Could Be Wrong

- **Hub consolidation catchment & SLA risk:** Cutting Gurugram & Hyderabad from 4 → 2 stores assumes ~100% order retention; longer rider distances could shed 10–25% of demand and push on-time % below 80%. Run a gated **30-day pilot** before permanent closure.
- **Could the A/B result be wrong?** User-level randomization eliminates most bias, but (a) **household/referral spillover** could attenuate control slightly; (b) **partial refund accounting** (deducting 22% GM forfeited on refunds shifts Night CM to −₹24.36/ord; 100% write-off → −₹34.44/ord — direction unchanged); (c) **8-week window** cannot rule out long-term holiday/exam seasonality, though steady decline in `free_delivery` vs. flat `control` strongly refutes habit formation.
- **Data-quality note:** Cleaned 102,224 UTC rows → IST (15,602 delivered orders flipped night/day!), 3,702 duplicate `order_id`s (only 1,133 exact), 900 test orders, 13 city variants, and linked 10,005 refunds (+6h lag) to base orders (4,303 flipped night/day).
