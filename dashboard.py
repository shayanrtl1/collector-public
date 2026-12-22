# dashboard.py — coin_one // DEEP FIELD OBSERVATORY v3 (read-only)
import asyncio, os, json
from urllib.parse import urlparse, unquote
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
from dotenv import load_dotenv

load_dotenv()
st.set_page_config(page_title="coin_one • Deep Field", page_icon="🛰️", layout="wide",
                   initial_sidebar_state="expanded")
PAL = ["#22d3ee", "#fbbf24", "#f472b6", "#34d399", "#60a5fa", "#a78bfa", "#a3e635", "#f87171"]
INK, SURF, LINE, TXT, MUT = "#070b18", "#0e1526", "#1d2a4a", "#eaf2ff", "#8fa3c8"
FIX_CUTOFF = pd.Timestamp("2026-12-20", tz="utc")

st.markdown(f"""
<style>
.stApp{{background:radial-gradient(1100px 520px at 88% -12%,rgba(34,211,238,.12),transparent 60%),
 radial-gradient(900px 480px at -12% 112%,rgba(244,114,182,.10),transparent 60%),{INK};}}
header[data-testid="stHeader"]{{background:transparent;}}
.block-container{{padding-top:1rem;max-width:1500px;}}
h1,h2,h3{{color:{TXT};}}
.hero{{background:linear-gradient(92deg,#22d3ee,#a78bfa 48%,#f472b6 82%,#fbbf24);
 -webkit-background-clip:text;background-clip:text;color:transparent;font-weight:900;font-size:2.2rem;margin:0;}}
.sub{{color:{MUT};margin:.15rem 0 .8rem;}}
.kpi{{background:linear-gradient(165deg,rgba(34,211,238,.10),rgba(14,21,38,.92));border:1px solid {LINE};
 border-radius:16px;padding:14px 16px;position:relative;overflow:hidden;}}
.kpi:after{{content:"";position:absolute;inset:0 0 auto auto;width:70px;height:70px;
 background:radial-gradient(circle,rgba(34,211,238,.25),transparent 70%);}}
.kpi .v{{font-size:1.7rem;font-weight:900;color:{TXT};}}
.kpi .l{{color:{MUT};font-size:.72rem;text-transform:uppercase;letter-spacing:.8px;}}
.badge{{display:inline-block;padding:3px 12px;border-radius:999px;font-size:.74rem;border:1px solid {LINE};
 color:#9fd8ff;background:rgba(34,211,238,.10);margin-right:6px;}}
.card{{background:{SURF};border:1px solid {LINE};border-radius:16px;padding:14px;}}
[data-testid="stSidebar"]{{background:#0a1020;border-right:1px solid {LINE};}}
*::-webkit-scrollbar{{width:10px;height:10px;}}
*::-webkit-scrollbar-track{{background:{INK};}}
*::-webkit-scrollbar-thumb{{background:linear-gradient(#22d3ee,#a78bfa);border-radius:8px;border:2px solid {INK};}}
*::-webkit-scrollbar-thumb:hover{{background:linear-gradient(#f472b6,#fbbf24);}}
.stTabs [data-baseweb="tab-list"]{{gap:6px;flex-wrap:wrap;}}
.stTabs [data-baseweb="tab"]{{background:{SURF};border:1px solid {LINE};border-radius:10px;color:{MUT};}}
.stTabs [aria-selected="true"]{{background:linear-gradient(90deg,rgba(34,211,238,.22),rgba(167,139,250,.22));color:{TXT};}}
.up{{color:#34d399;}}.dn{{color:#f87171;}}
</style>""", unsafe_allow_html=True)


def _pj(x):
    if isinstance(x, dict): return x
    if isinstance(x, str):
        try: return json.loads(x)
        except Exception: return {}
    return {}


