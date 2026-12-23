"""The /admin/dash page: a sign-in form and the weight & intake dashboard.

The dashboard is a static shell; the script fetches ``/admin/dash/data`` and
draws everything client-side with DOM calls (``textContent``, never HTML
strings), so labels from the database can't inject markup. Styles and script
are inline behind a per-response CSP nonce; nothing is loaded from elsewhere.
"""
from __future__ import annotations

import html


def csp(nonce: str) -> str:
    return (
        "default-src 'none'; "
        f"style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
        "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )


_HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>Weight &amp; intake</title>
<style nonce="__NONCE__">
:root{color-scheme:light;--bg:#f7f7f5;--card:#fff;--fg:#1d1d1b;--muted:#6b6b66;--line:#e2e2dc;--accent:#2557d6;
--grid:#e9e9e4;--axis:#c2c2bc;--gap:#f0f0ec;--s1:#257de0;--s1-soft:#84b9f3;--s2:#f47230;--s2-soft:#f9b997;
--mutedfill:#cfcfc9;--good:#1f7a3a;--good-bg:#e3f4e8;--warn:#8a5a00;--warn-bg:#fdf1d8;--warn-line:#e9c46a;
--neutral-bg:#ecece7}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#141413;--card:#1e1e1c;--fg:#e8e8e3;--muted:#9b9b94;
--line:#33332f;--accent:#7aa2ff;--grid:#2c2c29;--axis:#4a4a45;--gap:#272724;--s1:#338ced;--s1-soft:#1b64be;
--s2:#e76624;--s2-soft:#8f4a25;--mutedfill:#4a4a45;--good:#7fd69a;--good-bg:#173323;--warn:#f0c46a;--warn-bg:#352a12;
--warn-line:#6b5420;--neutral-bg:#2a2a27}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:64rem;margin:0 auto;padding:1.5rem 16px 4rem}
h1{font-size:1.5rem;margin:0}h2{font-size:1rem;margin:0 0 .5rem;font-weight:600}
h3{font-size:.95rem;margin:1.2rem 0 .4rem}
.muted{color:var(--muted)}.small{font-size:.85rem}
header{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem 1rem;margin-bottom:1rem}
header .grow{flex:1 1 12rem}
.sync.stale{color:var(--warn);font-weight:600}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:var(--card)}
.seg button{border:0;background:none;color:var(--fg);font:inherit;padding:.35rem .8rem;cursor:pointer}
.seg button+button{border-left:1px solid var(--line)}
.seg button[aria-pressed=true]{background:var(--fg);color:var(--card);font-weight:600}
.banner{border:1px solid var(--warn-line);background:var(--warn-bg);color:var(--fg);border-radius:8px;
padding:.6rem .9rem;margin-bottom:.6rem}
.banner b{color:var(--warn)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(13.5rem,1fr));gap:.75rem;margin-bottom:.75rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:.9rem 1rem;margin-bottom:.75rem}
.tiles .card{margin:0}
.tile .label{color:var(--muted);font-size:.85rem}
.tile .value{font-size:1.75rem;font-weight:600;line-height:1.25;margin:.1rem 0}
.tile .value.none{font-size:1.15rem;color:var(--muted)}
.tile .sub{font-size:.88rem}.tile .note{font-size:.8rem;color:var(--muted);margin-top:.2rem}
.strip{background:var(--neutral-bg);border-radius:8px;padding:.6rem .9rem;margin-bottom:.75rem;display:flex;
flex-wrap:wrap;gap:.3rem 1.4rem;align-items:center;font-size:.9rem}
.chip{display:inline-block;border-radius:999px;padding:.05rem .65rem;font-weight:600;font-size:.85rem}
.chip.good{background:var(--good-bg);color:var(--good)}.chip.warn{background:var(--warn-bg);color:var(--warn)}
.chip.grey{background:var(--line);color:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:.2rem 1rem;font-size:.8rem;color:var(--muted);margin:.1rem 0 .3rem}
.legend span{display:inline-flex;align-items:center;gap:.35rem}
.legend svg{flex:none}
.plots{outline:none}.plots:focus-visible{box-shadow:0 0 0 2px var(--accent);border-radius:6px}
#cov svg,#wchart svg,#ichart svg{display:block;width:100%;overflow:visible}
.plots h2{margin-top:.9rem}
svg text{font:11px system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--muted);font-variant-numeric:tabular-nums}
svg text.strong{fill:var(--fg);font-weight:600;font-size:12px}
#tip{position:fixed;z-index:10;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:8px;
box-shadow:0 4px 14px rgba(0,0,0,.15);padding:.45rem .65rem;font-size:.82rem;min-width:11rem;display:none}
#tip .t{font-weight:600;margin-bottom:.15rem}
#tip .r{display:flex;justify-content:space-between;gap:1rem}
#tip .r span:first-child{color:var(--muted)}#tip .r span:last-child{font-weight:600;font-variant-numeric:tabular-nums}
#tip .f{color:var(--muted);margin-top:.15rem;max-width:16rem}
ul.flags{list-style:none;margin:0;padding:0}ul.flags li{padding:.2rem 0}
table{width:100%;border-collapse:collapse;font-size:.88rem;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:.3rem .6rem .3rem 0;border-top:1px solid var(--line);vertical-align:top;white-space:nowrap}
thead th{border-top:0;color:var(--muted);font-weight:500;position:sticky;top:0;background:var(--card)}
td.wrap{white-space:normal}
.scroll{max-height:22rem;overflow:auto}.xscroll{overflow-x:auto}
input,button{font:inherit}
input[type=date],input[type=text],input[type=password]{padding:.3rem .45rem;border:1px solid var(--line);
border-radius:6px;background:var(--bg);color:var(--fg);max-width:100%}
button.btn{padding:.3rem .8rem;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);
cursor:pointer}
button.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
button.link{border:0;background:none;color:var(--accent);padding:0;cursor:pointer;text-decoration:underline}
details summary{cursor:pointer;font-weight:600}
footer{color:var(--muted);font-size:.85rem;margin-top:1rem;display:flex;flex-wrap:wrap;gap:.3rem 1rem;align-items:center}
footer form{margin-left:auto}
.err{color:var(--warn);font-size:.88rem;margin-top:.4rem}
.sk{background:var(--line);border-radius:6px;animation:pulse 1.4s ease-in-out infinite}
.sk.line{height:.8rem;margin:.45rem 0}.sk.big{height:1.9rem;width:60%;margin:.4rem 0}.sk.plot{height:14rem}
.sk.w40{width:40%}.sk.w80{width:80%}
@keyframes pulse{50%{opacity:.45}}
@media (prefers-reduced-motion:reduce){.sk{animation:none}}
#content.refetch{opacity:.5;transition:opacity .15s}
.hidden{display:none}
.login{max-width:24rem;margin:4rem auto}
.login label{display:block;margin:.8rem 0 .3rem}
.login input{width:100%}.login button{margin-top:.9rem}
</style></head>
"""

_LOGIN = _HEAD + """<body><main class="login">
<h1>Weight &amp; intake</h1>
<p class="muted">Sign in with the admin token. It stays signed in on this browser for 30 days.</p>
__MESSAGE__
<form method="post" action="/admin/dash/login" class="card">
  <label for="t">Admin token</label>
  <input id="t" name="admin_token" type="password" autocomplete="current-password" required autofocus>
  <button class="btn primary" type="submit">Sign in</button>
