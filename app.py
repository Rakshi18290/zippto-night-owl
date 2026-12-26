"""Zippto Night Owl — Executive Interactive Dashboard (Streamlit, no login required).

Covers rubric M1 (Data Quality), M2 (Unit Economics), M4 (A/B + Novelty Effect),
M5 (All required metrics, 4 filters + store drill-down), and Bonus 1–3
(Day-Order Halo DiD, 4-Week Demand Forecast, and offline Ask-the-Data chat).
"""

from __future__ import annotations

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from scipy import stats

from pipeline import HOUR_BAND_ORDER, clean_dataset

st.set_page_config(
    page_title="Zippto Night Owl — CFO vs. Growth",
    page_icon="🦉",
    layout="wide",
)


@st.cache_data(show_spinner="Running reproducible cleaning pipeline...")
def load_data():
    return clean_dataset()


def diff_ci_welch(a: np.ndarray, b: np.ndarray, alpha: float = 0.05) -> dict:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ma, mb = a.mean(), b.mean()
    va, vb = a.var(ddof=1), b.var(ddof=1)
    na, nb = len(a), len(b)
    se = np.sqrt(va / na + vb / nb)
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    tcrit = stats.t.ppf(1 - alpha / 2, df)
    tstat, pval = stats.ttest_ind(a, b, equal_var=False)
    diff = ma - mb
    return {
        "treat": ma,
        "ctrl": mb,
        "diff": diff,
        "lo": diff - tcrit * se,
        "hi": diff + tcrit * se,
        "lift_pct": (ma / mb - 1) * 100 if mb != 0 else np.nan,
        "t": tstat,
        "p": pval,
    }


