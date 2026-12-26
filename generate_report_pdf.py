"""Generate a crisp, publication-grade 6-page PDF report: zippto_night_owl_report.pdf."""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import FancyBboxPatch
from scipy import stats

from pipeline import HOUR_BAND_ORDER, clean_dataset

# Style defaults
NAVY = "#0f172a"
SLATE = "#334155"
MUTED = "#64748b"
BORDER = "#cbd5e1"
BLUE = "#2563eb"
GREEN = "#059669"
RED = "#dc2626"
AMBER = "#d97706"
BG_LIGHT = "#f8fafc"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": BORDER,
    "axes.linewidth": 0.8,
})


def new_page(title: str, subtitle: str, page_num: int, total_pages: int = 6):
    fig = plt.figure(figsize=(11, 8.5), facecolor="white")
    # Header bar
    ax_hdr = fig.add_axes([0.04, 0.905, 0.92, 0.068])
    ax_hdr.axis("off")
    ax_hdr.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0.02,rounding_size=0.02",
                                    facecolor=NAVY, edgecolor="none", transform=ax_hdr.transAxes))
    ax_hdr.text(0.02, 0.62, title, color="white", fontsize=14, fontweight="bold", va="center")
    ax_hdr.text(0.02, 0.24, subtitle, color="#cbd5e1", fontsize=8.5, va="center")
    ax_hdr.text(0.98, 0.5, f"Page {page_num}/{total_pages}", color="#94a3b8", fontsize=8.5, va="center", ha="right")
    # Footer
    fig.text(0.04, 0.018, "Zippto Night Owl Case Study  |  Cleaned Data: 316,981 Delivered Orders (16 Weeks, IST)  |  Dec 26, 2026",
             fontsize=7.2, color=MUTED)
    return fig