</form>
</main></body></html>
"""

_PAGE = _HEAD + r"""<body><main>
<header>
  <h1 class="grow">Weight &amp; intake</h1>
  <span id="sync" class="sync small muted" aria-live="polite"><span class="sk line w80">&nbsp;</span></span>
  <span id="range" class="small muted"></span>
  <div class="seg" role="group" aria-label="Window">
    <button type="button" data-days="14" aria-pressed="true">14 days</button>
    <button type="button" data-days="30" aria-pressed="false">30 days</button>
    <button type="button" data-days="90" aria-pressed="false">90 days</button>
  </div>
</header>
<div id="banners"></div>
<div id="content">
  <div id="skeleton" aria-busy="true" aria-label="Loading">
    <div class="tiles">
      <div class="card"><div class="sk line w40"></div><div class="sk big"></div><div class="sk line w80"></div></div>
      <div class="card"><div class="sk line w40"></div><div class="sk big"></div><div class="sk line w80"></div></div>
      <div class="card"><div class="sk line w40"></div><div class="sk big"></div><div class="sk line w80"></div></div>
      <div class="card"><div class="sk line w40"></div><div class="sk big"></div><div class="sk line w80"></div></div>
    </div>
    <div class="sk line"></div>
    <div class="card"><div class="sk plot"></div></div>
    <div class="card"><div class="sk plot"></div></div>
  </div>
  <div id="loaded" class="hidden">
    <div id="tiles" class="tiles"></div>
    <div id="reliability"></div>
    <div class="card plots" id="plots" tabindex="0"
         aria-label="Charts. Use the left and right arrow keys to read values day by day.">
      <h2>Coverage</h2>
      <div class="legend" id="cov-legend"></div>
      <div id="cov"></div>
      <h2>Weight, lb</h2>
      <div class="legend" id="w-legend"></div>
      <div id="wchart"></div>
      <h2>Intake, kcal per day</h2>
      <div class="legend" id="i-legend"></div>
      <div id="ichart"></div>
    </div>
    <div class="card"><h2>Flagged days</h2><div id="flagged"></div></div>
    <div class="card"><h2>Disruption periods</h2>
      <p class="muted small">Days in a disruption period are hatched on the charts and left out of every fit and
      of the intake average.</p>
      <div id="disruptions"></div></div>
    <details class="card"><summary>Details</summary><div id="details"></div></details>
  </div>
</div>
<footer><span id="foot">Source: local MyFitnessPal mirror</span>
  <form method="post" action="/admin/dash/logout"><button class="link" type="submit">Sign out</button></form>
</footer>
<div id="tip" role="status"></div>
</main>
<script nonce="__NONCE__">
'use strict';
const BASE = '/admin/dash';
const MINUS = '\u2212';
const S = {days: 14, data: null, hover: null, geom: null, seq: 0, showAllFlags: false};
const $ = (id) => document.getElementById(id);

// -- DOM helpers: text always goes in as text nodes --------------------------
function build(node, attrs, kids) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'text') node.textContent = v;
    else if (k === 'on') for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) node.append(kid);
  return node;
}
const el = (tag, attrs, ...kids) => build(document.createElement(tag), attrs, kids);
const sv = (tag, attrs, ...kids) => build(document.createElementNS('http://www.w3.org/2000/svg', tag), attrs, kids);
const clear = (node) => { node.replaceChildren(); return node; };

// -- formatting --------------------------------------------------------------
function num(v, dp = 0) {
  if (v == null) return 'n/a';
  const r = +v.toFixed(dp);
  return (r < 0 ? MINUS : '') + Math.abs(r).toLocaleString('en-GB', {minimumFractionDigits: dp, maximumFractionDigits: dp});
}
const signed = (v, dp = 0) => (v == null ? 'n/a' : (+v.toFixed(dp) > 0 ? '+' : '') + num(v, dp));
const asDate = (iso) => new Date(iso + 'T00:00:00Z');
const fd = (iso, opts) => asDate(iso).toLocaleDateString('en-GB', {day: '2-digit', month: 'short', timeZone: 'UTC', ...opts});
const fdy = (iso) => fd(iso, {year: 'numeric'});
const fdw = (iso) => fd(iso, {weekday: 'short'});
function fsync(iso) {
  if (!iso) return 'never';
  const d = new Date(iso);
  return d.toLocaleDateString('en-GB', {day: '2-digit', month: 'short', timeZone: 'UTC'}) + ' ' +
    d.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit', timeZone: 'UTC'}) + ' UTC';
}
const pval = (v) => (v == null ? 'n/a' : v < 0.001 ? '<0.001' : num(v, 3));
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const DIARY_TEXT = {logged: 'logged', unlogged: 'nothing logged', not_synced: 'not synced', in_progress: 'today, in progress'};

// -- data --------------------------------------------------------------------
async function load(days) {
  const seq = ++S.seq;
  S.days = days;
  for (const b of document.querySelectorAll('.seg button')) b.setAttribute('aria-pressed', String(+b.dataset.days === days));
  $('content').classList.add('refetch');
  let data;
  try {
    const r = await fetch(BASE + '/data?days=' + days, {credentials: 'same-origin', cache: 'no-store'});
    if (r.status === 401) { location.reload(); return; }
    data = await r.json();
    if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
  } catch (e) {
    if (seq !== S.seq) return;
    $('content').classList.remove('refetch');
    clear($('banners')).append(el('div', {class: 'banner'}, el('b', {text: 'Could not load data. '}),
      String(e.message || e) + (S.data ? ' Showing the last data that loaded.' : ''), ' ',
      el('button', {class: 'link', type: 'button', text: 'Retry', on: {click: () => load(days)}})));
    if (!S.data) { $('skeleton').classList.add('hidden'); clear($('sync')).append('Not loaded'); }
    return;
  }
  if (seq !== S.seq) return;
  S.data = data;
  S.hover = null;
  $('content').classList.remove('refetch');
  $('skeleton').classList.add('hidden');
  $('loaded').classList.remove('hidden');
  render();
}

function render() {
  const d = S.data;
  hideTip();
  renderHeader(d); renderBanners(d); renderTiles(d); renderReliability(d);
  renderPlots(d); renderFlagged(d); renderDisruptions(d); renderDetails(d); renderFooter(d);
}

