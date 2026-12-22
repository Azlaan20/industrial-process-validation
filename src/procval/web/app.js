// Operator screen. With the local server it shows the live simulation, otherwise recorded runs.
const $ = (id) => document.getElementById(id);
const NS = 'http://www.w3.org/2000/svg';
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, v);
  n.append(...kids.map((k) => (k instanceof Node ? k : String(k))));
  return n;
};
const sv = (tag, attrs = {}, text) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (text !== undefined) n.textContent = text;
  return n;
};
const TAG = { LT101: 0, LT102: 1, FT101: 2, FT102: 3, FT103: 4, PT101: 5, ST101: 6, ZT101: 7 };
const RES = ['R1 volume tank 1', 'R2 volume tank 2', 'R3 pump curve', 'R4 valve law', 'R5 pump head', 'R6 valve feedback', 'R7 pump feedback'];
const lpm = (q) => q * 60000;
const app = { mode: '', meta: null, frames: [], cursor: 0, playing: false, truth: null, tokens: {}, view: null, hover: null };

async function json(url, options) {
  const r = await fetch(url, options);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `Error ${r.status}`);
  return body;
}
const post = (url, body, role) =>
  json(url, { method: 'POST', headers: { 'content-type': 'application/json', 'x-role-token': app.tokens[role] || '' }, body: JSON.stringify(body) });

// ---------- schematic ----------
const S = {};
function buildSchema() {
  const g = $('schema');
  const add = (tag, attrs, text) => { const n = sv(tag, attrs, text); g.append(n); return n; };
  const pipe = (d) => add('path', { d, class: 'pipe' });
  S.p1 = pipe('M95 318 H150');
  S.p2 = pipe('M190 318 H225 V40 H290 V62');
  S.p3 = pipe('M370 262 H475');
  S.p4 = pipe('M590 262 H700 V350 H60');
  add('path', { d: 'M20 290 V360 H95 V290', class: 'vessel' });
  S.res = add('rect', { x: 21, y: 310, width: 73, height: 49, class: 'liquid' });
  add('text', { x: 20, y: 282 }, 'Reservoir');
  const tank = (x, name, i) => {
    const liquid = add('rect', { x: x + 1, y: 280, width: 118, height: 0, class: 'liquid' });
    add('path', { d: `M${x} 70 V280 H${x + 120} V70`, class: 'vessel' });
    add('line', { x1: x - 8, x2: x + 128, y1: 91, y2: 91, class: 'limit' });
    const sp = add('line', { x1: x - 8, x2: x + 128, y1: 200, y2: 200, class: 'sp' });
    add('text', { x: x + 60, y: 300, 'text-anchor': 'middle' }, name);
    const value = add('text', { x: x + 60, y: 180, 'text-anchor': 'middle', class: 'big' }, '');
    S[`t${i}`] = { liquid, sp, value };
  };
  tank(250, 'Tank 1', 1);
  tank(470, 'Tank 2', 2);
  S.pump = add('circle', { cx: 170, cy: 318, r: 20, class: 'device' });
  add('path', { d: 'M163 307 L183 318 L163 329 Z', class: 'device' });
  add('text', { x: 170, y: 288, 'text-anchor': 'middle' }, 'Pump');
  S.pumpv = add('text', { x: 170, y: 374, 'text-anchor': 'middle', class: 'soft' }, '');
  S.valve = add('path', { d: 'M405 248 L437 276 V248 L405 276 Z', class: 'device' });
  S.valvev = add('text', { x: 421, y: 240, 'text-anchor': 'middle' }, '');
  add('path', { d: 'M640 248 L672 276 V248 L640 276 Z', class: 'device' });
  add('text', { x: 656, y: 240, 'text-anchor': 'middle' }, 'Demand');
  S.f1 = add('text', { x: 232, y: 30 }, '');
  S.f2 = add('text', { x: 421, y: 298, 'text-anchor': 'middle' }, '');
  S.f3 = add('text', { x: 690, y: 298, 'text-anchor': 'end' }, '');
  S.pt = add('text', { x: 150, y: 250, 'text-anchor': 'middle' }, '');
  add('text', { x: 604, y: 95, class: 'soft' }, 'high-high 0.90 m');
}
function drawSchema(f) {
  const show = (node, text, q) => { node.textContent = q === 2 ? `${text} BAD` : text; node.classList.toggle('badsig', q === 2); };
  for (const i of [1, 2]) {
    const h = Math.min(Math.max(f.v[i - 1], 0), 1);
    const px = h * 210;
    S[`t${i}`].liquid.setAttribute('y', 280 - px);
    S[`t${i}`].liquid.setAttribute('height', px);
    show(S[`t${i}`].value, `${f.v[i - 1].toFixed(3)} m`, f.q[i - 1]);
    for (const a of ['y1', 'y2']) S[`t${i}`].sp.setAttribute(a, 280 - f.target[i - 1] * 210);
  }
  show(S.pumpv, `${(f.v[6] * 100).toFixed(0)} % speed`, f.q[6]);
  show(S.valvev, `Valve ${(f.v[7] * 100).toFixed(0)} %`, f.q[7]);
  show(S.f1, `Pump flow ${lpm(f.v[2]).toFixed(1)} L/min`, f.q[2]);
  show(S.f2, `${lpm(f.v[3]).toFixed(1)} L/min`, f.q[3]);
  show(S.f3, `${lpm(f.v[4]).toFixed(1)} L/min`, f.q[4]);
  show(S.pt, `${(f.v[5] / 1000).toFixed(0)} kPa`, f.q[5]);
  S.pump.classList.toggle('on', f.v[6] > 0.05);
  S.valve.classList.toggle('on', f.v[7] > 0.05);
  const run = !(app.mode === 'replay' && !app.playing);
  [[S.p1, 2], [S.p2, 2], [S.p3, 3], [S.p4, 4]].forEach(([p, k]) => p.classList.toggle('flow', run && f.v[k] > 8e-6));
  $('schemadesc').textContent = `Process schematic. Tank 1 ${f.v[0].toFixed(2)} metres, tank 2 ${f.v[1].toFixed(2)} metres, pump ${(f.v[6] * 100).toFixed(0)} percent, valve ${(f.v[7] * 100).toFixed(0)} percent open.`;
}