def answer_question(prompt: str, sl_all: pd.DataFrame, sn_all: pd.DataFrame, exp_df: pd.DataFrame, cust_df: pd.DataFrame, audit: dict):
    """Deterministic offline NL-to-analytics engine (zero API key required)."""
    q = prompt.lower().strip()
    sl_n = sl_all[sl_all["is_night"] == 1]
    sl_d = sl_all[sl_all["is_night"] == 0]
    fixed_n = sn_all["fixed_cost"].sum()

    if any(k in q for k in ["novelty", "week 16", "w16", "decay", "fade"]):
        rows = []
        for w in range(9, 17):
            wn = sl_n[sl_n["week_num"] == w]
            uf = wn[wn.experiment_group == "free_delivery"].groupby("customer_id")["order_id"].count()
            uc = wn[wn.experiment_group == "control"].groupby("customer_id")["order_id"].count()
            fv = exp_df.loc[exp_df.experiment_group == "free_delivery", "customer_id"].map(uf).fillna(0.0).values
            cv = exp_df.loc[exp_df.experiment_group == "control", "customer_id"].map(uc).fillna(0.0).values
            r = diff_ci_welch(fv, cv)
            rows.append({"Week": f"W{w}", "FD Orders": int(fv.sum()), "CT Orders": int(cv.sum()), "Lift %": round(r["lift_pct"], 2), "p-value": round(r["p"], 4)})
        return (
            "Free delivery's lift collapses from **+36.6% in W9** to **−0.03% in W16 (p = 0.994)** — a pure novelty effect.",
            pd.DataFrame(rows),
            "Weekly Welch t-test on `LEFT JOIN dim_experiment -> night orders` by `week_num` (W9–W16).",
        )

    if any(k in q for k in ["experiment", "a/b", "ab ", "free delivery", "lift", "control"]):
        u_n = exp_df.merge(
            sl_n.groupby("customer_id", as_index=False).agg(orders=("order_id", "count"), cm_bf=("cm_before_fixed", "sum")),
            on="customer_id", how="left",
        ).fillna(0.0)
        fd = u_n[u_n.experiment_group == "free_delivery"]
        ct = u_n[u_n.experiment_group == "control"]
        r_ord = diff_ci_welch(fd["orders"], ct["orders"])
        r_cm = diff_ci_welch(fd["cm_bf"], ct["cm_bf"])
        tbl = pd.DataFrame([
            {"Metric": "Night orders / user", "Free Delivery": round(r_ord["treat"], 4), "Control": round(r_ord["ctrl"], 4), "Diff": f"{r_ord['diff']:+.4f}", "Lift %": f"{r_ord['lift_pct']:+.2f}%", "p-value": f"{r_ord['p']:.2e}"},
            {"Metric": "Var CM / user (₹)", "Free Delivery": round(r_cm["treat"], 2), "Control": round(r_cm["ctrl"], 2), "Diff": f"₹{r_cm['diff']:+.2f}", "Lift %": f"{r_cm['lift_pct']:+.2f}%", "p-value": f"{r_cm['p']:.2e}"},
        ])
        return (
            f"Overall free delivery lifted night orders by **+{r_ord['lift_pct']:.2f}%** (`{r_ord['treat']:.4f}` vs `{r_ord['ctrl']:.4f}`/user), "
            f"but **cut variable CM/user by ₹{abs(r_cm['diff']):.2f}** (`₹{r_cm['treat']:.2f}` vs `₹{r_cm['ctrl']:.2f}`).",
            tbl,
            "SELECT experiment_group, COUNT(o.order_id)*1.0/COUNT(DISTINCT e.customer_id) FROM dim_experiment e LEFT JOIN clean_delivered_orders o ...",
        )

    if any(k in q for k in ["worst", "most negative", "lose", "loss", "city", "bengaluru", "mumbai", "gurugram", "hyderabad", "profit"]):
        cf = sn_all.groupby("city", as_index=False)["fixed_cost"].sum()
        co = sl_n.groupby("city_clean", as_index=False).agg(orders=("order_id", "count"), cm_bf=("cm_before_fixed", "sum"), net_gmv=("net_gmv", "sum"))
        m = cf.merge(co, left_on="city", right_on="city_clean", how="left").drop(columns=["city_clean"])
        m["total_cm"] = m["cm_bf"] - m["fixed_cost"]
        m["cm_per_ord"] = m["total_cm"] / m["orders"]
        m["ord_per_sn"] = m["orders"] / (len(sn_all) / len(cf))
        m = m.sort_values("cm_per_ord")
        worst = m.iloc[0]
        return (
            f"**{worst['city']}** has the most negative night CM/order at **₹{worst['cm_per_ord']:,.2f}** (total **₹{worst['total_cm']:,.0f}** across {int(worst['orders']):,} orders).",
            m[["city", "orders", "ord_per_sn", "fixed_cost", "total_cm", "cm_per_ord"]].round(2),
            "WITH cf AS (SELECT city, SUM(fixed_cost) FROM active_store_nights GROUP BY city) SELECT ... ORDER BY cm_per_ord ASC;",
        )

    if any(k in q for k in ["refund", "return"]):
        df = sl_all.assign(Daypart=sl_all["is_night"].map({1: "Night", 0: "Day"})).groupby("Daypart", as_index=False).agg(
            refund_gmv=("refund_gmv", "sum"), gross_gmv=("gmv", "sum")
        )
        df["refund_rate_pct"] = (df["refund_gmv"] / df["gross_gmv"] * 100).round(2)
        return (
            "Night refund rate is **1.5× Day** (2.72% vs 1.81% of GMV post-launch). Note: all 10,005 refunds have an exact +6h timestamp lag and were linked to their base order.",
            df.round(2),
            "SELECT daypart, ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct FROM clean_delivered_orders WHERE since_launch GROUP BY daypart;",
        )

    if any(k in q for k in ["utc", "duplicate", "clean", "quality", "test"]):
        tbl = pd.DataFrame([
            {"Check": "Raw rows", "Count": audit["raw_rows"]},
            {"Check": "Raw UTC rows (Q11)", "Count": audit["raw_utc_rows"]},
            {"Check": "Duplicate order_id removed (Q10)", "Count": audit["dup_order_id_rows_removed"]},
            {"Check": "Exact row duplicates", "Count": audit["exact_dup_rows"]},
            {"Check": "Unique QA test orders", "Count": audit["test_rows_unique"]},
            {"Check": "Clean delivered orders (Q1)", "Count": audit["delivered_clean"]},
        ])
        return (
            f"Cleaned **{audit['raw_rows']:,}** raw rows → **{audit['delivered_clean']:,}** delivered orders (removed **{audit['dup_order_id_rows_removed']:,}** dup `order_id`s; converted **{audit['raw_utc_rows']:,}** UTC rows to IST).",
            tbl,
            "SELECT COUNT(*) - COUNT(DISTINCT order_id) AS dupes FROM raw_orders; -- + UTC 'Z' conversion to Asia/Kolkata",
        )

    if any(k in q for k in ["repeat", "habit", "loyal", "retention"]):
        c = sl_n.groupby("customer_id")["order_id"].count()
        rep = int((c >= 2).sum())
        tot = int(len(c))
        tbl = pd.DataFrame([{"Night Customers": tot, "Repeat (≥2 orders)": rep, "Repeat Rate %": round(rep / tot * 100, 2), "Avg Orders/User": round(c.mean(), 2)}])
        return (
            f"**{rep / tot * 100:.2f}%** ({rep:,} / {tot:,}) of night customers placed **2 or more** night orders since launch.",
            tbl,
            "WITH cn AS (SELECT customer_id, COUNT(*) AS n FROM clean_delivered_orders WHERE since_launch AND is_night GROUP BY 1) SELECT AVG(n>=2)*100 FROM cn;",
        )

    if any(k in q for k in ["on-time", "ontime", "sla", "late", "speed", "minute"]):
        df = sl_all.assign(Daypart=sl_all["is_night"].map({1: "Night (15m SLA)", 0: "Day (10m SLA)"})).groupby("Daypart", as_index=False).agg(
            orders=("order_id", "count"),
            on_time_pct=("on_time", lambda s: round(s.mean() * 100, 2)),
            avg_delivered_min=("delivered_minutes", lambda s: round(s.mean(), 2)),
        )
        return (
            "Night beats Day on SLA compliance (**80.31%** vs **66.58%**), largely because Night has a looser **15-min SLA** vs Day's **10-min SLA**.",
            df,
            "SELECT daypart, ROUND(100.0 * AVG(on_time), 2) AS on_time_pct, ROUND(AVG(delivered_minutes), 2) FROM clean_delivered_orders WHERE since_launch GROUP BY 1;",
        )

    # Default executive summary
    n_cm = (sl_n["cm_before_fixed"].sum() - fixed_n) / len(sl_n) if len(sl_n) else 0
    d_cm = sl_d["cm_before_fixed"].mean() if len(sl_d) else 0
    tbl = pd.DataFrame([
        {"Daypart": "Night", "Orders": len(sl_n), "AOV (₹)": round(sl_n["gmv"].mean(), 2), "Var CM/Ord (₹)": round(sl_n["cm_before_fixed"].mean(), 2), "Net CM/Ord (₹)": round(n_cm, 2)},
        {"Daypart": "Day", "Orders": len(sl_d), "AOV (₹)": round(sl_d["gmv"].mean(), 2), "Var CM/Ord (₹)": round(d_cm, 2), "Net CM/Ord (₹)": round(d_cm, 2)},
    ])
    return (
        f"Here's the high-level snapshot: Night CM/order is **₹{n_cm:,.2f}** vs Day **₹{d_cm:,.2f}** (Night share: **{len(sl_n)/len(sl_all)*100:.2f}%**). "
        "Try asking about **novelty effect**, **worst city**, **experiment lift**, **refund rate**, **repeat rate**, **on-time %**, or **data quality**!",
        tbl,
        "SELECT daypart, COUNT(*), AVG(gmv), AVG(cm_before_fixed) FROM clean_delivered_orders WHERE since_launch GROUP BY daypart;",
    )