// -- header, banners ---------------------------------------------------------
function renderHeader(d) {
  const s = d.sync, node = clear($('sync'));
  node.className = 'sync small ' + (s.stale ? 'stale' : 'muted');
  node.append('Last sync ' + fsync(s.last_successful_sync) + (s.stale ? ' \u00b7 stale' : ''));
  $('range').textContent = fd(d.window.from) + ' \u2013 ' + fdy(d.window.to) +
    (d.window.ends_today ? '' : ' (today has no reading yet)');
}

function renderBanners(d) {
  const box = clear($('banners')), s = d.sync;
  if (s.last_attempt_failed || s.stale) {
    const parts = [];
    if (s.last_attempt_failed) parts.push('The last sync attempt failed (' + (s.last_error_kind || 'unknown error') +
      ') at ' + fsync(s.last_attempt_at) + '.');
    if (s.stale) parts.push(s.last_successful_sync
      ? 'No successful sync for ' + (s.age_hours > 72 ? num(s.age_hours / 24) + ' days' : num(s.age_hours) + ' hours') +
        ' (stale after ' + s.stale_after_hours + ' hours).'
      : 'No sync has ever succeeded.');
    parts.push(s.last_successful_sync
      ? 'Everything below is the last-known data, as of ' + fsync(s.last_successful_sync) + '.'
      : 'There is no data to show yet.');
    box.append(el('div', {class: 'banner'}, el('b', {text: s.last_attempt_failed ? 'Sync failed. ' : 'Data is stale. '}),
      parts.join(' ')));
  }
  const over = d.disruptions.filter((x) => x.overlaps_window);
  if (over.length) {
    const names = over.map((x) => x.label + ', ' + fd(x.from) + ' \u2013 ' + fdy(x.to)).join('; ');
    const c = d.coverage;
    const all = c.disrupted === c.days;
    box.append(el('div', {class: 'banner'},
      el('b', {text: all ? 'All fits suppressed. ' : 'Not comparable with an undisturbed window. '}),
      all ? 'Every day in this window is inside a disruption period (' + names + '). The charts show the readings, but no trend, rate or maintenance figure is fitted.'
          : 'This window overlaps a disruption period (' + names + '). ' + plural(c.disrupted, 'day') + ' of ' + c.days +
            ' are left out of every fit and of the intake average, so the figures describe only the remaining ' +
            plural(c.days - c.disrupted, 'day') + '.'));
  }
}

// -- tiles -------------------------------------------------------------------
function tile(label, value, sub, note, none) {
  return el('div', {class: 'card tile'}, el('div', {class: 'label', text: label}),
    el('div', {class: 'value' + (none ? ' none' : ''), text: value}),
    sub && el('div', {class: 'sub', text: sub}), note && el('div', {class: 'note', text: note}));
}

function renderTiles(d) {
  const box = clear($('tiles')), m = d.mean7, t = d.trend, it = d.intake, c = d.coverage;
  // 7-day mean
  if (m.mean_lb == null) {
    box.append(tile('7-day mean', 'No readings', null, 'None in the 7 days to ' + fd(m.as_of) + '.', true));
  } else {
    const vs = m.vs.map((v) => v.delta_lb == null ? 'no readings ' + v.days_back + ' days ago'
      : signed(v.delta_lb, 1) + ' lb vs ' + v.days_back + ' days ago').join(' \u00b7 ');
    const basis = m.vs.filter((v) => v.delta_lb != null).map((v) => v.days + ' of 7 days').join(' and ');
    box.append(tile('7-day mean', num(m.mean_lb, 1) + ' lb', vs,
      'Mean of ' + m.days + ' of 7 days to ' + fd(m.as_of) + (basis ? '; compared with means of ' + basis : '') + '.'));
  }
  // Rate and implied maintenance only exist with a fit.
  if (t) {
    box.append(tile('Rate', num(t.ols.slope_per_week, 2) + ' lb/wk',
      num(t.pct_bw_per_week, 2) + ' %bw/wk \u00b7 95% CI ' + num(t.ols.ci95_per_week[0], 2) + ' to ' + num(t.ols.ci95_per_week[1], 2),
      'OLS over ' + t.n + ' readings spanning ' + t.span_days + ' days.'));
  }
  // Intake vs goal: the gap leads, over every logged day; the stricter figure is a sensitivity check
  const basis = it.days + ' of ' + c.diary_days + ' complete days' +
    (it.flagged_days ? ', ' + it.flagged_days + ' flagged and still counted' : '') +
    (it.disrupted_excluded ? ' \u00b7 ' + it.disrupted_excluded + ' disrupted excluded' : '') +
    (c.in_progress ? ' \u00b7 today not counted' : '') + '.';
  const wo = it.without_incomplete;
  const sens = !it.days ? '' : wo
    ? ' Sensitivity: ' + (wo.gap_kcal == null ? num(wo.avg_kcal) + ' kcal/day' : signed(wo.gap_kcal) + ' kcal/day (' + num(wo.avg_kcal) + ' avg)') +
      ' without the ' + plural(it.incomplete_days, 'probably incomplete day') + '.'
    : ' Sensitivity: no probably incomplete days, so excluding them changes nothing.';
  if (!it.days) {
    box.append(tile('Intake vs goal', 'No usable days', null, basis, true));
  } else if (it.gap_kcal == null) {
    box.append(tile('Intake', num(it.avg_kcal) + ' kcal/day', 'No calorie goal synced, so no gap.', basis + sens));
  } else {
    box.append(tile('Intake vs goal', signed(it.gap_kcal) + ' kcal/day',
      num(it.avg_kcal) + ' avg against ' + num(it.goal_kcal) + (it.goal_varies ? ' avg goal' : ' goal'), basis + sens));
  }
  if (t) {
    const mt = d.maintenance;
    if (mt) {
      box.append(tile('Implied maintenance', num(Math.round(mt.kcal / 10) * 10) + ' kcal/day',
        'from intake + weight change, this window',
        'Range ' + num(Math.round(mt.range_kcal[0] / 10) * 10) + ' to ' + num(Math.round(mt.range_kcal[1] / 10) * 10) +
        ' \u00b7 ' + mt.intake_days + ' intake days \u00b7 assumes ' + num(mt.kcal_per_lb) +
        ' kcal/lb. The range covers rate uncertainty only, not logging error.'));
    } else {
      box.append(tile('Implied maintenance', 'Not available', null,
        'Needs at least ' + d.maintenance_needs_days + ' usable diary days; this window has ' + it.days + '.', true));
    }
  }
}