async def _fetch():
    import asyncpg
    u = os.getenv("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    p = urlparse(u)
    c = await asyncpg.connect(host=p.hostname, port=p.port or 5432, user=unquote(p.username or ""),
                              password=unquote(p.password or ""), database=p.path.lstrip("/"),
                              ssl="require", timeout=30)
    sig = [dict(r) for r in await c.fetch("""SELECT decision_id,symbol,chain_id,status,evaluation_stage,
        decision_at,price_usd_t0,liquidity_usd_t0,top10_holders_pct,holder_count,holder_data_status,
        holder_data_source,data_quality_status,reject_reasons,features_vector,price_change_1h_t0,
        pair_age_minutes,token_id FROM signals ORDER BY decision_at DESC LIMIT 4000""")]
    out = [dict(r) for r in await c.fetch("""SELECT decision_id,outcome_status,sampled_mfe_pct,
        sampled_mae_pct,coverage_ratio,coverage_quality,observed_ticks,expected_ticks,
        artifact_ticks_excluded,price_scale_suspect,entry_reference_price
        FROM outcomes WHERE horizon_minutes=2880""")]
    size = await c.fetchval("SELECT pg_size_pretty(pg_database_size(current_database()))")
    sizes = [dict(r) for r in await c.fetch("""SELECT c.relname t, pg_total_relation_size(c.oid) b
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE c.relkind='r' AND n.nspname='public' ORDER BY b DESC LIMIT 10""")]
    td = [dict(r) for r in await c.fetch("""SELECT date_trunc('day',observed_at) d, COUNT(*) n
        FROM price_ticks WHERE observed_at>now()-interval '7 days' GROUP BY 1 ORDER BY 1""")]
    rc = [dict(r) for r in await c.fetch("""SELECT date_trunc('hour',calculated_at) h, COUNT(*) n
        FROM outcomes WHERE calculated_at>now()-interval '24 hours' GROUP BY 1 ORDER BY 1""")]
    await c.close(); return sig, out, size, dict(sizes=sizes, td=td, rc=rc)


def _demo():
    rng = np.random.default_rng(7); now = datetime.now(timezone.utc)
    chains = ["solana", "bsc", "ethereum", "base"]; rows = []
    for i in range(900):
        ch = rng.choice(chains, p=[.62, .2, .12, .06])
        rows.append(dict(decision_id=f"d{i}", symbol=f"TKN{i:03d}", chain_id=ch,
            status=rng.choice(["APPROVED", "REJECTED", "UNVERIFIED"], p=[.08, .6, .32]),
            evaluation_stage="T0", decision_at=now - timedelta(hours=float(rng.uniform(0, 960))),
            price_usd_t0=float(10 ** rng.uniform(-6, -1)), liquidity_usd_t0=float(rng.lognormal(8, 1.4)),
            top10_holders_pct=None if rng.random() < .3 else float(rng.uniform(2, 99)),
            holder_count=int(rng.lognormal(5, 1.2)), holder_data_status="OK",
            holder_data_source="helius" if ch == "solana" else "goplus", data_quality_status="COMPLETE",
            reject_reasons=[], features_vector={}, price_change_1h_t0=float(rng.normal(0, 40)),
            pair_age_minutes=float(rng.uniform(1, 300)), token_id=f"t{i % 300}"))
    s = pd.DataFrame(rows)
    o = pd.DataFrame([dict(decision_id=r["decision_id"],
        outcome_status=rng.choice(["FINAL", "PROVISIONAL", "NO_VALID_PRICE_TICKS"], p=[.7, .2, .1]),
        sampled_mfe_pct=float(rng.lognormal(3, 1.3)), sampled_mae_pct=-float(rng.lognormal(2.5, 1.2)),
        coverage_ratio=float(rng.uniform(.4, 1)), coverage_quality="MEASURED",
        observed_ticks=int(rng.integers(20, 288)), expected_ticks=289,
        artifact_ticks_excluded=int(rng.integers(0, 4)), price_scale_suspect=bool(rng.random() < .05),
        entry_reference_price=r["price_usd_t0"]) for r in rows])
    h = dict(sizes=[dict(t="price_ticks", b=142e6), dict(t="signals", b=6e6), dict(t="outcomes", b=2e6)],
             td=[dict(d=now - timedelta(days=i), n=int(rng.integers(20000, 60000))) for i in range(7, 0, -1)],
             rc=[dict(h=now - timedelta(hours=i), n=int(rng.integers(3, 14))) for i in range(24, 0, -1)])
    return s, o, "212 MB (demo)", h


@st.cache_data(ttl=120, show_spinner=False)
def get_data():
    try:
        s, o, z, h = asyncio.run(_fetch()); return pd.DataFrame(s), pd.DataFrame(o), z, h, "LIVE"
    except Exception:
        s, o, z, h = _demo(); return s, o, z, h, "DEMO"


@st.cache_data(ttl=90, show_spinner=False)
def get_series(ids, mode):
    ids = list(ids)
    if mode == "DEMO":
        out = {}
        for t in ids:
            rng = np.random.default_rng(abs(hash(t)) % 2**32)
            p = 1e-4 * np.exp(np.cumsum(rng.normal(0, .07, 288)))
            out[t] = pd.DataFrame(dict(observed_at=pd.date_range(end=datetime.now(timezone.utc),
                          periods=288, freq="10min"), price_usd=p,
                          liquidity_usd=np.abs(rng.normal(5e4, 2e4, 288))))
        return out
    import asyncpg
    async def q():
        u = os.getenv("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
        p = urlparse(u)
        c = await asyncpg.connect(host=p.hostname, port=p.port or 5432, user=unquote(p.username or ""),
                                  password=unquote(p.password or ""), database=p.path.lstrip("/"),
                                  ssl="require", timeout=30)
        r = await c.fetch("""SELECT token_id,observed_at,price_usd,liquidity_usd FROM price_ticks
            WHERE token_id = ANY($1::uuid[]) AND price_usd>0 ORDER BY observed_at""", ids)
        await c.close(); return [dict(x) for x in r]
    df = pd.DataFrame(asyncio.run(q()))
    return {t: g.sort_values("observed_at") for t, g in df.groupby("token_id")} if len(df) else {}


def trailing(series, dist, act, fee, slip):
    p = series.price_usd.to_numpy()
    if len(p) < 3: return None
    entry = p[0]; peak = entry; armed = False
    for x in p[1:]:
        peak = max(peak, x)
        if not armed and peak >= entry * (1 + act / 100): armed = True
        if armed and x <= peak * (1 - dist / 100):
            return (x / entry - 1) * 100 - fee - slip
    return (p[-1] / entry - 1) * 100 - fee - slip


sig, out, dbsize, health, mode = get_data()
sig["decision_at"] = pd.to_datetime(sig["decision_at"], utc=True)
df = sig.merge(out, on="decision_id", how="left")
for col in ["sampled_mfe_pct", "sampled_mae_pct", "coverage_ratio", "top10_holders_pct",
            "liquidity_usd_t0", "holder_count"]:
    if col not in df: df[col] = np.nan

st.sidebar.markdown("## 🛰️ coin_one")
st.sidebar.markdown(f'<span class="badge">{mode}</span><span class="badge">{dbsize}</span>', unsafe_allow_html=True)
if st.sidebar.button("🔄 Refresh", use_container_width=True):
    get_data.clear(); get_series.clear(); st.rerun()
chains = st.sidebar.multiselect("Chain", sorted(df.chain_id.unique()), default=sorted(df.chain_id.unique()))
status = st.sidebar.multiselect("Status", ["APPROVED", "REJECTED", "UNVERIFIED"],
                                default=["APPROVED", "REJECTED", "UNVERIFIED"])
stage = st.sidebar.selectbox("Stage", ["ALL", "T0", "T10", "T30"])
search = st.sidebar.text_input("Search symbol", "")
t10 = st.sidebar.slider("Top-10 %", 0.0, 100.0, (0.0, 100.0))
minliq = st.sidebar.number_input("Min liquidity $", 0, 10_000_000, 0, step=1000)
mincov = st.sidebar.slider("Min coverage", 0.0, 1.0, 0.0)
palname = st.sidebar.selectbox("Palette", ["Observatory", "Sunset", "Aurora"])
PAL = {"Observatory": PAL, "Sunset": ["#fbbf24", "#f87171", "#f472b6", "#a78bfa", "#60a5fa", "#34d399", "#a3e635", "#22d3ee"],
       "Aurora": ["#34d399", "#22d3ee", "#60a5fa", "#a78bfa", "#f472b6", "#fbbf24", "#a3e635", "#f87171"]}[palname]
st.sidebar.markdown("### 💾 Saved views")
if "views" not in st.session_state: st.session_state.views = {}
vn = st.sidebar.text_input("View name", "")
if st.sidebar.button("Save current", use_container_width=True) and vn:
    st.session_state.views[vn] = dict(chains=chains, status=status, stage=stage, search=search)
if st.session_state.views:
    pk = st.sidebar.selectbox("Load", list(st.session_state.views))
    a, b = st.sidebar.columns(2)
    if a.button("Load"): st.session_state["_load"] = st.session_state.views[pk]; st.rerun()
    if b.button("Delete"): st.session_state["_undo"] = (pk, st.session_state.views.pop(pk)); st.rerun()
if st.session_state.get("_undo"):
    n, v = st.session_state["_undo"]
    if st.sidebar.button(f"↩️ undo {n}"): st.session_state.views[n] = v; st.session_state["_undo"] = None; st.rerun()

f = df[df.chain_id.isin(chains) & df.status.isin(status)].copy()
if stage != "ALL": f = f[f.evaluation_stage == stage]
if search: f = f[f.symbol.str.contains(search, case=False, na=False)]
f = f[(f.top10_holders_pct.isna()) | (f.top10_holders_pct.between(*t10))]
f = f[f.liquidity_usd_t0 >= minliq]
f = f[(f.coverage_ratio.isna()) | (f.coverage_ratio >= mincov)]

st.markdown('<p class="hero">coin_one // Deep Field Observatory</p>', unsafe_allow_html=True)
st.markdown('<p class="sub">Read-only research console · signals · outcomes · trailing-stop · data quality · resources</p>',
            unsafe_allow_html=True)
k = st.columns(6); appr = (f.status == "APPROVED").sum()
for c, (l, v) in zip(k, [("Decisions", f"{len(f):,}"), ("Approved", f"{appr:,}"),
        ("Median MFE", f"{f.sampled_mfe_pct.median():.0f}%"), ("Median MAE", f"{f.sampled_mae_pct.median():.0f}%"),
        ("Coverage", f"{f.coverage_ratio.median():.2f}"), ("DB size", dbsize)]):
    c.markdown(f'<div class="kpi"><div class="l">{l}</div><div class="v">{v}</div></div>', unsafe_allow_html=True)

tabs = st.tabs(["📊 Overview", "🔎 Signals", "🎯 Outcomes", "🧪 Trailing-Stop", "🩺 Data Quality",
                "🌌 Universe", "📈 Price", "🖥️ Health"])

with tabs[0]:
    a, b = st.columns(2)
    daily = f.assign(day=f.decision_at.dt.date).groupby(["day", "status"]).size().reset_index(name="n")
    a.plotly_chart(px.bar(daily, x="day", y="n", color="status", color_discrete_sequence=PAL,
        title="Decisions / day"), use_container_width=True)
    b.plotly_chart(px.pie(f, names="status", hole=.55, color_discrete_sequence=PAL, title="Status mix"),
                   use_container_width=True)
    c, d = st.columns(2)
    c.plotly_chart(px.pie(f, names="chain_id", hole=.5, color_discrete_sequence=PAL, title="Chain share"),
                   use_container_width=True)
    d.plotly_chart(px.histogram(f.dropna(subset=["coverage_ratio"]), x="coverage_ratio", nbins=30,
        color_discrete_sequence=[PAL[0]], title="Coverage"), use_container_width=True)

with tabs[1]:
    show = f[["symbol", "chain_id", "status", "evaluation_stage", "decision_at", "liquidity_usd_t0",
              "top10_holders_pct", "holder_count", "sampled_mfe_pct", "sampled_mae_pct",
              "coverage_ratio"]].sort_values("decision_at", ascending=False)
    st.dataframe(show, use_container_width=True, height=380)
    st.download_button("⬇️ Export CSV", show.to_csv(index=False).encode(), "signals.csv", "text/csv")
    pick = st.selectbox("Inspect", show.symbol.tolist())
    if pick:
        r = f[f.symbol == pick].iloc[0]
        a, b = st.columns([1, 1])
        a.json(_pj(r.features_vector) or {"note": "no features"})
        b.write({"reject_reasons": r.reject_reasons, "holder_source": r.holder_data_source,
                 "quality": r.data_quality_status, "scale_suspect": bool(r.price_scale_suspect)})
        tk = get_series([r.token_id], mode).get(r.token_id)
        if tk is not None and len(tk):
            fig = px.line(tk, x="observed_at", y="price_usd", log_y=True, color_discrete_sequence=[PAL[0]])
            if pd.notna(r.entry_reference_price):
                fig.add_hline(y=r.entry_reference_price, line_dash="dot", line_color=PAL[1],
                              annotation_text="entry")
            b.plotly_chart(fig, use_container_width=True)

with tabs[2]:
    a, b = st.columns(2)
    sc = f.dropna(subset=["sampled_mfe_pct", "sampled_mae_pct"])
    a.plotly_chart(px.scatter(sc, x="sampled_mae_pct", y="sampled_mfe_pct", color="chain_id",
        color_discrete_sequence=PAL, log_y=True, title="MFE vs MAE"), use_container_width=True)
    band = pd.cut(sc.sampled_mfe_pct, [-100, 50, 100, 400, 1e9], labels=["<50", "50-100", "100-400", "400+"])
    b.plotly_chart(px.histogram(band.astype(str), color_discrete_sequence=[PAL[1]], title="MFE bands"),
                   use_container_width=True)
    st.plotly_chart(px.pie(f, names="coverage_quality", hole=.5, color_discrete_sequence=PAL,
        title="Coverage quality"), use_container_width=True)

with tabs[3]:
    st.markdown("#### 🧪 Trailing-Stop research (exploratory)")
    ctl = st.columns(8)
    dist = ctl[0].slider("Trail %", 5, 60, 30); act = ctl[1].slider("Activate %", 0, 100, 0)
    fee = ctl[2].slider("Fee %", 0.0, 2.0, .3); slip = ctl[3].slider("Slippage %", 0.0, 3.0, .5)
    nsmp = ctl[4].slider("Sample", 20, 120, 60); seed = ctl[5].number_input("Seed", 0, 9999, 7)
    preset = ctl[6].selectbox("Preset", ["custom", "TS-20", "TS-30", "TS-40", "TS-50"])
    if preset != "custom": dist = int(preset.split("-")[1])
    if ctl[7].button("🎲"): st.session_state["_rs"] = int(np.random.randint(0, 9999)); st.rerun()
    seed = st.session_state.get("_rs", seed)
    pool = f.dropna(subset=["sampled_mfe_pct"]).token_id.dropna().unique().tolist()
    rng = np.random.default_rng(seed)
    sample = rng.choice(pool, size=min(nsmp, len(pool)), replace=False).tolist() if pool else []
    series = get_series(sample, mode)
    res = {p: [] for p in ["TS-20", "TS-30", "TS-40", "TS-50", "Hold"]}
    for t, s in series.items():
        for p in res:
            d = 100 if p == "Hold" else int(p.split("-")[1])
            r = trailing(s, d, act, fee, slip)
            if r is not None: res[p].append(r)
    summ = pd.DataFrame([dict(policy=p, mean=np.mean(v) if v else 0,
        win=np.mean([x > 0 for x in v]) * 100 if v else 0, n=len(v)) for p, v in res.items()])
    a, b = st.columns(2)
    a.plotly_chart(px.bar(summ, x="policy", y="mean", color="policy", color_discrete_sequence=PAL,
        title="Mean net return %"), use_container_width=True)
    b.plotly_chart(px.bar(summ, x="policy", y="win", color="policy", color_discrete_sequence=PAL,
        title="Win rate %"), use_container_width=True)
    st.dataframe(summ, use_container_width=True)
    st.download_button("⬇️ Export sim", summ.to_csv(index=False).encode(), "trailing_sim.csv", "text/csv")
    st.caption("Sample-based & exploratory. Not evidence of a profitable strategy.")

with tabs[4]:
    fake = f[(f.top10_holders_pct == 0) & (f.holder_count.isna())]
    hist = fake[fake.decision_at < FIX_CUTOFF].groupby("chain_id").size()
    new = fake[fake.decision_at >= FIX_CUTOFF].groupby("chain_id").size()
    a, b = st.columns(2)
    a.plotly_chart(px.bar(hist, color_discrete_sequence=[PAL[7]], title="Fake zeros — historical (pre-fix)"),
                   use_container_width=True)
    b.plotly_chart(px.bar(new if len(new) else pd.Series([0], index=["none"]),
        color_discrete_sequence=[PAL[3]], title="Fake zeros — NEW (post-fix, should be 0)"),
        use_container_width=True)
    c, d, e = st.columns(3)
    c.metric("No-ticks", int((f.outcome_status == "NO_VALID_PRICE_TICKS").sum()))
    d.metric("Scale-suspect", int(f.price_scale_suspect.fillna(False).sum()))
    e.metric("New fake zeros", int(len(fake[fake.decision_at >= FIX_CUTOFF])))
    st.plotly_chart(px.histogram(f.dropna(subset=["top10_holders_pct"]), x="top10_holders_pct",
        nbins=40, color_discrete_sequence=[PAL[0]], title="Top-10 concentration"), use_container_width=True)

with tabs[5]:
    a, b = st.columns(2)
    a.plotly_chart(px.pie(f, names="chain_id", hole=.5, color_discrete_sequence=PAL, title="Universe by chain"),
                   use_container_width=True)
    b.plotly_chart(px.scatter(f.dropna(subset=["holder_count", "top10_holders_pct"]), x="holder_count",
        y="top10_holders_pct", color="chain_id", color_discrete_sequence=PAL, log_x=True,
        title="Holders vs concentration"), use_container_width=True)
    st.info("Discovery = DexScreener token-profiles feed. Universe B (pool-creation) pending.")

with tabs[6]:
    sym = st.selectbox("Token", sorted(f.symbol.unique()))
    if sym:
        r = f[f.symbol == sym].iloc[0]
        tk = get_series([r.token_id], mode).get(r.token_id)
        if tk is not None and len(tk):
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=tk.observed_at, y=tk.price_usd, name="price",
                                     line=dict(color=PAL[0], width=2)))
            if "liquidity_usd" in tk:
                fig.add_trace(go.Scatter(x=tk.observed_at, y=tk.liquidity_usd, name="liq", yaxis="y2",
                                         line=dict(color=PAL[1], width=1, dash="dot")))
            fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
                              plot_bgcolor="rgba(0,0,0,0)", height=420, yaxis=dict(type="log", title="price"),
                              yaxis2=dict(overlaying="y", side="right", title="liq"),
                              legend=dict(orientation="h"))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.warning("No ticks.")

with tabs[7]:
    a, b = st.columns(2)
    sz = pd.DataFrame(health["sizes"]); sz["MB"] = sz.b / 1e6
    a.plotly_chart(px.bar(sz, x="t", y="MB", color_discrete_sequence=PAL, title="Table sizes (MB)"),
                   use_container_width=True)
    td = pd.DataFrame(health["td"])
    b.plotly_chart(px.bar(td, x="d", y="n", color_discrete_sequence=[PAL[0]], title="Ticks / day (7d)"),
                   use_container_width=True)
    rc = pd.DataFrame(health["rc"])
    st.plotly_chart(px.line(rc, x="h", y="n", color_discrete_sequence=[PAL[3]],
        title="Outcome recomputes / hour (24h) — lower is better"), use_container_width=True)
    st.caption("Egress proxy: recomputes/hr. DB size shown in header. Retention/archive pending.")