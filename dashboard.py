# dashboard.py
"""
Generate a self-contained, INTERACTIVE HTML dashboard for the Store Close Report.

Python fetches the latest month, generates AI insights once, and embeds the rows
as JSON. The page renders KPI tiles, charts, and the table in the browser, with
live filters (date range + store) that recompute everything client-side.

Light theme by default with a dark toggle. No external dependencies; works offline.
"""
import os
import re
import json
import html
import argparse
import webbrowser
from datetime import datetime

import pandas as pd

from src.data_loaded import DataLoader
from src.ai_insights import generate_insights

# Opening / closing outcomes as ordered severity scales (best -> critical).
OPEN_OUTCOMES = [
    ("OnTime", "ontime", "✔"),
    ("Open", "opened", "●"),
    ("Opened Late", "late", "▲"),
    ("Did not open register", "didnotopen", "✖"),
]
CLOSE_OUTCOMES = [
    ("OnTime", "ontime", "✔"),
    ("Closed", "closed", "●"),
    ("Closed Early", "early", "▲"),
    ("AutoPunchout", "auto", "◆"),
    ("Did not close register", "didnot", "✖"),
]


def esc(x):
    return html.escape(str(x))


# Icon + accent colour for each known AI-insight section.
INSIGHT_SECTIONS = {
    "opening & closing compliance summary": ("📊", "#2a78d6"),
    "stores to watch": ("🏬", "#eb6834"),
    "people of concern": ("👥", "#4a3aa7"),
    "revenue & risk": ("⚠️", "#d03b3b"),
    "trends & patterns": ("📈", "#1baf7a"),
    "recommended actions": ("✅", "#0ca30c"),
}


def _md_inline(s):
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(s))


def insights_to_cards(text):
    """Render the AI markdown (## headings + '- ' bullets) as section cards."""
    sections, cur = [], None
    for line in text.splitlines():
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("## "):
            cur = {"title": line[3:].strip(), "items": []}
            sections.append(cur)
        elif line.startswith("- "):
            if cur is None:
                cur = {"title": "Insights", "items": []}
                sections.append(cur)
            cur["items"].append(("li", line[2:]))
        else:
            if cur is None:
                cur = {"title": "Insights", "items": []}
                sections.append(cur)
            cur["items"].append(("p", line))
    if not sections:
        return "<p class='empty'>No insights available.</p>"

    cards = []
    for s in sections:
        key = s["title"].lower().strip()
        icon, acc = INSIGHT_SECTIONS.get(key, ("💡", "#2a78d6"))
        lis = [_md_inline(t) for k, t in s["items"] if k == "li"]
        ps = [_md_inline(t) for k, t in s["items"] if k == "p"]
        body = "".join(f"<p>{p}</p>" for p in ps)
        if lis:
            body += "<ul>" + "".join(f"<li>{x}</li>" for x in lis) + "</ul>"
        cards.append(
            f'<div class="ins-card" style="--acc:{acc}">'
            f'<div class="ins-head"><span class="ins-icon">{icon}</span>'
            f'<h3>{esc(s["title"])}</h3></div>{body}</div>'
        )
    return f'<div class="ins-grid">{"".join(cards)}</div>'