// -- reliability strip -------------------------------------------------------
function renderReliability(d) {
  const box = clear($('reliability')), c = d.coverage, t = d.trend;
  const cov = 'Coverage: ' + c.weighed + '/' + c.days + ' days weighed \u00b7 ' + c.logged + '/' + c.diary_days + ' days logged (' + c.flagged + ' flagged)' +
    (c.in_progress ? ' \u00b7 today not counted' : '');
  if (!t) {
    const u = d.trend_unavailable;
    const msg = u.reason === 'too_few'
      ? 'Not enough readings to fit a trend. ' + u.weighed + ' of ' + c.days + ' days weighed; ' + u.needed + ' needed.'
      : u.reason === 'all_disrupted'
        ? 'No trend fitted: the whole window is inside a disruption period. ' + u.weighed + ' of ' + c.days + ' days weighed.'
        : 'Not enough readings outside disruption periods to fit a trend. ' + u.weighed + ' of ' + c.days +
          ' days weighed, ' + u.usable + ' usable; ' + u.needed + ' needed.';
    box.append(el('div', {class: 'strip'}, el('span', {class: 'chip grey', text: '\u2013 Too few readings'}),
      el('span', {text: msg}), el('span', {class: 'muted', text: cov})));
    return;
  }
  const chip = t.detectable ? el('span', {class: 'chip good', text: '\u2713 Detectable'})
    : el('span', {class: 'chip warn', text: '\u25b3 Below detection floor'});
  box.append(el('div', {class: 'strip'}, chip, el('span', {text: cov}),
    el('span', {text: 'Detection floor: ' + num(t.mde_per_week, 2) + ' lb/wk at 80% power'}),
    el('span', {text: 'OLS ' + num(t.ols.slope_per_week, 2) + ' \u00b7 Theil\u2013Sen ' + num(t.theil_sen.slope_per_week, 2) +
      ' \u00b7 Mann\u2013Kendall p ' + pval(t.mann_kendall.p_value) + ' '},
      el('span', {title: t.directions_agree ? 'All three estimates point the same way' : 'The three estimates do not agree on direction',
        text: t.directions_agree ? '\u2713 agree' : '\u26a0 disagree on direction'}))));
}

// -- charts ------------------------------------------------------------------
const ML = 46, MR = 60;
function niceTicks(lo, hi, n) {
  const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / mag;
  const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag, out = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toFixed(6));
  return out;
}
function hatch(id) {
  return sv('pattern', {id, width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)'},
    sv('line', {x1: 0, y1: 0, x2: 0, y2: 6, stroke: 'var(--muted)', 'stroke-width': 1.2, 'stroke-opacity': .55}));
}
function crossHatch(id) {
  return sv('pattern', {id, width: 4, height: 4, patternUnits: 'userSpaceOnUse'},
    sv('path', {d: 'M0 0L4 4M4 0L0 4', stroke: 'var(--muted)', 'stroke-width': .9}));
}
// Runs of consecutive day indexes for which pick(day) is true -> [[from, to], ...]
function runs(days, pick) {
  const out = [];
  days.forEach((day, i) => {
    if (!pick(day)) return;
    const last = out[out.length - 1];
    if (last && last[1] === i - 1) last[1] = i; else out.push([i, i]);
  });
  return out;
}

function renderPlots(d) {
  const W = Math.max(320, Math.floor($('plots').clientWidth - 32)), N = d.days.length;
  const plotW = W - ML - MR, slot = plotW / N;
  const g = S.geom = {W, N, plotW, slot, cx: (i) => ML + (i + .5) * slot, x0: (i) => ML + i * slot, cross: []};
  const step = Math.max(1, Math.ceil(N / Math.max(2, Math.floor(plotW / 58))));
  g.xLabels = d.days.map((_, i) => (N - 1 - i) % step === 0);
  drawCoverage(d, g); drawWeight(d, g); drawIntake(d, g);
  if (S.hover != null) showDay(S.hover);
}

function frame(g, H, extra) {
  const svg = sv('svg', {viewBox: '0 0 ' + g.W + ' ' + H, height: H, role: 'img', ...extra});
  svg.addEventListener('pointermove', (e) => {
    const r = svg.getBoundingClientRect();
    const i = Math.floor(((e.clientX - r.left) * (g.W / r.width) - ML) / g.slot);
    if (i < 0 || i >= g.N) { hideTip(); return; }
    showDay(i, e.clientX, e.clientY);
  });
  svg.addEventListener('pointerleave', hideTip);
  return svg;
}
function disruptionBands(d, g, svg, y, h, pid) {
  for (const [a, b] of runs(d.days, (x) => x.disruption))
    svg.append(sv('rect', {x: g.x0(a), y, width: (b - a + 1) * g.slot, height: h, fill: 'url(#' + pid + ')'}));
}
function xAxis(d, g, svg, y) {
  svg.append(sv('line', {x1: ML, x2: ML + g.plotW, y1: y, y2: y, stroke: 'var(--axis)'}));
  d.days.forEach((day, i) => {
    if (g.xLabels[i]) svg.append(sv('text', {x: g.cx(i), y: y + 15, 'text-anchor': 'middle', text: fd(day.date)}));
  });
}
function crosshair(g, svg, y1, y2) {
  const line = sv('line', {y1, y2, stroke: 'var(--muted)', 'stroke-width': 1, visibility: 'hidden'});
  svg.append(line); g.cross.push(line);
}
function swatch(kind) {
  const s = sv('svg', {width: 18, height: 12, viewBox: '0 0 18 12', 'aria-hidden': 'true'});
  const add = (tag, attrs) => s.append(sv(tag, attrs));
  if (kind === 'dot') add('circle', {cx: 9, cy: 6, r: 4, fill: 'var(--s1-soft)'});
  if (kind === 'dot-out') add('circle', {cx: 9, cy: 6, r: 3.4, fill: 'var(--card)', stroke: 'var(--s1-soft)', 'stroke-width': 1.5});
  if (kind === 'mean') add('line', {x1: 1, x2: 17, y1: 6, y2: 6, stroke: 'var(--s1)', 'stroke-width': 2});
  if (kind === 'ols' || kind === 'goal') add('line', {x1: 1, x2: 17, y1: 6, y2: 6, stroke: 'var(--muted)', 'stroke-width': 1.5, 'stroke-dasharray': '5 3'});
  if (kind === 'gap') add('rect', {x: 3, y: 0, width: 12, height: 12, fill: 'var(--gap)', stroke: 'var(--line)'});
  if (kind === 'hatch') { s.append(sv('defs', {}, hatch('sw-h'))); add('rect', {x: 3, y: 0, width: 12, height: 12, fill: 'url(#sw-h)'}); }
  if (kind === 'bar') add('rect', {x: 5, y: 1, width: 8, height: 11, fill: 'var(--s2-soft)'});
  if (kind === 'bar-flag') { add('rect', {x: 5, y: 3, width: 8, height: 9, fill: 'var(--mutedfill)'}); add('path', {d: 'M9 3V0h5l-1.5 1.5L14 3z', fill: 'var(--muted)'}); }
  if (kind === 'flag') add('path', {d: 'M6 12V1h7l-2.2 2.5L13 6H6', fill: 'var(--muted)', stroke: 'var(--muted)', 'stroke-width': .8});
  if (kind === 'bar-today') add('rect', {x: 5, y: 1.5, width: 8, height: 10, fill: 'none', stroke: 'var(--s2)', 'stroke-dasharray': '2 2'});
  if (kind === 'imean') add('line', {x1: 1, x2: 17, y1: 6, y2: 6, stroke: 'var(--s2)', 'stroke-width': 2});
  if (kind === 'w-on') add('rect', {x: 4, y: 1, width: 10, height: 10, fill: 'var(--s1)'});
  if (kind === 'd-on') add('rect', {x: 4, y: 1, width: 10, height: 10, fill: 'var(--s2)'});
  if (kind === 'd-half') { add('rect', {x: 4.5, y: 1.5, width: 9, height: 9, fill: 'none', stroke: 'var(--s2)'}); add('rect', {x: 4, y: 6, width: 10, height: 5, fill: 'var(--s2)'}); }
  if (kind === 'off') add('rect', {x: 4.5, y: 1.5, width: 9, height: 9, fill: 'none', stroke: 'var(--axis)'});
  if (kind === 'd-x') { s.append(sv('defs', {}, crossHatch('sw-x'))); add('rect', {x: 4.5, y: 1.5, width: 9, height: 9, fill: 'url(#sw-x)', stroke: 'var(--axis)'}); }
  if (kind === 'd-today') { add('rect', {x: 4.5, y: 1.5, width: 9, height: 9, fill: 'none', stroke: 'var(--s2)', 'stroke-dasharray': '2 2'}); }
  return s;
}
function legend(id, items) {
  clear($(id)).append(...items.filter(Boolean).map(([kind, text]) => el('span', {}, kind === 'none' ? null : swatch(kind), text)));
}

