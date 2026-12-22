"""Self-contained HTML report for one or more runs.

python -m quickbench.html results/a.json results/b.json -o report.html
python -m quickbench.html --pool NAME a-s11.json a-s12.json --pool b-s11.json b-s12.json -o report.html
"""
import argparse
import json

from .pool import add_run_args, load_runs
from .report import CAT_ORDER
from .stats import all_pairs, margin, reasoning_ended, seeds_note, verdict

TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>quickbench · __TITLE__</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#14171c;--mut:#5d6673;--line:#e3e6eb;--ok:#14804a;--okbg:#e6f6ed;--bad:#c0362c;--badbg:#fdecea;--warn:#a15c00;--warnbg:#fff4e0;--acc:#3b5bdb}
@media (prefers-color-scheme:dark){:root{--bg:#0f1216;--card:#171b21;--fg:#e8ebef;--mut:#99a2ad;--line:#2a3038;--ok:#4cc38a;--okbg:#12291e;--bad:#ff6b5f;--badbg:#311715;--warn:#f0b35a;--warnbg:#2e2310;--acc:#7c95ff}}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--fg)}
main{max-width:1200px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:34px 0 12px}.mut{color:var(--mut)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 0}.chip{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border:1px solid var(--line);border-radius:999px;background:var(--card);font-size:12.5px}
.dot{width:9px;height:9px;border-radius:50%;display:inline-block}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.card h3{margin:0 0 2px;font-size:14px;display:flex;align-items:center;gap:8px}.card .model{font-size:12px;color:var(--mut);margin-bottom:10px;word-break:break-all}
.big{font-size:34px;font-weight:700;letter-spacing:-.5px}.big small{font-size:14px;font-weight:500;color:var(--mut)}
.kv{display:grid;grid-template-columns:1fr auto;gap:3px 12px;margin-top:10px;font-size:13px}.kv span:nth-child(odd){color:var(--mut)}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{font-size:12px;color:var(--mut);font-weight:600;background:var(--card);position:sticky;top:0}
tr:last-child td{border-bottom:0}td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.best{font-weight:700;color:var(--ok)}
.bars{display:flex;flex-direction:column;gap:3px;min-width:220px}.bar{display:flex;align-items:center;gap:8px;font-size:12px}
.bar .track{flex:1;height:10px;background:var(--line);border-radius:6px;overflow:hidden}.bar .fill{height:100%;border-radius:6px}
.bar .v{width:40px;text-align:right;font-variant-numeric:tabular-nums}
.filters{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 10px}select,input{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg)}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.pill.ok{background:var(--okbg);color:var(--ok)}.pill.bad{background:var(--badbg);color:var(--bad)}.pill.part{background:var(--warnbg);color:var(--warn)}
tr.item{cursor:pointer}tr.item:hover td{background:color-mix(in srgb,var(--acc) 6%,var(--card))}
tr.det td{background:var(--bg);padding:14px}.detgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}
pre{white-space:pre-wrap;word-break:break-word;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px;margin:6px 0;max-height:340px;overflow:auto;font:12px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}
details summary{cursor:pointer;color:var(--mut);font-size:12.5px}.lab{font-size:12px;color:var(--mut);margin-top:8px}
.note{font-size:12.5px;color:var(--mut);margin-top:8px}
.runs{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px}
.mtab{width:100%;border:0;background:transparent;font-size:13px}.mtab td{padding:3px 6px;border-bottom:1px dashed var(--line)}.mtab td:first-child{color:var(--mut);width:42%}
.mtab tr:last-child td{border-bottom:0}.ed{outline:none;border-radius:4px;padding:1px 4px;min-width:40px;display:inline-block}
.ed:focus,.ed:hover{background:color-mix(in srgb,var(--acc) 10%,transparent)}.ed:empty:before{content:attr(data-ph);color:var(--mut)}
textarea{width:100%;min-height:54px;font:inherit;font-size:13px;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);resize:vertical}
.btn{font:inherit;font-size:12.5px;padding:5px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);cursor:pointer}
.btn:hover{border-color:var(--acc)}.btn.pri{background:var(--acc);border-color:var(--acc);color:#fff}.rowx{color:var(--mut);cursor:pointer;padding:0 4px}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:-4px 0 12px}
</style></head><body><main>
<h1>quickbench report</h1>
<div class="mut" id="sub"></div>
<div class="chips" id="chips"></div>

<h2>Overview</h2><div class="cards" id="cards"></div>

<div id="sigbox" hidden><h2>Is the difference real?</h2>
<table><thead><tr><th>Pair</th><th class="num">Difference (points)</th><th class="num">p</th><th>Verdict</th></tr></thead><tbody id="sig"></tbody></table>
<div class="note">The ± margin (95%) and the p-value cover which items were drawn, not differences between servers or settings. Difference = first run minus second, on the overall score.</div></div>
<div id="seedbox" hidden></div>

<h2>Run details</h2>
<div class="toolbar"><span class="mut" style="font-size:12.5px">Values in <b>Your details</b> and <b>Notes</b> are editable: click to edit. Edits are kept in this browser.</span>
<button class="btn pri" id="dlhtml">Download edited report</button><button class="btn" id="reset">Discard edits</button></div>
<div class="runs" id="runs"></div>

<h2>Quality by category</h2>
<table><thead><tr><th>Category</th><th>Score (partial credit) per run</th><th class="num">Strict pass</th><th class="num">Items</th></tr></thead><tbody id="cats"></tbody></table>
<div class="note">Score = mean partial credit (0–100). Overall = average of the categories, each weighted equally. Strict pass = share of items fully correct. In the <code>hard</code> profile items count only when fully correct (before version 0.3.0, <code>policy</code> scored each of its 8 cases).</div>

<h2>Speed and efficiency</h2>
<table><thead id="perfh"></thead><tbody id="perf"></tbody></table>
<div class="note">Timings exclude long-context items except where noted. TTFT counts the first token of any kind (reasoning included); "first answer token" is the first visible output token. Best value per row in green.</div>
<div class="note" id="endnote" hidden></div>

<h2>Items</h2>
<div class="filters">
<select id="fcat"><option value="">All categories</option></select>
<select id="fstat"><option value="">All results</option><option value="diff">Runs disagree</option><option value="fail">Any run failed</option><option value="allfail">All runs failed</option><option value="pass">All runs passed</option></select>
<input id="fq" placeholder="Search id, detail, answer…" size="28">
<span class="mut" id="fcount" style="align-self:center"></span>
</div>
<table><thead id="itemh"></thead><tbody id="items"></tbody></table>
<div class="note">Click a row to see the prompt, the expected answer, each run's answer, reasoning and per-request metrics.</div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const RUNS = JSON.parse(document.getElementById('data').textContent);
const ORDER = __ORDER__;
const STATS = __STATS__;
const COLORS = ['#3b5bdb','#e8590c','#2b8a3e','#ae3ec9','#0c8599','#c2255c'];
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt = (v, d=1) => v == null || v === '' ? '–' : (typeof v === 'number' ? (Number.isInteger(v) ? v.toLocaleString() : v.toFixed(d)) : v);
const pill = (it) => !it ? '<span class="mut">–</span>' : it.unsupported ? '<span class="pill part">N/A</span>' : it.passed ? '<span class="pill ok">PASS</span>'
  : (it.score > 0 ? `<span class="pill part">${Math.round(it.score*100)}%</span>` : '<span class="pill bad">FAIL</span>');

const SEEDS = RUNS.map((r,i) => r.meta.pool || [{seed: r.meta.seed, score: r.summary.overall_score, margin: STATS.margins[i]}]);
const seedList = [...new Set(SEEDS.flat().map(p => p.seed))];
const ENDED = STATS.ended.map(e => e && new Set(e)), anyEnded = STATS.ended.some(e => e && e.length > 0);
const ENDTIP = 'Reasoning probably ended by the server: the reasoning has exactly the highest token count shared with other items of this run that stopped normally, which points to a limit on the server.';
const endPill = (i, id) => ENDED[i] && ENDED[i].has(id) ? ` <span class="pill part" title="${ENDTIP}">reasoning ended</span>` : '';
$('sub').textContent = RUNS.map(r => r.meta.date).filter((v,i,a)=>a.indexOf(v)===i).join(' · ') + ` · profile ${RUNS[0].meta.profile} · ` +
  (RUNS.some(r => r.meta.pool) ? `seed${seedList.length > 1 ? 's' : ''} ${seedList.join(', ')}` : `seed ${RUNS[0].meta.seed}`);
$('chips').innerHTML = RUNS.map((r,i) => `<span class="chip"><span class="dot" style="background:${COLORS[i%6]}"></span><b>${esc(r.meta.name)}</b><span class="mut">${esc(r.meta.model)} · effort ${esc(r.meta.reasoning_effort)}</span></span>`).join('');

// cards
$('cards').innerHTML = RUNS.map((r,i) => { const s = r.summary; return `<div class="card">
 <h3><span class="dot" style="background:${COLORS[i%6]}"></span>${esc(r.meta.name)}</h3><div class="model">${esc(r.meta.model)}</div>
 <div class="big">${fmt(s.overall_score)}<small>${STATS.margins[i] != null ? ' ± ' + STATS.margins[i].toFixed(1) : ''} / 100</small></div>
 <div class="kv"><span>Strict pass</span><span>${fmt(s.overall_pass_rate)}%</span>
 <span>Wall time</span><span>${fmt(s.wall_s/60)} min</span>
 <span>Output tokens</span><span>${fmt(s.completion_tokens_total)}</span>
 <span>Decode speed (median)</span><span>${fmt(s.decode_tps_median)} tok/s</span>
 <span>Response time (median)</span><span>${fmt(s.total_s_median,2)} s</span>
 <span>Errors / truncated</span><span>${s.errors} / ${s.truncated}</span>${anyEnded ? `
 <span>Reasoning ended by server</span><span>${STATS.ended[i] ? STATS.ended[i].length + ' of ' + s.items + ' items' : '–'}</span>` : ''}</div></div>`; }).join('');

// is the difference real?
const dot = i => `<span class="dot" style="background:${COLORS[i%6]}"></span>`;
const fmtP = p => p < 0.001 ? '<0.001' : p.toFixed(3);
$('sigbox').hidden = RUNS.length < 2;
$('sig').innerHTML = STATS.pairs.map(q => { const lab = `${dot(q.a)} ${esc(RUNS[q.a].meta.name)} vs ${dot(q.b)} ${esc(RUNS[q.b].meta.name)}${q.note ? ` <span class="mut">· ${esc(q.note)}</span>` : ''}`;
  if (!q.comparable) return `<tr><td>${lab}</td><td class="num">–</td><td class="num">–</td><td><span class="pill bad">${esc(q.verdict)}</span></td></tr>`;
  return `<tr><td>${lab}</td><td class="num">${q.diff > 0 ? '+' : ''}${q.diff.toFixed(1)}</td><td class="num">${fmtP(q.p)}</td><td><span class="pill ${q.clear ? 'ok' : 'part'}">${esc(q.verdict)}</span></td></tr>`; }).join('');

// score per seed (pooled runs)
$('seedbox').hidden = !SEEDS.some(p => p.length > 1);
if (!$('seedbox').hidden) $('seedbox').innerHTML = `<h2>Score per seed</h2>
<table><thead><tr><th>Seed</th>${RUNS.map((r,i)=>`<th class="num">${dot(i)} ${esc(r.meta.name)}</th>`).join('')}</tr></thead><tbody>${seedList.map(sd => `<tr><td>${esc(sd ?? '–')}</td>${SEEDS.map(ps => { const p = ps.find(x => x.seed === sd);
  return `<td class="num">${p && p.score != null ? p.score.toFixed(1) + (p.margin != null ? ' ± ' + p.margin.toFixed(1) : '') : '–'}</td>`; }).join('')}</tr>`).join('')}</tbody></table>
<div class="note">Wall time, token totals, truncated items and errors are sums over the seeds.</div>`;

// categories
const cats = ORDER.filter(c => RUNS.some(r => r.summary.categories[c]));
$('cats').innerHTML = cats.map(c => {
  const vals = RUNS.map(r => r.summary.categories[c]?.score ?? null), mx = Math.max(...vals.filter(v=>v!=null));
  return `<tr><td><b>${c}</b></td><td><div class="bars">${RUNS.map((r,i) => { const v = vals[i]; return `<div class="bar"><div class="track"><div class="fill" style="width:${v??0}%;background:${COLORS[i%6]}"></div></div><span class="v ${v===mx&&RUNS.length>1?'best':''}">${v==null?'n/a':fmt(v,0)}</span></div>`; }).join('')}</div></td>
  <td class="num">${RUNS.map(r => fmt(r.summary.categories[c]?.pass_rate,0)+'%').join('<br>')}</td><td class="num">${RUNS.map(r => r.summary.categories[c]?.n ?? '–').join('<br>')}</td></tr>`; }).join('');

// performance table
const PERF = [['Overall score','overall_score',1,'max'],['Strict pass %','overall_pass_rate',1,'max'],['Wall time (s)','wall_s',1,'min'],
 ['Output tokens (total)','completion_tokens_total',0,'min'],['Reasoning tokens (total)','reasoning_tokens_total',0,'min'],
 ['Output tokens per item (median)','tokens_per_item_median',0,'min'],['Output tokens per passed item','tokens_per_passed_item',0,'min'],
 ['TTFT median (s)','ttft_s_median',2,'min'],['First answer token median (s)','ttfa_s_median',2,'min'],
 ['Response time median (s)','total_s_median',2,'min'],['Decode tok/s (median)','decode_tps_median',1,'max'],
 ['Decode tok/s (token-weighted)','decode_tps_mean_weighted',1,'max'],['Prefill tok/s (long-context items)','prefill_tps_long',0,'max'],
 ['TTFT on long-context items (s)','ttft_s_long',1,'min'],['Truncated (hit max_tokens)','truncated',0,'min'],['Errors','errors',0,'min']];
if (anyEnded) { PERF.splice(PERF.findIndex(x => x[1] === 'truncated') + 1, 0, ['Reasoning probably ended by the server', (r,i) => STATS.ended[i] && STATS.ended[i].length, 0, 'min']);
  $('endnote').hidden = false; $('endnote').textContent = 'Reasoning probably ended by the server: two or more items of a run stopped normally with exactly the same, highest number of reasoning tokens, which points to a limit on the server and not to the model finishing. "–" means the server does not report reasoning tokens.'; }
else $('endnote').hidden = true;
$('perfh').innerHTML = `<tr><th>Metric</th>${RUNS.map((r,i)=>`<th class="num"><span class="dot" style="background:${COLORS[i%6]}"></span> ${esc(r.meta.name)}</th>`).join('')}</tr>`;
$('perf').innerHTML = PERF.map(([lab,k,d,dir]) => { const vs = RUNS.map((r,i) => typeof k === 'function' ? k(r,i) : r.summary[k]); const ok = vs.filter(v=>v!=null);
  const best = ok.length > 1 ? (dir==='max'?Math.max(...ok):Math.min(...ok)) : null;
  return `<tr><td>${lab}</td>${vs.map(v=>`<td class="num ${v===best&&new Set(ok).size>1?'best':''}">${fmt(v,d)}</td>`).join('')}</tr>`; }).join('');

// items
const ids = []; const byRun = RUNS.map(r => { const m = {}; r.items.forEach(it => { m[it.id] = it; if (!ids.includes(it.id)) ids.push(it.id); }); return m; });
const firstOf = id => byRun.find(m => m[id])[id];
if (anyEnded) $('fstat').insertAdjacentHTML('beforeend', '<option value="ended">Reasoning ended by server</option>');
cats.forEach(c => $('fcat').insertAdjacentHTML('beforeend', `<option>${c}</option>`));
$('itemh').innerHTML = `<tr><th>Item</th><th>Category · level</th>${RUNS.map((r,i)=>`<th><span class="dot" style="background:${COLORS[i%6]}"></span> ${esc(r.meta.name)}</th>`).join('')}</tr>`;
function cell(it, i){ if(!it) return '<td>–</td>'; const m = it.metrics||{};
  return `<td>${pill(it)}${endPill(i, it.id)} <span class="mut" style="font-size:12px">${fmt(m.completion_tokens,0)} tok · ${fmt(m.total_s,1)} s · ${fmt(m.decode_tps,0)} t/s</span></td>`; }
function detail(id){ const f = firstOf(id);
  return `<tr class="det"><td colspan="${2+RUNS.length}">
  ${f.image ? `<img src="${f.image}" style="max-width:420px;max-height:300px;border:1px solid var(--line);border-radius:8px;display:block;margin:4px 0 8px" alt="test image">` : ''}
  <details><summary>Prompt</summary><pre>${esc(f.prompt)}</pre></details>
  <div class="lab">Expected</div><pre>${esc(typeof f.expected==='string'?f.expected:JSON.stringify(f.expected,null,1))}</pre>
  <div class="detgrid">${RUNS.map((r,i)=>{ const it = byRun[i][id]; if(!it) return ''; const m = it.metrics||{};
    return `<div><div><span class="dot" style="background:${COLORS[i%6]}"></span> <b>${esc(r.meta.name)}</b> ${pill(it)}${endPill(i, id)}</div>
    <div class="lab">Grader</div><pre>${esc(it.detail)}</pre>
    <div class="lab">Answer${it.tool_calls&&it.tool_calls.length?' + tool calls':''}</div><pre>${esc(it.answer)}${it.tool_calls&&it.tool_calls.length?'\n\n'+esc(JSON.stringify(it.tool_calls.map(t=>t.function),null,1)):''}</pre>
    ${it.reasoning?`<details><summary>Reasoning (${fmt(m.reasoning_tokens,0)}${m.reasoning_tokens_estimated?' est.':''} tokens)</summary><pre>${esc(it.reasoning)}</pre></details>`:''}
    <div class="lab">Metrics</div><pre>TTFT ${fmt(m.ttft_s,2)} s · first answer token ${fmt(m.ttfa_s,2)} s · total ${fmt(m.total_s,2)} s
prompt ${fmt(m.prompt_tokens,0)} tok · output ${fmt(m.completion_tokens,0)} tok (reasoning ${fmt(m.reasoning_tokens,0)})
decode ${fmt(m.decode_tps)} tok/s · prefill ${fmt(m.prefill_tps,0)} tok/s · finish ${esc(m.finish_reason)}</pre></div>`; }).join('')}</div></td></tr>`; }
const open = new Set();
function render(){ const fc = $('fcat').value, fs = $('fstat').value, q = $('fq').value.toLowerCase(); let n = 0;
  $('items').innerHTML = ids.filter(id => { const its = byRun.map(m => m[id]).filter(Boolean), f = its[0];
    if (fc && f.category !== fc) return false; const p = its.map(x => !!x.passed);
    if (fs==='diff' && new Set(p).size < 2) return false; if (fs==='fail' && p.every(Boolean)) return false;
    if (fs==='allfail' && p.some(Boolean)) return false; if (fs==='pass' && !p.every(Boolean)) return false;
    if (fs==='ended' && !byRun.some((m,i) => m[id] && ENDED[i] && ENDED[i].has(id))) return false;
    if (q && !(id + its.map(x => (x.detail||'') + (x.answer||'')).join(' ')).toLowerCase().includes(q)) return false; n++; return true; })
   .map(id => `<tr class="item" data-id="${esc(id)}"><td><b>${esc(id)}</b></td><td>${firstOf(id).category}${firstOf(id).level?` <span class="mut">· L${firstOf(id).level}</span>`:''}</td>${byRun.map((m,i) => cell(m[id], i)).join('')}</tr>` + (open.has(id) ? detail(id) : '')).join('');
  $('fcount').textContent = `${n} of ${ids.length} items`; }
$('items').addEventListener('click', e => { const tr = e.target.closest('tr.item'); if (!tr) return; const id = tr.dataset.id; open.has(id) ? open.delete(id) : open.add(id); render(); });
['fcat','fstat'].forEach(x => $(x).addEventListener('change', render)); $('fq').addEventListener('input', render);
if (RUNS.length > 1) $('fstat').value = 'diff'; render();

// ---- run details (editable) ----
const KEY = r => 'qb:' + r.meta.name + '|' + r.meta.date;
RUNS.forEach(r => { try { const e = JSON.parse(localStorage.getItem(KEY(r)) || 'null'); if (e) { r.meta.user_meta = e.user_meta; r.meta.notes = e.notes; } } catch (_) {} });
const save = r => { try { localStorage.setItem(KEY(r), JSON.stringify({user_meta: r.meta.user_meta || {}, notes: r.meta.notes || ''})); } catch (_) {} };
function renderRuns(){
  $('runs').innerHTML = RUNS.map((r,i) => { const m = r.meta, rp = m.request_params || {}, si = m.server_info || {}, lc = si.llama_cpp || {};
    let host = m.url || ''; try { host = new URL(m.url).host; } catch(_) {}
    const auto = [['Model', m.model], ['Endpoint', host], ['Profile / seed', `${m.profile} / ${m.seed}`],
      ['Reasoning effort', rp.reasoning_effort ?? m.reasoning_effort], ['Temperature', rp.temperature ?? m.temperature], ['top_p', 'top_p' in rp ? (rp.top_p ?? 'server default') : null],
      ['Request seed', rp.seed], ['max_tokens', rp.max_tokens ?? m.max_tokens], ['Concurrency', m.concurrency],
      ['Extra request body', rp.extra_body ? JSON.stringify(rp.extra_body) : null], ['Server build', lc.build_info],
      ['Server slots / context', lc.total_slots ? `${lc.total_slots} × ${lc.n_ctx}` : null], ['Draft n_max', lc.speculative],
      ['Started', m.date], ['quickbench', m.version]].filter(x => x[1] != null && x[1] !== '');
    const um = m.user_meta || {};
    return `<div class="card"><h3><span class="dot" style="background:${COLORS[i%6]}"></span>${esc(m.name)}</h3>
    <table class="mtab">${auto.map(([k,v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('')}</table>
    <div class="lab" style="margin-top:12px"><b>Your details</b> (engine, quant, GPU, sampling the server applies, …)</div>
    <table class="mtab">${Object.entries(um).map(([k,v]) => `<tr><td><span class="ed" contenteditable data-run="${i}" data-k="${esc(k)}" data-f="k">${esc(k)}</span></td><td><span class="ed" contenteditable data-run="${i}" data-k="${esc(k)}" data-f="v" data-ph="value">${esc(v)}</span><span class="rowx" data-run="${i}" data-del="${esc(k)}" title="Remove">×</span></td></tr>`).join('')}</table>
    <button class="btn" data-add="${i}" style="margin-top:6px">+ Add field</button>
    <div class="lab" style="margin-top:12px"><b>Notes</b></div>
    <textarea data-notes="${i}" placeholder="Anything worth remembering about this run…">${esc(m.notes || '')}</textarea></div>`; }).join('');
}
$('runs').addEventListener('focusout', e => { const t = e.target; if (!t.classList.contains('ed')) return; const r = RUNS[+t.dataset.run], um = r.meta.user_meta = r.meta.user_meta || {};
  const k = t.dataset.k, val = t.textContent.trim();
  if (t.dataset.f === 'v') um[k] = val; else if (val && val !== k) { const v = um[k]; delete um[k]; um[val] = v; }
  save(r); renderRuns(); });
$('runs').addEventListener('keydown', e => { if (e.target.classList.contains('ed') && e.key === 'Enter') { e.preventDefault(); e.target.blur(); } });
$('runs').addEventListener('input', e => { const t = e.target; if (t.dataset.notes == null) return; const r = RUNS[+t.dataset.notes]; r.meta.notes = t.value; save(r); });
$('runs').addEventListener('click', e => { const t = e.target;
  if (t.dataset.add != null) { const r = RUNS[+t.dataset.add], um = r.meta.user_meta = r.meta.user_meta || {}; let k = 'new field', n = 2; while (k in um) k = 'new field ' + n++; um[k] = ''; save(r); renderRuns();
    const ed = [...document.querySelectorAll(`.ed[data-run="${t.dataset.add}"][data-f="k"]`)].pop(); if (ed) { ed.focus(); document.getSelection().selectAllChildren(ed); } }
  if (t.dataset.del != null) { const r = RUNS[+t.dataset.run]; delete r.meta.user_meta[t.dataset.del]; save(r); renderRuns(); } });
$('reset').addEventListener('click', () => { if (!confirm('Discard all edits made in this browser?')) return; RUNS.forEach(r => localStorage.removeItem(KEY(r))); location.reload(); });
$('dlhtml').addEventListener('click', () => {
  const doc = document.documentElement.cloneNode(true);
  doc.querySelector('#data').textContent = JSON.stringify(RUNS).replace(/<\//g, '<\\/');
  ['runs','cards','sig','seedbox','endnote','cats','perf','perfh','items','itemh','chips'].forEach(id => { const el = doc.querySelector('#'+id); if (el) el.innerHTML = ''; });
  doc.querySelectorAll('#fcat option:not(:first-child), #fstat option[value="ended"]').forEach(o => o.remove());
  const blob = new Blob(['<!doctype html>\n' + doc.outerHTML], {type: 'text/html'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
  a.download = (document.title.replace(/^quickbench · /, '').replace(/[^\w.-]+/g, '_') || 'report') + '.html'; a.click(); });
renderRuns();

</script></body></html>
"""


def _stats(runs):
    pairs = []
    for i, j, res in all_pairs(runs):
        res = dict(res, a=i, b=j, verdict=verdict(res), note=seeds_note(runs[i], runs[j], res))
        pairs.append(res)
    return {"margins": [margin(r) for r in runs], "pairs": pairs, "ended": [reasoning_ended(r) for r in runs]}


def render_html(runs):
    data = json.dumps(runs, default=str).replace("</", "<\\/")
    stats = json.dumps(_stats(runs)).replace("</", "<\\/")
    title = " vs ".join(r["meta"]["name"] for r in runs)
    return (TEMPLATE.replace("__ORDER__", json.dumps(CAT_ORDER)).replace("__STATS__", stats)
            .replace("__TITLE__", title).replace("__DATA__", data))


def main():
    ap = argparse.ArgumentParser()
    add_run_args(ap)
    ap.add_argument("-o", "--out", default="report.html")
    a = ap.parse_args()
    page = render_html(load_runs(ap, a))      # before opening: a refused input must not empty an existing report
    open(a.out, "w").write(page)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