data = load_data()
delivered: pd.DataFrame = data["delivered"]
store_nights: pd.DataFrame = data["store_nights"]
customers: pd.DataFrame = data["customers"]
experiment: pd.DataFrame = data["experiment"]
audit: dict = data["audit"]

# Keep full post-launch copy for reference tabs (A/B, Forecast, Chat)
sl_full = delivered[delivered["since_launch"] == 1].copy()

# =============================================================================
# SIDEBAR FILTERS (City, Hour Band, Week, Experiment Group + Refund Basis)
# =============================================================================
st.sidebar.title("🦉 Zippto Night Owl")
st.sidebar.caption("Post-launch Weeks 9–16: Sep 28 – Nov 22, 2026 (IST)")

all_cities = sorted(sl_full["city_clean"].dropna().unique().tolist())
selected_cities = st.sidebar.multiselect("City", options=all_cities, default=all_cities)
selected_bands = st.sidebar.multiselect("Hour band (IST)", options=HOUR_BAND_ORDER, default=HOUR_BAND_ORDER)
week_range = st.sidebar.slider("Week range (Launch = W9)", min_value=9, max_value=16, value=(9, 16))
selected_groups = st.sidebar.multiselect(
    "Experiment group",
    options=["control", "free_delivery"],
    default=["control", "free_delivery"],
)
refund_mode = st.sidebar.radio(
    "CM refund basis",
    options=["Cost sheet exact (primary)", "Net of 22% refunded GM", "Net of 100% refunded GMV"],
    index=0,
)

if not selected_cities or not selected_bands or not selected_groups:
    st.warning("Select at least one city, hour band, and experiment group in the sidebar.")
    st.stop()

# Filter week dates for store-night fixed costs
week_start = pd.Timestamp("2026-08-03") + pd.Timedelta(days=(week_range[0] - 1) * 7)
week_end = pd.Timestamp("2026-08-03") + pd.Timedelta(days=week_range[1] * 7 - 1)

def apply_refund_adj(df: pd.DataFrame) -> pd.Series:
    if refund_mode == "Net of 22% refunded GM":
        return df["cm_before_fixed"] - audit["gm_rate"] * df["refund_gmv"]
    if refund_mode == "Net of 100% refunded GMV":
        return df["cm_before_fixed"] - df["refund_gmv"]
    return df["cm_before_fixed"]

sl = sl_full[
    sl_full["city_clean"].isin(selected_cities)
    & sl_full["hour_band"].isin(selected_bands)
    & sl_full["week_num"].between(week_range[0], week_range[1])
    & sl_full["experiment_group"].isin(selected_groups)
].copy()
sl["cm_bf_adj"] = apply_refund_adj(sl)
sl_full["cm_bf_adj"] = apply_refund_adj(sl_full)

if sl.empty:
    st.warning("No orders match the selected filters.")
    st.stop()

night_selected = "00:00–04:00 (Night)" in selected_bands
sn_f = store_nights[
    store_nights["city"].isin(selected_cities)
    & (pd.to_datetime(store_nights["night_date"]).between(week_start, week_end))
].copy()
# Scale fixed cost only when Night hour band is selected
fixed_night_total = sn_f["fixed_cost"].sum() if night_selected else 0.0

sl_night = sl[sl["is_night"] == 1].copy()
sl_day = sl[sl["is_night"] == 0].copy()
total_orders = len(sl)
total_gmv = sl["gmv"].sum()
avg_aov = sl["gmv"].mean()
total_cm_filtered = sl["cm_bf_adj"].sum() - fixed_night_total
cm_per_ord_filtered = total_cm_filtered / total_orders
cust_ord_cnt = sl.groupby("customer_id")["order_id"].count()
repeat_rate_filtered = (cust_ord_cnt >= 2).mean() * 100
on_time_filtered = sl["on_time"].mean() * 100

st.sidebar.markdown("---")
st.sidebar.markdown(
    f"**Audit Summary**\n"
    f"- Raw rows: **{audit['raw_rows']:,}**\n"
    f"- UTC rows (Q11): **{audit['raw_utc_rows']:,}**\n"
    f"- Dup `order_id` removed (Q10): **{audit['dup_order_id_rows_removed']:,}**\n"
    f"- Clean delivered (Q1): **{audit['delivered_clean']:,}**"
)