function drawCoverage(d, g) {
  const cell = Math.max(3, Math.min(14, g.slot - 2)), gapY = Math.max(5, 13 - cell), H = cell * 2 + gapY + 8;
  const svg = frame(g, H, {'aria-label': 'Coverage: one cell per day for weight readings and diary logging'});
  svg.append(sv('defs', {}, hatch('h-cov'), crossHatch('x-cov')));
  const rows = [4, 4 + cell + gapY];
  svg.append(sv('text', {x: ML - 6, y: rows[0] + cell / 2 + 4, 'text-anchor': 'end', text: 'Weight'}));
  svg.append(sv('text', {x: ML - 6, y: rows[1] + cell / 2 + 4, 'text-anchor': 'end', text: 'Diary'}));
  d.days.forEach((day, i) => {
    const x = g.cx(i) - cell / 2, box = (y, attrs) => sv('rect', {x, y, width: cell, height: cell, ...attrs});
    const outline = (y, stroke, extra) => sv('rect', {x: x + .5, y: y + .5, width: cell - 1, height: cell - 1, fill: 'none', stroke, ...extra});
    svg.append(day.weight_lb != null ? box(rows[0], {fill: 'var(--s1)'}) : outline(rows[0], 'var(--axis)'));
    const y = rows[1];
    if (day.diary === 'logged' && !day.flags.length) svg.append(box(y, {fill: 'var(--s2)'}));
    else if (day.diary === 'logged') svg.append(outline(y, 'var(--s2)'), sv('rect', {x, y: y + cell / 2, width: cell, height: cell / 2, fill: 'var(--s2)'}));
    else if (day.diary === 'not_synced') svg.append(outline(y, 'var(--axis)', {fill: 'url(#x-cov)'}));
    else if (day.diary === 'in_progress') svg.append(outline(y, 'var(--s2)', {'stroke-dasharray': '2 2'}));
    else svg.append(outline(y, 'var(--axis)'));
  });
  disruptionBands(d, g, svg, 1, H - 2, 'h-cov');
  clear($('cov')).append(svg);
  const has = (fn) => d.days.some(fn);
  legend('cov-legend', [['w-on', 'reading'], ['off', 'none'], ['d-on', 'logged'],
    has((x) => x.flags.length) && ['d-half', 'logged, flagged'],
    has((x) => x.diary === 'not_synced') && ['d-x', 'not synced'],
    has((x) => x.diary === 'in_progress') && ['d-today', 'today, in progress'],
    has((x) => x.disruption) && ['hatch', 'disruption period']]);
}

