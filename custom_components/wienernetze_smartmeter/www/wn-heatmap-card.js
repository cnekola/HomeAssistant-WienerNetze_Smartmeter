/*
 * wn-heatmap-card – Stromverbrauch als Heatmap (Wiener Netze Smart Meter)
 * Liest die Statistiken <meter>_hourly (kWh je Stunde) und <meter>_peak (kW je Stunde)
 * der Integration wienernetze_smartmeter. Reines SVG, keine Bibliothek.
 *
 * Konfiguration (alles optional, Einstellung auch im visuellen Editor):
 *   type: custom:wn-heatmap-card
 *   zaehlpunkt: <Zählpunkt>          # sonst automatisch der erste gefundene
 *   title: Stromverbrauch
 *   default_period: month            # day | week | month | quarter | year
 *   default_view: week               # week (Wochentag x Stunde) | days (Tage x Stunde)
 *   default_metric: kwh              # kwh | kw
 *   show_summary: true
 *   show_night_band: true
 *   history_days: 800
 *   color: primary                   # Farbname oder #rrggbb
 *   night_color: '#6b4fa0'           # Farbe des Nacht-Rahmens (Farbname oder #rrggbb)
 *   night_start: 22                  # Nacht ab (Uhr)
 *   night_end: 6                     # Nacht bis (Uhr)
 *   font_size: 8                     # Schriftgröße der Heatmap (6 bis 13)
 * Alt (weiterhin gültig): hourly / peak mit voller Statistik-ID.
 */