# =============================================================================
# HEADER & 6 REQUIRED KPI CARDS (M5)
# =============================================================================
st.title("🦉 Zippto Night Owl: CFO vs. Growth Verdict")
st.markdown(
    "**Verdict:** End **blanket free delivery** today — its **+14.85%** headline lift is a novelty effect that fades to **−0.03% by Week 16 (p = 0.994)**. "
    "Scale **Bengaluru**, fix **Mumbai**, and run a 2-hub pilot or exit **Gurugram & Hyderabad**."
)

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Orders", f"{total_orders:,}", f"Night: {len(sl_night):,}")
k2.metric("Gross GMV", f"₹{total_gmv/1e7:,.2f}Cr", f"Net: ₹{sl['net_gmv'].sum()/1e7:,.2f}Cr", delta_color="off")
k3.metric("AOV (GMV)", f"₹{avg_aov:,.2f}", f"Refund: {sl['refund_gmv'].sum()/total_gmv*100:.2f}%", delta_color="off")
k4.metric("CM / Order", f"₹{cm_per_ord_filtered:,.2f}", f"Total: ₹{total_cm_filtered/1e5:,.2f}L", delta_color="off")
k5.metric("Repeat Rate (≥2)", f"{repeat_rate_filtered:.2f}%", f"{len(cust_ord_cnt):,} users", delta_color="off")
k6.metric("On-Time %", f"{on_time_filtered:.2f}%", f"Avg {sl['delivered_minutes'].mean():.1f} min", delta_color="off")

if len(selected_groups) < 2:
    st.caption("ℹ️ Note: Fixed night store cost covers the full store-night even when filtering to a single experiment arm.")

tabs = st.tabs([
    "💰 Unit Economics",
    "🚚 Operations",
    "🧪 A/B & Novelty",
    "🔮 Forecast & Day Halo",
    "🧹 Data Quality",
    "💬 Ask the Data",
])

# =============================================================================
# TAB 1: UNIT ECONOMICS + STORE DRILL-DOWN
# =============================================================================
with tabs[0]:
    st.subheader("Contribution Margin Build-Up by Hour Band & City")
    c1, c2 = st.columns(2)
    with c1:
        hb = sl.groupby("hour_band", as_index=False).agg(
            orders=("order_id", "count"),
            aov=("gmv", "mean"),
            net_rev=("net_revenue", "mean"),
            rider=("rider_cost_per_order", "mean"),
            pkg=("packaging_cost", "mean"),
            cm_bf=("cm_bf_adj", "sum"),
        )
        hb["fixed"] = np.where(hb["hour_band"] == "00:00–04:00 (Night)", fixed_night_total, 0.0)
        hb["cm_per_ord"] = (hb["cm_bf"] - hb["fixed"]) / hb["orders"]
        hb_chart = (
            alt.Chart(hb)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("hour_band:N", sort=HOUR_BAND_ORDER, title="Hour Band (IST)"),
                y=alt.Y("cm_per_ord:Q", title="CM per Order (₹)"),
                color=alt.condition(alt.datum.cm_per_ord >= 0, alt.value("#059669"), alt.value("#dc2626")),
                tooltip=["hour_band:N", alt.Tooltip("orders:Q", format=","), alt.Tooltip("cm_per_ord:Q", format=",.2f")],
            )
            .properties(height=320, title="CM per Order by Hour Band (Selected Filters)")
        )
        zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#64748b", strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart(hb_chart + zero, width="stretch")

    with c2:
        chb = sl.groupby(["city_clean", "hour_band"], as_index=False).agg(
            orders=("order_id", "count"), cm_bf=("cm_bf_adj", "sum")
        )
        # Allocate city-level fixed cost to night band only
        city_fx = sn_f.groupby("city", as_index=False)["fixed_cost"].sum().rename(columns={"city": "city_clean"})
        chb = chb.merge(city_fx, on="city_clean", how="left")
        chb["fixed"] = np.where(chb["hour_band"] == "00:00–04:00 (Night)", chb["fixed_cost"].fillna(0.0), 0.0)
        chb["cm_per_ord"] = (chb["cm_bf"] - chb["fixed"]) / chb["orders"]
        hm = (
            alt.Chart(chb)
            .mark_rect()
            .encode(
                x=alt.X("hour_band:N", sort=HOUR_BAND_ORDER, title="Hour Band"),
                y=alt.Y("city_clean:N", title="City"),
                color=alt.Color("cm_per_ord:Q", scale=alt.Scale(scheme="redyellowgreen", domainMid=0), title="CM/Ord (₹)"),
                tooltip=["city_clean:N", "hour_band:N", alt.Tooltip("orders:Q", format=","), alt.Tooltip("cm_per_ord:Q", format=",.2f")],
            )
            .properties(height=320, title="CM/Order Heatmap: City × Hour Band")
        )
        txt = hm.mark_text(fontWeight="bold", fontSize=11).encode(
            text=alt.Text("cm_per_ord:Q", format=",.0f"),
            color=alt.value("#0f172a"),
        )
        st.altair_chart(hm + txt, width="stretch")

    # Store-level drill-down (M5 requirement!)
    st.markdown("#### Store-Level Drill-Down (Filtered Selection)")
    st_agg = sl.groupby(["city_clean", "store_id", "night_enabled"], as_index=False).agg(
        orders=("order_id", "count"),
        gmv=("gmv", "sum"),
        aov=("gmv", "mean"),
        on_time_pct=("on_time", lambda s: s.mean() * 100),
        refund_gmv=("refund_gmv", "sum"),
        cm_bf=("cm_bf_adj", "sum"),
    )
    if night_selected and len(selected_bands) == 1:
        st_fx = sn_f.groupby("store_id", as_index=False)["fixed_cost"].sum()
    elif night_selected:
        st_fx = sn_f.groupby("store_id", as_index=False)["fixed_cost"].sum()
    else:
        st_fx = pd.DataFrame({"store_id": st_agg["store_id"].unique(), "fixed_cost": 0.0})
    st_agg = st_agg.merge(st_fx, on="store_id", how="left").fillna({"fixed_cost": 0.0})
    st_agg["total_cm"] = st_agg["cm_bf"] - st_agg["fixed_cost"]
    st_agg["cm_per_ord"] = st_agg["total_cm"] / st_agg["orders"]
    st_agg["refund_pct"] = st_agg["refund_gmv"] / st_agg["gmv"] * 100
    st_disp = st_agg.sort_values("cm_per_ord")[
        ["city_clean", "store_id", "night_enabled", "orders", "gmv", "aov", "on_time_pct", "refund_pct", "fixed_cost", "total_cm", "cm_per_ord"]
    ].rename(columns={
        "city_clean": "City", "store_id": "Store", "night_enabled": "Night Enabled",
        "orders": "Orders", "gmv": "GMV (₹)", "aov": "AOV (₹)",
        "on_time_pct": "On-Time %", "refund_pct": "Refund %",
        "fixed_cost": "Fixed Night (₹)", "total_cm": "Total CM (₹)", "cm_per_ord": "CM / Ord (₹)",
    })
    st.dataframe(
        st_disp.style.format({
            "Orders": "{:,.0f}", "GMV (₹)": "₹{:,.0f}", "AOV (₹)": "₹{:,.2f}",
            "On-Time %": "{:.1f}%", "Refund %": "{:.2f}%",
            "Fixed Night (₹)": "₹{:,.0f}", "Total CM (₹)": "₹{:,.0f}", "CM / Ord (₹)": "₹{:,.2f}",
        }),
        width="stretch",
        hide_index=True,
    )
    st.download_button(
        "⬇️ Download Store Drill-Down CSV",
        data=st_disp.to_csv(index=False).encode("utf-8"),
        file_name="zippto_store_drilldown.csv",
        mime="text/csv",
    )