function drawWeight(d, g) {
  const H = 260, MT = 12, MB = 24, pH = H - MT - MB, t = d.trend;
  const svg = frame(g, H, {'aria-label': 'Weight: daily readings, 7-day rolling mean and fitted trend. The same values are in the All readings table under Details.'});
  const vals = [];
  d.days.forEach((x) => { if (x.weight_lb != null) vals.push(x.weight_lb); if (x.mean7_lb != null) vals.push(x.mean7_lb); });
  const fit = (i) => t.ols.intercept + t.ols.slope_per_day * i;
  if (t) vals.push(fit(t.first_index), fit(t.last_index));
  svg.append(sv('defs', {}, hatch('h-w')));
  if (!vals.length) {
    svg.append(sv('text', {x: ML + g.plotW / 2, y: MT + pH / 2, 'text-anchor': 'middle', text: 'No weight readings in this window'}));
    xAxis(d, g, svg, MT + pH); disruptionBands(d, g, svg, MT, pH, 'h-w');
    clear($('wchart')).append(svg); legend('w-legend', []); return;
  }
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = Math.max(.5, (hi - lo) * .12); lo -= pad; hi += pad;
  const y = (v) => MT + pH * (1 - (v - lo) / (hi - lo));
  // gap days behind everything, then disruption hatching
  for (const [a, b] of runs(d.days, (x) => x.weight_lb == null))
    svg.append(sv('rect', {x: g.x0(a), y: MT, width: (b - a + 1) * g.slot, height: pH, fill: 'var(--gap)'}));
  disruptionBands(d, g, svg, MT, pH, 'h-w');
  for (const v of niceTicks(lo, hi, 5)) {
    svg.append(sv('line', {x1: ML, x2: ML + g.plotW, y1: y(v), y2: y(v), stroke: 'var(--grid)'}));
    svg.append(sv('text', {x: ML - 6, y: y(v) + 4, 'text-anchor': 'end', text: num(v, hi - lo < 4 ? 1 : 0)}));
  }
  xAxis(d, g, svg, MT + pH);
  if (t) svg.append(sv('line', {x1: g.cx(t.first_index), y1: y(fit(t.first_index)), x2: g.cx(t.last_index), y2: y(fit(t.last_index)),
    stroke: 'var(--muted)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4'}));
  crosshair(g, svg, MT, MT + pH);
  const r = Math.max(1.8, Math.min(4, g.slot * .32));
  d.days.forEach((day, i) => {
    if (day.weight_lb == null) return;
    svg.append(sv('circle', {cx: g.cx(i), cy: y(day.weight_lb), r, fill: day.in_fit ? 'var(--s1-soft)' : 'var(--card)',
      stroke: day.in_fit ? 'var(--card)' : 'var(--s1-soft)', 'stroke-width': day.in_fit ? Math.min(2, r / 2) : 1.5}));
  });
  // rolling mean: joined only across consecutive days, never across a gap
  let lastMean = null;
  for (const [a, b] of runs(d.days, (x) => x.mean7_lb != null)) {
    if (a === b) svg.append(sv('circle', {cx: g.cx(a), cy: y(d.days[a].mean7_lb), r: 1.6, fill: 'var(--s1)'}));
    else {
      let p = '';
      for (let i = a; i <= b; i++) p += (i === a ? 'M' : 'L') + g.cx(i).toFixed(1) + ' ' + y(d.days[i].mean7_lb).toFixed(1);
      svg.append(sv('path', {d: p, fill: 'none', stroke: 'var(--s1)', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round'}));
    }
    lastMean = b;
  }
  if (lastMean != null) {
    const v = d.days[lastMean].mean7_lb;
    svg.append(sv('circle', {cx: g.cx(lastMean), cy: y(v), r: 4, fill: 'var(--s1)', stroke: 'var(--card)', 'stroke-width': 2}));
    svg.append(sv('text', {class: 'strong', x: g.cx(lastMean) + 9, y: y(v) + 4, text: num(v, 1)}));
  }
  clear($('wchart')).append(svg);
  const has = (fn) => d.days.some(fn);
  legend('w-legend', [['dot', 'daily reading'], has((x) => x.weight_lb != null && !x.in_fit) && ['dot-out', 'reading left out of the fit'],
    ['mean', '7-day mean (breaks at gaps)'], t && ['ols', 'OLS fit'],
    has((x) => x.weight_lb == null) && ['gap', 'no reading'], has((x) => x.disruption) && ['hatch', 'disruption period']]);
}

function drawIntake(d, g) {
  const H = 200, MT = 14, MB = 24, pH = H - MT - MB;
  const svg = frame(g, H, {'aria-label': 'Intake: daily kcal, goal and 7-day mean. The same values are in the All diary totals table under Details.'});
  svg.append(sv('defs', {}, hatch('h-i')));
  const vals = d.days.flatMap((x) => [x.kcal, x.goal_kcal]).filter((v) => v != null);
  const hi = Math.max(500, ...vals) * 1.08, y = (v) => MT + pH * (1 - v / hi);
  disruptionBands(d, g, svg, MT, pH, 'h-i');
  for (const v of niceTicks(0, hi, 4)) {
    if (v > 0) svg.append(sv('line', {x1: ML, x2: ML + g.plotW, y1: y(v), y2: y(v), stroke: 'var(--grid)'}));
    svg.append(sv('text', {x: ML - 6, y: y(v) + 4, 'text-anchor': 'end', text: num(v)}));
  }
  const bw = Math.max(1, Math.min(24, g.slot - 2)), rr = Math.min(4, bw / 2), base = MT + pH;
  d.days.forEach((day, i) => {
    if (day.kcal == null) return;  // unlogged or not synced: an empty slot, never a zero bar
    const x = g.cx(i) - bw / 2, top = Math.min(y(day.kcal), base - rr);
    const path = 'M' + x + ' ' + base + 'V' + (top + rr) + 'Q' + x + ' ' + top + ' ' + (x + rr) + ' ' + top + 'H' + (x + bw - rr) +
      'Q' + (x + bw) + ' ' + top + ' ' + (x + bw) + ' ' + (top + rr) + 'V' + base + 'Z';
    if (day.diary === 'in_progress') svg.append(sv('path', {d: path, fill: 'none', stroke: 'var(--s2)', 'stroke-dasharray': '3 2'}));
    else {
      svg.append(sv('path', {d: path, fill: day.probably_incomplete ? 'var(--mutedfill)' : 'var(--s2-soft)'}));
      const fx = g.cx(i), fy = top - 3;
      if (day.flags.length && g.slot >= 9) svg.append(sv('path', {d: 'M' + fx + ' ' + fy + 'v-8h6l-2 2.2 2 2.2h-6', fill: 'var(--muted)', stroke: 'var(--muted)', 'stroke-width': .8}));
    }
  });
  xAxis(d, g, svg, base);
  // goal: dashed reference, one segment per run of days sharing a goal
  let lastGoal = null;
  for (const [a, b] of runs(d.days, (x) => x.goal_kcal != null)) {
    let p = '';
    for (let i = a; i <= b; i++) {
      const gy = y(d.days[i].goal_kcal).toFixed(1);
      p += (i === a ? 'M' : 'L') + g.x0(i).toFixed(1) + ' ' + gy + 'L' + g.x0(i + 1).toFixed(1) + ' ' + gy;
    }
    svg.append(sv('path', {d: p, fill: 'none', stroke: 'var(--muted)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4'}));
    lastGoal = b;
  }
  if (lastGoal === g.N - 1) {
    const v = d.days[lastGoal].goal_kcal;
    svg.append(sv('text', {x: ML + g.plotW + 5, y: y(v) + 4, text: num(v) + ' goal'}));
  }
  crosshair(g, svg, MT, base);
  for (const [a, b] of runs(d.days, (x) => x.kcal_mean7 != null)) {
    if (a === b) { svg.append(sv('circle', {cx: g.cx(a), cy: y(d.days[a].kcal_mean7), r: 1.8, fill: 'var(--s2)'})); continue; }
    let p = '';
    for (let i = a; i <= b; i++) p += (i === a ? 'M' : 'L') + g.cx(i).toFixed(1) + ' ' + y(d.days[i].kcal_mean7).toFixed(1);
    svg.append(sv('path', {d: p, fill: 'none', stroke: 'var(--s2)', 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round'}));
  }
  clear($('ichart')).append(svg);
  const has = (fn) => d.days.some(fn);
  legend('i-legend', [['bar', 'daily kcal'], has((x) => x.flags.length) && ['flag', 'flagged, still counted'],
    has((x) => x.probably_incomplete) && ['bar-flag', 'probably incomplete'],
    has((x) => x.diary === 'in_progress' && x.kcal != null) && ['bar-today', 'today so far'],
    has((x) => x.kcal_mean7 != null) && ['imean', '7-day mean of logged days (drawn where at least 5 of the 7 are logged)'],
    has((x) => x.goal_kcal != null) && ['goal', 'goal'], has((x) => x.disruption) && ['hatch', 'disruption period'],
    has((x) => x.kcal == null) && ['none', 'empty slot = nothing logged or not synced, never zero']]);
}

// -- hover / keyboard readout ------------------------------------------------
function showDay(i, px, py) {
  const d = S.data, g = S.geom, day = d.days[i], tip = clear($('tip'));
  S.hover = i;
  for (const line of g.cross) { line.setAttribute('x1', g.cx(i)); line.setAttribute('x2', g.cx(i)); line.setAttribute('visibility', 'visible'); }
  const row = (k, v) => el('div', {class: 'r'}, el('span', {text: k}), el('span', {text: v}));
  tip.append(...[el('div', {class: 't', text: fdw(day.date)}),
    row('Reading', day.weight_lb == null ? 'none' : num(day.weight_lb, 1) + ' lb'),
    row('7-day mean', day.mean7_lb == null ? 'n/a' : num(day.mean7_lb, 1) + ' lb (' + day.mean7_days + ' of 7 days)'),
    row('Intake', day.kcal == null ? DIARY_TEXT[day.diary] : num(day.kcal) + ' kcal' + (day.diary === 'in_progress' ? ' so far' : '')),
    day.kcal_mean7 != null && row('Intake 7-day mean', num(day.kcal_mean7) + ' kcal (' + day.kcal_mean7_days + ' of 7 days)'),
    day.entry_count != null && row('Entries', String(day.entry_count))].filter(Boolean));
  if (day.flags.length) tip.append(el('div', {class: 'f', text: 'Flagged: ' + day.flags.join(', ')}));
  if (day.disruption) tip.append(el('div', {class: 'f', text: 'Disruption: ' + day.disruption + ' (left out of fits)'}));
  tip.style.display = 'block';
  if (px == null) {
    const r = $('wchart').getBoundingClientRect();
    px = r.left + g.cx(i) * (r.width / g.W); py = r.top + 20;
  }
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.max(4, px + 14 + w > innerWidth ? px - 14 - w : px + 14) + 'px';
  tip.style.top = Math.max(4, Math.min(py + 12, innerHeight - h - 4)) + 'px';
}
function hideTip() {
  $('tip').style.display = 'none';
  if (S.geom) for (const line of S.geom.cross) line.setAttribute('visibility', 'hidden');
  S.hover = null;
}
$('plots').addEventListener('keydown', (e) => {
  if (!S.data) return;
  const n = S.data.days.length;
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault();
    showDay(Math.max(0, Math.min(n - 1, (S.hover == null ? n : S.hover) + (e.key === 'ArrowLeft' ? -1 : 1))));
  } else if (e.key === 'Escape') hideTip();
});
$('plots').addEventListener('blur', hideTip);

// -- flagged days ------------------------------------------------------------
const FLAG_PREVIEW = 12;
function renderFlagged(d) {
  const box = clear($('flagged')), r = d.flag_rules, it = d.intake, n = d.flagged.length;
  const rules = 'Checks: fewer than ' + r.low_entries + ' entries with under ' + r.incomplete_kcal_pct +
    '% of the goal logged is \u201cprobably incomplete\u201d; fewer than ' + r.low_entries +
    ' entries with normal or high kcal is \u201ccoarsely logged\u201d; any quick-add is \u201cnutrients incomplete\u201d.';
  if (!n) {
    box.append(el('p', {class: 'muted', text: 'No days in this window tripped a check. ' + rules}));
    return;
  }
  const item = (f) => el('li', {}, el('b', {text: fd(f.date)}),
    ' \u2014 ' + f.reasons.join(', ') + (f.kcal != null ? ' (' + num(f.kcal) + ' kcal logged)' : '') + ' \u2192 ' + f.verdicts.join(', ') +
    (f.in_disruption ? ' \u00b7 in a disruption period' : ''));
  const list = el('ul', {class: 'flags'}, d.flagged.slice(0, S.showAllFlags ? n : FLAG_PREVIEW).map(item));
  box.append(list);
  if (n > FLAG_PREVIEW) {
    box.append(el('p', {class: 'small'}, 'Showing ' + (S.showAllFlags ? n : FLAG_PREVIEW) + ' of ' + n + ' \u00b7 ',
      el('button', {class: 'link', type: 'button', text: S.showAllFlags ? 'show fewer' : 'show all',
        on: {click: () => { S.showAllFlags = !S.showAllFlags; renderFlagged(d); }}})));
  }
  const wo = it.without_incomplete;
  box.append(el('p', {class: 'small', text: 'Flagged days stay in the intake average. ' + (wo
    ? 'Without the ' + plural(it.incomplete_days, 'probably incomplete day') + ' it is ' + num(wo.avg_kcal) + ' kcal/day (' +
      plural(wo.days, 'day') + ') instead of ' + num(it.avg_kcal) + ' (' + plural(it.days, 'day') + ').'
    : 'None in the average is probably incomplete, so there is no stricter figure to compare.')}),
    el('p', {class: 'muted small', text: rules}));
}

// -- disruption periods ------------------------------------------------------
async function postDisruption(body, errNode) {
  errNode.textContent = '';
  try {
    const r = await fetch(BASE + '/disruptions', {method: 'POST', credentials: 'same-origin',
      headers: {'content-type': 'application/json'}, body: JSON.stringify(body)});
    if (r.status === 401) { location.reload(); return; }
    const out = await r.json();
    if (!r.ok) throw new Error(out.error || ('HTTP ' + r.status));
    await load(S.days);
  } catch (e) { errNode.textContent = 'Not saved: ' + (e.message || e); }
}
function renderDisruptions(d) {
  const box = clear($('disruptions')), err = el('div', {class: 'err', role: 'alert'});
  const from = el('input', {type: 'date', 'aria-label': 'From', required: true});
  const to = el('input', {type: 'date', 'aria-label': 'To', required: true});
  const label = el('input', {type: 'text', 'aria-label': 'Label', placeholder: 'Label', maxlength: 60, required: true});
  const add = () => {
    if (!from.value || !to.value || !label.value.trim()) { err.textContent = 'Give a from date, a to date and a label.'; return; }
    postDisruption({action: 'add', from: from.value, to: to.value, label: label.value}, err);
  };
  const rows = d.disruptions.map((x) => el('tr', {}, el('td', {text: fdy(x.from)}), el('td', {text: fdy(x.to)}),
    el('td', {class: 'wrap'}, x.label, x.overlaps_window ? el('span', {class: 'muted small', text: ' \u00b7 overlaps this window'}) : null),
    el('td', {}, el('button', {class: 'link', type: 'button', text: 'remove', 'aria-label': 'Remove ' + x.label,
      on: {click: () => postDisruption({action: 'remove', id: x.id}, err)}}))));
  if (!rows.length) rows.push(el('tr', {}, el('td', {colspan: 4, class: 'muted', text: 'No disruption periods.'})));
  rows.push(el('tr', {}, el('td', {}, from), el('td', {}, to), el('td', {}, label),
    el('td', {}, el('button', {class: 'btn', type: 'button', text: 'Add', on: {click: add}}))));
  box.append(el('div', {class: 'scroll'}, el('table', {}, el('thead', {}, el('tr', {},
    ['From', 'To', 'Label', ''].map((h) => el('th', {text: h})))), el('tbody', {}, rows))), err);
}

// -- details -----------------------------------------------------------------
function table(heads, rows, tall) {
  return el('div', {class: tall ? 'xscroll' : 'scroll'}, el('table', {}, el('thead', {}, el('tr', {}, heads.map((h) => el('th', {text: h})))),
    el('tbody', {}, rows.map((r) => el('tr', {}, r.map((c, i) => el('td', {class: i === r.length - 1 ? 'wrap' : null, text: c})))))));
}
function renderDetails(d) {
  const box = clear($('details')), t = d.trend, c = d.coverage;
  box.append(el('h3', {text: 'Full statistics, ' + fd(d.window.from) + ' \u2013 ' + fdy(d.window.to)}));
  if (!t) {
    box.append(el('p', {class: 'muted', text: 'No fit for this window: ' + d.trend_unavailable.usable + ' usable readings, ' +
      d.trend_unavailable.needed + ' needed (' + c.weighed + ' of ' + c.days + ' days weighed, ' + c.disrupted + ' days in a disruption period).'}));
  } else {
    const o = t.ols, ts = t.theil_sen, mk = t.mann_kendall;
    box.append(table(['Statistic', 'Value'], [
      ['Readings used (n)', t.n + ' of ' + c.weighed + ' weighed days' + (c.weighed > t.n ? ' (rest in a disruption period)' : '')],
      ['Span', t.span_days + ' days, ' + fd(d.days[t.first_index].date) + ' to ' + fd(d.days[t.last_index].date)],
      ['OLS slope', num(o.slope_per_day, 4) + ' lb/day \u00b7 ' + num(o.slope_per_week, 3) + ' lb/week'],
      ['HAC standard error', num(o.se_per_day, 4) + ' lb/day \u00b7 ' + num(o.se_per_week, 3) + ' lb/week (Newey\u2013West, Bartlett kernel)'],
      ['HAC lag', String(o.hac_lag)],
      ['95% CI', num(o.ci95_per_week[0], 3) + ' to ' + num(o.ci95_per_week[1], 3) + ' lb/week (normal approximation)'],
      ['p', pval(o.p_value)],
      ['R\u00b2', o.r_squared == null ? 'n/a (no variation)' : num(o.r_squared, 3)],
      ['Residual SD', num(o.residual_sd, 3) + ' lb'],
      ['Theil\u2013Sen slope', num(ts.slope_per_day, 4) + ' lb/day \u00b7 ' + num(ts.slope_per_week, 3) + ' lb/week'],
      ['Theil\u2013Sen 95% CI', num(ts.ci95_per_week[0], 3) + ' to ' + num(ts.ci95_per_week[1], 3) + ' lb/week (Sen 1968)'],
      ['Mann\u2013Kendall S', String(mk.s)], ['Mann\u2013Kendall var(S)', num(mk.var_s, 2) + ' (tie-corrected)'],
      ['Mann\u2013Kendall z', num(mk.z, 3)], ['Mann\u2013Kendall tau', num(mk.tau, 3)],
      ['Mann\u2013Kendall p', pval(mk.p_value) + ' (no autocorrelation correction, so optimistic for daily weights)'],
      ['MDE', num(t.mde_per_week, 3) + ' lb/week at 80% power (2.80 \u00d7 HAC SE) \u2014 observed ' +
        num(o.slope_per_week, 3) + (t.detectable ? ' clears it' : ' does not clear it')],
      ['Mean weight in fit', num(t.mean_weight_lb, 2) + ' lb (basis for %bw/week)'],
    ], true));
  }
  const rev = d.days.slice().reverse();
  box.append(el('h3', {text: 'All readings'}), table(['Date', 'Weight, lb', '7-day mean, lb', 'Days in mean', 'Note'],
    rev.filter((x) => x.weight_lb != null).map((x) => [fdy(x.date), num(x.weight_lb, 1), num(x.mean7_lb, 2), x.mean7_days + ' of 7',
      (x.readings > 1 ? 'mean of ' + x.readings + ' readings' : '') + (x.in_fit ? '' : (x.readings > 1 ? '; ' : '') + 'not in fit: ' + x.disruption)])));
  box.append(el('h3', {text: 'All diary totals'}), table(
    ['Date', 'kcal', 'Protein, g', 'Carbs, g', 'Fat, g', 'Fibre, g', 'Sodium, mg', 'Entries', 'Quick-adds', 'Flags'],
    rev.map((x) => {
      const v = (k, dp) => x[k] == null ? (x.diary === 'logged' || x.diary === 'in_progress' ? 'not recorded' : '') : num(x[k], dp);
      const state = x.diary === 'logged' ? x.flags.join(', ') : DIARY_TEXT[x.diary];
      return [fdy(x.date), v('kcal'), v('protein'), v('carbs'), v('fat'), v('fibre'), v('sodium'),
        x.entry_count == null ? '' : String(x.entry_count), x.quick_adds == null ? '' : String(x.quick_adds),
        [state, x.disruption ? 'disruption: ' + x.disruption : ''].filter(Boolean).join(' \u00b7 ')];
    })));
}

// -- footer, CSV -------------------------------------------------------------
function csv(d) {
  const cols = ['date', 'weight_lb', 'readings', 'mean7_lb', 'mean7_days', 'diary', 'kcal', 'protein', 'carbs', 'fat', 'fibre', 'sodium',
    'entry_count', 'quick_adds', 'goal_kcal', 'kcal_mean7', 'flags', 'probably_incomplete', 'disruption', 'in_fit', 'in_intake_average'];
  const cell = (v) => {
    if (v == null) return '';
    let s = Array.isArray(v) ? v.join('; ') : String(v);
    if (/^[=+\-@\t\r]/.test(s) && typeof v !== 'number') s = "'" + s;  // keep spreadsheets from running a label as a formula
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };
  return [cols.join(','), ...d.days.map((x) => cols.map((k) => cell(x[k])).join(','))].join('\n') + '\n';
}
function renderFooter(d) {
  const dl = el('button', {class: 'link', type: 'button', text: 'download window as CSV', on: {click: () => {
    const a = el('a', {href: URL.createObjectURL(new Blob([csv(d)], {type: 'text/csv'})),
      download: 'weight-intake-' + d.window.from + '-to-' + d.window.to + '.csv'});
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }}});
  clear($('foot')).append('Source: local MyFitnessPal mirror \u00b7 last sync ' + fsync(d.sync.last_successful_sync) + ' \u00b7 ', dl);
}

// -- wiring ------------------------------------------------------------------
for (const b of document.querySelectorAll('.seg button')) b.addEventListener('click', () => load(+b.dataset.days));
let resizeTimer;
addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { if (S.data) { hideTip(); renderPlots(S.data); } }, 120); });
load(14);
</script></body></html>
"""


def login(nonce: str, message: str = "") -> str:
    msg = f'<div class="banner" role="alert">{html.escape(message)}</div>' if message else ""
    return _LOGIN.replace("__NONCE__", nonce).replace("__MESSAGE__", msg)


def render(nonce: str) -> str:
    return _PAGE.replace("__NONCE__", nonce)