// ---------- charts ----------
const W = 900, L = 48, R = 12;
const CHARTS = [
  { id: 'level', title: 'Level in m', lo: 0, hi: 1, h: 190, ticks: [0, 0.25, 0.5, 0.75, 1], series: [
    { name: 'Tank 1', c: 1, get: (f) => f.v[0] }, { name: 'Tank 2', c: 2, get: (f) => f.v[1] },
    { name: 'Setpoints', c: 0, dash: 1, get: (f) => (f.state === 'RUNNING' ? f.sp[0] : null) },
    { name: '', c: 0, dash: 1, get: (f) => (f.state === 'RUNNING' ? f.sp[1] : null) }] },
  { id: 'flow', title: 'Flow in L/min', lo: 0, hi: 40, h: 130, ticks: [0, 20, 40], series: [
    { name: 'Pump', c: 1, get: (f) => lpm(f.v[2]) }, { name: 'Transfer', c: 2, get: (f) => lpm(f.v[3]) }, { name: 'Outlet', c: 3, get: (f) => lpm(f.v[4]) }] },
  { id: 'act', title: 'Actuator commands in %', lo: 0, hi: 100, h: 120, ticks: [0, 50, 100], series: [
    { name: 'Pump speed', c: 1, get: (f) => f.cmd[0] * 100 }, { name: 'Valve opening', c: 2, get: (f) => f.cmd[1] * 100 }] },
];
const legend = (series) => el('div', { class: 'legend' }, ...series.filter((s) => s.name).map((s) => el('span', {}, el('i', { class: `c${s.c}${s.dash ? ' dash' : ''}` }), s.name)));
function buildCharts() {
  for (const c of CHARTS) {
    c.svg = sv('svg', { viewBox: `0 0 ${W} ${c.h}`, role: 'img', 'aria-label': `${c.title} over time. Values are in the table below.` });
    c.tip = el('div', { class: 'tip', hidden: '' });
    const box = el('div', { class: 'chart' }, el('h4', {}, c.title), legend(c.series), c.svg, c.tip);
    c.svg.addEventListener('pointermove', (e) => {
      const r = c.svg.getBoundingClientRect();
      app.hover = Math.min(Math.max((((e.clientX - r.left) / r.width) * W - L) / (W - L - R), 0), 1);
      drawCharts();
      const [t0, t1] = range(); const f = nearest(t0 + app.hover * (t1 - t0));
      if (!f) return;
      c.tip.textContent = `${Math.round(f.t)} s   ${c.series.filter((s) => s.name).map((s) => { const v = s.get(f); return `${s.name} ${v === null ? 'off' : v.toFixed(c.hi > 1 ? 1 : 3)}`; }).join('   ')}`;
      c.tip.hidden = false;
      c.tip.style.left = `${Math.min(e.clientX - r.left + 12, Math.max(r.width - c.tip.offsetWidth, 0))}px`;
      c.tip.style.top = '4px';
    });
    c.svg.addEventListener('pointerleave', () => { app.hover = null; c.tip.hidden = true; drawCharts(); });
    $('trends').append(box);
  }
}
function range() {
  if (app.mode === 'replay') return [0, app.frames.at(-1)?.t || 1];
  const end = app.frames.at(-1)?.t || 0;
  return [Math.max(0, end - 600), Math.max(end, 60)];
}
const shown = () => (app.mode === 'replay' ? app.frames.slice(0, app.cursor + 1) : app.frames);
const nearest = (t) => shown().reduce((a, f) => (!a || Math.abs(f.t - t) < Math.abs(a.t - t) ? f : a), null);
function drawCharts() {
  const [t0, t1] = range();
  const x = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R);
  const frames = shown().filter((f) => f.t >= t0);
  for (const c of CHARTS) {
    const top = 8, bottom = c.h - 22;
    const y = (v) => bottom - ((Math.min(Math.max(v, c.lo), c.hi) - c.lo) / (c.hi - c.lo)) * (bottom - top);
    const kids = [];
    for (const v of c.ticks) kids.push(sv('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'axis' }), sv('text', { x: L - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'soft' }, v));
    for (let i = 0; i <= 5; i += 1) { const t = t0 + ((t1 - t0) * i) / 5; kids.push(sv('text', { x: x(t), y: c.h - 4, 'text-anchor': i === 5 ? 'end' : i ? 'middle' : 'start', class: 'soft' }, `${Math.round(t)} s`)); }
    for (const s of c.series) {
      let d = '', pen = false;
      for (const f of frames) { const v = s.get(f); if (v === null) { pen = false; continue; } d += `${pen ? 'L' : 'M'}${x(f.t).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; }
      if (d) kids.push(sv('path', { d, class: `line c${s.c}${s.dash ? ' dash' : ''}` }));
    }
    if (app.hover !== null) { const h = L + app.hover * (W - L - R); kids.push(sv('line', { x1: h, x2: h, y1: top, y2: bottom, class: 'cross' })); }
    c.svg.replaceChildren(...kids);
  }
  drawTimeline(frames, x);
}
function drawTimeline(frames, x) {
  const rows = [
    ['Running', 'f3', (f) => f.state === 'RUNNING'], ['Fault state', 'fhigh', (f) => f.state === 'FAULT'],
    ['Interlock', 'fhigh', (f) => f.interlocks > 0], ['Alarm', 'fmed', (f) => f.alarms > 0], ['Detection', 'f1', (f) => !!f.diag],
  ];
  const height = (rows.length + (app.truth ? 1 : 0)) * 22 + 6;
  const g = sv('svg', { viewBox: `0 0 ${W} ${height}`, role: 'img', 'aria-label': 'Timeline of states, interlocks, alarms and detections' });
  const y0 = (i) => i * 22 + 4;
  rows.forEach(([name, cls, on], i) => {
    let start = null;
    const flush = (end) => { g.append(sv('rect', { x: x(start), y: y0(i) + 2, width: Math.max(x(end) - x(start), 2), height: 12, class: cls })); start = null; };
    frames.forEach((f) => { if (on(f)) { if (start === null) start = f.t; } else if (start !== null) flush(f.t); });
    if (start !== null) flush(frames.at(-1).t);
    g.append(sv('text', { x: L + 2, y: y0(i) + 12, class: 'halo' }, name));
  });
  if (app.truth) {
    const i = rows.length;
    for (const f of app.truth) if (f.start <= (frames.at(-1)?.t ?? 0)) g.append(sv('rect', { x: x(f.start), y: y0(i) + 2, width: Math.max(x(Math.min(f.end, frames.at(-1).t)) - x(f.start), 2), height: 12, class: 'f0' }));
    g.append(sv('text', { x: L + 2, y: y0(i) + 12, class: 'halo' }, 'Injected (truth, for the viewer only)'));
  }
  $('timeline').replaceChildren(g);
}

// ---------- panels ----------
const pairs = (node, items) => node.replaceChildren(...items.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)]));
function drawPanels(f) {
  $('state').textContent = f.state;
  $('state').classList.toggle('bad', f.state === 'FAULT');
  pairs($('facts'), [
    ['Simulation time', `${f.t.toFixed(0)} s`], ['Setpoint tank 1', `${f.target[0].toFixed(2)} m`], ['Setpoint tank 2', `${f.target[1].toFixed(2)} m`],
    ['Pump command', `${(f.cmd[0] * 100).toFixed(1)} %`], ['Valve command', `${(f.cmd[1] * 100).toFixed(1)} %`], ['Output at its limit', f.saturated ? 'yes' : 'no'],
  ]);
  const active = app.meta.alarms.map((a, i) => ({ ...a, on: (f.alarms >> i) & 1, un: (f.unacked >> i) & 1 })).filter((a) => a.on || a.un).sort((a, b) => a.severity - b.severity);
  $('alarms').replaceChildren(...(active.length ? active.map((a) => el('li', { class: `sev${a.severity}` }, el('strong', {}, `${['', 'High', 'Medium', 'Low'][a.severity]}: ${a.text}`), el('small', {}, `${a.un ? 'not acknowledged' : 'acknowledged'}${a.on ? '' : ', condition gone'}. ${a.response}`))) : [el('li', { class: 'muted' }, 'No alarm')]));
  $('interlocks').replaceChildren(...app.meta.interlocks.map((l, i) => { const on = (f.interlocks >> i) & 1; return el('li', { class: on ? 'on' : null, title: l.condition }, `${l.id} ${l.text}${on ? ': tripped' : ''}`); }));
  $('diag').textContent = f.diag ? `${f.diag.status[0].toUpperCase()}${f.diag.status.slice(1)}${f.diag.causes.length ? `. Possible: ${f.diag.causes.join(', ')}` : ''}` : 'No fault found';
  const g = sv('svg', { viewBox: '0 0 320 160', role: 'img', 'aria-label': `Residuals in units of their limit scale: ${f.res.map((r, i) => `R${i + 1} ${r}`).join(', ')}` });
  g.append(sv('line', { x1: 230, x2: 230, y1: 0, y2: 154, class: 'axis' }));
  f.res.forEach((r, i) => {
    const w = Math.min(Math.abs(r), 4) * 20;
    g.append(sv('text', { x: 0, y: i * 22 + 14 }, RES[i]), sv('rect', { x: r < 0 ? 230 - w : 230, y: i * 22 + 4, width: Math.max(w, 1), height: 12, class: Math.abs(r) > 1 ? 'fmed' : 'f0' }));
  });
  $('residuals').replaceChildren(g);
  const c = f.counters || {}, m = f.modbus;
  pairs($('comm'), [
    ['Link', f.comm ? 'connected' : 'interrupted'], ['Age of the data', `${f.age.toFixed(1)} s`],
    ...(m ? [['Modbus TCP port', m.port], ['Read time, mean', m.read_ms === null ? 'none' : `${m.read_ms} ms`], ['Connections', m.connect || 0], ['Timeouts', m.timeout || 0]] : []),
    ['Frames accepted', c.accepted || 0], ['Missing', c.missing || 0], ['Duplicate', c.duplicate || 0], ['Out of order', c.out_of_order || 0], ['Malformed', c.malformed || 0], ['Stale', c.stale_frame || 0],
    ['Historian', f.historian ? 'recording' : 'down, buffering'],
  ]);
  const head = el('tr', {}, ...['Signal', 'Value', 'Unit', 'Quality'].map((t, i) => el('th', { scope: 'col', class: i === 1 ? 'n' : null }, t)));
  const fmt = (s, v) => (s.unit === 'm3/s' ? [lpm(v).toFixed(2), 'L/min'] : s.unit === 'Pa' ? [(v / 1000).toFixed(1), 'kPa'] : s.unit === '1' ? [(v * 100).toFixed(1), '%'] : [v.toFixed(4), s.unit]);
  $('table').replaceChildren(head, ...app.meta.signals.map((s, i) => { const [v, u] = fmt(s, f.v[i]); return el('tr', {}, el('td', {}, `${s.tag} ${s.text}`), el('td', { class: 'n' }, v), el('td', {}, u), el('td', {}, ['good', 'held', 'bad'][f.q[i]])); }));
}
function draw(f) { if (!f) return; drawSchema(f); drawPanels(f); drawCharts(); }
const fail = (e) => { $('notice').textContent = e.message; $('notice').hidden = false; };

// ---------- replay ----------
function expand(d) {
  const c = d.columns;
  return c.t.map((t, i) => ({
    t, state: d.states[c.state[i]], v: d.tags.map((k) => c[k][i]), q: d.tags.map((k) => c[`q_${k}`][i]), sp: [c.sp1[i], c.sp2[i]], target: [c.target1[i], c.target2[i]],
    cmd: [c.pump[i], c.valve[i]], alarms: c.alarms[i], unacked: c.unacked[i], interlocks: c.interlocks[i], age: c.age[i], comm: c.age[i] <= 1.0001,
    diag: c.diag[i] < 0 ? null : d.diagnoses[c.diag[i]], res: [1, 2, 3, 4, 5, 6, 7].map((k) => c[`r${k}`][i]), saturated: !!c.saturated[i], counters: d.counters[i], historian: !!c.historian[i],
  }));
}
async function openScenario(id) {
  const d = await json(`data/replay/${id}.json`);
  app.frames = expand(d); app.truth = d.faults; app.cursor = Math.min(app.frames.length - 1, d.start_at);
  $('scenariotext').textContent = `${d.title}. ${d.text}`;
  $('seek').max = app.frames.length - 1;
  tickReplay(0);
}
function tickReplay(step) {
  app.cursor = Math.min(app.cursor + step, app.frames.length - 1);
  if (app.cursor >= app.frames.length - 1) setPlaying(false);
  $('seek').value = app.cursor; $('clock').textContent = `${Math.round(app.frames[app.cursor].t)} s`;
  draw(app.frames[app.cursor]);
}
function setPlaying(on) { app.playing = on; $('play').textContent = on ? 'Pause' : 'Play'; }
async function startReplay() {
  const index = await json('data/replay/index.json');
  app.mode = 'replay'; app.meta = index.meta;
  $('mode').textContent = 'Replay of recorded simulation runs'; $('replaybar').hidden = false;
  $('scenario').replaceChildren(...index.scenarios.map((s) => el('option', { value: s.id }, s.title)));
  const wanted = new URLSearchParams(location.search).get('scenario');
  if (index.scenarios.some((s) => s.id === wanted)) $('scenario').value = wanted;
  $('scenario').addEventListener('change', () => { setPlaying(false); openScenario($('scenario').value).catch(fail); });
  $('seek').addEventListener('input', () => { setPlaying(false); app.cursor = +$('seek').value; tickReplay(0); });
  $('play').addEventListener('click', () => { if (!app.playing && app.cursor >= app.frames.length - 1) app.cursor = 0; setPlaying(!app.playing); });
  setInterval(() => { if (app.playing) tickReplay(Math.max(1, Math.round(+$('replayspeed').value / 5))); }, 200);
  await openScenario($('scenario').value);
}

// ---------- live ----------
async function startLive(meta) {
  app.mode = 'live'; app.meta = meta;
  const p = new URLSearchParams(location.hash.slice(1));
  for (const r of ['operator', 'simulation']) { if (p.get(r)) sessionStorage.setItem(r, p.get(r)); app.tokens[r] = sessionStorage.getItem(r) || ''; }
  if (location.hash) history.replaceState(null, '', location.pathname);
  $('mode').textContent = 'Live: local simulator over Modbus TCP'; $('mode').classList.add('live');
  $('operate').hidden = !app.tokens.operator; $('simcard').hidden = !app.tokens.simulation;
  if (!app.tokens.operator) { $('notice').textContent = 'View only. Open the address with the role tokens that the start command printed to operate the simulation.'; $('notice').hidden = false; }
  const say = (p2, text) => p2.then(() => { $('reply').textContent = text; }, (e) => { $('reply').textContent = `Refused: ${e.message}`; });
  const NAMES = { POWER_ON: 'Power on', START: 'Start', HOLD: 'Hold', STOP: 'Stop', POWER_OFF: 'Power off', ACK: 'Acknowledge', RESET: 'Reset' };
  $('commands').replaceChildren(...Object.entries(NAMES).map(([k, n]) => { const b = el('button', { type: 'button', 'data-command': k }, n); b.addEventListener('click', () => say(post('/api/command', { command: k }, 'operator'), `${n} sent`)); return b; }));
  $('spform').addEventListener('submit', (e) => { e.preventDefault(); say(post('/api/command', { command: $('sptank').value, value: +$('spvalue').value }, 'operator'), 'Setpoint sent'); });
  $('livescenario').replaceChildren(el('option', { value: 'free' }, 'Free operation'), ...meta.scenarios.map((s) => el('option', { value: s.id }, `${s.id} ${s.title}`)));
  $('livespeed').replaceChildren(...meta.speeds.map((s) => el('option', { value: s }, `${s}×`)));
  $('faultkind').replaceChildren(...Object.keys(meta.faults).map((k) => el('option', { value: k }, k.replaceAll('_', ' '))));
  $('faulttarget').replaceChildren(el('option', { value: '' }, 'none'), ...meta.signals.map((s) => el('option', { value: s.tag }, `${s.tag} ${s.text}`)));
  const showRange = () => { const r = meta.faults[$('faultkind').value]; $('faultrange').textContent = r.lo === r.hi ? 'No size needed (0).' : `Allowed ${r.lo} to ${r.hi}, in SI units or as a factor.`; $('faultsize').value = r.lo <= 0 && r.hi >= 0 ? 0 : r.lo; };
  $('faultkind').addEventListener('change', showRange); showRange();
  $('faultform').addEventListener('submit', (e) => { e.preventDefault(); say(post('/api/simulation/fault', { kind: $('faultkind').value, target: $('faulttarget').value, magnitude: +$('faultsize').value, seconds: +$('faulttime').value }, 'simulation'), 'Fault injected'); });
  $('clear').addEventListener('click', () => say(post('/api/simulation/clear', {}, 'simulation'), 'Faults cleared'));
  $('livespeed').addEventListener('change', () => say(post('/api/simulation/speed', { speed: +$('livespeed').value }, 'simulation'), 'Speed changed'));
  $('loadscenario').addEventListener('click', () => { say(post('/api/simulation/scenario', { scenario: $('livescenario').value }, 'simulation'), 'Simulation restarted'); app.frames = []; });
  app.frames = await json('/api/history');
  const poll = async () => {
    try {
      const f = await json('/api/view');
      if (app.frames.length && f.t < app.frames.at(-1).t) app.frames = [];
      if (!app.frames.length || f.t - app.frames.at(-1).t >= 1) app.frames.push(f);
      if (app.frames.length > 900) app.frames.shift();
      app.view = f;
      $('scenariotext').textContent = `Scenario: ${f.scenario}. Speed ${f.speed}×. ${f.active_faults.length ? `Injected now: ${f.active_faults.map((a) => a.label).join(', ')}` : 'No fault injected.'}`;
      if (f.error) fail(new Error(`The simulation stopped: ${f.error}`));
      draw(f);
      if ($('mode').dataset.lost) { delete $('mode').dataset.lost; $('mode').textContent = 'Live: local simulator over Modbus TCP'; }
    } catch { $('mode').dataset.lost = '1'; $('mode').textContent = 'No connection to the local server. The values are old.'; }
    setTimeout(poll, 500);
  };
  poll();
}

// ---------- evaluation ----------
function tableOf(t) {
  return el('div', { class: 'scroll' }, el('table', {}, el('thead', {}, el('tr', {}, ...t.head.map((h, i) => el('th', { scope: 'col', class: i ? 'n' : null }, h)))),
    el('tbody', {}, ...t.rows.map((r) => el('tr', {}, ...r.map((c, i) => el('td', { class: [i ? 'n' : '', c === 'met' ? 'pass' : c === 'missed' ? 'fail' : ''].join(' ').trim() || null }, c)))))));
}
let loaded = false;
async function showResults() {
  if (loaded) return;
  loaded = true;
  try {
    const d = await json('data/results.json');
    $('resultbody').replaceChildren(...d.sections.map((s) => el('section', { class: 'card' }, el('h2', {}, s.title), el('p', {}, s.text), tableOf(s.table))));
  } catch { $('resultbody').textContent = 'No evaluation file found.'; loaded = false; }
}
function view(name) {
  for (const b of document.querySelectorAll('[data-view]')) b.setAttribute('aria-pressed', b.dataset.view === name);
  $('process').hidden = name !== 'process'; $('results').hidden = name !== 'results';
  if (name === 'results') showResults();
}
for (const b of document.querySelectorAll('[data-view]')) b.addEventListener('click', () => view(b.dataset.view));

buildSchema(); buildCharts();
const replayOnly = new URLSearchParams(location.search).has('scenario') || location.hostname.endsWith('.github.io');
let meta = null;
if (!replayOnly) meta = await json('/api/meta').catch(() => null);
(meta ? startLive(meta) : startReplay()).catch(fail);
if (new URLSearchParams(location.search).get('view') === 'results') view('results');