def draw_table(ax, col_labels, rows, col_widths=None, font_size=7.6, header_color=NAVY, row_heights=None, alignments=None):
    ax.axis("off")
    tbl = ax.table(
        cellText=rows,
        colLabels=col_labels,
        colWidths=col_widths,
        loc="center",
        cellLoc="left",
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(font_size)
    n_rows = len(rows) + 1
    n_cols = len(col_labels)
    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor(BORDER)
        cell.set_linewidth(0.5)
        if r == 0:
            cell.set_facecolor(header_color)
            cell.set_text_props(color="white", fontweight="bold")
        else:
            cell.set_facecolor(BG_LIGHT if r % 2 == 0 else "white")
            cell.set_text_props(color=NAVY)
        if row_heights is not None:
            cell.set_height(row_heights[r] if r < len(row_heights) else 0.09)
        else:
            cell.set_height(0.92 / max(n_rows, 1))
        if alignments and c < len(alignments):
            cell.set_text_props(ha=alignments[c])
        cell.PAD = 0.03
    return tbl


def main():
    data = clean_dataset()
    delivered = data["delivered"]
    store_nights = data["store_nights"]
    customers = data["customers"]
    exp = data["experiment"]
    audit = data["audit"]

    sl = delivered[delivered["since_launch"] == 1].copy()
    sl_n = sl[sl["is_night"] == 1].copy()
    sl_d = sl[sl["is_night"] == 0].copy()

    # Precompute stats for charts & tables
    # 1) Hour band table
    hb = sl.groupby("hour_band").agg(
        orders=("order_id", "count"),
        aov=("gmv", "mean"),
        discount=("discount", "mean"),
        fee=("delivery_fee", "mean"),
        net_rev=("net_revenue", "mean"),
        rider=("rider_cost_per_order", "mean"),
        pkg=("packaging_cost", "mean"),
        cm_bf_tot=("cm_before_fixed", "sum"),
        on_time_pct=("on_time", lambda s: s.mean() * 100),
        refund_gmv=("refund_gmv", "sum"),
        gmv=("gmv", "sum"),
    ).reindex(HOUR_BAND_ORDER)
    hb["gm22"] = hb["net_rev"] - hb["fee"]
    hb["fixed_tot"] = 0.0
    hb.loc["00:00–04:00 (Night)", "fixed_tot"] = audit["total_fixed_night_cost"]
    hb["fixed_ord"] = hb["fixed_tot"] / hb["orders"]
    hb["cm_ord"] = (hb["cm_bf_tot"] - hb["fixed_tot"]) / hb["orders"]
    hb["refund_pct"] = hb["refund_gmv"] / hb["gmv"] * 100

    # 2) City x Hour band CM matrix
    chb = sl.groupby(["city_clean", "hour_band"]).agg(
        orders=("order_id", "count"), cm_bf=("cm_before_fixed", "sum")
    ).reset_index()
    chb["fixed"] = np.where(chb["hour_band"] == "00:00–04:00 (Night)", 224 * 2300.0, 0.0)
    chb["cm_ord"] = (chb["cm_bf"] - chb["fixed"]) / chb["orders"]
    piv = chb.pivot(index="city_clean", columns="hour_band", values="cm_ord")[HOUR_BAND_ORDER]

    # 3) Weekly novelty effect
    wk_rows = []
    for w in range(9, 17):
        wn = sl_n[sl_n["week_num"] == w]
        uf = wn[wn.experiment_group == "free_delivery"].groupby("customer_id")["order_id"].count()
        uc = wn[wn.experiment_group == "control"].groupby("customer_id")["order_id"].count()
        fv = exp.loc[exp.experiment_group == "free_delivery", "customer_id"].map(uf).fillna(0.0).values
        cv = exp.loc[exp.experiment_group == "control", "customer_id"].map(uc).fillna(0.0).values
        diff = fv.mean() - cv.mean()
        se = np.sqrt(fv.var(ddof=1) / len(fv) + cv.var(ddof=1) / len(cv))
        wk_rows.append({
            "week": w,
            "lift_pct": (fv.mean() / cv.mean() - 1) * 100,
            "lo_pct": ((diff - 1.96 * se) / cv.mean()) * 100,
            "hi_pct": ((diff + 1.96 * se) / cv.mean()) * 100,
            "fd_orders": int(fv.sum()),
            "ct_orders": int(cv.sum()),
        })
    wk_df = pd.DataFrame(wk_rows)

    # 4) Forecast OLS (daily DOW + trend)
    daily = sl_n.groupby("order_date_ist", as_index=False)["order_id"].count().rename(columns={"order_id": "orders"})
    daily["date"] = pd.to_datetime(daily["order_date_ist"])
    daily = daily.sort_values("date").reset_index(drop=True)
    daily["t"] = np.arange(len(daily))
    daily["dow"] = daily["date"].dt.dayofweek
    X_dum = pd.get_dummies(daily["dow"], drop_first=True, dtype=float).reindex(columns=[1, 2, 3, 4, 5, 6], fill_value=0.0)
    X = np.column_stack([np.ones(len(daily)), daily["t"].values, X_dum.values])
    y = daily["orders"].values.astype(float)
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    sigma = np.sqrt(np.sum(resid ** 2) / (len(y) - X.shape[1]))
    cov = sigma ** 2 * np.linalg.inv(X.T @ X)

    fut_dates = pd.date_range("2026-11-23", "2026-12-20", freq="D")
    fut = pd.DataFrame({"date": fut_dates, "t": np.arange(len(daily), len(daily) + len(fut_dates))})
    fut["dow"] = fut["date"].dt.dayofweek
    Xd_f = pd.get_dummies(fut["dow"], drop_first=True, dtype=float).reindex(columns=[1, 2, 3, 4, 5, 6], fill_value=0.0)
    Xf = np.column_stack([np.ones(len(fut)), fut["t"].values, Xd_f.values])
    fut["pred"] = Xf @ beta
    fut["se"] = np.sqrt(sigma ** 2 + np.einsum("ij,jk,ik->i", Xf, cov, Xf))
    fut["lo95"] = fut["pred"] - 1.96 * fut["se"]
    fut["hi95"] = fut["pred"] + 1.96 * fut["se"]

    out_pdf = "zippto_night_owl_report.pdf"
    with PdfPages(out_pdf) as pdf:
        # =====================================================================
        # PAGE 1: CFO MEMO (M6)
        # =====================================================================
        fig = new_page(
            "Zippto Night Owl — CFO Memo & Executive Verdict",
            "Settling the CFO vs. Growth debate  |  Weeks 9–16 post-launch (Sep 28 – Nov 22, 2026 IST)",
            1,
        )
        # Verdict banner
        ax_v = fig.add_axes([0.04, 0.775, 0.92, 0.105])
        ax_v.axis("off")
        ax_v.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0.015,rounding_size=0.02",
                                      facecolor="#eff6ff", edgecolor=BLUE, linewidth=1.2, transform=ax_v.transAxes))
        ax_v.text(0.018, 0.74, "DECISION: END BLANKET FREE DELIVERY IMMEDIATELY — DO NOT KILL NIGHT OWL WHOLESALE",
                  color=NAVY, fontsize=10.2, fontweight="bold", va="center")
        ax_v.text(0.018, 0.34,
                  "Night Owl burns Rs 6.32L over 8 weeks (-Rs 21.52/ord vs. +Rs 97.17 Day), erasing 4.5% of Day CM. "
                  "Yet variable CM before fixed store cost is +Rs 48.71/ord today —\n"
                  "and +Rs 61.99/ord at the Rs 25 delivery fee. Ending free delivery + right-sizing Gurugram & Hyderabad "
                  "(4->2 hubs) swings profit to +Rs 1.47L to +Rs 2.78L.",
                  color=SLATE, fontsize=8.4, va="center", linespacing=1.4)

        # KPI cards
        kpis = [
            ("Night CM / Order", "-Rs 21.52", "Var CM: +Rs 48.71 | Fixed: -Rs 70.23", RED),
            ("Total Night CM (8 wks)", "-Rs 6.32L", "Day CM: +Rs 140.30L", RED),
            ("A/B Lift (Overall -> W16)", "+14.9% -> 0.0%", "W16 p = 0.994 (pure novelty!)", AMBER),
            ("Night Repeat Rate", "85.72%", "7,687 / 8,968 night users", GREEN),
            ("Night Refund Rate", "2.72%", "1.5x Day (1.81%) — Rs 1.27L gap", RED),
        ]
        for i, (lbl, val, sub, col) in enumerate(kpis):
            ax_k = fig.add_axes([0.04 + i * 0.186, 0.675, 0.175, 0.082])
            ax_k.axis("off")
            ax_k.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0.02,rounding_size=0.03",
                                          facecolor=BG_LIGHT, edgecolor=BORDER, linewidth=0.8, transform=ax_k.transAxes))
            ax_k.text(0.08, 0.76, lbl, fontsize=7.2, color=MUTED, fontweight="bold")
            ax_k.text(0.08, 0.43, val, fontsize=12.5, color=col, fontweight="bold")
            ax_k.text(0.08, 0.14, sub, fontsize=6.5, color=SLATE)

        # City action table
        fig.text(0.04, 0.642, "City-Level Verdict & Counterfactual Contribution Margin (8-Week Basis)", fontsize=9.8, fontweight="bold", color=NAVY)
        ax_t1 = fig.add_axes([0.04, 0.44, 0.92, 0.195])
        city_rows = [
            ["Bengaluru", "10,070", "45.0", "-Rs 1.77", "-Rs 17.8K", "+Rs 75.4K", "+Rs 115.7K", "SCALE (profitable at Rs 25 fee)"],
            ["Mumbai", "8,973", "40.1", "-Rs 9.41", "-Rs 84.4K", "-Rs 6.1K", "+Rs 38.2K", "FIX (Rs 25 fee; 3 hubs / Rs 30 backup)"],
            ["Gurugram", "5,239", "23.4", "-Rs 50.65", "-Rs 265.4K", "-Rs 226.5K", "-Rs 194.0K", "KILL / 2-HUB PILOT (half breakeven)"],
            ["Hyderabad", "5,061", "22.6", "-Rs 52.14", "-Rs 263.9K", "-Rs 210.9K", "-Rs 197.5K", "KILL / 2-HUB PILOT (worst CM/ord)"],
            ["TOTAL (16 stores)", "29,343", "32.7", "-Rs 21.52", "-Rs 631.5K", "-Rs 368.0K", "-Rs 237.7K", "4->2 in GUR+HYD: +Rs 1.47L to +Rs 2.78L"],
        ]
        draw_table(
            ax_t1,
            ["City", "Orders", "Ord / SN", "Cur CM/Ord", "Cur Total CM", "Conserv. (Rs 25)", "Steady W16 (Rs 25)", "Recommended Verdict"],
            city_rows,
            col_widths=[0.14, 0.08, 0.08, 0.10, 0.11, 0.12, 0.13, 0.24],
            font_size=7.6,
            alignments=["left", "right", "right", "right", "right", "right", "right", "left"],
        )

        # 3 Evidence & Risks columns
        ax_ev = fig.add_axes([0.04, 0.06, 0.445, 0.355])
        ax_ev.axis("off")
        ax_ev.text(0, 0.94, "THREE PIECES OF EVIDENCE", fontsize=9.8, fontweight="bold", color=NAVY)
        ev_text = (
            "1. Fee waiver + low density drive the loss — not rider cost.\n"
            "   At Rs 25 fee (control), Night earns Rs 126.99 net rev - Rs 58 rider\n"
            "   - Rs 7 pkg = +Rs 61.99 variable CM/ord. Breakeven drops from\n"
            "   47.2 -> 37.1 orders/store-night. Bengaluru (45.0) & Mumbai (40.1)\n"
            "   clear that bar. Gurugram & Hyderabad drive 83.8% of total loss.\n\n"
            "2. Free delivery's +14.85% lift is a novelty effect -> ZERO by W16.\n"
            "   Clean A/B (SRM p=0.34, pre-balance p=0.83). Conversion barely\n"
            "   moved (+0.35pp, p=0.38); AOV was flat (+Rs 0.99, p=0.71). Weekly\n"
            "   lift decayed -4.26pp/wk (R²=0.81, p=0.002): +36.6% (W9) ->\n"
            "   -0.03% (W16, p=0.994), while costing -Rs 12.48/user (-Rs 2.63L).\n\n"
            "3. No compounding habit or day halo — plus refund leakage.\n"
            "   Total night orders fell -10.3% (W9: 3,946 -> W16: 3,538). DiD\n"
            "   shows no day halo (-0.053 ord/user, p=0.089). Night refunds run\n"
            "   2.72% vs 1.81% Day (1.5x higher; Rs 1.27L excess GMV leaked)."
        )
        ax_ev.text(0, 0.87, ev_text, fontsize=7.6, color=SLATE, va="top", linespacing=1.42)

        ax_rk = fig.add_axes([0.515, 0.06, 0.445, 0.355])
        ax_rk.axis("off")
        ax_rk.text(0, 0.94, "KEY RISKS, 90-DAY PLAN & WHAT COULD BE WRONG", fontsize=9.8, fontweight="bold", color=NAVY)
        rk_text = (
            "Risks & Counterfactual Caveats:\n"
            "• Hub consolidation (4->2 stores in GUR & HYD) assumes 100%\n"
            "  demand capture; longer rider distances may shed 10–25% of orders\n"
            "  and erode 80.3% on-time rate. Pilot 30 days before permanent exit.\n"
            "• Refund-adjusted CM: deducting 22% GM forfeited lowers Night CM\n"
            "  to -Rs 24.36/ord; 100% write-off -> -Rs 34.44/ord (same verdict).\n"
            "• Experiment limits: user-level split leaves minor spillover risk;\n"
            "  8-week window cannot capture annual holiday/exam seasonality.\n\n"
            "Recommended 90-Day Action Plan:\n"
            "• Day 1: Restore Rs 25 night delivery fee (instant +Rs 2.63L to\n"
            "  +Rs 3.94L per 8 wks). Optionally test free delivery at >= Rs 600.\n"
            "• Days 1–30: Scale Bengaluru (4 stores). Test 3 hubs or Rs 30 fee\n"
            "  in Mumbai. Run 2-hub pilot in Gurugram & Hyderabad.\n"
            "• Days 30–60: Audit night pick-pack errors causing 2.72% refunds\n"
            "  (partial refunds average 60% of GMV — missing/wrong-item signal)."
        )
        ax_rk.text(0, 0.87, rk_text, fontsize=7.6, color=SLATE, va="top", linespacing=1.42)
        pdf.savefig(fig)
        plt.close(fig)

        # =====================================================================
        # PAGE 2: M1 DATA QUALITY AUDIT
        # =====================================================================
        fig = new_page(
            "M1 · Data Quality Audit & Cleaning Reconciliation",
            "Every planted issue found, rows affected, exact fix, and proof of why UTC & refund-lag bugs distort metrics",
            2,
        )
        ax_dq = fig.add_axes([0.04, 0.45, 0.92, 0.42])
        dq_rows = [
            ["UTC timestamps (Q11)", "102,224 raw", "Convert Z -> Asia/Kolkata (+5:30)", "17,710 raw / 15,602 deliv flip Night/Day"],
            ["Duplicate order_id (Q10)", "3,702 rows", "Deterministic ROW_NUMBER() dedup", "Only 1,133 exact; 2,569 differ on city/UTC"],
            ["QA test orders", "917 raw / 900 uniq", "Filter is_test = FALSE (C_TEST_QA)", "Prevents orphan customer_id in A/B join"],
            ["City spelling variants", "13 raw strings", "LOWER(TRIM(city)) -> 4 canonical", "0 unmapped; 0 mismatches vs stores.csv"],
            ["Cancelled orders", "8,793 raw / 8,661 uniq", "Exclude status = 'CANCELLED'", "Keeps delivered_minutes SLA accurate"],
            ["Refund rows (+6h lag)", "10,128 raw / 10,005 uniq", "Strip '-R', LEFT JOIN to base order", "Prevents 4,303 night/day flips (2.72% vs 3.71%)"],
            ["Store-night spine", "896 store-nights", "CROSS JOIN 16 stores x 56 nights", "0 zero-order nights; Rs 20.61L fixed cost"],
            ["Zero-order A/B users", "33,032 users (78.7%)", "LEFT JOIN from experiment_assignment", "Keeps all 42,000 users in denominator"],
        ]
        draw_table(
            ax_dq,
            ["Data Quality Issue", "Rows Affected", "Fix Applied", "Impact If Missed"],
            dq_rows,
            col_widths=[0.21, 0.16, 0.28, 0.35],
            font_size=7.6,
        )

        # Left chart: Cleaning Funnel Waterfall
        ax_f = fig.add_axes([0.07, 0.09, 0.36, 0.31])
        labels_f = ["Raw\nOrders", "Dup\nIDs", "QA\nTest", "Cancelled", "Refund\nAdj.", "Clean\nDelivered"]
        vals_f = [340249, -3702, -900, -8661, -10005, 316981]
        starts = [0, 340249 - 3702, 336547 - 900, 335647 - 8661, 326986 - 10005, 0]
        heights = [abs(v) for v in vals_f]
        colors = [NAVY, RED, AMBER, AMBER, "#8b5cf6", GREEN]
        ax_f.bar(labels_f, heights, bottom=starts, color=colors, width=0.62)
        for i, (st, h, v) in enumerate(zip(starts, heights, vals_f)):
            txt = f"{v:+,}" if 0 < i < 5 else f"{v:,}"
            y_pos = st + h + 6000 if i in (0, 5) else st + h + 8000
            ax_f.text(i, y_pos, txt, ha="center", va="bottom", fontsize=7.0, fontweight="bold", color=NAVY)
        ax_f.set_ylim(0, 385000)
        ax_f.set_title("Cleaning Waterfall: Raw Rows -> Q1 Delivered Orders", fontsize=9.2, fontweight="bold", color=NAVY)
        ax_f.set_ylabel("Row Count", fontsize=8)
        ax_f.tick_params(labelsize=7.5)
        ax_f.spines["top"].set_visible(False)
        ax_f.spines["right"].set_visible(False)

        # Right chart: Silent-error impact bars
        ax_e = fig.add_axes([0.62, 0.09, 0.34, 0.31])
        err_labels = ["Delivered flipping\nNight/Day (no UTC fix)", "Raw rows crossing\nmidnight (no UTC fix)",
                      "Refunds flipping\nNight/Day (+6h lag)", "Non-exact dups\nmissed by naive dedup"]
        err_vals = [15602, 10423, 4303, 2569]
        bars = ax_e.barh(err_labels[::-1], err_vals[::-1], color=[AMBER, "#8b5cf6", BLUE, RED], height=0.55)
        for bar, v in zip(bars, err_vals[::-1]):
            ax_e.text(v + 300, bar.get_y() + bar.get_height() / 2, f"{v:,}", va="center", fontsize=8, fontweight="bold", color=NAVY)
        ax_e.set_xlim(0, 18800)
        ax_e.set_title("Rows Corrupted by Naive Cleaning Traps", fontsize=9.2, fontweight="bold", color=NAVY)
        ax_e.set_xlabel("Affected Rows", fontsize=8)
        ax_e.tick_params(labelsize=7.5)
        ax_e.spines["top"].set_visible(False)
        ax_e.spines["right"].set_visible(False)
        pdf.savefig(fig)
        plt.close(fig)

        # =====================================================================
        # PAGE 3: M2 UNIT ECONOMICS
        # =====================================================================
        fig = new_page(
            "M2 · Unit Economics Build-Up (Hour Band & City)",
            "Full margin waterfall from GMV -> Net Revenue -> Variable CM -> Fixed Store Cost -> Contribution Margin",
            3,
        )
        ax_hb = fig.add_axes([0.04, 0.56, 0.92, 0.30])
        hb_rows = []
        for idx, r in hb.iterrows():
            hb_rows.append([
                idx,
                f"{int(r['orders']):,}",
                f"Rs {r['aov']:,.2f}",
                f"Rs {r['gm22']:,.2f}",
                f"Rs {r['fee']:,.2f}",
                f"Rs {r['net_rev']:,.2f}",
                f"-Rs {r['rider']:,.0f}",
                f"-Rs {r['pkg']:,.0f}",
                f"-Rs {r['fixed_ord']:,.2f}",
                f"Rs {r['cm_ord']:,.2f}",
                f"{r['on_time_pct']:.1f}%",
                f"{r['refund_pct']:.2f}%",
            ])
        draw_table(
            ax_hb,
            ["Hour Band (IST)", "Orders", "AOV", "GM (22%)", "Fee", "Net Rev", "Rider", "Pkg", "Fixed/Ord", "CM/Ord", "On-Time", "Refund%"],
            hb_rows,
            col_widths=[0.17, 0.07, 0.08, 0.08, 0.07, 0.08, 0.065, 0.055, 0.08, 0.09, 0.08, 0.08],
            font_size=7.0,
            alignments=["left"] + ["right"] * 11,
        )

        # Bottom left: Night Per-Order Waterfall
        ax_wf = fig.add_axes([0.06, 0.09, 0.42, 0.40])
        wf_lbls = ["GM 22%\n(GMV-Disc)", "Delivery\nFee", "Rider\nCost", "Pkg\nCost", "Fixed\nStore", "Net CM\n/ Order"]
        wf_vals = [102.13, 11.58, -58.00, -7.00, -70.23, -21.52]
        wf_starts = [0.0, 102.13, 113.71 - 58.00, 55.71 - 7.00, 48.71 - 70.23, 0.0]
        wf_heights = [abs(v) for v in wf_vals]
        wf_colors = [GREEN, GREEN, RED, RED, RED, NAVY]
        ax_wf.bar(wf_lbls, wf_heights, bottom=wf_starts, color=wf_colors, width=0.58)
        ax_wf.axhline(0, color=MUTED, linewidth=0.8, linestyle="--")
        for i, (st, h, v) in enumerate(zip(wf_starts, wf_heights, wf_vals)):
            yp = st + h + 3 if v >= 0 else st - 5
            va = "bottom" if v >= 0 else "top"
            ax_wf.text(i, yp, f"{v:+.2f}" if i < 5 else f"{v:.2f}", ha="center", va=va, fontsize=7.5, fontweight="bold", color=NAVY)
        ax_wf.set_ylim(-48, 136)
        ax_wf.set_title("Night Per-Order Margin Waterfall (INR)", fontsize=9.5, fontweight="bold", color=NAVY)
        ax_wf.set_ylabel("INR per Night Order", fontsize=8)
        ax_wf.tick_params(labelsize=7.5)
        ax_wf.spines["top"].set_visible(False)
        ax_wf.spines["right"].set_visible(False)

        # Bottom right: City x Hour Band CM Heatmap
        ax_hm = fig.add_axes([0.56, 0.11, 0.40, 0.37])
        mat = piv.values
        im = ax_hm.imshow(mat, cmap="RdYlGn", vmin=-60, vmax=105, aspect="auto")
        ax_hm.set_xticks(range(len(HOUR_BAND_ORDER)))
        ax_hm.set_xticklabels(["Night\n00–04", "Morn\n06–12", "Aftn\n12–18", "Eve\n18–22", "Late\n22–24"], fontsize=7.5)
        ax_hm.set_yticks(range(len(piv.index)))
        ax_hm.set_yticklabels(piv.index, fontsize=8, fontweight="bold")
        for r in range(mat.shape[0]):
            for c in range(mat.shape[1]):
                val = mat[r, c]
                ax_hm.text(c, r, f"Rs {val:.1f}", ha="center", va="center", fontsize=7.2,
                           fontweight="bold", color="white" if val < -25 else NAVY)
        ax_hm.set_title("CM per Order Matrix: City x Hour Band (INR)", fontsize=9.5, fontweight="bold", color=NAVY)
        cbar = fig.colorbar(im, ax=ax_hm, fraction=0.046, pad=0.04)
        cbar.ax.tick_params(labelsize=7)
        pdf.savefig(fig)
        plt.close(fig)

        # =====================================================================
        # PAGE 4: M4 A/B EXPERIMENT & NOVELTY EFFECT
        # =====================================================================
        fig = new_page(
            "M4 · A/B Experiment Readout & Novelty Effect",
            "Free Delivery (n=21,098) vs. Control (n=20,902)  |  95% Confidence Intervals, Balance Checks & Weekly Decay",
            4,
        )
        # Randomization strip
        ax_bal = fig.add_axes([0.04, 0.805, 0.92, 0.07])
        ax_bal.axis("off")
        ax_bal.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0.015,rounding_size=0.02",
                                        facecolor="#ecfdf5", edgecolor=GREEN, linewidth=1.0, transform=ax_bal.transAxes))
        ax_bal.text(0.018, 0.50,
                    "RANDOMIZATION PASSED:\n"
                    "SRM 50.23% vs 49.77% (chi2=0.915, p=0.339)  |  City balance p=0.493  |  "
                    "Pre-launch ord/user: 3.408 vs 3.414 (p=0.826)  |  Pre-launch GMV/user: p=0.534  |  100% fee compliance",
                    fontsize=6.9, color=NAVY, fontweight="bold", va="center", linespacing=1.45)

        # Effects table with 95% CIs
        ax_ab = fig.add_axes([0.04, 0.455, 0.92, 0.325])
        ab_rows = [
            ["Conversion (>=1 night ord)", "21.53%", "21.18%", "+0.35 pp", "[-0.43, +1.14]", "+1.67%", "0.377 (n.s.)"],
            ["Repeat >=2 (of active night)", "88.11%", "83.26%", "+4.85 pp", "[+3.41, +6.30]", "+5.83%", "5.15e-11"],
            ["Orders / assigned user (Q12)", "0.7467", "0.6501", "+0.0966", "[+0.067, +0.126]", "+14.85%", "1.66e-10"],
            ["Freq (orders / active user)", "3.4685", "3.0703", "+0.3982", "[+0.329, +0.467]", "+12.97%", "2.17e-29"],
            ["AOV (GMV / order)", "Rs 475.54", "Rs 474.54", "+Rs 0.99", "[-4.19, +6.18]", "+0.21%", "0.707 (n.s.)"],
            ["Var CM / order", "Rs 37.26", "Rs 61.99", "-Rs 24.73", "[-25.86, -23.59]", "-39.89%", "< 1e-300"],
            ["Var CM / assigned user", "Rs 27.82", "Rs 40.30", "-Rs 12.48", "[-14.16, -10.80]", "-30.96%", "5.50e-48"],
            ["Day orders / user (halo)", "3.4539", "3.4213", "+0.0326", "[-0.026, +0.091]", "+0.95%", "0.275 (n.s.)"],
        ]
        draw_table(
            ax_ab,
            ["Metric", "Free Delivery", "Control", "Abs. Diff", "95% CI", "Rel. Lift", "p-value"],
            ab_rows,
            col_widths=[0.26, 0.12, 0.11, 0.11, 0.16, 0.11, 0.13],
            font_size=7.6,
            alignments=["left", "right", "right", "right", "right", "right", "right"],
        )

        # Bottom left: NOVELTY EFFECT DECAY CHART
        ax_nv = fig.add_axes([0.07, 0.09, 0.44, 0.31])
        ax_nv.fill_between(wk_df["week"], wk_df["lo_pct"], wk_df["hi_pct"], color=BLUE, alpha=0.16, label="95% CI")
        ax_nv.plot(wk_df["week"], wk_df["lift_pct"], marker="o", color=BLUE, linewidth=2.2, label="Weekly % Lift")
        ax_nv.axhline(0, color=RED, linestyle="--", linewidth=1.1, label="Zero Lift")
        for _, row in wk_df.iterrows():
            ax_nv.text(row["week"], row["lift_pct"] + 2.5, f"{row['lift_pct']:+.1f}%", ha="center", fontsize=6.8, fontweight="bold", color=NAVY)
        ax_nv.set_ylim(-12, 52)
        ax_nv.set_xticks(range(9, 17))
        ax_nv.set_xticklabels([f"W{w}" for w in range(9, 17)], fontsize=7.5)
        ax_nv.set_ylabel("Order Lift vs Control (%)", fontsize=8)
        ax_nv.set_title("NOVELTY EFFECT: Lift Fades -4.26 pp/wk (R²=0.81, p=0.002)", fontsize=9.0, fontweight="bold", color=NAVY)
        ax_nv.legend(fontsize=7, loc="upper right")
        ax_nv.spines["top"].set_visible(False)
        ax_nv.spines["right"].set_visible(False)

        # Bottom right: Free Delivery vs Control Weekly Orders
        ax_wo = fig.add_axes([0.57, 0.09, 0.39, 0.31])
        ax_wo.plot(wk_df["week"], wk_df["fd_orders"], marker="o", color=GREEN, linewidth=2.0, label="Free Delivery (Rs 0)")
        ax_wo.plot(wk_df["week"], wk_df["ct_orders"], marker="s", color=NAVY, linewidth=2.0, label="Control (Rs 25)")
        ax_wo.set_ylim(1450, 2450)
        ax_wo.set_xticks(range(9, 17))
        ax_wo.set_xticklabels([f"W{w}" for w in range(9, 17)], fontsize=7.5)
        ax_wo.set_ylabel("Weekly Night Orders", fontsize=8)
        ax_wo.set_title("Control Holds Steady; Free Delivery Converges Down", fontsize=9.0, fontweight="bold", color=NAVY)
        ax_wo.legend(fontsize=7.2, loc="upper right")
        ax_wo.spines["top"].set_visible(False)
        ax_wo.spines["right"].set_visible(False)
        pdf.savefig(fig)
        plt.close(fig)

        # =====================================================================
        # PAGE 5: BONUS ANALYSES (DAY HALO + 4-WEEK FORECAST)
        # =====================================================================
        fig = new_page(
            "Bonus Analyses · Day-Order Halo (DiD) & 4-Week Demand Forecast",
            "Testing whether night users order more during the day + projecting Weeks 17–20 night orders & losses",
            5,
        )
        # Top: Day Halo Summary Table
        fig.text(0.04, 0.855, "Bonus 1: Do Night Users Order More During the Day? (Difference-in-Differences)", fontsize=9.8, fontweight="bold", color=NAVY)
        ax_b1 = fig.add_axes([0.04, 0.635, 0.92, 0.20])
        b1_rows = [
            ["Night Adopters (n=8,968)", "3.4539", "3.4391", "-0.0148", "Slightly higher baseline before launch"],
            ["Non-Night Users (n=33,032)", "3.3991", "3.4373", "+0.0382", "Daytime volume grew slightly post-launch"],
            ["DiD Estimate (Adopter - Non)", "—", "+0.0018 (naive)", "-0.0530", "95% CI [-0.114, +0.008], p=0.089 (no halo!)"],
            ["Causal A/B Day Check (FD vs CT)", "3.4076 vs 3.4141", "3.4539 vs 3.4213", "+0.0326", "+0.95%, 95% CI [-0.026, +0.091], p=0.275 (null)"],
        ]
        draw_table(
            ax_b1,
            ["Cohort / Test", "Pre-Launch Day/User", "Post-Launch Day/User", "Change / Diff", "Statistical Interpretation"],
            b1_rows,
            col_widths=[0.26, 0.16, 0.17, 0.12, 0.29],
            font_size=7.4,
            alignments=["left", "right", "right", "right", "left"],
        )

        # Bottom: Forecast Chart (daily actuals + OLS 4-wk forecast w/ 95% PI)
        fig.text(0.04, 0.59, "Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20: Nov 23 – Dec 20, 2026)  |  Backtest MAPE: 4.61%", fontsize=9.8, fontweight="bold", color=NAVY)
        ax_fc = fig.add_axes([0.06, 0.24, 0.90, 0.325])
        ax_fc.plot(daily["date"], daily["orders"], color=NAVY, linewidth=1.6, marker="o", markersize=2.8, label="Actual Daily Night Orders (W9–W16)")
        ax_fc.plot(fut["date"], fut["pred"], color=BLUE, linewidth=2.0, linestyle="--", label="Forecast (Trend + Day-of-Week OLS)")
        ax_fc.fill_between(fut["date"], fut["lo95"], fut["hi95"], color=BLUE, alpha=0.18, label="95% Prediction Interval")
        ax_fc.axvline(pd.Timestamp("2026-11-22 12:00"), color=RED, linestyle=":", linewidth=1.2)
        ax_fc.text(pd.Timestamp("2026-11-23"), 615, "  Forecast ->", color=RED, fontsize=8, fontweight="bold")
        ax_fc.set_ylim(380, 650)
        ax_fc.set_ylabel("Night Orders / Day", fontsize=8.2)
        ax_fc.tick_params(labelsize=7.5)
        ax_fc.legend(fontsize=7.6, loc="lower left")
        ax_fc.spines["top"].set_visible(False)
        ax_fc.spines["right"].set_visible(False)

        # Forecast weekly table
        ax_ft = fig.add_axes([0.04, 0.06, 0.92, 0.145])
        ft_rows = [
            ["Week 17", "Nov 23 – Nov 29", "3,436", "[3,268, 3,603]", "-Rs 90,250"],
            ["Week 18", "Nov 30 – Dec 06", "3,384", "[3,204, 3,564]", "-Rs 92,764"],
            ["Week 19", "Dec 07 – Dec 13", "3,332", "[3,139, 3,525]", "-Rs 95,277"],
            ["Week 20", "Dec 14 – Dec 20", "3,281", "[3,073, 3,488]", "-Rs 97,791"],
            ["4-Wk Total", "Nov 23 – Dec 20", "13,433", "Slope: -7.4 ord/wk", "-Rs 3,76,082"],
        ]
        draw_table(
            ax_ft,
            ["Forecast Week", "Dates (IST)", "Predicted Orders", "95% PI", "Status Quo CM (INR)"],
            ft_rows,
            col_widths=[0.16, 0.22, 0.18, 0.22, 0.22],
            font_size=7.4,
            alignments=["left", "left", "right", "right", "right"],
        )
        pdf.savefig(fig)
        plt.close(fig)

        # =====================================================================
        # PAGE 6: M3 ALL 12 ANSWERS + M7 AI JUDGMENT
        # =====================================================================
        fig = new_page(
            "M3 · The 12 Business Questions  &  M7 · AI Judgment",
            "Verified answers (full SQL in analysis.sql & answers_table.md) plus honest log of AI errors caught",
            6,
        )
        ax_q = fig.add_axes([0.04, 0.39, 0.92, 0.48])
        q_rows = [
            ["Q1", "Delivered orders (16 wks)", "316,981"],
            ["Q2", "Net GMV by city since launch", "1. BLR Rs 3.21Cr | 2. MUM Rs 2.92Cr | 3. GUR Rs 1.70Cr | 4. HYD Rs 1.68Cr"],
            ["Q3", "Night share since launch", "16.89% (29,343 / 173,726)"],
            ["Q4", "AOV (GMV) Night vs Day", "Night Rs 475.08 | Day Rs 575.30"],
            ["Q5", "On-time % Night vs Day", "Night 80.31% (15m SLA) | Day 66.58% (10m SLA)"],
            ["Q6", "CM / order Night vs Day", "Night -Rs 21.52 (-Rs 6.32L) | Day +Rs 97.17 (+Rs 140.30L)"],
            ["Q7", "Most negative city CM/night ord", "Hyderabad: -Rs 52.14 (-Rs 2.64L) | GUR -Rs 50.65 | MUM -Rs 9.41 | BLR -Rs 1.77"],
            ["Q8", "Night repeat rate (>=2 orders)", "85.72% (7,687 / 8,968 customers)"],
            ["Q9", "Refund rate (GMV) Night vs Day", "Night 2.72% | Day 1.81%"],
            ["Q10", "Duplicate order rows removed", "3,702 raw order_id dupes (1,133 exact; 3,685 non-test)"],
            ["Q11", "Raw rows stamped in UTC", "102,224 (30.04%; 100% of legacy_pos)"],
            ["Q12", "Experiment orders/user & lift", "FD 0.7467 vs CT 0.6501 (+14.85% lift, p=1.66e-10; W16 = -0.03%)"],
        ]
        draw_table(
            ax_q,
            ["Q#", "Question", "Verified Answer"],
            q_rows,
            col_widths=[0.06, 0.34, 0.60],
            font_size=7.4,
            alignments=["center", "left", "left"],
        )

        # M7 AI Judgment box
        ax_ai = fig.add_axes([0.04, 0.06, 0.92, 0.30])
        ax_ai.axis("off")
        ax_ai.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0.015,rounding_size=0.02",
                                       facecolor=BG_LIGHT, edgecolor=BORDER, linewidth=0.9, transform=ax_ai.transAxes))
        ax_ai.text(0.018, 0.89, "M7 · AI JUDGMENT — WHERE AI HELPED, VERIFICATION & REAL MISTAKES CAUGHT",
                   fontsize=9.3, fontweight="bold", color=NAVY)
        ai_txt = (
            "• How AI helped: Rapidly profiled 340K+ rows across 7 files, identified non-exact duplicates & exact +6h refund lag, built reusable pipeline.py,\n"
            "  DuckDB analysis.sql, Streamlit dashboard (app.py), statistical CIs, DiD check, novelty decay regression, and 4-week OLS demand forecast.\n"
            "• Independent checks: Every SQL query verified in BOTH SQLite and pandas (verify_analysis.py); SRM/balance tests passed; AppTest smoke-tested.\n"
            "• 4 Real Errors Caught & Fixed:\n"
            "   1. Draft CFO memo table had Night GM22 = Rs 102.11 (actual Rs 102.13) and Day rider = Rs 34.45 (actual Rs 34.81) -> caught by sum-check script.\n"
            "   2. answers_table.md Q7 SQL had alias typo 'co.cm_bf' instead of 'co.cm_before_fixed' -> fixed to match analysis.sql verbatim.\n"
            "   3. Intermediate scratch script printed 0 refund flips -> refused to trust it, re-verified via pipeline.py confirming 4,303 night/day & 33 launch flips.\n"
            "   4. Initial static counterfactual assumed permanent -14.85% order loss; adding weekly novelty check proved lift hit -0.03% (p=0.994) by W16 -> added steady-state case."
        )
        ax_ai.text(0.018, 0.78, ai_txt, fontsize=7.3, color=SLATE, va="top", linespacing=1.42)
        pdf.savefig(fig)
        plt.close(fig)

    print(f"Saved {out_pdf} successfully (6 pages).")


if __name__ == "__main__":
    main()