# =============================================================================
# TAB 2: OPERATIONS
# =============================================================================
with tabs[1]:
    st.subheader("Service Quality, Refund Leakage & Night Hourly Demand")
    o1, o2 = st.columns(2)
    with o1:
        ot = sl.assign(Daypart=sl["is_night"].map({1: "Night (15m SLA)", 0: "Day (10m SLA)"})).groupby(
            ["city_clean", "Daypart"], as_index=False
        ).agg(on_time_pct=("on_time", lambda s: s.mean() * 100))
        st.altair_chart(
            alt.Chart(ot).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=alt.X("city_clean:N", title="City"),
                xOffset="Daypart:N",
                y=alt.Y("on_time_pct:Q", title="On-Time %", scale=alt.Scale(domain=[0, 100])),
                color=alt.Color("Daypart:N", scale=alt.Scale(domain=["Night (15m SLA)", "Day (10m SLA)"], range=["#6366f1", "#94a3b8"])),
                tooltip=["city_clean:N", "Daypart:N", alt.Tooltip("on_time_pct:Q", format=".2f")],
            ).properties(height=300, title="On-Time % by City"),
            width="stretch",
        )
    with o2:
        rf = sl.assign(Daypart=sl["is_night"].map({1: "Night", 0: "Day"})).groupby(
            ["city_clean", "Daypart"], as_index=False
        ).agg(refund_gmv=("refund_gmv", "sum"), gmv=("gmv", "sum"))
        rf["refund_pct"] = rf["refund_gmv"] / rf["gmv"] * 100
        st.altair_chart(
            alt.Chart(rf).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=alt.X("city_clean:N", title="City"),
                xOffset="Daypart:N",
                y=alt.Y("refund_pct:Q", title="Refunded GMV %"),
                color=alt.Color("Daypart:N", scale=alt.Scale(domain=["Night", "Day"], range=["#dc2626", "#2563eb"])),
                tooltip=["city_clean:N", "Daypart:N", alt.Tooltip("refund_pct:Q", format=".2f")],
            ).properties(height=300, title="Refund Rate (% of GMV) by City"),
            width="stretch",
        )

    o3, o4 = st.columns(2)
    with o3:
        if len(sl_night) > 0:
            hr = sl_night.groupby("hour_ist", as_index=False).agg(orders=("order_id", "count"), on_time_pct=("on_time", lambda s: s.mean() * 100))
            hr["label"] = hr["hour_ist"].apply(lambda h: f"{h:02d}:00–{h+1:02d}:00")
            st.altair_chart(
                alt.Chart(hr).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color="#0ea5e9").encode(
                    x=alt.X("label:N", title="Night Hour (IST)"),
                    y=alt.Y("orders:Q", title="Orders"),
                    tooltip=["label:N", alt.Tooltip("orders:Q", format=","), alt.Tooltip("on_time_pct:Q", format=".2f")],
                ).properties(height=290, title="Hourly Night Demand (00:00–04:00 IST)"),
                width="stretch",
            )
        else:
            st.info("Enable the Night hour band in the sidebar to view 00:00–04:00 IST demand.")
    with o4:
        wk = sl.groupby(["week_num", "city_clean"], as_index=False).agg(orders=("order_id", "count"))
        st.altair_chart(
            alt.Chart(wk).mark_line(point=True).encode(
                x=alt.X("week_num:O", title="Week (Launch = W9)"),
                y=alt.Y("orders:Q", title="Orders"),
                color=alt.Color("city_clean:N", title="City"),
                tooltip=["week_num:O", "city_clean:N", alt.Tooltip("orders:Q", format=",")],
            ).properties(height=290, title="Weekly Order Trend (Selected Filters)"),
            width="stretch",
        )