(() => {
  const DN = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
  const PERIODS = [
    ['day', 'Tag'],
    ['week', 'Woche'],
    ['month', 'Monat'],
    ['quarter', 'Quartal'],
    ['year', 'Jahr'],
  ];
  const NS = 'http://www.w3.org/2000/svg';
  const HISTORY_DAYS = 800;
  const nf = (d) => new Intl.NumberFormat('de-AT', { minimumFractionDigits: d, maximumFractionDigits: d });
  const nf1 = nf(1);
  const nf2 = nf(2);
  const pad = (n) => String(n).padStart(2, '0');
  const dayKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const dowMon = (d) => (d.getDay() + 6) % 7; // Mo=0
  const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

  function el(tag, attrs = {}, ...kids) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined) continue;
      if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v);
    }
    for (const k of kids) n.append(k);
    return n;
  }

  /* Zeitraum [von, bis) für Art und Ankertag */
  function range(kind, anchor) {
    const a = startOfDay(anchor);
    if (kind === 'day') return [a, addDays(a, 1)];
    if (kind === 'week') {
      const s = addDays(a, -dowMon(a));
      return [s, addDays(s, 7)];
    }
    if (kind === 'month') return [new Date(a.getFullYear(), a.getMonth(), 1), new Date(a.getFullYear(), a.getMonth() + 1, 1)];
    if (kind === 'quarter') {
      const q = Math.floor(a.getMonth() / 3) * 3;
      return [new Date(a.getFullYear(), q, 1), new Date(a.getFullYear(), q + 3, 1)];
    }
    return [new Date(a.getFullYear(), 0, 1), new Date(a.getFullYear() + 1, 0, 1)];
  }

  function shift(kind, anchor, dir) {
    const a = startOfDay(anchor);
    if (kind === 'day') return addDays(a, dir);
    if (kind === 'week') return addDays(a, 7 * dir);
    if (kind === 'month') return new Date(a.getFullYear(), a.getMonth() + dir, 1);
    if (kind === 'quarter') return new Date(a.getFullYear(), a.getMonth() + 3 * dir, 1);
    return new Date(a.getFullYear() + dir, 0, 1);
  }

  function label(kind, from, to) {
    const last = addDays(to, -1);
    const f = (d) => `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
    if (kind === 'day') return `${DN[dowMon(from)]} ${f(from)}`;
    if (kind === 'week') return `${f(from)} – ${f(last)}`;
    if (kind === 'month') return new Intl.DateTimeFormat('de-AT', { month: 'long', year: 'numeric' }).format(from);
    if (kind === 'quarter') return `Q${Math.floor(from.getMonth() / 3) + 1} ${from.getFullYear()}`;
    return String(from.getFullYear());
  }

  class WnHeatmapCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: 'open' });
      this._kind = 'month';
      this._anchor = startOfDay(new Date());
      this._view = 'week'; // 'week' = Wochentag × Stunde, 'days' = Tage × Stunde
      this._metric = 'kwh'; // 'kwh' | 'kw'
      this._sel = null;
      this._data = null; // Map dayKey -> {kwh: Array(24), kw: Array(24)}
      this._loading = false;
      this._error = null;
    }

    setConfig(config) {
      this._config = { ...config };
      const zp = config.zaehlpunkt;
      if (zp) {
        this._config.hourly = `wienernetze_smartmeter:${zp}_hourly`;
        this._config.peak = `wienernetze_smartmeter:${zp}_peak`;
      }
      this._kind = PERIODS.some((p) => p[0] === config.default_period) ? config.default_period : 'month';
      this._view = config.default_view === 'days' ? 'days' : 'week';
      this._metric = config.default_metric === 'kw' ? 'kw' : 'kwh';
      this._sel = null;
      this._data = null;
      this._loading = false;
      this._applyColor(config.color);
      const fs = Math.min(Math.max(Number(config.font_size) || 8, 6), 13);
      this.style.setProperty('--wn-fs', `${fs}px`);
      this._renderShell();
      if (this._hass) this._load();
    }

    _applyColor(c) {
      let v = 'var(--primary-color)';
      if (c) v = /^(#|rgb|hsl|var\()/.test(c) ? c : `var(--${c}-color, var(--primary-color))`;
      this.style.setProperty('--wn-color', v);
    }

    static getConfigElement() {
      return document.createElement('wn-heatmap-card-editor');
    }

    /* Ohne Angabe wird der erste Zählpunkt der Integration automatisch gefunden. */
    async _resolveIds() {
      if (this._config.hourly && this._config.peak) return;
      const list = await this._hass.callWS({ type: 'recorder/list_statistic_ids' });
      const hs = list.map((i) => i.statistic_id).filter((i) => /^wienernetze_smartmeter:.+_hourly$/.test(i));
      if (!hs.length) throw new Error('Keine Statistik der Integration gefunden. Ist wienernetze_smartmeter eingerichtet und hat sie Daten geladen?');
      const base = hs.sort()[0].slice(0, -'_hourly'.length);
      this._config.hourly = `${base}_hourly`;
      this._config.peak = `${base}_peak`;
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._data && !this._loading) this._load();
    }

    getGridOptions() {
      return { columns: 12, rows: 'auto', min_columns: 6 };
    }

    getCardSize() {
      return 12;
    }

    static getStubConfig() {
      return {};
    }

    async _load() {
      this._loading = true;
      this._error = null;
      this._renderBody();
      try {
        await this._resolveIds();
        const end = addDays(startOfDay(new Date()), 1);
        const start = addDays(end, -(Number(this._config.history_days) || HISTORY_DAYS));
        const res = await this._hass.callWS({
          type: 'recorder/statistics_during_period',
          start_time: start.toISOString(),
          end_time: end.toISOString(),
          statistic_ids: [this._config.hourly, this._config.peak],
          period: 'hour',
          types: ['change', 'max'],
        });
        const map = new Map();
        const put = (rows, field, src) => {
          for (const r of rows || []) {
            const v = r[src];
            if (v === null || v === undefined) continue;
            const d = new Date(r.start);
            const k = dayKey(d);
            if (!map.has(k)) map.set(k, { kwh: Array(24).fill(null), kw: Array(24).fill(null) });
            map.get(k)[field][d.getHours()] = v;
          }
        };
        put(res[this._config.hourly], 'kwh', 'change');
        put(res[this._config.peak], 'kw', 'max');
        this._data = map;
        // Anker auf den neuesten Tag mit Daten setzen
        const keys = [...map.keys()].sort();
        if (keys.length) {
          const [y, m, dd] = keys[keys.length - 1].split('-').map(Number);
          this._anchor = new Date(y, m - 1, dd);
        }
      } catch (err) {
        this._error = String(err && err.message ? err.message : err);
      }
      this._loading = false;
      this._renderBody();
    }

    _renderShell() {
      const root = this.shadowRoot;
      root.innerHTML = `
        <style>
          :host { display:block; height:100%; }
          ha-card { padding:12px 14px 14px; }
          .head { display:flex; flex-wrap:wrap; gap:8px 14px; align-items:center; margin-bottom:6px; }
          .title { font-size:1.1em; font-weight:600; margin-right:auto; }
          .grp { display:inline-flex; border:1px solid var(--divider-color,#ccc); border-radius:8px; overflow:hidden; }
          .grp button { border:0; background:transparent; color:var(--primary-text-color); padding:7px 13px; cursor:pointer; font:inherit; font-size:.95em; }
          .grp button + button { border-left:1px solid var(--divider-color,#ccc); }
          .grp button.on { background:var(--wn-color); color:#0b1622; font-weight:700; }
          .nav { display:flex; align-items:center; gap:6px; }
          .nav button { border:1px solid var(--divider-color,#ccc); background:transparent; color:var(--primary-text-color); border-radius:8px; padding:6px 12px; cursor:pointer; font:inherit; }
          .sum { display:flex; flex-wrap:wrap; gap:4px 22px; margin:10px 2px 6px; font-size:1.05em; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); }
          .sum b { color:var(--primary-text-color); font-size:1.1em; }
          .nav .lab { min-width:150px; text-align:center; font-weight:700; font-size:1.05em; }
          svg { width:100%; height:auto; display:block; }
          svg text { fill:var(--primary-text-color); font-size:calc(var(--wn-fs, 8px) * 1.06); }
          svg text.cell { font-weight:400; font-size:var(--wn-fs, 8px); }
          svg text.mut { fill:color-mix(in srgb, var(--primary-text-color) 82%, transparent); }
          .info { margin-top:8px; min-height:0; font-size:.9em; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); }
          .info b { color:var(--primary-text-color); }
          .legend { display:flex; flex-wrap:wrap; align-items:center; gap:4px 8px; font-size:.8em; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); margin-top:6px; }
          .legend .bar { flex:0 0 140px; height:10px; border-radius:5px; }
          .msg { padding:30px 0; text-align:center; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); }
        </style>
        <ha-card>
          <div class="head">
            <div class="title"></div>
          </div>
          <div class="head">
            <div class="grp" id="period"></div>
            <div class="grp" id="metric"></div>
            <div class="nav"><button id="prev">◀</button><span class="lab" id="lab"></span><button id="next">▶</button></div>
          </div>
          <div id="body"></div>
        </ha-card>`;
      root.querySelector('.title').textContent = this._config.title || 'Stromverbrauch (Smart Meter)';
      const btns = (id, items, get, set) => {
        const box = root.getElementById(id);
        box.innerHTML = '';
        for (const [val, text] of items) {
          const b = document.createElement('button');
          b.textContent = text;
          b.dataset.v = val;
          b.addEventListener('click', () => {
            set(val);
            this._sel = null;
            this._syncButtons();
            this._renderBody();
          });
          box.append(b);
        }
      };
      btns('period', PERIODS, () => this._kind, (v) => (this._kind = v));
      btns('metric', [['kwh', 'kWh'], ['kw', 'Spitze kW']], () => this._metric, (v) => (this._metric = v));
      root.getElementById('prev').addEventListener('click', () => this._step(-1));
      root.getElementById('next').addEventListener('click', () => this._step(1));
      this._syncButtons();
      this._renderBody();
    }

    _step(dir) {
      this._anchor = shift(this._kind, this._anchor, dir);
      this._sel = null;
      this._renderBody();
    }

    _syncButtons() {
      const root = this.shadowRoot;
      const mark = (id, cur) => root.getElementById(id).querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.dataset.v === cur));
      mark('period', this._kind);
      mark('metric', this._metric);
    }

    /* Tage des Zeitraums, für die Daten da sind */
    _days() {
      const [from, to] = range(this._kind, this._anchor);
      const out = [];
      for (let d = from; d < to; d = addDays(d, 1)) out.push({ date: d, rec: this._data.get(dayKey(d)) || null });
      return { from, to, days: out };
    }

    _renderBody() {
      const root = this.shadowRoot;
      const body = root.getElementById('body');
      if (!body) return;
      body.innerHTML = '';
      if (this._loading || !this._data) {
        body.innerHTML = `<div class="msg">${this._error ? 'Fehler: ' + this._error : 'Lade Daten …'}</div>`;
        return;
      }
      const { from, to, days } = this._days();
      root.getElementById('lab').textContent = label(this._kind, from, to);
      if (!days.some((d) => d.rec)) {
        body.innerHTML = '<div class="msg">Für diesen Zeitraum liegen keine Daten vor.</div>';
        return;
      }
      const withData = days.filter((d) => d.rec && d.rec.kwh.some((v) => v !== null));
      const totalKwh = withData.reduce((s, d) => s + d.rec.kwh.reduce((a, v) => a + (v || 0), 0), 0);
      const peakKw = Math.max(0, ...withData.flatMap((d) => d.rec.kw.filter((v) => v !== null)));
      const fd = (d) => `${pad(d.date.getDate())}.${pad(d.date.getMonth() + 1)}.`;
      const sum = document.createElement('div');
      sum.className = 'sum';
      sum.innerHTML = `<span>Gesamt <b>${nf1.format(totalKwh)} kWh</b></span>` +
        `<span>Ø <b>${nf1.format(totalKwh / withData.length)} kWh/Tag</b></span>` +
        `<span>Spitze <b>${nf1.format(peakKw)} kW</b></span>` +
        `<span>Daten für <b>${withData.length} von ${days.length} Tagen</b> (${fd(withData[0])}–${fd(withData[withData.length - 1])})</span>`;
      if (this._config.show_summary !== false) body.append(sum);
      let pk = null;
      for (const d of withData) d.rec.kw.forEach((v, h) => { if (v !== null && (!pk || v > pk.v)) pk = { v, h, date: d.date }; });
      this._pk = pk;
      const svg = this._view === 'week' ? this._weekGrid(days) : this._dayGrid(days);
      body.append(svg);
      const info = document.createElement('div');
      info.className = 'info';
      info.id = 'info';
      info.innerHTML = this._sel ? this._sel : '';
      body.append(info);
      this._info = info;
      const lg = document.createElement('div');
      lg.className = 'legend';
      lg.innerHTML = `<span>wenig</span><span class="bar" style="background:linear-gradient(90deg,color-mix(in srgb,var(--wn-color) 14%,var(--card-background-color,#fff)),var(--wn-color))"></span><span>viel</span>`;
      body.append(lg);
    }

    _fmt(v) {
      return this._metric === 'kwh' ? nf2.format(v) : nf1.format(v);
    }

    _cellFill(v, max) {
      if (v === null || v === undefined) return 'var(--divider-color,#e6e9f0)';
      const pct = Math.round(14 + 86 * Math.min(v / (max || 1), 1));
      return `color-mix(in srgb, var(--wn-color) ${pct}%, var(--card-background-color,#fff))`;
    }

    _textFill(v, max, isPeak) {
      const f = Math.min((v || 0) / (max || 1), 1);
      if (isPeak) return f > 0.5 ? '#b71c1c' : '#ff5252';
      return f > 0.5 ? '#0b1622' : 'var(--primary-text-color)';
    }

    _nightBand(svg, L, T, W, ch) {
      if (this._config.show_night_band === false) return;
      const nc = this._config.night_color; const stroke = !nc ? '#6b4fa0' : /^(#|rgb|hsl|var\()/.test(nc) ? nc : `var(--${nc}-color, #6b4fa0)`;
      const ns = this._config.night_start === undefined || this._config.night_start === '' ? 22 : Number(this._config.night_start);
      const ne = this._config.night_end === undefined || this._config.night_end === '' ? 6 : Number(this._config.night_end);
      const style = { fill: 'none', stroke, 'stroke-width': 0.8, 'stroke-opacity': 0.55, 'stroke-dasharray': '3 3', rx: 3, style: 'pointer-events:none' };
      const band = (from, to) => { if (to > from) svg.append(el('rect', { x: L, y: T + from * ch, width: W, height: (to - from) * ch, ...style })); };
      if (ns > ne) { band(0, ne); band(ns, 24); } else band(ns, ne);
    }

    /* Wochentag × Stunde: Summe (kWh, optional Mittelwert) bzw. Maximum (kW) aller gleichen Wochentage */
    _weekGrid(days) {
      const field = this._metric;
      const cell = Array.from({ length: 7 }, () => Array.from({ length: 24 }, () => []));
      for (const { date, rec } of days) {
        if (!rec) continue;
        for (let h = 0; h < 24; h++) {
          const v = rec[field][h];
          if (v !== null) cell[dowMon(date)][h].push({ date, v });
        }
      }
      const avg = false;
      const agg = (arr) => (!arr.length ? null : field === 'kwh' ? arr.reduce((s, x) => s + x.v, 0) / (avg ? arr.length : 1) : Math.max(...arr.map((x) => x.v)));
      const g = cell.map((col) => col.map(agg));
      const max = Math.max(...g.flat().filter((v) => v !== null), 1e-9);
      const cw = 96, ch = 17, L = 46, T = 36;
      const W = L + 7 * cw, H = T + 24 * ch + 4;
      const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
      for (let c = 0; c < 7; c++) {
        const colTotal = field === 'kwh' ? g[c].reduce((s, v) => s + (v || 0), 0) : Math.max(...g[c].map((v) => v || 0));
        const wk = c >= 5;
        svg.append(
          el('text', { x: L + c * cw + cw / 2, y: 14, 'text-anchor': 'middle', style: `font-weight:600;font-size:calc(var(--wn-fs, 8px) * 1.25)${wk ? ';fill:color-mix(in srgb, var(--primary-text-color) 82%, transparent)' : ''}` }, DN[c]),
          el('text', { x: L + c * cw + cw / 2, y: 28, 'text-anchor': 'middle', class: 'mut' }, `${nf1.format(colTotal)} ${field === 'kwh' ? (avg ? 'kWh/Tag Ø' : 'kWh') : 'kW max'}`),
        );
        for (let h = 0; h < 24; h++) {
          const v = g[c][h];
          const rect = el('rect', {
            x: L + c * cw + 1, y: T + h * ch + 1, width: cw - 2, height: ch - 2, rx: 3,
            fill: this._cellFill(v, max), style: v === null ? '' : 'cursor:pointer',
            onclick: v === null ? null : () => this._pickWeek(c, h, cell[c][h], v),
          }, el('title', {}, `${DN[c]} ${pad(h)}:00–${pad(h + 1)}:00: ${v === null ? 'keine Daten' : this._fmt(v) + (field === 'kwh' ? (avg ? ' kWh (Ø)' : ' kWh (Summe)') : ' kW (Max)')}`));
          svg.append(rect);
          if (v !== null) svg.append(el('text', { x: L + c * cw + cw / 2, y: T + h * ch + ch - 4.5, 'text-anchor': 'middle', class: 'cell', style: `pointer-events:none;fill:${this._textFill(v, max, !!this._pk && this._pk.h === h && dowMon(this._pk.date) === c)}${!!this._pk && this._pk.h === h && dowMon(this._pk.date) === c ? ';font-weight:800' : ''}` }, this._fmt(v)));
        }
      }
      for (let h = 0; h < 24; h += 2) svg.append(el('text', { x: L - 6, y: T + h * ch + ch - 4, 'text-anchor': 'end', class: 'mut' }, `${pad(h)}:00`));
      this._nightBand(svg, L, T, 7 * cw, ch);
      return svg;
    }

    _pickWeek(c, h, items, v) {
      const field = this._metric;
      const unit = field === 'kwh' ? 'kWh' : 'kW';
      const list = [...items].sort((a, b) => b.date - a.date).slice(0, 8)
        .map((x) => `${pad(x.date.getDate())}.${pad(x.date.getMonth() + 1)}. ${nf2.format(x.v)}`).join(' · ');
      this._sel = `<b>${DN[c]} ${pad(h)}–${pad(h + 1)} Uhr</b>: ${field === 'kwh' ? 'Summe' : 'Max'} <b>${this._fmt(v)} ${unit}</b> aus ${items.length} Tag(en)<br>Letzte Werte (${unit}): ${list}`;
      this._info.innerHTML = this._sel;
    }

    /* Tage × Stunde */
    _dayGrid(days) {
      const field = this._metric;
      const n = days.length;
      const all = days.flatMap((d) => (d.rec ? d.rec[field] : [])).filter((v) => v !== null);
      const max = Math.max(...all, 1e-9);
      const L = 46, T = 34, ch = 17, W = 820;
      const cw = (W - L) / n;
      const H = T + 24 * ch + 4;
      const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
      const showTxt = cw >= 34;
      const labelEvery = cw >= 26 ? 1 : cw >= 12 ? 2 : cw >= 5 ? 7 : 31;
      days.forEach(({ date, rec }, i) => {
        const wk = dowMon(date) >= 5;
        if (n > 40) {
          if (date.getDate() === 1) {
            svg.append(el('text', { x: L + i * cw, y: 14, 'text-anchor': 'start', style: 'font-weight:600' }, new Intl.DateTimeFormat('de-AT', { month: 'short' }).format(date)));
            svg.append(el('line', { x1: L + i * cw, x2: L + i * cw, y1: 18, y2: T + 24 * ch, stroke: 'color-mix(in srgb, var(--primary-text-color) 82%, transparent)', 'stroke-width': 0.6, 'stroke-opacity': 0.5, style: 'pointer-events:none' }));
          }
        } else if (i % labelEvery === 0 || n <= 7) {
          svg.append(
            el('text', { x: L + i * cw + cw / 2, y: 14, 'text-anchor': 'middle', style: `font-weight:600${wk ? ';fill:color-mix(in srgb, var(--primary-text-color) 82%, transparent)' : ''}` }, n <= 8 ? DN[dowMon(date)] : String(date.getDate())),
          );
          if (n <= 8) svg.append(el('text', { x: L + i * cw + cw / 2, y: 27, 'text-anchor': 'middle', class: 'mut' }, `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.`));
        }
        for (let h = 0; h < 24; h++) {
          const v = rec ? rec[field][h] : null;
          svg.append(el('rect', {
            x: L + i * cw + (cw > 4 ? 0.5 : 0), y: T + h * ch + 1, width: Math.max(cw - (cw > 4 ? 1 : 0), 0.5), height: ch - 2, rx: cw > 8 ? 2 : 0,
            fill: this._cellFill(v, max), style: v === null ? '' : 'cursor:pointer',
            onclick: v === null ? null : () => this._pickDay(date, h, rec),
          }, el('title', {}, `${DN[dowMon(date)]} ${pad(date.getDate())}.${pad(date.getMonth() + 1)}. ${pad(h)}:00: ${v === null ? 'keine Daten' : this._fmt(v) + (field === 'kwh' ? ' kWh' : ' kW')}`)));
          if (v !== null && showTxt) svg.append(el('text', { x: L + i * cw + cw / 2, y: T + h * ch + ch - 4.5, 'text-anchor': 'middle', class: 'cell', style: `pointer-events:none;fill:${this._textFill(v, max, !!this._pk && this._pk.h === h && dayKey(this._pk.date) === dayKey(date))}${!!this._pk && this._pk.h === h && dayKey(this._pk.date) === dayKey(date) ? ';font-weight:800' : ''}` }, this._fmt(v)));
        }
      });
      for (let h = 0; h < 24; h += 2) svg.append(el('text', { x: L - 6, y: T + h * ch + ch - 4, 'text-anchor': 'end', class: 'mut' }, `${pad(h)}:00`));
      this._nightBand(svg, L, T, n * cw, ch);
      return svg;
    }

    _pickDay(date, h, rec) {
      const kwh = rec.kwh[h];
      const kw = rec.kw[h];
      const total = rec.kwh.reduce((s, v) => s + (v || 0), 0);
      this._sel = `<b>${DN[dowMon(date)]} ${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${date.getFullYear()}, ${pad(h)}–${pad(h + 1)} Uhr</b>: ` +
        `${kwh === null ? '–' : `<b>${nf2.format(kwh)} kWh</b>`} · höchste Viertelstunde ${kw === null ? '–' : `<b>${nf1.format(kw)} kW</b>`}` +
        `<br>Tagessumme: ${nf1.format(total)} kWh`;
      this._info.innerHTML = this._sel;
    }
  }


  /* ---------- Visueller Editor ---------- */
  const PERIOD_OPTS = PERIODS.map(([value, label]) => ({ value, label }));
  const LABELS = {
    title: 'Titel',
    zaehlpunkt: 'Zählpunkt',
    default_period: 'Standard-Zeitraum',
    default_view: 'Standard-Ansicht',
    default_metric: 'Standard-Wert',
    show_summary: 'Summenzeile anzeigen',
    show_night_band: 'Nachtband anzeigen',
    night_start: 'Nacht ab (Uhr)',
    night_end: 'Nacht bis (Uhr)',
    font_size: 'Schriftgröße Heatmap',
    history_days: 'Verlauf laden (Tage)',
    color: 'Farbe',
    night_color: 'Farbe des Nachtbands',
  };

  class WnHeatmapCardEditor extends HTMLElement {
    constructor() {
      super();
      this._config = {};
      this._zps = null;
    }

    setConfig(config) {
      this._config = config;
      this._render();
    }

    set hass(hass) {
      this._hass = hass;
      if (this._form) this._form.hass = hass;
      if (!this._zps && !this._loading) this._loadZaehlpunkte();
    }

    async _loadZaehlpunkte() {
      this._loading = true;
      try {
        const list = await this._hass.callWS({ type: 'recorder/list_statistic_ids' });
        this._zps = list
          .map((i) => i.statistic_id)
          .filter((i) => /^wienernetze_smartmeter:.+_hourly$/.test(i))
          .map((i) => i.slice('wienernetze_smartmeter:'.length, -'_hourly'.length))
          .sort();
      } catch (e) {
        this._zps = [];
      }
      this._loading = false;
      this._render();
    }

    _schema() {
      const zp = this._zps && this._zps.length
        ? { select: { mode: 'dropdown', options: this._zps.map((v) => ({ value: v, label: v })) } }
        : { text: {} };
      return [
        { name: 'title', selector: { text: {} } },
        { name: 'zaehlpunkt', selector: zp },
        {
          type: 'grid', name: '', schema: [
            { name: 'default_period', selector: { select: { mode: 'dropdown', options: PERIOD_OPTS } } },
            { name: 'default_metric', selector: { select: { mode: 'dropdown', options: [{ value: 'kwh', label: 'Verbrauch kWh' }, { value: 'kw', label: 'Spitze kW' }] } } },
          ],
        },
        { name: 'default_view', selector: { select: { mode: 'dropdown', options: [{ value: 'week', label: 'Wochentag × Stunde' }, { value: 'days', label: 'Tage × Stunde' }] } } },
        {
          type: 'grid', name: '', schema: [
            { name: 'show_summary', selector: { boolean: {} } },
            { name: 'show_night_band', selector: { boolean: {} } },
          ],
        },
        {
          type: 'grid', name: '', schema: [
            { name: 'night_start', selector: { number: { min: 0, max: 23, step: 1, mode: 'box' } } },
            { name: 'night_end', selector: { number: { min: 1, max: 24, step: 1, mode: 'box' } } },
          ],
        },
        { name: 'font_size', selector: { number: { min: 6, max: 13, step: 0.5, mode: 'slider' } } },
        { name: 'history_days', selector: { number: { min: 30, max: 1500, step: 30, mode: 'box' } } },
        { name: 'color', selector: { ui_color: {} } },
        { name: 'night_color', selector: { ui_color: {} } },
      ];
    }

    _render() {
      if (!this._form) {
        this._form = document.createElement('ha-form');
        this._form.computeLabel = (s) => LABELS[s.name] || s.name;
        this._form.addEventListener('value-changed', (ev) => {
          ev.stopPropagation();
          const config = { ...this._config, ...ev.detail.value };
          for (const k of Object.keys(config)) if (config[k] === '' || config[k] === undefined || config[k] === null) delete config[k];
          this._config = config;
          this.dispatchEvent(new CustomEvent('config-changed', { detail: { config }, bubbles: true, composed: true }));
        });
        this.append(this._form);
      }
      this._form.hass = this._hass;
      this._form.schema = this._schema();
      this._form.data = {
        show_summary: true, show_night_band: true, night_start: 22, night_end: 6, font_size: 8, default_period: 'month', default_metric: 'kwh', default_view: 'week', history_days: 800,
        ...this._config,
      };
    }
  }
  if (!customElements.get('wn-heatmap-card-editor')) customElements.define('wn-heatmap-card-editor', WnHeatmapCardEditor);

  if (!customElements.get('wn-heatmap-card')) customElements.define('wn-heatmap-card', WnHeatmapCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: 'wn-heatmap-card', name: 'Wiener Netze – Heatmap', description: 'Stromverbrauch nach Stunde und Wochentag aus dem Smart Meter', preview: true });
})();