def build_html(df, insights_md, insights_period, default_from, default_to):
    # Embed rows as JSON (NaN -> None, Decimals/other -> str via default).
    safe = df.astype(object).where(pd.notna(df), None)
    records = safe.to_dict("records")
    data_json = json.dumps(records, ensure_ascii=False, default=str).replace("</", "<\\/")
    # "Location" (store name) is used only to drive the filter, not shown as a
    # table column, so keep it in the embedded data (DATA) but drop it from the
    # displayed/exported columns (COLS).
    cols_json = json.dumps([c for c in df.columns if c != "Location"])
    loc_col = "Location" if "Location" in df.columns else "Store"
    locations = sorted(s for s in df[loc_col].dropna().unique().tolist())
    locations_json = json.dumps(locations).replace("</", "<\\/")
    loc_field_json = json.dumps(loc_col)
    open_outcomes_json = json.dumps(
        [{"label": l, "cls": c, "glyph": g} for l, c, g in OPEN_OUTCOMES]
    )
    close_outcomes_json = json.dumps(
        [{"label": l, "cls": c, "glyph": g} for l, c, g in CLOSE_OUTCOMES]
    )
    iso_dates = sorted({str(d).replace("/", "-") for d in df["Date"].dropna().unique()})
    dmin, dmax = (iso_dates[0], iso_dates[-1]) if iso_dates else ("", "")
    # Default view (max date by default); clamp into the loaded range.
    def_from = default_from or dmax
    def_to = default_to or dmax

    period = f"{dmin} → {dmax}"
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    _dtmax = datetime.strptime(dmax, "%Y-%m-%d") if dmax else None
    if _dtmax:
        title_range = (f"{_dtmax.replace(day=1).strftime('%d %B %Y')} "
                       f"to {_dtmax.strftime('%d %B %Y')}")
    else:
        title_range = insights_period
    insights_html = insights_to_cards(insights_md)

    return f"""<!doctype html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Store Open/Close Report</title>
<style>
:root, :root[data-theme="light"] {{
  --plane:#f4f5f7; --surface:#ffffff; --surface2:#f9fafb; --ink:#0b0b0b;
  --ink2:#52514e; --muted:#8a8f98; --grid:#e6e8eb; --border:#e3e6ea;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.06);
  --c-ontime:#0ca30c; --c-closed:#2a78d6; --c-early:#fab219;
  --c-auto:#ec835a; --c-didnot:#d03b3b; --series:#2a78d6;
  --c-opened:#12a594; --c-late:#e8892b; --c-didnotopen:#d03b3b;
  --good:#067306; --bad:#d03b3b; --accent:#2a78d6;
}}
:root[data-theme="dark"] {{
  --plane:#0d0d0d; --surface:#1a1a19; --surface2:#141413; --ink:#fff;
  --ink2:#c3c2b7; --muted:#8a8f98; --grid:#2c2c2a; --border:#2c2c2a;
  --shadow:0 1px 2px rgba(0,0,0,.4);
  --c-closed:#3987e5; --series:#3987e5; --good:#0ca30c; --accent:#3987e5;
}}
* {{ box-sizing:border-box; }}
html {{ scroll-behavior:smooth; }}
body {{ margin:0; background:var(--plane); color:var(--ink);
  font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; line-height:1.5;
  -webkit-font-smoothing:antialiased; }}
.appbar {{ position:sticky; top:0; z-index:20; background:var(--surface);
  border-bottom:1px solid var(--border); }}
.appbar-in {{ max-width:1400px; margin:0 auto; padding:14px 24px;
  display:flex; align-items:center; justify-content:space-between; gap:16px; }}
.brand h1 {{ margin:0; font-size:18px; font-weight:680; letter-spacing:-.2px; }}
.brand .sub {{ color:var(--ink2); font-size:12.5px; margin-top:1px; }}
.appbar-right {{ display:flex; align-items:center; gap:14px; flex:none; }}
.gen {{ font-size:11px; color:var(--muted); text-align:right; line-height:1.35;
  text-transform:uppercase; letter-spacing:.3px; }}
.gen span {{ display:block; color:var(--ink2); font-size:12px; text-transform:none;
  letter-spacing:0; font-variant-numeric:tabular-nums; }}
.theme-btn {{ flex:none; background:var(--surface2); border:1px solid var(--border);
  color:var(--ink); border-radius:8px; padding:8px 12px; font-size:13px; cursor:pointer; }}
.theme-btn:hover {{ border-color:var(--accent); }}
.presets {{ display:flex; flex-wrap:nowrap; gap:8px; margin:0; overflow-x:auto;
  padding-top:12px; border-top:1px solid var(--border); }}
.chip {{ background:var(--surface2); border:1px solid var(--border); color:var(--ink2);
  border-radius:999px; padding:6px 14px; font-size:12.5px; font-weight:500; cursor:pointer;
  white-space:nowrap; flex:none; }}
.chip:hover {{ border-color:var(--accent); color:var(--ink); }}
.chip.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
.page {{ max-width:1400px; margin:0 auto; padding:22px 24px 64px; }}

/* Filter bar */
.filterbar {{ background:var(--surface); border:1px solid var(--border);
  border-radius:14px; box-shadow:var(--shadow); padding:14px 16px; margin-bottom:18px;
  display:flex; flex-direction:column; gap:12px; }}
.filter-row {{ display:flex; flex-wrap:nowrap; align-items:flex-end; gap:14px; }}
.filter-row .grow {{ flex:1; min-width:0; }}
.filter-row .grow select {{ width:100%; }}
.field {{ display:flex; flex-direction:column; gap:4px; }}
.field label {{ font-size:11px; font-weight:600; letter-spacing:.3px;
  text-transform:uppercase; color:var(--muted); }}
.field input, .field select {{ background:var(--surface2); color:var(--ink);
  border:1px solid var(--border); border-radius:8px; padding:8px 10px; font-size:13px;
  min-width:150px; font-family:inherit; }}
.field select {{ min-width:220px; }}
.rangepick {{ position:relative; }}
.rp-input {{ background:var(--surface2); color:var(--ink); border:1px solid var(--border);
  border-radius:8px; padding:8px 12px; font-size:13px; font-family:inherit; cursor:pointer;
  min-width:236px; text-align:left; }}
.rp-input:hover {{ border-color:var(--accent); }}
.rp-caret {{ color:var(--muted); float:right; }}
.rp-pop {{ position:absolute; top:calc(100% + 6px); left:0; z-index:40; width:274px;
  background:var(--surface); border:1px solid var(--border); border-radius:12px;
  box-shadow:0 10px 34px rgba(16,24,40,.20); padding:12px; }}
.rp-head {{ display:flex; align-items:center; justify-content:space-between; margin-bottom:8px; }}
.rp-head span {{ font-size:13px; font-weight:640; }}
.rp-head button {{ background:var(--surface2); border:1px solid var(--border); color:var(--ink);
  border-radius:6px; width:28px; height:28px; cursor:pointer; font-size:16px; line-height:1; }}
.rp-head button:disabled {{ opacity:.35; cursor:default; }}
.rp-grid {{ display:grid; grid-template-columns:repeat(7,1fr); gap:2px; }}
.rp-dow {{ text-align:center; font-size:11px; color:var(--muted); padding:4px 0; }}
.rp-cell {{ border:none; background:none; color:var(--ink); height:32px; border-radius:6px;
  font-size:12.5px; cursor:pointer; font-family:inherit; font-variant-numeric:tabular-nums; }}
.rp-cell.empty {{ visibility:hidden; cursor:default; }}
.rp-cell:hover:not(.disabled):not(.empty):not(.start):not(.end) {{ background:var(--surface2); }}
.rp-cell.disabled {{ color:var(--muted); opacity:.35; cursor:default; }}
.rp-cell.inrange {{ background:color-mix(in srgb, var(--accent) 16%, transparent); border-radius:0; }}
.rp-cell.start, .rp-cell.end {{ background:var(--accent); color:#fff; }}
.rp-foot {{ display:flex; align-items:center; gap:8px; margin-top:10px; }}
.rp-foot #rp-hint {{ flex:1; font-size:11.5px; color:var(--muted); }}
.rp-foot .btn {{ padding:6px 12px; font-size:12px; }}
.field input:focus, .field select:focus {{ outline:none; border-color:var(--accent);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--accent) 18%, transparent); }}
.btn {{ background:var(--accent); color:#fff; border:none; border-radius:8px;
  padding:9px 14px; font-size:13px; font-weight:600; cursor:pointer; }}
.btn.ghost {{ background:var(--surface2); color:var(--ink); border:1px solid var(--border); }}
.btn:hover {{ filter:brightness(1.05); }}

/* Tabs */
.tabs {{ display:flex; gap:2px; margin-bottom:18px; border-bottom:1px solid var(--border); }}
.tab {{ background:none; border:none; border-bottom:2px solid transparent;
  color:var(--ink2); font-size:14px; font-weight:560; padding:10px 16px; cursor:pointer;
  margin-bottom:-1px; }}
.tab:hover {{ color:var(--ink); }}
.tab.active {{ color:var(--accent); border-bottom-color:var(--accent); }}
.tab-panel {{ display:none; }}
.tab-panel.active {{ display:block; }}

/* KPIs */
.kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr));
  gap:14px; margin-bottom:18px; }}
.tile {{ background:var(--surface); border:1px solid var(--border); border-radius:14px;
  box-shadow:var(--shadow); padding:16px 18px; }}
.tile-v {{ font-size:30px; font-weight:680; letter-spacing:-.5px; }}
.tile-l {{ color:var(--ink2); font-size:12.5px; margin-top:2px; }}
.tile.good .tile-v {{ color:var(--good); }}
.tile.bad .tile-v {{ color:var(--bad); }}
.tile.warn .tile-v {{ color:var(--c-auto); }}

.grid2 {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
@media (max-width:860px) {{ .grid2 {{ grid-template-columns:1fr; }} }}
.card {{ background:var(--surface); border:1px solid var(--border); border-radius:14px;
  box-shadow:var(--shadow); padding:18px 20px; margin-bottom:16px; }}
.card h2 {{ margin:0 0 2px; font-size:15px; font-weight:640; }}
.card .hint {{ color:var(--muted); font-size:12px; margin:0 0 16px; }}

/* Horizontal bars */
.hbars {{ display:flex; flex-direction:column; gap:11px; }}
.hbar-row {{ display:grid; grid-template-columns:150px 1fr 78px; align-items:center; gap:10px; }}
.hbar-label {{ font-size:12px; color:var(--ink2); text-align:right;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.hbar-track {{ background:var(--surface2); border-radius:6px; height:18px; overflow:hidden; }}
.hbar-fill {{ height:100%; border-radius:6px; min-width:2px; transition:width .3s ease; }}
.hbar-val {{ font-size:12px; color:var(--ink); font-variant-numeric:tabular-nums; }}

/* Vertical stacked bars */
.vbars {{ display:flex; align-items:flex-end; gap:10px; height:250px;
  padding-top:8px; border-bottom:1px solid var(--border); }}
.vcol {{ flex:1; display:flex; flex-direction:column; align-items:center; height:100%; }}
.vstack {{ width:60%; max-width:48px; flex:1; display:flex; flex-direction:column-reverse;
  gap:2px; justify-content:flex-start; }}
.vseg {{ width:100%; border-radius:3px; min-height:1px; }}
.vlabel {{ font-size:11px; color:var(--muted); margin-top:8px;
  font-variant-numeric:tabular-nums; }}

/* Legend */
.legend {{ display:flex; flex-wrap:wrap; gap:14px; margin-top:14px; font-size:12px;
  color:var(--ink2); }}
.lg {{ display:inline-flex; align-items:center; gap:6px; }}
.sw {{ width:16px; height:16px; border-radius:4px; color:#fff; font-size:10px;
  display:inline-flex; align-items:center; justify-content:center; }}

/* Outcome colours (background) */
.bg-ontime {{ background:var(--c-ontime); }} .bg-closed {{ background:var(--c-closed); }}
.bg-early {{ background:var(--c-early); }} .bg-auto {{ background:var(--c-auto); }}
.bg-didnot {{ background:var(--c-didnot); }} .bg-series {{ background:var(--series); }}
.bg-opened {{ background:var(--c-opened); }} .bg-late {{ background:var(--c-late); }}
.bg-didnotopen {{ background:var(--c-didnotopen); }}

/* Insights */
.note {{ font-size:12px; color:var(--muted); background:var(--surface2);
  border:1px solid var(--border); border-radius:8px; padding:8px 12px; margin:0; }}
.ins-top {{ margin-bottom:16px; }}
.ins-top h2 {{ margin:0 0 10px; font-size:17px; font-weight:680; display:flex;
  align-items:center; gap:10px; }}
.ins-badge {{ font-size:11px; font-weight:600; color:var(--accent);
  background:color-mix(in srgb, var(--accent) 12%, transparent);
  border:1px solid color-mix(in srgb, var(--accent) 30%, transparent);
  padding:3px 9px; border-radius:999px; }}
.ins-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
@media (max-width:760px) {{ .ins-grid {{ grid-template-columns:1fr; }} }}
.ins-card {{ background:var(--surface); border:1px solid var(--border);
  border-left:3px solid var(--acc); border-radius:12px; padding:16px 18px;
  box-shadow:var(--shadow); }}
.ins-head {{ display:flex; align-items:center; gap:10px; margin-bottom:12px; }}
.ins-icon {{ width:32px; height:32px; border-radius:8px; flex:none; font-size:16px;
  display:flex; align-items:center; justify-content:center;
  background:color-mix(in srgb, var(--acc) 14%, transparent); }}
.ins-head h3 {{ margin:0; font-size:14px; font-weight:650; letter-spacing:-.1px; }}
.ins-card ul {{ margin:0; padding:0; list-style:none; }}
.ins-card li {{ position:relative; padding-left:18px; margin:8px 0; font-size:13px;
  color:var(--ink2); line-height:1.55; }}
.ins-card li::before {{ content:''; position:absolute; left:3px; top:8px; width:6px;
  height:6px; border-radius:50%; background:var(--acc); }}
.ins-card p {{ margin:0 0 8px; font-size:13px; color:var(--ink2); }}
.ins-card strong {{ color:var(--ink); font-weight:640; }}

/* Table */
.data-head {{ display:flex; align-items:center; justify-content:space-between;
  gap:12px; margin-bottom:14px; }}
.data-head h2 {{ margin:0; }}
.table-wrap {{ overflow-x:auto; border:1px solid var(--border); border-radius:10px; }}
table {{ border-collapse:collapse; width:100%; font-size:12.5px; font-variant-numeric:tabular-nums; }}
thead th {{ background:var(--surface2); text-align:left;
  padding:9px 12px; border-bottom:1px solid var(--border); color:var(--ink2);
  white-space:nowrap; font-weight:600; }}
tbody td {{ padding:8px 12px; border-bottom:1px solid var(--grid); }}
tbody tr:hover {{ background:color-mix(in srgb, var(--accent) 6%, transparent); }}
td.na {{ color:var(--muted); }}
.pill {{ display:inline-block; padding:2px 9px; border-radius:999px; font-size:11px;
  color:#fff; white-space:nowrap; font-weight:500; }}
.pill.early {{ color:#3a2c00; }}
.empty {{ color:var(--muted); font-size:13px; padding:20px 0; text-align:center; }}
#tooltip {{ position:fixed; pointer-events:none; background:#111; color:#fff;
  padding:6px 9px; border-radius:6px; font-size:12px; opacity:0; transition:opacity .1s;
  z-index:50; white-space:nowrap; }}
footer {{ color:var(--muted); font-size:12px; margin-top:24px; text-align:center; }}
</style>
</head>
<body>
<div class="appbar">
  <div class="appbar-in">
    <div class="brand">
      <h1>Store Open/Close Report &mdash; {esc(title_range)}</h1>
    </div>
    <div class="appbar-right">
      <div class="gen">Generated<br><span>{esc(generated)}</span></div>
      <button id="theme-toggle" class="theme-btn" aria-label="Toggle dark mode">🌙 Dark</button>
    </div>
  </div>
</div>

<div class="page">
  <div class="filterbar">
    <div class="filter-row">
      <div class="field">
        <label>Date range</label>
        <div class="rangepick">
          <button type="button" class="rp-input" id="rp-input"></button>
          <div class="rp-pop" id="rp-pop" hidden>
            <div class="rp-head">
              <button type="button" id="rp-prev" aria-label="Previous month">&lsaquo;</button>
              <span id="rp-title"></span>
              <button type="button" id="rp-next" aria-label="Next month">&rsaquo;</button>
            </div>
            <div class="rp-grid" id="rp-grid"></div>
            <div class="rp-foot">
              <span id="rp-hint"></span>
              <button type="button" class="btn" id="rp-done">Done</button>
            </div>
          </div>
        </div>
        <input type="hidden" id="f-from" value="{def_from}">
        <input type="hidden" id="f-to" value="{def_to}">
      </div>
      <div class="field grow">
        <label for="f-location">Location</label>
        <select id="f-location"><option value="__all__">All locations</option></select>
      </div>
      <button class="btn ghost" id="f-reset">Reset</button>
    </div>
    <div class="presets" id="presets">
      <button class="chip active" data-range="max">Recent Date</button>
      <button class="chip" data-range="week">This week</button>
      <button class="chip" data-range="month">This month</button>
      <button class="chip" data-range="lastmonth">Last month</button>
      <button class="chip" data-range="last7">Last 7 days</button>
      <button class="chip" data-range="last30">Last 30 days</button>
      <button class="chip" data-range="all">All</button>
    </div>
  </div>

  <nav class="tabs" role="tablist">
    <button class="tab active" data-tab="insights" role="tab">AI Insights</button>
    <button class="tab" data-tab="overview" role="tab">Overview</button>
    <button class="tab" data-tab="data" role="tab">Data</button>
  </nav>

  <section class="tab-panel" id="overview" role="tabpanel">
    <div class="kpis" id="kpis"></div>
    <div class="grid2">
      <section class="card">
        <h2>Opening outcomes</h2>
        <p class="hint">Store opens by outcome (best &rarr; critical).</p>
        <div id="chart-open"></div>
        <div class="legend" id="legend-open"></div>
      </section>
      <section class="card">
        <h2>Closing outcomes</h2>
        <p class="hint">Store closes by outcome (best &rarr; critical).</p>
        <div id="chart-close"></div>
        <div class="legend" id="legend-close"></div>
      </section>
    </div>
    <section class="card">
      <h2>Stores to watch</h2>
      <p class="hint">Top 10 stores by non-compliant opens or closes.</p>
      <div id="chart-stores"></div>
    </section>
    <div class="grid2">
      <section class="card" id="daily-open-card">
        <h2>Daily opening mix</h2>
        <p class="hint">Opening outcomes per day across the selected range.</p>
        <div id="chart-daily-open"></div>
        <div class="legend" id="legend-daily-open"></div>
      </section>
      <section class="card" id="daily-close-card">
        <h2>Daily closing mix</h2>
        <p class="hint">Closing outcomes per day across the selected range.</p>
        <div id="chart-daily-close"></div>
        <div class="legend" id="legend-daily-close"></div>
      </section>
    </div>
  </section>

  <section class="tab-panel active" id="insights" role="tabpanel">
    <div class="ins-top">
      <div class="note">Generated for {esc(insights_period)} (the latest month).
        These do not change with the date/store filters above.</div>
    </div>
    {insights_html}
  </section>

  <section class="tab-panel" id="data" role="tabpanel">
    <section class="card">
      <div class="data-head">
        <h2>Data <span id="data-count" style="color:var(--muted);font-weight:400;"></span></h2>
        <button type="button" class="btn" id="export-btn">⤓ Export to Excel</button>
      </div>
      <div id="table-host"></div>
    </section>
  </section>

  <footer>Store Open/Close Report dashboard &middot; {esc(period)}</footer>
</div>
<div id="tooltip"></div>
<script>
const DATA = {data_json};
const COLS = {cols_json};
const LOCATIONS = {locations_json};
const LOC_FIELD = {loc_field_json};
const OPEN_OUTCOMES = {open_outcomes_json};
const CLOSE_OUTCOMES = {close_outcomes_json};
const BAD_OPEN = ['Opened Late','Did not open register'];
const BAD_CLOSE = ['Closed Early','AutoPunchout','Did not close register'];
const OPEN_VAR = 'Store Open Time Variance';
const CLOSE_VAR = 'Store Close Time Variance';
const OPEN_EMP = 'Store Open Employee Name';
const CLOSE_EMP = 'Store Close Employee Name';
const DMIN = '{dmin}', DMAX = '{dmax}', DEF_FROM = '{def_from}', DEF_TO = '{def_to}';
DATA.forEach(r => r._iso = (r['Date']||'').replaceAll('/','-'));

const $ = s => document.querySelector(s);
const clsOpen = {{}}; OPEN_OUTCOMES.forEach(o => clsOpen[o.label] = o.cls);
const clsClose = {{}}; CLOSE_OUTCOMES.forEach(o => clsClose[o.label] = o.cls);

function compute(rows){{
  const openC = {{}}, closeC = {{}};
  OPEN_OUTCOMES.forEach(o => openC[o.label] = 0);
  CLOSE_OUTCOMES.forEach(o => closeC[o.label] = 0);
  const emps = new Set();
  rows.forEach(r => {{
    const ov = r[OPEN_VAR]; if (ov in openC) openC[ov]++;
    const cv = r[CLOSE_VAR]; if (cv in closeC) closeC[cv]++;
    [r[OPEN_EMP], r[CLOSE_EMP]].forEach(e => {{ if (e && e !== '-') emps.add(e); }});
  }});
  const total = rows.length;
  const goodOpen = (openC['OnTime']||0) + (openC['Open']||0);
  const goodClose = (closeC['OnTime']||0) + (closeC['Closed']||0);
  return {{
    openC, closeC, total,
    openCompliance: total ? goodOpen/total*100 : 0,
    closeCompliance: total ? goodClose/total*100 : 0,
    stores: new Set(rows.map(r => r['Store'])).size,
    emps: emps.size,
    didnotopen: openC['Did not open register']||0,
    didnotclose: closeC['Did not close register']||0,
    auto: closeC['AutoPunchout']||0,
  }};
}}

function renderKPIs(m){{
  const tile = (v,l,tone='') => `<div class="tile ${{tone}}"><div class="tile-v">${{v}}</div><div class="tile-l">${{l}}</div></div>`;
  $('#kpis').innerHTML = [
    tile(m.total.toLocaleString(), 'Store/day records'),
    tile(m.openCompliance.toFixed(0)+'%', 'Open compliance (on-time / early)', m.openCompliance>=60?'good':'bad'),
    tile(m.closeCompliance.toFixed(0)+'%', 'Close compliance (on-time / closed)', m.closeCompliance>=60?'good':'bad'),
    tile(m.didnotopen.toLocaleString(), 'Did not open register', m.didnotopen?'bad':''),
    tile(m.didnotclose.toLocaleString(), 'Did not close register', m.didnotclose?'bad':''),
    tile(m.auto.toLocaleString(), 'Auto punch-outs', m.auto?'warn':''),
    tile(m.stores.toLocaleString(), 'Stores'),
    tile(m.emps.toLocaleString(), 'Employees'),
  ].join('');
}}

function hbars(rows){{  // rows: [{{label, value, cls, sub, tip}}]
  const max = Math.max(1, ...rows.map(r => r.value));
  if (!rows.length) return '<p class="empty">No data.</p>';
  return '<div class="hbars">' + rows.map(r => `
    <div class="hbar-row">
      <div class="hbar-label" title="${{r.tip||r.label}}">${{r.label}}</div>
      <div class="hbar-track"><div class="hbar-fill bg-${{r.cls}}" style="width:${{r.value/max*100}}%" data-tip="${{r.tip||r.label}}: ${{r.value}}"></div></div>
      <div class="hbar-val">${{r.sub||r.value.toLocaleString()}}</div>
    </div>`).join('') + '</div>';
}}

function renderOutcome(counts, total, outcomes, elId){{
  const rows = outcomes.map(o => ({{
    label:o.label, value:counts[o.label]||0, cls:o.cls,
    sub:(counts[o.label]||0).toLocaleString()+' ('+(total?((counts[o.label]||0)/total*100).toFixed(0):0)+'%)',
    tip:o.label
  }})).sort((a,b) => b.value-a.value);
  $(elId).innerHTML = hbars(rows);
}}

function renderStores(rows){{
  const by = {{}};
  rows.forEach(r => {{
    if (BAD_OPEN.includes(r[OPEN_VAR]) || BAD_CLOSE.includes(r[CLOSE_VAR]))
      by[r['Store']] = (by[r['Store']]||0)+1;
  }});
  const top = Object.entries(by).sort((a,b) => b[1]-a[1]).slice(0,10)
    .map(([s,n]) => ({{ label: (s && s.length>26) ? s.slice(0,26)+'…' : (s||'—'), value:n, cls:'series', tip:s }}));
  $('#chart-stores').innerHTML = top.length ? hbars(top) : '<p class="empty">No non-compliant opens or closes.</p>';
}}

function renderDaily(rows, varCol, outcomes, chartId, cardId){{
  const dates = [...new Set(rows.map(r => r['Date']))].sort();
  const card = $(cardId);
  if (dates.length <= 1){{ card.style.display='none'; return; }}
  card.style.display='';
  const piv = {{}}; dates.forEach(d => {{ piv[d] = {{}}; outcomes.forEach(o => piv[d][o.label]=0); }});
  rows.forEach(r => {{ if (piv[r['Date']] && r[varCol] in piv[r['Date']]) piv[r['Date']][r[varCol]]++; }});
  const max = Math.max(1, ...dates.map(d => outcomes.reduce((s,o) => s+piv[d][o.label], 0)));
  $(chartId).innerHTML = '<div class="vbars">' + dates.map(d => {{
    const segs = outcomes.map(o => {{
      const v = piv[d][o.label]; if (!v) return '';
      return `<div class="vseg bg-${{o.cls}}" style="height:${{v/max*100}}%" data-tip="${{d}} · ${{o.label}}: ${{v}}"></div>`;
    }}).join('');
    return `<div class="vcol"><div class="vstack">${{segs}}</div><div class="vlabel">${{d.split('/').pop()}}</div></div>`;
  }}).join('') + '</div>';
}}

function renderTable(rows){{
  const head = '<tr>' + COLS.map(c => `<th>${{c}}</th>`).join('') + '</tr>';
  const body = rows.map(r => '<tr>' + COLS.map(c => {{
    const v = r[c];
    if (v === null || v === undefined || String(v).trim()==='' || String(v).trim()==='-') return '<td class="na">—</td>';
    if (c === OPEN_VAR) return `<td><span class="pill bg-${{clsOpen[v]||''}}">${{v}}</span></td>`;
    if (c === CLOSE_VAR) return `<td><span class="pill bg-${{clsClose[v]||''}}">${{v}}</span></td>`;
    return `<td>${{v}}</td>`;
  }}).join('') + '</tr>').join('');
  $('#table-host').innerHTML = rows.length
    ? `<div class="table-wrap"><table><thead>${{head}}</thead><tbody>${{body}}</tbody></table></div>`
    : '<p class="empty">No rows match the filters.</p>';
  $('#data-count').textContent = `(${{rows.length.toLocaleString()}} rows)`;
}}

function legendHTML(outcomes){{
  return outcomes.map(o => `<span class="lg"><span class="sw bg-${{o.cls}}">${{o.glyph}}</span>${{o.label}}</span>`).join('');
}}

function applyFilters(){{
  const from = $('#f-from').value, to = $('#f-to').value, loc = $('#f-location').value;
  const rows = DATA.filter(r => {{
    if (from && r._iso < from) return false;
    if (to && r._iso > to) return false;
    if (loc !== '__all__' && r[LOC_FIELD] !== loc) return false;
    return true;
  }});
  currentRows = rows;
  const m = compute(rows);
  renderKPIs(m);
  renderOutcome(m.openC, m.total, OPEN_OUTCOMES, '#chart-open');
  renderOutcome(m.closeC, m.total, CLOSE_OUTCOMES, '#chart-close');
  renderStores(rows);
  renderDaily(rows, OPEN_VAR, OPEN_OUTCOMES, '#chart-daily-open', '#daily-open-card');
  renderDaily(rows, CLOSE_VAR, CLOSE_OUTCOMES, '#chart-daily-close', '#daily-close-card');
  renderTable(rows);
}}

// Export the currently-filtered rows to a CSV (opens in Excel)
let currentRows = [];
function csvCell(v){{
  if (v === null || v === undefined) return '';
  v = String(v);
  return /[",\\n\\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
}}
function exportExcel(){{
  const lines = [COLS.map(csvCell).join(',')];
  currentRows.forEach(r => lines.push(COLS.map(c => csvCell(r[c])).join(',')));
  const blob = new Blob(['\\ufeff' + lines.join('\\r\\n')], {{type:'text/csv;charset=utf-8;'}});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'store_openclose_report_' + $('#f-from').value + '_to_' + $('#f-to').value + '.csv';
  document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(url);
}}

// Date helpers + presets (relative to the latest data date, DMAX)
const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
const DOW = ['Su','Mo','Tu','We','Th','Fr','Sa'];
function toISO(d){{ return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'); }}
function parseISO(s){{ const p = s.split('-').map(Number); return new Date(p[0],p[1]-1,p[2]); }}
function clampISO(s){{ return s < DMIN ? DMIN : (s > DMAX ? DMAX : s); }}
function clearChips(){{ document.querySelectorAll('.chip').forEach(x => x.classList.remove('active')); }}
function niceDate(iso){{ const d = parseISO(iso); return d.getDate()+' '+MONTHS[d.getMonth()].slice(0,3)+' '+d.getFullYear(); }}

// committed range (rpFrom/rpTo) + temp selection while the calendar is open
let rpFrom = DEF_FROM, rpTo = DEF_TO, tFrom = DEF_FROM, tTo = DEF_TO, viewY, viewM, picking = false;

function updateLabel(){{
  $('#rp-input').innerHTML = niceDate(rpFrom)+' &ndash; '+niceDate(rpTo)+' <span class="rp-caret">▾</span>';
}}
function setRange(from, to){{
  from = clampISO(from); to = clampISO(to); if (to < from){{ const t=from; from=to; to=t; }}
  rpFrom = from; rpTo = to; $('#f-from').value = from; $('#f-to').value = to;
  updateLabel(); applyFilters();
}}
function applyPreset(kind){{
  const d = parseISO(DMAX); let from, to = DMAX;
  if (kind==='max') from = DMAX;
  else if (kind==='week'){{ const s=new Date(d); s.setDate(d.getDate()-((d.getDay()+6)%7)); from=toISO(s); }}
  else if (kind==='month') from = toISO(new Date(d.getFullYear(), d.getMonth(), 1));
  else if (kind==='lastmonth'){{ from=toISO(new Date(d.getFullYear(), d.getMonth()-1, 1)); to=toISO(new Date(d.getFullYear(), d.getMonth(), 0)); }}
  else if (kind==='last7'){{ const s=new Date(d); s.setDate(d.getDate()-6); from=toISO(s); }}
  else if (kind==='last30'){{ const s=new Date(d); s.setDate(d.getDate()-29); from=toISO(s); }}
  else if (kind==='all'){{ from=DMIN; to=DMAX; }}
  setRange(from, to);
}}

// --- single range-picker calendar ---
function openPop(){{ tFrom=rpFrom; tTo=rpTo; picking=false; const d=parseISO(rpFrom); viewY=d.getFullYear(); viewM=d.getMonth(); renderCal(); $('#rp-pop').hidden=false; }}
function closePop(){{ $('#rp-pop').hidden=true; }}
function renderCal(){{
  const minD=parseISO(DMIN), maxD=parseISO(DMAX);
  $('#rp-title').textContent = MONTHS[viewM]+' '+viewY;
  $('#rp-prev').disabled = (viewY<minD.getFullYear() || (viewY===minD.getFullYear() && viewM<=minD.getMonth()));
  $('#rp-next').disabled = (viewY>maxD.getFullYear() || (viewY===maxD.getFullYear() && viewM>=maxD.getMonth()));
  let html = DOW.map(x => '<span class="rp-dow">'+x+'</span>').join('');
  const offset = new Date(viewY, viewM, 1).getDay();
  const days = new Date(viewY, viewM+1, 0).getDate();
  for (let i=0;i<offset;i++) html += '<span class="rp-cell empty"></span>';
  const hi = tTo || tFrom;
  for (let day=1; day<=days; day++){{
    const iso = toISO(new Date(viewY, viewM, day));
    const disabled = iso<DMIN || iso>DMAX;
    let cls = 'rp-cell';
    if (disabled) cls += ' disabled';
    else {{
      if (iso===tFrom) cls += ' start';
      if (iso===hi) cls += ' end';
      if (tFrom && tTo && iso>tFrom && iso<tTo) cls += ' inrange';
    }}
    html += '<button type="button" class="'+cls+'" data-d="'+iso+'"'+(disabled?' disabled':'')+'>'+day+'</button>';
  }}
  $('#rp-grid').innerHTML = html;
  $('#rp-hint').textContent = picking ? 'Click another date for a range' : 'Pick a day, or two for a range';
}}
function pickDay(iso){{
  if (!picking){{
    // first click: filter to that single day immediately, stay open for a range
    tFrom = iso; tTo = iso; picking = true;
    renderCal(); clearChips(); setRange(iso, iso);
  }} else {{
    // second click: extend to a range, apply and close
    picking = false; tTo = iso; if (tTo < tFrom){{ const t=tFrom; tFrom=tTo; tTo=t; }}
    renderCal(); clearChips(); setRange(tFrom, tTo); closePop();
  }}
}}

// init
(function(){{
  const sel = $('#f-location');
  LOCATIONS.forEach(s => {{ const o = document.createElement('option'); o.value=s; o.textContent=s; sel.appendChild(o); }});
  $('#legend-open').innerHTML = legendHTML(OPEN_OUTCOMES);
  $('#legend-close').innerHTML = legendHTML(CLOSE_OUTCOMES);
  $('#legend-daily-open').innerHTML = legendHTML(OPEN_OUTCOMES);
  $('#legend-daily-close').innerHTML = legendHTML(CLOSE_OUTCOMES);
  $('#f-location').addEventListener('change', applyFilters);
  $('#export-btn').addEventListener('click', exportExcel);
  document.querySelectorAll('.chip').forEach(c => c.addEventListener('click', () => {{
    clearChips(); c.classList.add('active'); applyPreset(c.dataset.range);
  }}));
  $('#f-reset').addEventListener('click', () => {{
    clearChips(); document.querySelector('.chip[data-range="max"]').classList.add('active');
    $('#f-location').value='__all__'; setRange(DEF_FROM, DEF_TO);
  }});

  // range-picker wiring
  updateLabel();
  $('#rp-input').addEventListener('click', e => {{ e.stopPropagation(); $('#rp-pop').hidden ? openPop() : closePop(); }});
  // keep clicks inside the popup from reaching the outside-click handler
  // (renderCal detaches the clicked cell, which would otherwise read as "outside")
  $('#rp-pop').addEventListener('click', e => {{ e.stopPropagation(); }});
  $('#rp-grid').addEventListener('click', e => {{ const b=e.target.closest('[data-d]'); if (b && !b.disabled) pickDay(b.dataset.d); }});
  $('#rp-prev').addEventListener('click', () => {{ if (viewM===0){{ viewM=11; viewY--; }} else viewM--; renderCal(); }});
  $('#rp-next').addEventListener('click', () => {{ if (viewM===11){{ viewM=0; viewY++; }} else viewM++; renderCal(); }});
  $('#rp-done').addEventListener('click', closePop);
  document.addEventListener('click', e => {{ if (!e.target.closest('.rangepick')) closePop(); }});

  // tabs
  const tabs = document.querySelectorAll('.tab'), panels = document.querySelectorAll('.tab-panel');
  tabs.forEach(t => t.addEventListener('click', () => {{
    tabs.forEach(x => x.classList.remove('active'));
    panels.forEach(p => p.classList.remove('active'));
    t.classList.add('active');
    $('#'+t.dataset.tab).classList.add('active');
  }}));

  // theme
  const root = document.documentElement, btn = $('#theme-toggle');
  try {{ const s = localStorage.getItem('scr-theme'); if (s) root.setAttribute('data-theme', s); }} catch(e){{}}
  const sync = () => {{ btn.textContent = root.getAttribute('data-theme')==='dark' ? '☀ Light' : '🌙 Dark'; }};
  sync();
  btn.addEventListener('click', () => {{
    const d = root.getAttribute('data-theme')==='dark';
    root.setAttribute('data-theme', d?'light':'dark');
    try {{ localStorage.setItem('scr-theme', d?'light':'dark'); }} catch(e){{}}
    sync();
  }});

  // tooltip
  const tip = $('#tooltip');
  document.addEventListener('mouseover', e => {{ const t = e.target.closest('[data-tip]'); if (!t) return; tip.textContent = t.getAttribute('data-tip'); tip.style.opacity=1; }});
  document.addEventListener('mousemove', e => {{ if (tip.style.opacity=='1'){{ let x=e.clientX+14,y=e.clientY+14; if (x+tip.offsetWidth>innerWidth) x=e.clientX-tip.offsetWidth-14; tip.style.left=x+'px'; tip.style.top=y+'px'; }} }});
  document.addEventListener('mouseout', e => {{ if (e.target.closest('[data-tip]')) tip.style.opacity=0; }});

  applyFilters();
}})();
</script>
</body>
</html>"""