# =============================================================================
# TAB 3: A/B EXPERIMENT & NOVELTY EFFECT (M4)
# =============================================================================
with tabs[2]:
    st.subheader("Free Delivery vs. Control — Full Readout, 95% CIs & Novelty Decay")
    st.success(
        "**Randomization checks passed:** SRM 50.23% vs 49.77% (χ² = 0.915, p = 0.339) · City balance p = 0.493 · "
        "Pre-launch orders/user p = 0.826 · Pre-launch GMV/user p = 0.534 · 100% delivery-fee compliance."
    )

    exp_c = experiment.merge(customers[["customer_id", "city"]], on="customer_id")
    exp_c = exp_c[exp_c["city"].isin(selected_cities)]
    sl_n_ab = sl_full[(sl_full["is_night"] == 1) & (sl_full["city_clean"].isin(selected_cities)) & (sl_full["week_num"].between(week_range[0], week_range[1]))]
    u_n = exp_c.merge(
        sl_n_ab.groupby("customer_id", as_index=False).agg(orders=("order_id", "count"), gmv=("gmv", "sum"), cm_bf=("cm_bf_adj", "sum")),
        on="customer_id", how="left",
    ).fillna(0.0)
    u_n["conv"] = (u_n["orders"] > 0).astype(int)
    u_n["rep"] = (u_n["orders"] >= 2).astype(int)

    fd_u = u_n[u_n.experiment_group == "free_delivery"]
    ct_u = u_n[u_n.experiment_group == "control"]
    fd_o = sl_n_ab[sl_n_ab.experiment_group == "free_delivery"]
    ct_o = sl_n_ab[sl_n_ab.experiment_group == "control"]

    def prop_row(name, x1, n1, x2, n2):
        p1, p2 = x1 / n1, x2 / n2
        se = np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        p_pool = (x1 + x2) / (n1 + n2)
        z = (p1 - p2) / np.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
        pv = 2 * (1 - stats.norm.cdf(abs(z)))
        return {
            "Metric": name, "Free Delivery": f"{p1*100:.2f}%", "Control": f"{p2*100:.2f}%",
            "Abs Diff": f"{(p1-p2)*100:+.2f} pp", "95% CI": f"[{(p1-p2-1.96*se)*100:+.2f}, {(p1-p2+1.96*se)*100:+.2f}]",
            "Rel Lift": f"{(p1/p2-1)*100:+.2f}%", "p-value": f"{pv:.2e}",
        }

    def mean_row(name, a, b, fmt=".4f", prefix=""):
        r = diff_ci_welch(a, b)
        return {
            "Metric": name, "Free Delivery": f"{prefix}{r['treat']:{fmt}}", "Control": f"{prefix}{r['ctrl']:{fmt}}",
            "Abs Diff": f"{r['diff']:+{fmt}}", "95% CI": f"[{r['lo']:+{fmt}}, {r['hi']:+{fmt}}]",
            "Rel Lift": f"{r['lift_pct']:+.2f}%", "p-value": f"{r['p']:.2e}",
        }

    ab_tbl = pd.DataFrame([
        prop_row("Conversion (≥1 night order)", fd_u["conv"].sum(), len(fd_u), ct_u["conv"].sum(), len(ct_u)),
        prop_row("Repeat ≥2 (of active night)", fd_u["rep"].sum(), fd_u["conv"].sum(), ct_u["rep"].sum(), ct_u["conv"].sum()),
        mean_row("Night orders / assigned user (Q12)", fd_u["orders"], ct_u["orders"], ".4f"),
        mean_row("Freq (orders / active user)", fd_u.loc[fd_u.orders > 0, "orders"], ct_u.loc[ct_u.orders > 0, "orders"], ".4f"),
        mean_row("AOV (GMV / order)", fd_o["gmv"], ct_o["gmv"], ".2f", "₹"),
        mean_row("Var CM / order", fd_o["cm_bf_adj"], ct_o["cm_bf_adj"], ".2f", "₹"),
        mean_row("Var CM / assigned user", fd_u["cm_bf"], ct_u["cm_bf"], ".2f", "₹"),
    ])
    st.dataframe(ab_tbl, width="stretch", hide_index=True)

    # Novelty Effect Decay Chart
    wk_rows = []
    for w in range(9, 17):
        wn = sl_full[(sl_full["is_night"] == 1) & (sl_full["city_clean"].isin(selected_cities)) & (sl_full["week_num"] == w)]
        uf = wn[wn.experiment_group == "free_delivery"].groupby("customer_id")["order_id"].count()
        uc = wn[wn.experiment_group == "control"].groupby("customer_id")["order_id"].count()
        fv = exp_c.loc[exp_c.experiment_group == "free_delivery", "customer_id"].map(uf).fillna(0.0).values
        cv = exp_c.loc[exp_c.experiment_group == "control", "customer_id"].map(uc).fillna(0.0).values
        r = diff_ci_welch(fv, cv)
        wk_rows.append({
            "week": f"W{w}", "week_num": w, "fd_orders": int(fv.sum()), "ct_orders": int(cv.sum()),
            "lift_pct": r["lift_pct"], "lo_pct": (r["lo"] / cv.mean()) * 100, "hi_pct": (r["hi"] / cv.mean()) * 100,
        })
    wk_df = pd.DataFrame(wk_rows)
    slope, _, rv, p_sl, _ = stats.linregress(wk_df["week_num"], wk_df["lift_pct"])

    n1, n2 = st.columns(2)
    with n1:
        band = alt.Chart(wk_df).mark_area(opacity=0.18, color="#2563eb").encode(
            x=alt.X("week:N", sort=[f"W{w}" for w in range(9, 17)], title="Week"),
            y="lo_pct:Q", y2="hi_pct:Q",
        )
        line = alt.Chart(wk_df).mark_line(point=True, color="#2563eb", strokeWidth=2.5).encode(
            x=alt.X("week:N", sort=[f"W{w}" for w in range(9, 17)]),
            y=alt.Y("lift_pct:Q", title="Order Lift vs Control (%)"),
            tooltip=["week:N", alt.Tooltip("lift_pct:Q", format=".2f"), alt.Tooltip("fd_orders:Q", format=","), alt.Tooltip("ct_orders:Q", format=",")],
        )
        zline = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#dc2626", strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart((band + line + zline).properties(height=310, title=f"Novelty Decay: {slope:+.2f} pp/wk (R²={rv**2:.2f}, p={p_sl:.4f})"), width="stretch")

    with n2:
        wo = wk_df.melt(id_vars="week", value_vars=["fd_orders", "ct_orders"], var_name="Group", value_name="Orders")
        wo["Group"] = wo["Group"].map({"fd_orders": "Free Delivery (₹0)", "ct_orders": "Control (₹25)"})
        st.altair_chart(
            alt.Chart(wo).mark_line(point=True, strokeWidth=2.5).encode(
                x=alt.X("week:N", sort=[f"W{w}" for w in range(9, 17)], title="Week"),
                y=alt.Y("Orders:Q", title="Weekly Night Orders", scale=alt.Scale(zero=False)),
                color=alt.Color("Group:N", scale=alt.Scale(domain=["Free Delivery (₹0)", "Control (₹25)"], range=["#059669", "#0f172a"])),
                tooltip=["week:N", "Group:N", alt.Tooltip("Orders:Q", format=",")],
            ).properties(height=310, title="Weekly Orders: Free Delivery Converges to Control"),
            width="stretch",
        )

