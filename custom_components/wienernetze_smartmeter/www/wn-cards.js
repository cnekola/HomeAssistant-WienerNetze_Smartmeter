/*
 * Wiener Netze – Karten (Smart Meter), Teil der Integration wienernetze_smartmeter
 *   Wiener Netze – Tagesverbrauch   custom:wn-daily-card
 *   Wiener Netze – Leistungsspitze  custom:wn-peak-card
 *   Wiener Netze – Grundlast        custom:wn-baseload-card
 *   Wiener Netze – Kosten           custom:wn-cost-card
 * Alle Karten lesen die Statistiken der Integration, haben einen visuellen Editor
 * und finden den Zählpunkt automatisch (oder per Option "zaehlpunkt").
 * Gemeinsame Optionen: title, zaehlpunkt, color (Farbname oder #rrggbb).
 */
(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const DN = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
  const nf = (d) => new Intl.NumberFormat('de-AT', { minimumFractionDigits: d, maximumFractionDigits: d });
  const nf0 = nf(0);
  const nf1 = nf(1);
  const nf2 = nf(2);
  const pad = (n) => String(n).padStart(2, '0');
  const dayKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const dowMon = (d) => (d.getDay() + 6) % 7;
  const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  const fd = (d) => `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.`;
  const monthShort = (d) => new Intl.DateTimeFormat('de-AT', { month: 'short' }).format(d).replace('.', '');
  const monthLong = (d) => new Intl.DateTimeFormat('de-AT', { month: 'long', year: 'numeric' }).format(d);
  const delta = (a, b) => (b ? ((a - b) / b) * 100 : null);

  function svgEl(tag, attrs = {}, ...kids) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, v);
    for (const k of kids) n.append(k);
    return n;
  }

  /* "Schöne" Achsenteilung: liefert Schrittweite und Obergrenze */
  function niceScale(max, ticks = 5) {
    const raw = max / ticks;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const f = raw / mag;
    const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * mag;
    return { step, top: Math.ceil(max / step - 1e-9) * step };
  }

  /* Balkendiagramm im Stil der ApexCharts-Karten: Y-Achse, Gitterlinien, schlanke Balken.
     items: [{label, parts:[{v,c}], hi, title}] */
  function barsSvg(items, o, W, H) {
    const L = 36, R = 14, T = 18, B = 22;
    const totals = items.map((i) => i.parts.reduce((s, p) => s + p.v, 0));
    const { step, top } = niceScale(Math.max(o.line || 0, ...totals, 1e-9));
    const n = items.length;
    const slot = (W - L - R) / n;
    const bw = Math.max(Math.min(slot * 0.62, 14), 2);
    const dec = step < 1 ? (step < 0.1 ? 2 : 1) : 0;
    const yf = nf(dec);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}` });
    const yOf = (v) => H - B - (v / top) * (H - B - T);
    if (o.unit) svg.append(svgEl('text', { x: 0, y: 9, 'text-anchor': 'start', class: 'u' }, o.unit));
    for (let v = 0; v <= top + step / 2; v += step) {
      const y = yOf(v);
      svg.append(svgEl('line', { x1: L, x2: W - R, y1: y, y2: y, stroke: 'rgba(255,255,255,0.12)', 'stroke-width': 0.6 }));
      svg.append(svgEl('text', { x: L - 5, y: y + 3.5, 'text-anchor': 'end' }, yf.format(v)));
    }
    const every = Math.max(1, Math.ceil(n / Math.max(3, Math.floor((W - L - R) / 62))));
    items.forEach((it, i) => {
      const cx = L + i * slot + slot / 2;
      let y = H - B;
      it.parts.forEach((p) => {
        const h = (p.v / top) * (H - B - T);
        const r = svgEl('rect', { x: cx - bw / 2, y: y - h, width: bw, height: Math.max(h, 0), rx: Math.min(bw / 2, 3), fill: p.c || 'var(--wn-color)', 'fill-opacity': it.hi === false ? 0.6 : 1 });
        if (it.title) r.append(svgEl('title', {}, it.title));
        svg.append(r);
        y -= h;
      });
      if (o.values === true && n <= 16 && totals[i] > 0) {
        svg.append(svgEl('text', { x: cx, y: y - 4, 'text-anchor': 'middle', class: 'v' }, (o.fmt || nf1).format(totals[i])));
      }
      if ((n - 1 - i) % every === 0) svg.append(svgEl('text', { x: cx, y: H - 6, 'text-anchor': 'middle' }, it.label));
    });
    if (o.line) {
      const y = yOf(o.line);
      svg.append(svgEl('line', { x1: L, x2: W - R, y1: y, y2: y, stroke: '#ef4444', 'stroke-width': 1, 'stroke-dasharray': '4 3' }));
      svg.append(svgEl('text', { x: W - R, y: y - 3, 'text-anchor': 'end', style: 'fill:#ef4444' }, o.lineLabel || ''));
    }
    return svg;
  }

  /* Balkendiagramm im Stil der ApexCharts-Karten. Passt sich der verfügbaren Höhe an,
     damit Karten mit fester Zeilenzahl (grid_options.rows) die Fläche füllen.
     items: [{label, parts:[{v,c}], hi, title}] */
  function bars(items, o = {}) {
    const box = document.createElement('div');
    box.className = 'chart';
    const draw = () => {
      const W = Math.max(box.clientWidth, 200);
      const H = Math.max(box.clientHeight, 120);
      box.replaceChildren(barsSvg(items, o, W, H));
    };
    if (typeof ResizeObserver !== 'undefined') {
      let last = '';
      new ResizeObserver(() => {
        const k = `${box.clientWidth}x${box.clientHeight}`;
        if (k !== last) { last = k; draw(); }
      }).observe(box);
    } else {
      box.append(barsSvg(items, o, 340, 170));
    }
    return box;
  }

  const CSS = `
    :host { display:block; height:100%; }
    ha-card { padding:12px 14px 14px; height:100%; box-sizing:border-box; display:flex; flex-direction:column; }
    #body { flex:1 1 auto; display:flex; flex-direction:column; }
    .title { font-size:1.1em; font-weight:600; margin-bottom:6px; }
    .big { font-size:2em; font-weight:700; line-height:1.1; }
    .big small { font-size:.45em; font-weight:500; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); margin-left:4px; }
    .sub { color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); font-size:.9em; margin-top:2px; }
    .chips { display:flex; flex-wrap:wrap; gap:6px; margin:8px 0; }
    .chip { border:1px solid var(--divider-color,#ccc); border-radius:999px; padding:2px 10px; font-size:.85em; }
    .up { color:#ef4444; } .down { color:#22c55e; }
    .msg { padding:24px 0; text-align:center; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); }
    .chart { position:relative; flex:1 1 auto; min-height:170px; margin-top:6px; }
    .chart svg { position:absolute; inset:0; width:100%; height:100%; display:block; }
    svg text { fill:color-mix(in srgb, var(--primary-text-color) 82%, transparent); font-size:11px; }
    svg text.u { font-size:10.5px; }
    svg text.v { fill:var(--primary-text-color); }
    .kv { display:flex; flex-wrap:wrap; gap:4px 18px; margin-top:auto; padding-top:8px; font-size:.9em; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); }
    .kv b { color:var(--primary-text-color); }
    .note { font-size:.8em; color:color-mix(in srgb, var(--primary-text-color) 82%, transparent); margin-top:auto; padding-top:6px; }
    .kv ~ .note { margin-top:0; }
  `;

  const chip = (text, d, invert) => {
    const cls = d === null || d === undefined || Math.abs(d) < 0.5 ? '' : (d > 0) !== !!invert ? 'up' : 'down';
    return `<span class="chip">${text} <b class="${cls}">${d === null || d === undefined ? '–' : (d > 0 ? '+' : '') + nf0.format(d) + ' %'}</b></span>`;
  };

  /* ---------- Basisklasse ---------- */
  /* Zeitraum-Auswahl: Anzahl Tage, aktuelle Woche oder aktueller Monat */
  function pickPeriod(all, cfg, dflt, maxN) {
    const period = cfg.period === 'week' || cfg.period === 'month' ? cfg.period : 'days';
    const n = Math.min(Math.max(Number(cfg.days) || dflt, 1), maxN);
    const lastDay = all[all.length - 1];
    if (period === 'week') {
      const mon = addDays(lastDay.date, -dowMon(lastDay.date));
      return { period, list: all.filter((x) => x.date >= mon), name: 'Woche' };
    }
    if (period === 'month') {
      return { period, list: all.filter((x) => x.date.getFullYear() === lastDay.date.getFullYear() && x.date.getMonth() === lastDay.date.getMonth()), name: 'Monat' };
    }
    const list = all.slice(-n);
    return { period, list, name: `${list.length} Tage` };
  }

  class WnBase extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: 'open' });
      this._config = {};
      this._data = null;
      this._loading = false;
      this._error = null;
    }

    static getStubConfig() {
      return {};
    }

    getCardSize() {
      return 4;
    }

    getGridOptions() {
      return { columns: 12, rows: 'auto', min_columns: 6 };
    }

    setConfig(config) {
      this._config = { ...config };
      if (config.zaehlpunkt) this._setIds(config.zaehlpunkt);
      this._applyColor(config.color);
      this._data = null;
      this._loading = false;
      this._error = null;
      this._shell();
      if (this._hass) this._load();
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._data && !this._loading && !this._error) this._load();
    }

    _setIds(zp) {
      this._hourly = `wienernetze_smartmeter:${zp}_hourly`;
      this._peak = `wienernetze_smartmeter:${zp}_peak`;
    }

    _applyColor(c) {
      let v = 'var(--primary-color)';
      if (c) v = /^(#|rgb|hsl|var\()/.test(c) ? c : `var(--${c}-color, var(--primary-color))`;
      this.style.setProperty('--wn-color', v);
    }

    _shell() {
      this.shadowRoot.innerHTML = `<style>${CSS}</style><ha-card><div class="title"></div><div id="body"></div></ha-card>`;
      this.shadowRoot.querySelector('.title').textContent = this._config.title || this.constructor.defaultTitle;
      this._paint();
    }

    async _resolveIds() {
      if (this._hourly) return;
      const list = await this._hass.callWS({ type: 'recorder/list_statistic_ids' });
      const hs = list.map((i) => i.statistic_id).filter((i) => /^wienernetze_smartmeter:.+_hourly$/.test(i));
      if (!hs.length) throw new Error('Keine Statistik der Integration gefunden. Ist wienernetze_smartmeter eingerichtet und hat sie Daten geladen?');
      this._setIds(hs.sort()[0].slice('wienernetze_smartmeter:'.length, -'_hourly'.length));
    }

    _stats(ids, start, end, period, types) {
      return this._hass.callWS({
        type: 'recorder/statistics_during_period',
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        statistic_ids: ids,
        period,
        types,
      });
    }

    async _load() {
      this._loading = true;
      this._error = null;
      this._paint();
      try {
        await this._resolveIds();
        this._data = await this._fetch();
      } catch (e) {
        this._error = String(e && e.message ? e.message : e);
      }
      this._loading = false;
      this._paint();
    }

    _paint() {
      const body = this.shadowRoot.getElementById('body');
      if (!body) return;
      body.innerHTML = '';
      if (this._error) body.innerHTML = `<div class="msg">Fehler: ${this._error}</div>`;
      else if (this._loading || !this._data) body.innerHTML = '<div class="msg">Lade Daten …</div>';
      else if (!this._data.length) body.innerHTML = '<div class="msg">Keine Daten im gewählten Zeitraum.</div>';
      else this._draw(body, this._data);
    }

    /* Tageswerte (kWh) aus der Stundenstatistik als Map dayKey -> kWh */
    async _dailyKwh(start, end) {
      const res = await this._stats([this._hourly], start, end, 'day', ['change']);
      const map = new Map();
      for (const r of res[this._hourly] || []) {
        if (r.change === null || r.change === undefined) continue;
        map.set(dayKey(new Date(r.start)), r.change);
      }
      return map;
    }
  }

  /* ---------- Tagesverbrauch ---------- */
  class WnDailyCard extends WnBase {
    static defaultTitle = 'Tagesverbrauch (Smart Meter)';

    async _fetch() {
      const end = addDays(startOfDay(new Date()), 1);
      const map = await this._dailyKwh(addDays(end, -72), end);
      const keys = [...map.keys()].sort();
      return keys.map((k) => {
        const [y, m, d] = k.split('-').map(Number);
        return { date: new Date(y, m - 1, d), kwh: map.get(k), map };
      });
    }

    _draw(body, all) {
      const pp = pickPeriod(all, this._config, 14, 60);
      const list = pp.list;
      const lastDay = all[all.length - 1];
      const sumLabel = pp.period === 'month' ? `Summe ${monthLong(lastDay.date)}` : `Summe ${pp.name}`;
      const avgLabel = `Ø ${pp.name}`;
      const last = list[list.length - 1];
      const map = last.map;
      const prev = map.get(dayKey(addDays(last.date, -1)));
      const week = map.get(dayKey(addDays(last.date, -7)));
      const avg = list.reduce((s, x) => s + x.kwh, 0) / list.length;
      const sum = list.reduce((s, x) => s + x.kwh, 0);
      body.innerHTML = `<div class="big">${nf1.format(last.kwh)}<small>kWh · ${DN[dowMon(last.date)]} ${fd(last.date)}</small></div>`;
      if (this._config.show_compare !== false) {
        const c = document.createElement('div');
        c.className = 'chips';
        c.innerHTML = chip('Vortag', prev === undefined ? null : delta(last.kwh, prev), true) + chip('Vorwoche', week === undefined ? null : delta(last.kwh, week), true) + chip(avgLabel, delta(last.kwh, avg), true);
        body.append(c);
      }
      body.append(
        bars(
          list.map((x) => ({
            label: `${pad(x.date.getDate())} ${monthShort(x.date)}`,
            parts: [{ v: x.kwh }],
            hi: x === last,
            title: `${DN[dowMon(x.date)]} ${fd(x.date)}: ${nf1.format(x.kwh)} kWh`,
          })),
          { values: false, fmt: list.length <= 14 ? nf1 : nf0, unit: 'kWh' },
        ),
      );
      const kv = document.createElement('div');
      kv.className = 'kv';
      kv.innerHTML = `<span>${sumLabel} <b>${nf1.format(sum)} kWh</b></span><span>Ø <b>${nf1.format(avg)} kWh/Tag</b></span>`;
      body.append(kv);
    }
  }

  /* ---------- Leistungsspitze ---------- */
  class WnPeakCard extends WnBase {
    static defaultTitle = 'Leistungsspitze (Smart Meter)';

    async _fetch() {
      const months = Math.min(Math.max(Number(this._config.months) || 12, 3), 24);
      const now = new Date();
      const start = new Date(now.getFullYear(), now.getMonth() - (months - 1), 1);
      const end = addDays(startOfDay(now), 1);
      const res = await this._stats([this._peak], start, end, 'hour', ['max']);
      const m = new Map();
      for (const r of res[this._peak] || []) {
        if (r.max === null || r.max === undefined) continue;
        const d = new Date(r.start);
        const k = `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
        const cur = m.get(k);
        if (!cur || r.max > cur.kw) m.set(k, { kw: r.max, at: d, month: new Date(d.getFullYear(), d.getMonth(), 1) });
      }
      return [...m.keys()].sort().map((k) => m.get(k));
    }

    _draw(body, list) {
      const cur = list[list.length - 1];
      const prev = list.length > 1 ? list[list.length - 2] : null;
      const best = list.reduce((a, b) => (b.kw > a.kw ? b : a));
      body.innerHTML = `<div class="big">${nf1.format(cur.kw)}<small>kW · ${monthLong(cur.month)}</small></div>
        <div class="sub">höchste Viertelstunde, ${DN[dowMon(cur.at)]} ${fd(cur.at)} ab ${pad(cur.at.getHours())}:00 Uhr</div>`;
      const c = document.createElement('div');
      c.className = 'chips';
      c.innerHTML = `<span class="chip">Vormonat <b>${prev ? nf1.format(prev.kw) + ' kW' : '–'}</b></span>` +
        (prev ? chip('Veränderung', delta(cur.kw, prev.kw), true) : '') +
        `<span class="chip">Höchster Monat <b>${nf1.format(best.kw)} kW</b> (${monthShort(best.month)})</span>`;
      body.append(c);
      const limit = Number(this._config.limit_kw) || 0;
      body.append(
        bars(
          list.map((x) => ({ label: monthShort(x.month), parts: [{ v: x.kw }], hi: x === cur, title: `${monthLong(x.month)}: ${nf1.format(x.kw)} kW (${fd(x.at)} ${pad(x.at.getHours())}:00)` })),
          { fmt: nf1, unit: 'kW', values: true, line: limit || undefined, lineLabel: limit ? `Grenze ${nf1.format(limit)} kW` : '' },
        ),
      );
    }
  }

  /* ---------- Grundlast ---------- */
  class WnBaseloadCard extends WnBase {
    static defaultTitle = 'Grundlast nachts (Smart Meter)';

    _win() {
      const a = Math.min(Math.max(Number(this._config.night_start) || 0, 0), 23);
      let b = Number(this._config.night_end);
      if (!b || b <= a) b = a === 0 ? 5 : Math.min(a + 5, 24);
      return [a, Math.min(b, 24)];
    }

    async _fetch() {
      const [a, b] = this._win();
      const n = 62;
      const end = addDays(startOfDay(new Date()), 1);
      const res = await this._stats([this._hourly], addDays(end, -(n + 14)), end, 'hour', ['change']);
      const days = new Map();
      for (const r of res[this._hourly] || []) {
        if (r.change === null || r.change === undefined) continue;
        const d = new Date(r.start);
        const h = d.getHours();
        if (h < a || h >= b) continue;
        const k = dayKey(d);
        if (!days.has(k)) days.set(k, { date: startOfDay(d), v: [] });
        days.get(k).v.push(r.change);
      }
      return [...days.keys()].sort().map((k) => days.get(k)).filter((x) => x.v.length >= (b - a) * 0.75)
        .map((x) => ({ date: x.date, w: (x.v.reduce((s, y) => s + y, 0) / x.v.length) * 1000 }));
    }

    _draw(body, all) {
      const [a, b] = this._win();
      const pp = pickPeriod(all, this._config, 30, 62);
      const list = pp.list;
      const avg = (arr) => arr.reduce((s, x) => s + x.w, 0) / arr.length;
      const w7 = all.slice(-7);
      const p7 = all.slice(-14, -7);
      const min = list.reduce((x, y) => (y.w < x.w ? y : x));
      body.innerHTML = `<div class="big">${nf0.format(avg(w7))}<small>W · Ø letzte ${w7.length} Tage</small></div>
        <div class="sub">Durchschnitt ${pad(a)}–${pad(b)} Uhr</div>`;
      const c = document.createElement('div');
      c.className = 'chips';
      c.innerHTML = (p7.length >= 3 ? chip('zu Vorwoche', delta(avg(w7), avg(p7)), true) : '') +
        `<span class="chip">Minimum <b>${nf0.format(min.w)} W</b> (${fd(min.date)})</span>` +
        `<span class="chip">Ø ${pp.name} <b>${nf0.format(avg(list))} W</b></span>`;
      body.append(c);
      body.append(
        bars(
          list.map((x) => ({ label: `${pad(x.date.getDate())} ${monthShort(x.date)}`, parts: [{ v: x.w }], title: `${fd(x.date)}: ${nf0.format(x.w)} W` })),
          { fmt: nf0, unit: 'W' },
        ),
      );
    }
  }

  /* ---------- Kosten ---------- */
  class WnCostCard extends WnBase {
    static defaultTitle = 'Stromkosten (Smart Meter)';

    async _fetch() {
      const now = new Date();
      const start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
      const end = addDays(startOfDay(now), 1);
      const map = await this._dailyKwh(start, end);
      return [...map.keys()].sort().map((k) => {
        const [y, m, d] = k.split('-').map(Number);
        return { date: new Date(y, m - 1, d), kwh: map.get(k) };
      });
    }

    _draw(body, all) {
      const price = Number(this._config.price_kwh);
      const p = Number.isFinite(price) && this._config.price_kwh !== undefined && this._config.price_kwh !== '' ? price : 0.3;
      const base = Number(this._config.base_fee_month) || 0;
      const cur = this._config.currency || '€';
      const money = (v) => `${nf2.format(v)} ${cur}`;
      const last = all[all.length - 1];
      const ym = (d) => `${d.getFullYear()}-${d.getMonth()}`;
      const thisM = all.filter((x) => ym(x.date) === ym(last.date));
      const pm = new Date(last.date.getFullYear(), last.date.getMonth() - 1, 1);
      const prevM = all.filter((x) => ym(x.date) === ym(pm));
      const dim = new Date(last.date.getFullYear(), last.date.getMonth() + 1, 0).getDate();
      const sumKwh = thisM.reduce((s, x) => s + x.kwh, 0);
      const proj = (sumKwh / thisM.length) * dim * p + base;
      const soFar = sumKwh * p + (base * thisM.length) / dim;
      body.innerHTML = `<div class="big">${money(soFar)}<small>${monthLong(last.date)} bisher (${nf0.format(sumKwh)} kWh)</small></div>
        <div class="sub">${base > 0 ? 'inkl. anteiligem Grundpreis' : 'nur Energiekosten'}, Preis ${nf2.format(p)} ${cur}/kWh</div>`;
      const kv = document.createElement('div');
      kv.className = 'kv';
      const cfg = this._config;
      kv.innerHTML = (cfg.show_last_day !== false ? `<span>Letzter Tag (${fd(last.date)}) <b>${money(last.kwh * p + base / dim)}</b></span>` : '') +
        (cfg.show_forecast !== false ? `<span>Hochrechnung Monat <b>${money(proj)}</b></span>` : '') +
        (cfg.show_prev_month !== false && prevM.length ? `<span>Vormonat <b>${money(prevM.reduce((s, x) => s + x.kwh, 0) * p + base)}</b></span>` : '');
      if (kv.innerHTML) body.append(kv);
      const list = pickPeriod(all, cfg, 14, 62).list;
      body.append(
        bars(list.map((x) => ({ label: `${pad(x.date.getDate())} ${monthShort(x.date)}`, parts: [{ v: x.kwh * p + base / dim }], title: `${fd(x.date)}: ${money(x.kwh * p + base / dim)}` })), { fmt: nf2, unit: cur }),
      );
    }
  }

  /* ---------- Editor ---------- */
  const LABELS = {
    title: 'Titel', zaehlpunkt: 'Zählpunkt', color: 'Farbe', days: 'Anzahl Tage', months: 'Anzahl Monate',
    show_compare: 'Vergleich (Vortag, Vorwoche)', limit_kw: 'Grenzlinie (kW, 0 = aus)',
    night_start: 'Nacht ab (Uhr)', night_end: 'Nacht bis (Uhr)', price_kwh: 'Preis pro kWh (brutto)',
    base_fee_month: 'Grundpreis pro Monat', currency: 'Währung',
    period: 'Zeitraum', show_last_day: 'Letzter Tag anzeigen', show_forecast: 'Hochrechnung anzeigen', show_prev_month: 'Vormonat anzeigen',
  };
  const PERIOD_FIELD = { name: 'period', selector: { select: { mode: 'dropdown', options: [{ value: 'days', label: 'Anzahl Tage' }, { value: 'week', label: 'Aktuelle Woche' }, { value: 'month', label: 'Aktueller Monat' }] } } };
  const num = (min, max, step) => ({ number: { min, max, step: step || 1, mode: 'box' } });

  function defineEditor(tag, fieldsFn, defaults) {
    class Editor extends HTMLElement {
      constructor() {
        super();
        this._config = {};
        this._zps = null;
      }

      setConfig(c) {
        this._config = c;
        this._render();
      }

      set hass(h) {
        this._hass = h;
        if (this._form) this._form.hass = h;
        if (!this._zps && !this._loading) this._loadZps();
      }

      async _loadZps() {
        this._loading = true;
        try {
          const list = await this._hass.callWS({ type: 'recorder/list_statistic_ids' });
          this._zps = list.map((i) => i.statistic_id).filter((i) => /^wienernetze_smartmeter:.+_hourly$/.test(i))
            .map((i) => i.slice('wienernetze_smartmeter:'.length, -'_hourly'.length)).sort();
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
          ...fieldsFn(this._config),
          { name: 'color', selector: { ui_color: {} } },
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
        this._form.data = { ...defaults, ...this._config };
      }
    }
    customElements.define(tag, Editor);
  }

  const defs = [
    ['wn-daily-card', WnDailyCard, 'Wiener Netze – Tagesverbrauch', 'Balken pro Tag mit Vergleich zu Vortag und Vorwoche',
      (c) => [
        PERIOD_FIELD,
        ...(c.period === 'week' || c.period === 'month' ? [] : [{ name: 'days', selector: num(1, 60) }]),
        { name: 'show_compare', selector: { boolean: {} } },
      ],
      { period: 'days', days: 14, show_compare: true }],
    ['wn-peak-card', WnPeakCard, 'Wiener Netze – Leistungsspitze', 'Höchste Viertelstunde pro Monat im Vergleich',
      () => [{ name: 'months', selector: num(3, 24) }, { name: 'limit_kw', selector: num(0, 30, 0.5) }],
      { months: 12 }],
    ['wn-baseload-card', WnBaseloadCard, 'Wiener Netze – Grundlast', 'Durchschnittlicher Nachtverbrauch in Watt',
      (c) => [PERIOD_FIELD, ...(c.period === 'week' || c.period === 'month' ? [] : [{ name: 'days', selector: num(1, 62) }]), { type: 'grid', name: '', schema: [{ name: 'night_start', selector: num(0, 23) }, { name: 'night_end', selector: num(1, 24) }] }],
      { period: 'days', days: 30, night_start: 0, night_end: 5 }],
    ['wn-cost-card', WnCostCard, 'Wiener Netze – Kosten', 'Stromkosten pro Tag und Monat mit eigenem Tarif',
      (c) => [
        { name: 'price_kwh', selector: num(0, 2, 0.001) },
        { type: 'grid', name: '', schema: [{ name: 'base_fee_month', selector: num(0, 200, 0.01) }, { name: 'currency', selector: { text: {} } }] },
        PERIOD_FIELD,
        ...(c.period === 'week' || c.period === 'month' ? [] : [{ name: 'days', selector: num(1, 60) }]),
        { type: 'grid', name: '', schema: [{ name: 'show_last_day', selector: { boolean: {} } }, { name: 'show_forecast', selector: { boolean: {} } }, { name: 'show_prev_month', selector: { boolean: {} } }] },
      ],
      { price_kwh: 0.3, base_fee_month: 0, currency: '€', days: 14, show_last_day: true, show_forecast: true, show_prev_month: true, period: 'days' }],
  ];

  window.customCards = window.customCards || [];
  for (const [tag, cls, name, description, fields, defaults] of defs) {
    cls.getConfigElement = () => document.createElement(`${tag}-editor`);
    if (!customElements.get(tag)) customElements.define(tag, cls);
    if (!customElements.get(`${tag}-editor`)) defineEditor(`${tag}-editor`, fields, defaults);
    window.customCards.push({ type: tag, name, description, preview: true });
  }
})();