def parse_args():
    p = argparse.ArgumentParser(
        description="Generate the interactive Store Close Report dashboard. "
                    "Loads ALL data from the database and filters live in the "
                    "browser; defaults to the latest date. AI insights cover the "
                    "latest month only.")
    p.add_argument("--output", default=None,
                   help="Output HTML path (default: store_close_dashboard-<YYYY-MM-DD>.html)")
    p.add_argument("--no-open", action="store_true", help="Do not open the browser")
    return p.parse_args()


def main():
    args = parse_args()
    loader = DataLoader()

    latest = loader.get_latest_close_date()
    if latest is None:
        print("No store-close data found.")
        return
    max_date = latest.isoformat()

    # Load ALL data (one proc call per active day across the whole history).
    dates = loader.get_active_dates_between("1900-01-01", max_date)
    if not dates:
        print("No store-close data found.")
        return
    data_min = dates[0].isoformat()
    print(f"Loading ALL data: {data_min} to {max_date} ({len(dates)} days). This may take a couple of minutes...")
    df = loader.fetch_store_range(data_min, max_date, progress=True)
    if df.empty:
        print("No data returned.")
        return
    print(f"Fetched {len(df)} rows across {df['Date'].nunique()} day(s).")

    # AI insights cover the latest month only.
    year, month = latest.year, latest.month
    insights_period = datetime(year, month, 1).strftime("%B %Y")
    month_prefix = datetime(year, month, 1).strftime("%Y/%m/")
    month_df = df[df["Date"].astype(str).str.startswith(month_prefix)]
    print(f"Generating AI insights for {insights_period} ({len(month_df)} rows)...")
    insights_md = generate_insights(month_df if not month_df.empty else df)

    # Default view = the max (latest) date only.
    html_str = build_html(df, insights_md, insights_period,
                          default_from=max_date, default_to=max_date)
    out_name = args.output or f"store_close_dashboard-{datetime.now():%Y-%m-%d}.html"
    out_path = os.path.abspath(out_name)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_str)
    print(f"Dashboard written to: {out_path}")
    if not args.no_open:
        try:
            webbrowser.open(f"file://{out_path}")
        except Exception:
            pass


if __name__ == "__main__":
    main()