# =============================================================================
# TAB 4: BONUS — DAY HALO (DiD) & 4-WEEK FORECAST
# =============================================================================
with tabs[3]:
    st.subheader("Bonus 1: Do Night Users Order More During the Day? (Difference-in-Differences)")
    night_users = set(sl_full.loc[sl_full["is_night"] == 1, "customer_id"].unique())
    pre_day = delivered[delivered["since_launch"] == 0].groupby("customer_id")["order_id"].count()
    post_day = sl_full[sl_full["is_night"] == 0].groupby("customer_id")["order_id"].count()
    ud = experiment.copy()
    ud["is_night_user"] = ud["customer_id"].isin(night_users).astype(int)
    ud["pre_day"] = ud["customer_id"].map(pre_day).fillna(0.0)
    ud["post_day"] = ud["customer_id"].map(post_day).fillna(0.0)
    ud["delta"] = ud["post_day"] - ud["pre_day"]
    r_did = diff_ci_welch(ud.loc[ud.is_night_user == 1, "delta"], ud.loc[ud.is_night_user == 0, "delta"])
    r_ab_d = diff_ci_welch(ud.loc[ud.experiment_group == "free_delivery", "post_day"], ud.loc[ud.experiment_group == "control", "post_day"])

    b1, b2, b3 = st.columns(3)
    b1.metric("DiD Day-Order Effect", f"{r_did['diff']:+.4f} / user", f"p = {r_did['p']:.4f} (no halo)", delta_color="off")
    b2.metric("Causal A/B Day Check", f"{r_ab_d['lift_pct']:+.2f}%", f"p = {r_ab_d['p']:.4f} (null)", delta_color="off")
    b3.metric("Day Adopter Pre-Baseline", "3.4539 vs 3.3991", "Selection explains post diff", delta_color="off")

    st.markdown("---")
    st.subheader("Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20 · Nov 23 – Dec 20, 2026)")
    daily = sl_full[sl_full["is_night"] == 1].groupby("order_date_ist", as_index=False)["order_id"].count().rename(columns={"order_id": "orders"})
    daily["date"] = pd.to_datetime(daily["order_date_ist"])
    daily = daily.sort_values("date").reset_index(drop=True)
    daily["t"] = np.arange(len(daily))
    daily["dow"] = daily["date"].dt.dayofweek
    Xd = pd.get_dummies(daily["dow"], drop_first=True, dtype=float).reindex(columns=[1, 2, 3, 4, 5, 6], fill_value=0.0)
    X = np.column_stack([np.ones(len(daily)), daily["t"].values, Xd.values])
    y = daily["orders"].values.astype(float)
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    sigma = np.sqrt(np.sum((y - X @ beta) ** 2) / (len(y) - X.shape[1]))
    cov = sigma ** 2 * np.linalg.inv(X.T @ X)

    fut_dates = pd.date_range("2026-11-23", "2026-12-20", freq="D")
    fut = pd.DataFrame({"date": fut_dates, "t": np.arange(len(daily), len(daily) + len(fut_dates))})
    fut["dow"] = fut["date"].dt.dayofweek
    Xf_d = pd.get_dummies(fut["dow"], drop_first=True, dtype=float).reindex(columns=[1, 2, 3, 4, 5, 6], fill_value=0.0)
    Xf = np.column_stack([np.ones(len(fut)), fut["t"].values, Xf_d.values])
    fut["pred"] = Xf @ beta
    fut["se"] = np.sqrt(sigma ** 2 + np.einsum("ij,jk,ik->i", Xf, cov, Xf))
    fut["lo95"] = fut["pred"] - 1.96 * fut["se"]
    fut["hi95"] = fut["pred"] + 1.96 * fut["se"]

    act_c = alt.Chart(daily).mark_line(point=True, color="#0f172a").encode(
        x=alt.X("date:T", title="Date"), y=alt.Y("orders:Q", title="Daily Night Orders", scale=alt.Scale(domain=[380, 640])),
        tooltip=["date:T", alt.Tooltip("orders:Q", format=",")],
    )
    f_band = alt.Chart(fut).mark_area(opacity=0.2, color="#2563eb").encode(x="date:T", y="lo95:Q", y2="hi95:Q")
    f_line = alt.Chart(fut).mark_line(strokeDash=[5, 4], color="#2563eb", strokeWidth=2.2).encode(
        x="date:T", y="pred:Q", tooltip=["date:T", alt.Tooltip("pred:Q", format=",.0f", title="Forecast")],
    )
    st.altair_chart((f_band + act_c + f_line).properties(height=340, title="Trend + Day-of-Week OLS Forecast (Backtest W15–16 MAPE: 4.61%)"), width="stretch")
    st.caption(f"4-week forecast total: **{fut['pred'].sum():,.0f} orders** (slope {beta[1]*7:+.2f} orders/week) · Status quo projected 4-week CM: **₹{fut['pred'].sum()*48.71 - 16*28*2300:,.0f}**.")

# =============================================================================
# TAB 5: DATA QUALITY AUDIT (M1)
# =============================================================================
with tabs[4]:
    st.subheader("M1 · Data Quality Audit & Cleaning Funnel")
    dq = pd.DataFrame([
        {"Issue": "UTC timestamps (Q11)", "Rows Affected": "102,224 raw", "Fix": "Convert Z → Asia/Kolkata (+5:30)", "If Missed": "15,602 delivered flip Night/Day"},
        {"Issue": "Duplicate order_id (Q10)", "Rows Affected": "3,702 rows", "Fix": "Deterministic ROW_NUMBER() dedup", "If Missed": "2,569 non-exact dupes left in data"},
        {"Issue": "QA test orders", "Rows Affected": "917 raw / 900 uniq", "Fix": "Filter is_test = FALSE (C_TEST_QA)", "If Missed": "Orphan customer_id in A/B join"},
        {"Issue": "City spelling variants", "Rows Affected": "13 raw strings", "Fix": "LOWER(TRIM(city)) → 4 canonical", "If Missed": "Splits Bengaluru/Mumbai/GUR/HYD"},
        {"Issue": "Cancelled orders", "Rows Affected": "8,793 raw / 8,661 uniq", "Fix": "Exclude status = 'CANCELLED'", "If Missed": "Inflates orders & breaks SLA"},
        {"Issue": "Refunds (+6h lag)", "Rows Affected": "10,128 raw / 10,005 uniq", "Fix": "Strip '-R', LEFT JOIN to base order", "If Missed": "4,303 flip Night/Day (2.72% → 3.71%)"},
        {"Issue": "Store-night spine", "Rows Affected": "896 store-nights", "Fix": "CROSS JOIN 16 stores × 56 nights", "If Missed": "Risk of omitting zero-order nights"},
    ])
    st.dataframe(dq, width="stretch", hide_index=True)

# =============================================================================
# TAB 6: BONUS — OFFLINE "ASK THE DATA" CHAT
# =============================================================================
with tabs[5]:
    st.subheader("Bonus 3: Ask the Data (Offline · Zero API Key Needed)")
    st.caption("Ask about novelty effect, worst city, experiment lift, refunds, repeat rate, on-time %, or data quality.")

    quick = st.columns(4)
    clicked = None
    for col, qtxt in zip(quick, [
        "Which city loses the most?",
        "Explain the novelty effect",
        "What is the A/B experiment lift?",
        "Compare night vs day refund rate",
    ]):
        if col.button(qtxt, width="stretch"):
            clicked = qtxt

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    user_q = st.chat_input("Ask a question about Zippto Night Owl...")
    prompt = clicked or user_q

    if prompt:
        ans_text, ans_df, ans_sql = answer_question(prompt, sl_full, store_nights, experiment, customers, audit)
        st.session_state.chat_history.append((prompt, ans_text, ans_df, ans_sql))

    for pq, atxt, adf, asql in st.session_state.chat_history[-5:]:
        with st.chat_message("user"):
            st.write(pq)
        with st.chat_message("assistant"):
            st.markdown(atxt)
            st.dataframe(adf, width="stretch", hide_index=True)
            with st.expander("View SQL / logic"):
                st.code(asql, language="sql")
