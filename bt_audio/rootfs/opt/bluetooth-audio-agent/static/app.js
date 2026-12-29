'use strict';
// BT Audio – Ingress panel. Vanilla JS, no libraries and no build step.
// The full state arrives over the WebSocket (/ws) every ~3 s and after every change; render() draws the speaker grid.
// Every text from a device (Bluetooth names!) goes through esc(), and actions go through data-action (no inline JS).
// Every UI text goes through t()/th() with keys from static/i18n/<lang>.json; en.json is the source and the fallback.

const base = (location.pathname.endsWith('/') ? location.pathname : location.pathname + '/').replace(/\/$/, '');
const VERSION = new URL(document.currentScript.src).searchParams.get('v') || 'dev';
const $ = (id) => document.getElementById(id);
let S = {};               // last status from the backend
let openMenu = null;      // key of the card whose ⋮ menu is open (survives re-rendering)
let dragging = false;     // do not redraw the grid while the volume slider is being dragged
let addAdapter = null;    // adapter chosen in "Add speaker"
let pairing = null;       // MAC being paired
let phoneAdapter = null;  // adapter chosen in "Add phone"
let phoneCount = null;    // phones when "Add phone" opened: one more = paired
let live = 'connecting';  // the WebSocket: connecting, connected or reconnecting
let choosing = false;     // do not redraw the phone cards while a speaker is being chosen

// ------------------------------------------------------------------ languages

// Native names; a language is available when static/i18n/<code>.json exists.
const LANGUAGES = {
  cs: 'Čeština', da: 'Dansk', de: 'Deutsch', en: 'English', es: 'Español', fr: 'Français', it: 'Italiano',
  hu: 'Magyar', nl: 'Nederlands', pl: 'Polski', pt: 'Português', ro: 'Română', sk: 'Slovenčina', fi: 'Suomi',
  sv: 'Svenska',
};
const LANG_KEY = 'bt_audio.lang';  // 'auto' or a code; per browser (the HA origin's localStorage)
let LANG = 'en';
let EN = {};
let STRINGS = {};

// The panel is an Ingress iframe on the HA origin, so the HA frontend's <html lang> (the user's profile language)
// is readable. Outside Ingress (LAN access) the parent is another origin and the browser throws SecurityError.
function haLanguage() {
  if (window.parent === window) return '';
  try {
    return window.parent.document.documentElement.lang || '';
  } catch (e) {
    if (e.name === 'SecurityError') return '';
    throw e;
  }
}

const toCode = (tag) => String(tag || '').toLowerCase().split(/[-_]/)[0];

function autoLanguage() {
  for (const tag of [haLanguage(), ...(navigator.languages || [navigator.language])]) {
    if (LANGUAGES[toCode(tag)]) return toCode(tag);
  }
  return 'en';
}

function chosenLanguage() {
  const saved = localStorage.getItem(LANG_KEY);
  return saved && LANGUAGES[saved] ? saved : autoLanguage();
}

async function fetchStrings(code) {
  const response = await fetch(`${base}/static/i18n/${code}.json?v=${encodeURIComponent(VERSION)}`);
  if (!response.ok) throw new Error(`i18n/${code}.json: HTTP ${response.status}`);
  return response.json();
}

async function loadLanguage(code) {
  if (!Object.keys(EN).length) EN = await fetchStrings('en');
  try {
    STRINGS = code === 'en' ? EN : await fetchStrings(code);
    LANG = code;
  } catch (e) {
    console.warn('BT Audio: language not loaded, using English', e);
    STRINGS = EN;
    LANG = 'en';
  }
  applyI18n();
}

const hasKey = (key) => key in STRINGS || key in EN;

// Plain-text translation with {param} placeholders.
function t(key, params = {}) {
  const text = STRINGS[key] ?? EN[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (m, p) => (p in params ? String(params[p]) : m));
}

// Translation as HTML: the text is escaped, the params are inserted as given (the caller escapes them).
function th(key, params = {}) {
  return esc(STRINGS[key] ?? EN[key] ?? key).replace(/\{(\w+)\}/g, (m, p) => (p in params ? params[p] : m));
}

function applyI18n() {
  document.documentElement.lang = LANG;
  // A missing text leaves the English one from index.html: the user must never see a key.
  const put = (attribute, property) => document.querySelectorAll(`[data-${attribute}]`).forEach((el) => {
    const key = el.getAttribute(`data-${attribute}`);
    if (hasKey(key)) el[property] = t(key);
  });
  put('i18n', 'textContent');
  put('i18n-title', 'title');
  put('i18n-placeholder', 'placeholder');
  showLive();
  renderLanguageSelect();
}

// Not a data-i18n text: a language change must keep the current state.
function showLive(state = live) {
  live = state;
  $('live').textContent = t('live.' + live);
}

function renderLanguageSelect() {
  const saved = localStorage.getItem(LANG_KEY) || 'auto';
  const auto = `<option value="auto">${esc(t('settings.language_auto', { name: LANGUAGES[autoLanguage()] }))}</option>`;
  const options = Object.entries(LANGUAGES).map(([code, name]) => `<option value="${code}">${esc(name)}</option>`);
  $('sLang').innerHTML = auto + options.join('');
  $('sLang').value = LANGUAGES[saved] ? saved : 'auto';
  // Someone stuck in a language they cannot read still finds the selector by its English name.
  const label = document.querySelector('label[for="sLang"]');
  label.textContent = LANG === 'en' ? t('settings.language') : `${t('settings.language')} (Language)`;
}

// ------------------------------------------------------------------ helpers

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// API error text: errors.<code> translated, else the English message, else the raw text.
function errorText(detail, fallback) {
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join('; ');  // pydantic validation errors
  if (detail && typeof detail === 'object') {
    return detail.code && hasKey('errors.' + detail.code) ? t('errors.' + detail.code, withAdapterName(detail.params || {})) : detail.message;
  }
  return detail || fallback;
}

async function api(path, options = {}) {
  const response = await fetch(base + path, options);
  const text = await response.text();
  if (!response.ok) {
    let detail = text;
    try { detail = JSON.parse(text).detail ?? text; } catch (e) { /* plain text, not JSON */ }
    throw new Error(errorText(detail, response.statusText));
  }
  return text ? JSON.parse(text) : {};
}

const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

let toastTimer = null;
function toast(message, isError = false) {
  const el = $('toast');
  el.textContent = message;
  el.className = 'toast show' + (isError ? ' error' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast'; }, isError ? 7000 : 3000);
}

function show(id) { $(id).classList.add('show'); }
function closeModals() { document.querySelectorAll('.overlay').forEach((o) => o.classList.remove('show')); }
const key = (adapterId, mac) => `${adapterId}|${String(mac).toUpperCase()}`;
const numOrNull = (v) => (v === '' || v == null ? null : Number(v));
const today = () => new Date().toISOString().slice(0, 10);

const downloadJson = (filename, data) => download(filename, JSON.stringify(data, null, 2), 'application/json');

function download(filename, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ------------------------------------------------------------------ view model

/** Speakers = paired audio devices from all adapters + their zones (a zone without a device is a card too). */
function speakers() {
  const items = new Map();
  for (const d of S.paired_audio_devices || []) items.set(key(d.adapter_id, d.mac), { device: d, zone: null });
  for (const z of S.zones || []) {
    const k = key(z.adapter_id, z.device_mac);
    if (items.has(k)) items.get(k).zone = z;
    else items.set(k, { device: null, zone: z });
  }
  return [...items.entries()].map(([k, v]) => ({ key: k, ...v }))
    .sort((a, b) => (b.zone ? 1 : 0) - (a.zone ? 1 : 0) || title(a).localeCompare(title(b)));
}

function title(item) {
  const d = item.device;
  return (item.zone && item.zone.name) || (d && (d.alias || d.name)) || (item.zone && item.zone.device_mac) || '?';
}

// An adapter's automatic name: what the hardware calls itself, otherwise "Built-in Bluetooth" / "Bluetooth adapter".
const autoAdapterName = (a) => a.hardware || t(a.builtin ? 'adapter.builtin' : 'adapter.generic');
const givenAdapterName = (a) => ((S.settings || {}).adapter_names || {})[String(a.address || '').toUpperCase()];

// An adapter that is away now: its id is the last number, or its address with _ when another adapter got the number.
function awayAdapterName(adapterId) {
  const address = (S.adapter_addresses || {})[adapterId] || (adapterId.includes('_') ? adapterId.replaceAll('_', ':') : '');
  const esp = (S.esp_adapters || []).find((b) => b.address === address);
  return givenAdapterName({ address }) || (esp && esp.label) || address || adapterId;
}

/** Name for people instead of "hci1"; two adapters with the same name keep the id in brackets. */
function adapterName(adapterId) {
  const name = (a) => givenAdapterName(a) || autoAdapterName(a);
  const adapters = S.adapters || [];
  const adapter = adapters.find((a) => a.id === adapterId);
  if (!adapter) return awayAdapterName(adapterId || '');
  const twins = adapters.filter((a) => name(a) === name(adapter)).length > 1;
  return twins ? `${name(adapter)} (${adapterId})` : name(adapter);
}

// Events and API errors carry the adapter id.
const withAdapterName = (params) => (params.adapter ? { ...params, adapter: adapterName(params.adapter) } : params);

// The name in the phone's Bluetooth list.
const visibleName = (adapterId) => ((S.adapters || []).find((a) => a.id === adapterId) || {}).alias || adapterName(adapterId);

const adapterZones = (adapterId) => (S.zones || []).filter((z) => z.adapter_id === adapterId && z.enabled);
const adapterZone = (adapterId) => adapterZones(adapterId)[0];
// With "One audio device per adapter" off, an adapter takes several zones (they share its bandwidth).
const adapterBlocked = (adapterId) => (S.settings || {}).single_device_per_adapter !== false && adapterZone(adapterId);

// [label, class]: the class colours the badge and the card's status stripe (ok / warn / bad / '' = neutral).
function zoneState(z) {
  if (!z.enabled) return [t('state.disabled'), ''];
  if (z.state === 'READY') return [t('state.ready'), 'ok'];
  if (z.state === 'UNAVAILABLE' && z.state_reason === 'speaker_off_or_out_of_range') {
    const away = !(S.adapters || []).some((a) => a.id === z.adapter_id);
    return away ? [t('state.adapter_away'), 'warn'] : [t('state.speaker_off'), ''];
  }
  if (z.manual_disconnect) return [releasedLabel(z), ''];
  if (z.state === 'ERROR' || z.state === 'BACKOFF') return [t('state.error_retrying'), 'bad'];
  const busy = {
    CONNECTING: 'state.connecting', CONNECTED_BT: 'state.connected_bt', WAITING_FOR_A2DP_SINK: 'state.waiting_sink',
    ROUTING_AUDIO: 'state.routing', PAIRING: 'state.pairing',
  }[z.state];
  return [busy ? t(busy) : z.state, 'warn'];
}

function releasedLabel(z) {
  if (!z.released_until) return t('state.released');
  const time = new Date(z.released_until * 1000).toLocaleTimeString(LANG, { hour: '2-digit', minute: '2-digit' });
  return t('state.released_until', { time });
}

const maConnected = () => !!((S.services || {}).music_assistant || {}).connected;

function playback(z) {
  if (z.streaming) return t('playback.playing');
  if (z.playback_state === 'paused') return t('playback.paused');
  return t('playback.idle');
}

function volumeLabel(z) {
  const m = z.effective_volume_mode;
  if (m === 'absolute') return t('volume.absolute');
  if (m === 'software') return t('volume.software');
  return t('volume.pending');
}

function nowPlaying(z) {
  const m = z.now_playing;
  if (!m || !m.title) return '';
  return `<div class="sub now">♪ ${esc(m.title)}${m.artist ? ' – ' + esc(m.artist) : ''}</div>`;
}

const zoneLatency = (z) => z.latency_ms ?? z.snapcast_latency ?? 0;

function latencyRow(z) {
  // Only for speakers in an MA group (or already tuned): one speaker alone has nothing to line up with.
  if (!z.grouped && z.latency_ms == null) return '';
  return `<div class="row"><span class="sub">${esc(t('card.latency', { ms: zoneLatency(z) }))}</span>
    <button class="secondary" data-action="latency-down" title="${esc(t('card.latency_down'))}">−10</button>
    <button class="secondary" data-action="latency-up" title="${esc(t('card.latency_up'))}">+10</button></div>`;
}

async function stepLatency(card, delta) {
  const z = S.zones.find((x) => x.id === card.dataset.zone);
  await api(`/api/v1/zones/${z.id}/latency/${Math.max(0, zoneLatency(z) + delta)}`, { method: 'POST' });
}

// ------------------------------------------------------------------ rendering

function render() {
  $('version').textContent = /^\d/.test(S.version || '') ? 'v' + S.version : S.version || '';
  renderServices();
  if (!dragging) renderSpeakers();
  if (!choosing) renderPhones();
  if ($('phoneModal').classList.contains('show')) renderPhoneModal();
  if ($('addModal').classList.contains('show')) renderAddModal();
  if ($('settingsModal').classList.contains('show')) renderEsp();
  drawReport();
  if ($('eventsModal').classList.contains('show')) renderEvents();
}

const BREAKS = {
  wifi: 'banner.breaks_wifi', bluetooth: 'banner.breaks_bluetooth', wires: 'banner.breaks_wires',
  busy: 'banner.breaks_busy', computer: 'banner.breaks_computer', radio: 'banner.breaks_radio',
};

function renderServices() {
  const services = S.services || {};
  const ma = services.music_assistant || {};
  const snap = services.snapcast_control || {};
  $('svcMa').className = 'svc ' + (ma.connected ? 'ok' : 'bad');
  $('svcMa').title = ma.connected ? t('svc.ma_connected', { version: ma.server_version || '' })
    : t('svc.ma_error', { error: ma.error || t('svc.not_connected') });
  $('svcSnap').className = 'svc ' + (snap.connected ? 'ok' : 'bad');
  $('svcSnap').title = snap.connected ? t('svc.snap_connected') : t('svc.snap_error', { error: snap.error || t('svc.not_connected') });
  const banners = [];
  if (ma.connected === false && !(S.settings || {}).music_assistant_token_set) {
    banners.push(t('banner.ma_no_token'));
  } else if (ma.connected === false && ma.error) {
    banners.push(t('banner.ma_error', { error: ma.error }));
  }
  for (const s of S.shared_adapters || []) {
    banners.push(t('banner.adapter_shared', { adapter: adapterName(s.adapter), count: s.devices.length, devices: s.devices.map((d) => d.name).join(', ') }));
  }
  const shared = (S.shared_adapters || []).map((s) => s.adapter);
  for (const b of S.sound_breaks || []) {
    if (b.cause === 'busy' && shared.includes(b.adapter)) continue;  // said above
    banners.push(t(BREAKS[b.cause], { adapter: adapterName(b.adapter) }));
  }
  $('banners').innerHTML = banners.map((b) => `<div class="banner">⚠ ${esc(b)}</div>`).join('');
}

// Signal in the unit chosen in ⚙ (percent, dB or a word). A reading of the live connection wins over a scan.
function signalInfo(d) {
  if (d.link_rssi != null) {
    // Read RSSI is the distance from the golden range in dB; some controllers give absolute dBm (link_quality.py).
    return { rssi: d.link_rssi, pct: d.link_percent, quality: d.link_quality, unit: d.link_rssi <= -30 ? 'dBm' : 'dB' };
  }
  if (d.rssi != null) return { rssi: d.rssi, pct: d.signal_percent, quality: d.signal_quality, unit: 'dBm' };
  return null;
}

function signalText(s) {
  const mode = (S.settings || {}).signal_unit || 'percent';
  if (mode === 'label' && s.quality) return t('signal.' + s.quality);
  if (mode === 'percent' && s.pct != null) return `${s.pct}%`;
  return `${s.rssi} ${s.unit}`;
}

function signalBadge(d) {
  const s = signalInfo(d);
  if (!s) return '';
  const weak = s.pct != null && s.pct < 40;
  const title = `${t('badge.signal')}: ${s.rssi} ${s.unit}${weak ? ' – ' + t('badge.signal_weak') : ''}`;
  return `<span class="badge sig${weak ? ' warn' : ''}" title="${esc(title)}">📶 ${esc(signalText(s))}</span>`;
}

// A2DP codec ids from BlueZ MediaTransport1.Codec; 255 = vendor codec (aptX, LDAC…).
const CODECS = { 0: 'SBC', 1: 'MP3', 2: 'AAC', 4: 'ATRAC' };

function transportBadge(d) {
  // idle while nothing plays = the sink is suspended; with keep awake on it stays active.
  if (!d.connected || !['active', 'idle', 'pending'].includes(d.transport_state)) return '';
  const codec = d.codec == null ? '' : `${CODECS[d.codec] || t('codec.vendor')} · `;
  return `<span class="badge" title="${esc(t('badge.transport'))}">${esc(codec + t('transport.' + d.transport_state))}</span>`;
}

function deviceBadges(d) {
  if (!d) return '';
  const out = [];
  out.push(d.connected ? `<span class="badge ok">${esc(t('badge.connected'))}</span>` : `<span class="badge">${esc(t('badge.paired'))}</span>`);
  for (const p of d.audio_profiles || []) out.push(`<span class="badge">${esc(p.replace(' Sink', ''))}</span>`);
  out.push(transportBadge(d));
  if (d.battery != null) out.push(`<span class="badge">🔋 ${esc(d.battery)}%</span>`);
  out.push(signalBadge(d));
  return out.join('');
}

function adapterShared(adapterId) {
  return (S.shared_adapters || []).some((s) => s.adapter === adapterId);
}

function speakerCard(item) {
  const { device: d, zone: z } = item;
  const adapterId = z ? z.adapter_id : d.adapter_id;
  const mac = z ? z.device_mac : d.mac;
  const alias = d && z && z.name ? `<span>${esc(d.alias || d.name)}</span> · ` : '';
  const number = z && z.number ? `<span class="badge" title="${esc(t('zone.number_hint'))}">${esc(t('badge.zone', { number: z.number }))}</span>` : '';
  const sub = `${alias}<span title="${esc(adapterId)}">${esc(adapterName(adapterId))}</span>`;
  const menu = [];
  if (z) menu.push(`<button data-action="zone-settings">${esc(t('menu.settings'))}</button>`);
  if (z && z.enabled && !z.manual_disconnect) {
    menu.push(`<button data-action="release-hour">${esc(t('menu.release_hour'))}</button>`);
    menu.push(`<button data-action="release">${esc(t('menu.release'))}</button>`);
  }
  if (d && !d.connected && !(z && z.manual_disconnect)) menu.push(`<button data-action="connect">${esc(t('menu.connect'))}</button>`);
  if (d && d.connected && !z) menu.push(`<button data-action="disconnect">${esc(t('menu.disconnect'))}</button>`);
  if (z) menu.push(`<button data-action="repair">${esc(t('menu.repair'))}</button>`);
  menu.push(`<button class="danger" data-action="forget">${esc(t('menu.forget'))}</button>`);

  let player;
  let stateClass = d && d.connected ? 'ok' : '';
  if (z) {
    const [label, cls] = zoneState(z);
    stateClass = cls;
    const vol = z.volume ?? 50;
    player = `<div class="player">
      <div class="row"><span class="badge ${cls}" title="${esc(z.state)} ${esc(z.state_reason || '')}">${esc(label)}</span>
        <span>${esc(z.phone ? t('playback.playing') : playback(z))}</span>${z.ma_was_playing ? `<span class="sub">${esc(t('card.resume_pending'))}</span>` : ''}</div>
      ${z.manual_disconnect ? `<div class="sub">${esc(t('card.released'))}</div>
        <div class="row"><button data-action="take-back">${esc(t('card.take_back'))}</button></div>` : ''}
      ${z.phone ? `<div class="sub now">${esc(t('card.from_phone', { name: z.phone }))}</div>` : ''}${nowPlaying(z)}
      <div class="sub">${th('card.in_ma', { name: `<b>${esc(z.player_name)}</b>` })}</div>
      ${maConnected() && !z.music_assistant_available ? `<div class="note">${th('card.ma_missing', { id: `<code>${esc(z.expected_ma_player_id)}</code>`, name: `<b>${esc(z.player_name)}</b>` })}</div>` : ''}
      <div class="vol"><input type="range" min="0" max="100" value="${esc(vol)}" data-action="volume" aria-label="${esc(t('card.volume'))}">
        <span>${esc(vol)}%</span></div>
      <div class="sub">${esc(volumeLabel(z))}</div>
      ${latencyRow(z)}
      <div class="row"><button data-action="play" title="${esc(t('card.play'))}">▶</button><button data-action="pause" title="${esc(t('card.pause'))}">⏸</button>
        <button class="secondary" data-action="previous" title="${esc(t('card.previous'))}">⏮</button><button class="secondary" data-action="next" title="${esc(t('card.next'))}">⏭</button></div>
    </div>`;
  } else {
    const busy = adapterBlocked(adapterId);
    player = busy
      ? `<div class="player"><div class="note">${esc(t('card.adapter_busy', { adapter: adapterName(adapterId), name: busy.player_name }))}</div></div>`
      : `<div class="player"><button data-action="enable">${esc(t('card.enable'))}</button></div>`;
  }

  const classes = ['card', `st-${stateClass || 'none'}`, z && !z.enabled ? 'off' : ''].join(' ');
  return `<div class="${classes}" data-key="${esc(item.key)}" data-zone="${esc(z ? z.id : '')}"
      data-mac="${esc(mac)}" data-adapter="${esc(adapterId)}">
    <div class="card-head">
      <div><div class="card-title">${esc(title(item))}</div><div class="sub">${sub}</div></div>
      <div class="menu-wrap"><button class="icon-btn" data-action="menu" title="${esc(t('menu.more'))}">⋮</button>
        ${openMenu === item.key ? `<div class="menu">${menu.join('')}</div>` : ''}</div>
    </div>
    <div class="badges">${number}${deviceBadges(d)}</div>
    ${d && d.connected && adapterShared(adapterId) ? `<div class="note">${esc(t('card.adapter_shared'))}</div>` : ''}
    ${player}
    ${d && d.connected ? `<div class="row"><button class="secondary" data-action="test-sound" title="${esc(t('card.test_sound_hint'))}">🔔 ${esc(t('card.test_sound'))}</button></div>` : ''}
  </div>`;
}

function renderSpeakers() {
  const cards = speakers().map(speakerCard);
  cards.push(`<button class="add-tile" data-action="open-add"><b>＋</b>${esc(t('card.add'))}</button>`);
  $('speakers').innerHTML = cards.join('');
}

// ------------------------------------------------------------------ phones

const zoneName = (zoneId) => ((S.zones || []).find((z) => z.id === zoneId) || {}).player_name || '';

function phoneCard(p) {
  const k = 'phone|' + key(p.adapter_id, p.mac);
  const playing = p.playing_on.map(zoneName).filter(Boolean).join(', ');
  const zones = (S.zones || []).map((z) => `<option value="${esc(z.id)}" ${z.id === p.zone_id ? 'selected' : ''}>${esc(z.player_name)}</option>`).join('');
  // The adapter's own speaker is on too: both streams go through one radio.
  const shared = p.connected && (S.zones || []).some((z) => z.adapter_id === p.adapter_id && z.state === 'READY');
  const menu = [
    `<button data-action="${p.connected ? 'disconnect' : 'connect'}">${esc(t(p.connected ? 'menu.disconnect' : 'menu.connect'))}</button>`,
    `<button class="danger" data-action="forget-phone">${esc(t('phone.forget'))}</button>`,
  ];
  return `<div class="card phone st-${p.connected ? 'ok' : 'none'}" data-key="${esc(k)}" data-mac="${esc(p.mac)}" data-adapter="${esc(p.adapter_id)}">
    <div class="card-head">
      <div><div class="card-title">📱 ${esc(p.name)}</div><div class="sub"><span title="${esc(p.adapter_id)}">${esc(visibleName(p.adapter_id))}</span></div></div>
      <div class="menu-wrap"><button class="icon-btn" data-action="menu" title="${esc(t('menu.more'))}">⋮</button>
        ${openMenu === k ? `<div class="menu">${menu.join('')}</div>` : ''}</div>
    </div>
    <div class="badges"><span class="badge ${p.connected ? 'ok' : ''}">${esc(t(p.connected ? 'badge.connected' : 'badge.paired'))}</span></div>
    ${playing ? `<div class="sub now">${esc(t('phone.playing_on', { name: playing }))}</div>` : ''}
    ${shared ? `<div class="note">${esc(t('phone.shared'))}</div>` : ''}
    <label>${esc(t('phone.speaker'))}
      <select data-phone-zone><option value="">${esc(t('phone.speaker_auto'))}</option>${zones}</select></label>
    <div class="hint">${esc(t('phone.speaker_hint'))}</div>
  </div>`;
}

function renderPhones() {
  const cards = (S.phones || []).map(phoneCard);
  cards.push(`<button class="add-tile" data-action="open-phone"><b>＋</b>${esc(t('phone.add'))}</button>`);
  $('phones').innerHTML = cards.join('');
}

function renderPhoneModal() {
  const p = S.phone_pairing || {};
  const adapters = S.adapters || [];
  if (p.running) phoneAdapter = p.adapter_id;
  if (!adapters.some((a) => a.id === phoneAdapter)) phoneAdapter = p.adapter_id;
  const select = $('phoneAdapter');
  const options = adapters.map((a) => {
    const zone = adapterZone(a.id);
    const extra = !a.powered ? ' – ' + t('add.adapter_off') : zone ? ' – ' + t('add.adapter_used_by', { name: zone.player_name }) : '';
    return `<option value="${esc(a.id)}">${esc(adapterName(a.id))}${esc(extra)}</option>`;
  }).join('');
  if (select.dataset.html !== options) { select.innerHTML = options; select.dataset.html = options; }
  select.value = phoneAdapter || '';
  select.disabled = !!p.running;
  const seconds = (S.settings || {}).phone_pairing_seconds || 60;
  $('phoneBtn').textContent = p.running ? t('add.stop') : t('phone.start', { seconds });
  $('phoneBtn').disabled = !phoneAdapter;
  $('phoneState').innerHTML = p.running
    ? `<p>${th('phone.visible', { name: `<b>${esc(p.visible_as)}</b>`, seconds: esc(p.remaining_seconds) })}</p>` : '';
  if ((S.phones || []).length > phoneCount) {
    closeModals();
    toast(t('phone.paired', { name: p.last_paired || '' }));
  }
}

async function togglePhonePairing() {
  const running = (S.phone_pairing || {}).running;
  await api('/api/v1/phones/pairing' + (running ? '' : `?adapter_id=${encodeURIComponent(phoneAdapter)}`), { method: running ? 'DELETE' : 'POST' });
}

async function savePhoneZone(select) {
  const { mac, adapter } = select.closest('.card').dataset;
  try {
    await api(`/api/v1/phones/${encodeURIComponent(mac)}?adapter_id=${adapter}`, json('PUT', { zone_id: select.value || null }));
    toast(t('phone.saved'));
  } catch (e) {
    toast(e.message, true);
  }
  choosing = false;
}

async function forgetPhone(card) {
  const { mac, adapter } = card.dataset;
  const phone = S.phones.find((p) => p.mac === mac && p.adapter_id === adapter);
  if (!confirm(t('forget.confirm', { name: phone.name, adapter: adapterName(adapter) }))) return;
  const q = `/api/v1/devices/${encodeURIComponent(mac)}/forget`;
  await api(`${q}/arm?adapter_id=${adapter}`, { method: 'POST' });
  await api(`${q}/confirm?adapter_id=${adapter}`, { method: 'POST' });
  toast(t('phone.forgotten'));
}

/** ⚙ "A phone plays on": 'last', 'all' or 'zone:<id>' in one list. */
function fillPhoneSettings(s) {
  const zones = (S.zones || []).map((z) => `<option value="zone:${esc(z.id)}">${esc(t('settings.phone_target_zone', { name: z.player_name }))}</option>`);
  $('sPhoneTarget').innerHTML = `<option value="last">${esc(t('settings.phone_target_last'))}</option>
    <option value="all">${esc(t('settings.phone_target_all'))}</option>${zones.join('')}`;
  $('sPhoneTarget').value = s.phone_target === 'zone' ? 'zone:' + s.phone_zone_id : s.phone_target || 'last';
  if (!$('sPhoneTarget').value) $('sPhoneTarget').value = 'last';  // the chosen zone was deleted
  const adapters = (S.adapters || []).map((a) => `<option value="${esc(a.address || '')}">${esc(adapterName(a.id))}</option>`);
  $('sPhoneAdapter').innerHTML = `<option value="">${esc(t('settings.phone_adapter_auto'))}</option>${adapters.join('')}`;
  $('sPhoneAdapter').value = s.phone_adapter || '';
  if (!$('sPhoneAdapter').value) $('sPhoneAdapter').value = '';
  $('sPhoneSeconds').value = s.phone_pairing_seconds || 60;
  $('sPhoneBuffer').value = s.phone_buffer_ms || 500;
  $('sPhoneMa').value = s.phone_ma_mode || 'mute';
  $('sPhoneReturn').value = s.phone_return_seconds ?? 2;
  $('sPhoneFade').value = s.phone_fade_seconds ?? 1;
  $('sPhoneIdle').value = s.phone_idle_minutes ?? 5;  // 0 = never
}

function phoneSettings() {
  const [target, zoneId] = $('sPhoneTarget').value.split(':');
  return {
    phone_target: target, phone_zone_id: zoneId || '', phone_adapter: $('sPhoneAdapter').value,
    phone_pairing_seconds: numOrNull($('sPhoneSeconds').value), phone_buffer_ms: numOrNull($('sPhoneBuffer').value),
    phone_idle_minutes: numOrNull($('sPhoneIdle').value), phone_ma_mode: $('sPhoneMa').value,
    phone_return_seconds: numOrNull($('sPhoneReturn').value), phone_fade_seconds: numOrNull($('sPhoneFade').value),
  };
}

function renderAddModal() {
  const select = $('addAdapter');
  const adapters = S.adapters || [];
  if (!addAdapter || !adapters.some((a) => a.id === addAdapter)) {
    addAdapter = (adapters.find((a) => a.powered && !adapterZone(a.id)) || adapters[0] || {}).id || null;
  }
  const options = adapters.map((a) => {
    const zone = adapterZone(a.id);
    const extra = !a.powered ? ' – ' + t('add.adapter_off') : zone ? ' – ' + t('add.adapter_used_by', { name: zone.player_name }) : '';
    return `<option value="${esc(a.id)}" ${a.id === addAdapter ? 'selected' : ''}>${esc(adapterName(a.id))}${esc(extra)}</option>`;
  }).join('');
  if (select.dataset.html !== options) { select.innerHTML = options; select.dataset.html = options; }
  $('addAdapterNote').textContent = adapterBlocked(addAdapter) ? t('add.adapter_busy_note') : '';

  const disc = S.discovery || {};
  const scanning = disc.running && disc.adapter_id === addAdapter;
  $('scanBtn').textContent = scanning ? t('add.stop') : t('add.scan', { seconds: (S.settings || {}).scan_seconds || 30 });
  $('scanBtn').dataset.action = scanning ? 'stop-scan' : 'scan';
  $('scanBtn').disabled = !addAdapter || (disc.running && !scanning);
  $('scanState').textContent = scanning ? t('add.scanning', { seconds: disc.remaining_seconds })
    : disc.running ? t('add.scan_running_on', { adapter: adapterName(disc.adapter_id) }) : disc.error ? t('add.scan_error', { error: disc.error }) : '';

  const fresh = (S.new_audio_devices || []).filter((d) => d.adapter_id === addAdapter);
  $('newDevices').innerHTML = fresh.map((d) => `<div class="device" data-mac="${esc(d.mac)}" data-adapter="${esc(d.adapter_id)}">
      <div><b>${esc(d.alias || d.name)}</b><div class="sub"><span class="mono">${esc(d.mac)}</span>${signalInfo(d) ? ' · 📶 ' + esc(signalText(signalInfo(d))) : ''}
        · ${esc((d.audio_profiles || []).join(', '))}</div></div>
      <button data-action="pair" ${pairing ? 'disabled' : ''}>${esc(pairing === d.mac ? t('add.pairing') : t('add.pair'))}</button>
    </div>`).join('') || `<div class="empty">${esc(scanning ? t('add.empty_scanning') : t('add.empty_idle'))}</div>`;
}

// Events from the backend carry an English message and (since 4.1) a code; translate the code when we know it.
function eventText(e) {
  const k = 'events.' + e.code;
  return e.code && hasKey(k) ? t(k, withAdapterName(e.data || {})) : e.message;
}

function renderEvents() {
  const onlyWarn = $('evFilter').value === 'warn';
  const events = (S.events || []).filter((e) => !onlyWarn || e.level === 'warning' || e.level === 'error').slice().reverse();
  $('events').innerHTML = events.map((e) => {
    const time = new Date(e.ts).toLocaleTimeString(LANG);
    const data = e.data && Object.keys(e.data).length ? `<div class="data">${esc(JSON.stringify(e.data))}</div>` : '';
    return `<div class="ev ${esc(e.level)}"><span class="muted mono">${esc(time)}</span><span class="lvl mono">${esc(e.type)}</span>
      <span>${esc(eventText(e))}</span>${data}</div>`;
  }).join('') || `<div class="empty">${esc(t('log.none'))}</div>`;
}

// ------------------------------------------------------------------ forms

// The zone's speaker and the paired speakers without a zone.
function fillSpeakerSelect(z) {
  const current = key(z.adapter_id, z.device_mac);
  const free = speakers().filter((item) => !item.zone || item.key === current);
  $('zSpeaker').innerHTML = free.map((item) => {
    const d = item.device;
    const [adapterId, mac] = item.key.split('|');
    return `<option value="${esc(item.key)}">${esc(d ? d.alias || d.name : mac)} · ${esc(mac)} · ${esc(adapterName(adapterId))}</option>`;
  }).join('');
  $('zSpeaker').value = current;
}

function openZoneSettings(zoneId) {
  const z = (S.zones || []).find((x) => x.id === zoneId);
  if (!z) return;
  const s = S.settings || {};
  $('zId').value = z.id;
  $('zoneTitle').textContent = t('zone.title_named', { name: z.player_name || z.name });
  $('zNumber').value = z.number || '';
  fillSpeakerSelect(z);
  $('zName').value = z.name || '';
  $('zMaName').value = z.ma_name || '';
  updateMaNamePlaceholder();
  $('zEnabled').checked = z.enabled;
  $('zVolume').value = z.volume_mode || 'auto';
  $('zPolicy').value = z.snapclient_policy === 'when_speaker_available' ? 'when_speaker_available' : 'always';
  $('zIdle').value = ['sleep', 'sleep_after'].includes(z.idle_mode) ? z.idle_mode : 'keep_awake';
  $('zIdleMinutes').value = z.idle_minutes ?? 20;
  updateIdleMinutes();
  $('zHost').value = z.snapserver_host || '';
  $('zHost').placeholder = s.snapserver_host || '';
  $('zPort').value = z.snapserver_port || '';
  $('zPort').placeholder = s.snapserver_port || 1704;
  $('zMaId').value = z.music_assistant_player_id || '';
  $('zLatency').value = z.latency_ms ?? '';
  $('zTest').textContent = '';
  show('zoneModal');
}

function updateIdleMinutes() {
  $('zIdleAfter').hidden = $('zIdle').value !== 'sleep_after';
}

function updateMaNamePlaceholder() {
  const name = $('zName').value.trim();
  const suffix = ((S.settings || {}).player_name_suffix || '').trim();
  const auto = name ? `${name} ${suffix}`.trim() : 'BT Audio';
  $('zMaName').placeholder = t('zone.ma_name_auto', { name: auto });
  $('zMaHint').textContent = t('zone.ma_name_hint', { suffix });
}

async function saveZone() {
  const z = S.zones.find((x) => x.id === $('zId').value);
  const [adapterId, mac] = $('zSpeaker').value.split('|');
  const body = {
    number: numOrNull($('zNumber').value), name: $('zName').value, ma_name: $('zMaName').value, enabled: $('zEnabled').checked,
    adapter_id: adapterId, device_mac: mac,
    snapserver_host: $('zHost').value.trim() || null, snapserver_port: numOrNull($('zPort').value),
    music_assistant_player_id: $('zMaId').value.trim() || null,
    audio_backend: z.audio_backend, audio_device: z.audio_device, snapclient_policy: $('zPolicy').value,
    loss_mode: z.loss_mode, pause_group: z.pause_group, volume_mode: $('zVolume').value,
    idle_mode: $('zIdle').value, idle_minutes: numOrNull($('zIdleMinutes').value) ?? 20, latency_ms: numOrNull($('zLatency').value),
  };
  await api('/api/v1/zones/' + z.id, json('PUT', body));
  closeModals();
  toast(t('zone.saved'));
}

async function deleteZone() {
  const z = S.zones.find((x) => x.id === $('zId').value);
  if (!confirm(t('zone.delete_confirm', { name: z.player_name }))) return;
  await api('/api/v1/zones/' + z.id, { method: 'DELETE' });
  closeModals();
  toast(t('zone.deleted'));
}

function haEntitiesState() {
  const ha = (S.services || {}).ha_mqtt || {};
  if ((S.settings || {}).ha_entities === false) return '';
  if (ha.state === 'connected') return `<span class="good">${esc(t('settings.ha_connected'))}</span>`;
  if (ha.state === 'no_broker') return esc(t('settings.ha_no_broker'));
  if (ha.state === 'error') return `<span class="bad">✕ ${esc(t('settings.ha_error', { error: ha.error }))}</span>`;
  return '';
}

let category = null;          // the open category of ⚙ (null = the list)

const categories = () => [...document.querySelectorAll('#settingsModal .set')];
const categoryName = (el) => el.querySelector('.set-name').textContent;
const servicesOk = () => maConnected() && !!((S.services || {}).snapcast_control || {}).connected;

function connectionSummary() {
  const ma = (S.services || {}).music_assistant || {};
  if (servicesOk()) return `<span class="good">${esc(t('settings.ma_connected', { version: ma.server_version || '' }))}</span>`;
  const key = maConnected() ? 'svc.snap_error' : 'svc.ma_error';
  return `<span class="bad">✕ ${esc(t(key, { error: t('svc.not_connected') }))}</span>`;
}

function summaries() {
  const target = $('sPhoneTarget').selectedOptions[0];
  return {
    general: esc(LANGUAGES[LANG]),
    phones: esc(target ? `${t('settings.phone_target')}: ${target.textContent}` : ''),
    adapters: esc((S.adapters || []).map((a) => adapterName(a.id)).join(', ') || t('settings.no_adapters')),
    ha: (S.settings || {}).ha_entities === false ? esc(t('settings.ha_off')) : haEntitiesState(),
    connection: connectionSummary(),
    // An open API must not hide in a closed category.
    advanced: $('sAllowLan').checked ? `<span class="note">⚠ ${esc(t('settings.lan_on'))}</span>` : esc(t('settings.advanced_sum')),
    help: esc(t('settings.backup_sum')),
  };
}

function drawSettings() {
  const opened = categories().find((el) => el.dataset.section === category);
  const sums = summaries();
  $('sBack').hidden = !opened;
  $('sTitle').textContent = opened ? categoryName(opened) : t('settings.title');
  for (const el of categories()) {
    el.hidden = !!opened && el !== opened;
    el.querySelector('.set-head').hidden = el === opened;
    el.querySelector('.set-body').hidden = el !== opened;
    el.querySelector('.set-sum').innerHTML = sums[el.dataset.section];
  }
}

function goToCategory(name) {
  category = name;
  drawSettings();
  $('settingsModal').scrollTop = 0;
}

// The browser shows its message only at a visible field, so its category has to open first.
function showBadNumber() {
  const bad = [...$('settingsModal').querySelectorAll('input[type=number]')]
    .find((el) => el.validity.badInput || el.validity.rangeUnderflow || el.validity.rangeOverflow);
  if (!bad) return false;
  goToCategory(bad.closest('.set').dataset.section);
  bad.reportValidity();
  return true;
}

function openSettings() {
  category = null;
  fillSettings();
  show('settingsModal');
  $('settingsModal').scrollTop = 0;
  loadOptionTexts().catch(() => {});  // without them the names are English
}

function fillSettings() {
  const s = S.settings || {};
  renderLanguageSelect();
  $('sHost').value = s.snapserver_host || '';
  $('sPort').value = s.snapserver_port || '';
  $('sCtrl').value = s.snapserver_control_port || '';
  $('sMaUrl').value = s.music_assistant_url || '';
  $('sSuffix').value = s.player_name_suffix ?? '';
  $('sMaToken').value = '';
  $('sMaToken').placeholder = s.music_assistant_token_set ? t('settings.token_set') : t('settings.token_missing');
  $('sReconnect').value = s.reconnect_interval || '';
  $('sScan').value = s.scan_seconds || '';
  $('sResume').checked = !!s.resume_after_ma_restart;
  $('sSignal').value = s.signal_unit || 'percent';
  $('sSingle').checked = s.single_device_per_adapter !== false;
  $('sAllowLan').checked = !!s.allow_lan_api;
  $('sHaEntities').checked = s.ha_entities !== false;
  fillPhoneSettings(s);
  $('sHaState').innerHTML = haEntitiesState();
  // GitHub issue forms fill a field from the query parameter with its id (bug_report.yml: version).
  $('sReport').href = `https://github.com/jtk-works/ha-bt-audio/issues/new?template=bug_report.yml&version=${encodeURIComponent(S.version || '')}`;
  const ma = (S.services || {}).music_assistant || {};
  $('sMaState').innerHTML = ma.connected ? `<span class="good">${esc(t('settings.ma_connected', { version: ma.server_version || '' }))}</span>`
    : `<span class="bad">✕ ${esc(ma.error || t('svc.not_connected'))}</span>`;
  $('sTest').textContent = '';
  const own = new Set((S.esp_adapters || []).map((b) => b.address));  // they are in the list below, also while they are away
  const others = (S.adapters || []).filter((a) => !own.has(String(a.address || '').toUpperCase()));
  $('sAdapters').innerHTML = others.map((a) => adapterBox({
    id: a.address || a.id, name: adapterName(a.id), use: adapterUse(a.id),
    state: a.powered ? esc(t('settings.adapter_on')) : `<span class="badge warn">${esc(t('settings.adapter_off'))}</span>`,
    body: `${nameField(a.address, givenAdapterName(a) || '', autoAdapterName(a))}
      <div class="sub"><span class="mono">${esc(a.id)} · ${esc(a.address || '')}</span>${a.hardware ? ' · ' + esc(a.hardware) : ''}</div>
      ${a.alias ? `<div class="sub">${esc(t('settings.adapter_visible', { name: a.alias }))}</div>` : ''}`,
  })).join('') || (own.size ? '' : `<div class="empty">${esc(t('settings.no_adapters'))}</div>`);
  typedNames = {};
  espFound = null;
  openEspWifi(null);
  drawSettings();
}

// An adapter in the settings: one line that opens, because there may be ten of them.
const openBoxes = new Set();
let typedNames = {};  // address of an ESP32 -> the name that is typed and not saved yet: its row is drawn again and again

const adapterBox = ({ id, name, use, state, body, data = '' }) => `<details class="adapter-box" data-box="${esc(id)}" ${data} ${openBoxes.has(id) ? 'open' : ''}>
  <summary><span class="grow"><b>${esc(name)}</b><span class="sub"> · ${esc(use)}</span></span><span class="state">${state}</span></summary>
  <div class="adapter-body">${body}</div></details>`;

const nameField = (address, value, automatic) => `<label>${esc(t('settings.adapter_name'))}<input data-adapter-address="${esc(address || '')}"
  maxlength="40" value="${esc(value)}" placeholder="${esc(automatic)}"></label>`;

function adapterUse(adapterId) {
  const names = [...adapterZones(adapterId).map((z) => z.player_name), ...(S.phones || []).filter((p) => p.adapter_id === adapterId).map((p) => p.name)];
  return names.length ? names.join(', ') : t('settings.adapter_free');
}

// ESP32 boards. Only this part of the settings follows the live state: the fields above must not lose what is typed.
const ESP_STATE = {
  connected: ['ok', 'settings.esp_connected'], connecting: ['', 'settings.esp_connecting'],
  offline: ['warn', 'settings.esp_offline'], error: ['bad', 'settings.esp_error'],
  changing_wifi: ['', 'settings.esp_changing_wifi'],
  updating: ['', 'settings.esp_updating'], restarting: ['', 'settings.esp_restarting'],
};
let espFound = null;  // result of the last search, null = not searched yet
let espWifiFor = null;  // address of the board whose Wi-Fi form is open

function espFacts(board) {
  const facts = [
    board.wifi_dbm ? t('settings.esp_wifi', { dbm: board.wifi_dbm }) : '',
    board.dropped ? t('settings.esp_dropped', { count: board.dropped }) : '',
    board.late ? t('settings.esp_late', { count: board.late }) : '',
    board.shortcut ? t('settings.esp_shortcut') : '',
  ].filter(Boolean).join(' · ');
  return `<div class="sub mono">${esc(board.host)} · ${esc(board.address)}${board.adapter_id ? ' · ' + esc(board.adapter_id) : ''}${board.version ? ' · ' + esc(board.version) : ''}</div>
    ${facts ? `<div class="sub">${esc(facts)}</div>` : ''}`;
}

const foundRow = (board, right) => `<div class="adapter" data-host="${esc(board.host)}"><div class="grow">ESP32 ${espFacts(board)}</div>${right}</div>`;

/** An update takes a minute without music: it must be seen at once, and nobody should pull the plug. */
function espBusy(board) {
  if (!['updating', 'restarting'].includes(board.state)) return '';
  const percent = Number(board.progress || 0), writing = board.state === 'updating';
  return `<div class="banner busy"><b>${esc(t(ESP_STATE[board.state][1], { percent }))}</b>
    <progress max="100" ${writing && percent ? `value="${percent}"` : ''}></progress>
    <div class="sub">${esc(t('settings.esp_busy'))}</div></div>`;
}

function espBox(board) {
  const [style, text] = ESP_STATE[board.state] || ESP_STATE.error;
  const given = givenAdapterName(board) || '', adapter = (S.adapters || []).find((a) => a.id === board.adapter_id) || {};
  const busy = ['updating', 'restarting', 'changing_wifi'].includes(board.state);
  // Only what needs attention gets a colour.
  const warns = !!board.radio || !!board.wire_errors || !board.wait_wire;
  const state = [
    board.new_version && !busy ? `<span class="badge info">${esc(t('settings.esp_update'))}</span>` : '',
    ['warn', 'bad'].includes(style) || warns ? `<span class="badge ${style === 'bad' ? 'bad' : 'warn'}">${esc(warns && style === 'ok' ? '⚠' : t(text))}</span>`
      : busy ? `<span class="badge info">${esc(t(text, { percent: board.progress || 0 }))}</span>` : esc(t(text)),
  ].join(' ');
  return adapterBox({
    id: board.address, name: given || board.label, use: board.adapter_id ? adapterUse(board.adapter_id) : t('settings.adapter_free'), state,
    data: `data-esp="${esc(board.address)}"`,
    body: espBusy(board) + nameField(board.address, typedNames[board.address] ?? given, board.label) + espFacts(board)
      + (adapter.alias ? `<div class="sub">${esc(t('settings.adapter_visible', { name: adapter.alias }))}</div>` : '')
      + (busy ? '' : `${espWires(board)}${espUpdate(board)}${espTuning(board)}<div class="hint">${esc(t('settings.esp_tuning_hint'))}</div>
        <div class="row">${board.state === 'connected' && !board.needs_cable ? `<button class="secondary" data-action="esp-wifi">${esc(t('settings.esp_wifi_change'))}</button>` : ''}
          <button class="secondary" data-action="open-report">${esc(t('esp_report.title'))}</button>
          <button class="danger" data-action="esp-remove">${esc(t('settings.esp_remove'))}</button></div>`),
  });
}

let optionTexts = {};  // texts for the settings of a board, from the page of the firmware

const ESP_BUFFERS = [0, 100, 150, 200, 250, 300];  // ms

function espTuning(board) {
  const select = (name, label, options) => `<div><label>${esc(t(label))}<select data-esp-setting="${name}">${options.map(([value, text]) =>
    `<option value="${value}" ${value === board[name] ? 'selected' : ''}>${esc(text)}</option>`).join('')}</select></label></div>`;
  return `<div class="esp-tuning" data-esp="${esc(board.address)}">
    ${select('buffer_ms', 'settings.esp_buffer', ESP_BUFFERS.map((ms) => [ms, `${ms} ms`]))}
    ${select('quality', 'settings.esp_quality', ['high', 'medium', 'low'].map((q) => [q, t(`settings.esp_quality_${q}`)]))}
    ${(board.options || []).map(espOption).join('')}</div>`;
}

const inMyLanguage = (texts) => (texts || {})[LANG] || (texts || {}).en || '';

/** Whatever the board offers is shown: new firmware brings new settings without a new version of BT Audio. */
function espOption(option) {
  const about = optionTexts[option.id] || {};
  const values = option.values.includes(option.value) ? option.values : [...option.values, option.value].sort((a, b) => a - b);
  const text = (value) => inMyLanguage((about.values || {})[value]) || `${value} ${option.unit}`.trim();
  return `<div><label>${esc(inMyLanguage(about.name) || option.name)}<select data-esp-setting="option" data-option="${esc(option.id)}">${values.map((v) =>
    `<option value="${Number(v)}" ${v === option.value ? 'selected' : ''}>${esc(v === option.default ? t('settings.esp_option_default', { value: text(v) }) : text(v))}</option>`).join('')}</select></label>
    <div class="hint">${esc(inMyLanguage(about.hint))}</div></div>`;
}

async function loadOptionTexts() {
  if (!(S.esp_adapters || []).length) return;
  optionTexts = (await api('/api/v1/esp/catalog')).options || {};
  renderEsp();
}

function espUpdate(board) {
  if (!board.new_version) return '';
  if (board.needs_cable) return `<div class="hint">${esc(t('settings.esp_needs_cable'))}</div>`;
  return `<div class="adapter" data-esp="${esc(board.address)}"><div class="grow hint">${esc(t('settings.esp_new_version', { version: board.new_version }))}</div>
    <button data-action="esp-update">${esc(t('settings.esp_update'))}</button></div>`;
}

async function saveEspOption(select) {
  const address = select.closest('[data-esp]').dataset.esp;
  select.disabled = true;  // some take 3 s, until the board has shown that it is still there
  try {
    await api(`/api/v1/esp/${encodeURIComponent(address)}/option`, json('POST', { id: select.dataset.option, value: Number(select.value) }));
    toast(t('settings.saved'));
  } catch (err) {
    toast(err.message, true);
  }
  select.blur();
  renderEsp();
}

async function saveEspSetting(select) {
  if (select.dataset.espSetting === 'option') { await saveEspOption(select); return; }
  const value = select.dataset.espSetting === 'buffer_ms' ? Number(select.value) : select.value;
  select.blur();  // the list follows the live state again
  try {
    await api(`/api/v1/esp/${encodeURIComponent(select.closest('[data-esp]').dataset.esp)}`, json('PATCH', { [select.dataset.espSetting]: value }));
  } catch (err) {
    toast(err.message, true);
  }
}

function renderEsp() {
  const active = document.activeElement;
  if (active && active.matches('input, select') && active.closest('#espList')) return;  // an open list must not close, nor a name lose its letters
  if (document.querySelector('#espList [data-esp-setting]:disabled')) return;  // being saved
  const own = [...(S.esp_adapters || [])].sort((a, b) => a.label.localeCompare(b.label, LANG, { numeric: true }));
  const form = $('espWifi');  // it moves into the row of its board, with what is typed in it
  $('espExpected').after(form);
  $('espList').innerHTML = own.map(espBox).join('');
  const box = espWifiFor && [...$('espList').children].find((el) => el.dataset.esp === espWifiFor);
  if (box) box.querySelector('.adapter-body').append(form);
  $('espExpected').innerHTML = (S.esp_expected || []).map((b) => `<div class="adapter" data-name="${esc(b.name)}"><div class="grow">ESP32
    <div class="sub mono">${esc(b.name)}${b.host ? ' · ' + esc(b.host) : ''}</div><div class="sub">${esc(expectedText(b))}</div></div>
    <button class="danger" data-action="esp-forget">${esc(t('settings.esp_remove'))}</button></div>`).join('');
  const found = (espFound || []).filter((b) => !own.some((o) => o.address === b.address));
  $('espFound').innerHTML = found.map((b) => (b.radio ? foundRow(b, '') + espWires(b) : b.claimed ? foundRow(b, '') + `<div class="hint">${esc(t('settings.esp_claimed'))}</div>`
    : foundRow(b, `<button data-action="esp-add">${esc(t('settings.esp_add'))}</button>`))).join('')
    || (espFound && !espFound.length ? `<div class="empty">${esc(t('settings.esp_none'))}</div>` : '');
  $('espManual').hidden = !espFound || found.some((b) => !b.claimed);
}

function espWires(board) {
  if (board.radio) return `<div class="hint bad">⚠ ${esc(expectedText({ answers: true, radio: board.radio }))}</div>`;
  return board.wire_errors || !board.wait_wire ? `<div class="hint bad">⚠ ${esc(t('settings.esp_wires'))}</div>` : '';
}

function openEspWifi(address) {
  espWifiFor = address;
  $('espSsid').value = $('espPassword').value = '';
  $('espLater').checked = false;
  $('espWifi').hidden = !address;
  renderEsp();
  if (address) listEspNetworks(address);
}

const ESP_OTHER = 'other';  // the option for a name that is not on the list; the others are numbers
let espNetworks = [];

async function listEspNetworks(address) {
  const list = $('espNetwork');
  espNetworks = [];
  list.innerHTML = `<option value="">${esc(t('settings.esp_wifi_searching'))}</option>`;
  list.disabled = true;
  chooseEspNetwork();
  try {
    espNetworks = (await api(`/api/v1/esp/${encodeURIComponent(address)}/networks`)).networks;
  } catch { /* the name can be typed */ }
  if (espWifiFor !== address) return;
  list.disabled = false;
  list.innerHTML = networkOptions(espNetworks);
  chooseEspNetwork();
}

function chooseEspNetwork() {
  const value = $('espNetwork').value;
  $('espSsid').hidden = value !== ESP_OTHER;
  $('espPasswordRow').hidden = !!(espNetworks[value] || {}).open;
}

async function sendEspWifi() {
  const network = espNetworks[$('espNetwork').value];
  const ssid = network ? network.ssid : $('espNetwork').value === ESP_OTHER ? $('espSsid').value : '';
  const password = network && network.open ? '' : $('espPassword').value;
  if (!ssid || (password && password.length < 8)) { toast(t('settings.esp_wifi_invalid'), true); return; }
  await api(`/api/v1/esp/${encodeURIComponent(espWifiFor)}/wifi`, json('POST', { ssid, password, later: $('espLater').checked }));
  openEspWifi(null);
}

async function searchEsp() {
  const button = $('espSearch');
  button.disabled = true;
  button.textContent = t('settings.esp_searching');
  try {
    espFound = (await api('/api/v1/esp/search')).found;
  } finally {
    button.disabled = false;
    button.textContent = t('settings.esp_search');
  }
  renderEsp();
}

async function addEsp(host) {
  if (!host) return;
  await api('/api/v1/esp', json('POST', { host }));
  espFound = null;
  $('espHost').value = '';
  renderEsp();
  toast(t('settings.esp_added'));
}

async function removeEsp(address) {
  if (confirm(t('settings.esp_remove_confirm'))) await api(`/api/v1/esp/${encodeURIComponent(address)}`, { method: 'DELETE' });
}

async function updateEsp(address) {
  if (confirm(t('settings.esp_update_confirm'))) await api(`/api/v1/esp/${encodeURIComponent(address)}/update`, { method: 'POST' });
}

// ------------------------------------------------------------------ an ESP32 on USB

const FLASH_POLL = 1000;  // ms
let F = null;             // GET /esp/usb while the window is open
let boards = {};          // the catalog
let flashVersion = '';
let flashStep = '';       // the last step drawn: a form must not lose what is typed
let flashTimer = null;
let flashBoard = null;    // name of the board that was set up here
let flashFound = null;    // the last answer to "which board is it" that was used
const flashResult = {};   // role -> [text, class] of its last job

const flashSingle = () => document.querySelector('[name=fCount]:checked').value === '1';
const flashRole = (role) => (role === 'wifi' && flashSingle() ? 'single' : role);

async function openFlash() {
  closeModals();
  F = null;
  flashStep = '';
  flashBoard = flashFound = null;
  $('fFound').textContent = t('esp_flash.found_hint');
  delete flashResult.radio;
  delete flashResult.wifi;
  $('fErase').checked = $('fSlow').checked = false;
  $('fBeta').checked = !!(S.settings || {}).esp_beta;
  show('espModal');
  $('espModal').scrollTop = 0;
  drawFlash();
  await Promise.all([loadCatalog(), api('/api/v1/esp/usb', { method: 'POST' }).then((state) => { F = state; })]);
  drawFlash();
  clearTimeout(flashTimer);  // of a window that was closed a moment ago
  flashTimer = setTimeout(pollFlash, FLASH_POLL);
}

async function loadCatalog() {
  const catalog = await api('/api/v1/esp/catalog');
  boards = catalog.boards;
  flashVersion = catalog.version || '';
  $('fOffline').hidden = !catalog.error;
  $('fPage').dataset.page = catalog.page;
  fillBoards();
}

async function pollFlash() {
  if (!$('espModal').classList.contains('show')) {
    await api('/api/v1/esp/usb', { method: 'DELETE' }).catch(() => {});
    return;
  }
  try { F = await api('/api/v1/esp/usb'); } catch { /* the next one */ }
  drawFlash();
  clearTimeout(flashTimer);  // of a window that was closed a moment ago
  flashTimer = setTimeout(pollFlash, FLASH_POLL);
}

function fillBoards() {
  for (const [id, role] of [['fWifi', flashRole('wifi')], ['fRadio', 'radio']]) {
    const tested = (b) => b.tested.includes(role);
    const chosen = $(id).value;
    const found = Object.entries(boards).filter(([, b]) => b.roles.includes(role)).sort((a, b) => tested(b[1]) - tested(a[1]));
    $(id).innerHTML = found.map(([name, b]) => `<option value="${esc(name)}">${esc(b.name)}</option>`).join('');
    if (found.some(([name]) => name === chosen)) $(id).value = chosen;
  }
  drawBoards();
}

function drawBoards() {
  const single = flashSingle(), wifi = boards[$('fWifi').value] || {}, radio = boards[$('fRadio').value] || {};
  for (const id of ['fRadioColumn', 'fRadioStep', 'fWires']) $(id).hidden = single;
  $('fAlone').hidden = !single;
  $('fWifiTitle').textContent = single ? 'Wi-Fi + Bluetooth' : 'Wi-Fi';
  $('fWifiNumber').textContent = single ? '' : '2. ';
  $('fWifiText').textContent = t(single ? 'esp_flash.single_text' : 'esp_flash.wifi_text');
  $('fWifiLooks').textContent = wifi.looks || '';
  $('fRadioLooks').textContent = radio.looks || '';
  $('fBoot').hidden = single || !!radio.boot;
  document.querySelectorAll('.flash-write').forEach((b) => { 
    b.textContent = t(single || b.dataset.role === 'radio' ? 'esp_flash.write' : 'esp_flash.write_both', { version: flashVersion });
  });
  const [a, b] = [$('fWifi').value, $('fRadio').value].map(encodeURIComponent);
  $('fPage').href = `${$('fPage').dataset.page || ''}?${single ? `single=${a}` : `wifi=${a}&radio=${b}`}&lang=${LANG}`;
  if (single && a) $('fAloneDrawing').src = `${base}/api/v1/esp/wiring/${a}.svg`;
  if (!single && a && b) $('fDrawing').src = `${base}/api/v1/esp/wiring/${a}/${b}.svg`;
}

// The one new port is chosen by itself; a port that was there before only by the user.
function drawPorts() {
  const ports = (F || {}).ports || [], list = $('fPort');
  $('fPortNone').hidden = !F || ports.length > 0;
  if (document.activeElement === list) return;
  const fresh = ports.filter((p) => p.new);
  const chosen = ports.some((p) => p.port === list.value && !p.other_radio) ? list.value : fresh.length === 1 ? fresh[0].port : '';
  list.innerHTML = `<option value="">–</option>` + ports.map((p) => {
    const name = `${p.name} (${p.port})`;
    if (p.other_radio) return `<option value="${esc(p.port)}" disabled>${esc(t('esp_flash.port_radio', { name }))}</option>`;
    return `<option value="${esc(p.port)}">${esc(p.new ? name : t('esp_flash.port_old', { name }))}</option>`;
  }).join('');
  list.value = chosen;
}

function flashText(state) {
  if (state.error) {
    const key = { gone: 'errors.esp_usb_gone', port: 'esp_flash.error_silent' }[state.error] || `esp_flash.error_${state.error}`;
    return [t(hasKey(key) ? key : 'esp_flash.error_no_answer', state.params || {}), 'bad'];
  }
  const steps = {
    connecting: 'settings.esp_connecting', erasing: 'esp_flash.erasing', writing: 'settings.esp_updating', starting: 'settings.esp_connecting',
    saving: 'settings.esp_connecting', scanning: 'settings.esp_wifi_searching', choose: 'settings.esp_wifi_choose',
    joining: 'settings.esp_connecting', done: state.role === 'radio' ? 'esp_flash.done' : '',
  };
  return [steps[state.step] ? t(steps[state.step], { percent: state.percent || 0 }) : '', state.step === 'done' ? 'good' : ''];
}

function drawFlash() {
  drawPorts();
  const state = F || {}, choosing = state.step === 'choose';
  const role = state.role === 'radio' ? 'radio' : 'wifi';
  if (state.role && state.step !== 'idle') flashResult[role] = flashText(state);
  for (const [id, name] of [['fRadioState', 'radio'], ['fWifiState', 'wifi']]) {
    const [text, style] = flashResult[name] || ['', ''];
    const bar = state.busy && role === name && ['writing', 'erasing'].includes(state.step);
    $(id).innerHTML = `<span class="${style}">${esc(text)}</span>`
      + (bar ? `<progress max="100" ${state.step === 'writing' ? `value="${Number(state.percent || 0)}"` : ''}></progress>` : '');
  }
  document.querySelectorAll('.flash-write, [data-action^="flash-"]').forEach((b) => { b.disabled = !F || state.busy; });
  if (state.step === 'looking') $('fFound').textContent = t('esp_flash.looking');
  if (state.found && state.found.number !== flashFound && Object.keys(boards).length) useFound(state.found);
  const step = `${state.step} ${JSON.stringify(state.networks || '')}`;
  if (step !== flashStep) {
    flashStep = step;
    $('fNetwork').hidden = !choosing;
    $('fKeep').hidden = !state.wifi_saved;
    if (choosing) {
      $('fSsid').innerHTML = networkOptions(state.networks);
      $('fPassword').value = '';
      chooseFlashNetwork();
    }
  }
  if (state.step === 'done' && state.board) flashBoard = state.board;
  drawArrival();
}

/** A board that was plugged in: chosen when it is certain or fits only one, otherwise the user chooses by its look. */
function useFound(found) {
  flashFound = found.number;
  const ids = found.boards.filter((id) => boards[id]), names = ids.map((id) => boards[id].name);
  if (!ids.length) {
    $('fFound').innerHTML = found.chip ? `<span class="bad">${esc(t('esp_flash.found_chip', { found: found.chip }))}</span>` : esc(t('esp_flash.found_none'));
    return;
  }
  // Only the ESP32 can work alone, and in a pair the ESP32-S3 can only be the one with Wi-Fi.
  const esp32 = boards[ids[0]].chip === 'esp32';
  if ((found.radio || !esp32) && flashSingle()) {
    document.querySelector('[name=fCount][value="2"]').checked = true;
    fillBoards();
  }
  const wifi = flashSingle() || found.radio || !esp32 || (boards[$('fWifi').value] || {}).chip === 'esp32';
  const list = $(wifi ? 'fWifi' : 'fRadio');
  if (!ids.includes(list.value)) list.value = [...list.options].find((o) => ids.includes(o.value)).value;
  if (found.radio) $('fRadio').value = found.radio;
  drawBoards();
  const board = found.radio ? `${names[0]} + ${boards[found.radio].name}` : names[0];
  const text = found.certain ? t('esp_flash.found_known', { board }) : ids.length === 1 ? t('esp_flash.found_likely', { board })
    : t('esp_flash.found_several', { boards: names.join('; ') });
  $('fFound').innerHTML = `<b>${esc(text)}</b>`;
}

/** The board that was set up here, until it is an adapter. */
function drawArrival() {
  const expected = (S.esp_expected || []).find((b) => b.name === flashBoard);
  const own = (S.esp_adapters || []).find((b) => b.name === flashBoard);
  let text = '', style = '';
  const writing = F && F.step === 'radio';  // the board on USB writes the other one
  if (writing) text = expectedText({ answers: true, radio: F.radio });
  else if (flashBoard && expected) text = expectedText(expected);
  else if (flashBoard && own) {
    text = own.state === 'connected' ? `${t('esp_flash.added')} ${t('esp_flash.done')}` : own.radio ? expectedText({ answers: true, radio: own.radio }) : t('settings.esp_connecting');
    style = own.state === 'connected' ? 'good' : '';
  }
  $('fArrival').innerHTML = text ? `<div class="banner"><b class="${style}">${esc(text)}</b></div>${writing && F.radio === 'writing' ? '<progress></progress>' : ''}` : '';
}

function expectedText(b) {
  const known = { wires: 'esp_flash.wait_wires', button: 'esp_flash.wait_button', writing: 'esp_flash.wait_writing' };
  return t(b.answers ? known[b.radio] || 'esp_flash.wait_search' : 'esp_flash.wait_network');
}

const networkOptions = (networks) => (networks.length ? `<option value="">${esc(t('settings.esp_wifi_choose'))}</option>` : '')
  + networks.map((n, i) => `<option value="${i}">${esc(n.ssid)} (${Number(n.rssi)} dBm)</option>`).join('')
  + `<option value="${ESP_OTHER}">${esc(t('settings.esp_wifi_other'))}</option>`;

function chooseFlashNetwork() {
  const value = $('fSsid').value;
  $('fOther').hidden = value !== ESP_OTHER;
  $('fPasswordRow').hidden = !!(((F || {}).networks || [])[value] || {}).open;
}

function chosenPort() {
  const port = ((F || {}).ports || []).find((p) => p.port === $('fPort').value && !p.other_radio);
  if (!port) throw new Error(t('esp_flash.port_none'));
  if (!port.new && !confirm(t('esp_flash.port_confirm', { name: `${port.name} (${port.port})` }))) return null;
  return { port: port.port, confirmed: !port.new };
}

async function flashJob(path, body) {
  F = await api(`/api/v1/esp/usb${path}`, body ? json('POST', body) : { method: 'POST' });
  drawFlash();
}

async function writeFlash(role) {
  const port = chosenPort();
  if (!port) return;
  if (role === 'wifi') flashBoard = null;
  const board = $(role === 'radio' ? 'fRadio' : 'fWifi').value;
  await flashJob('/write', { ...port, role: flashRole(role), board, radio: $('fRadio').value, erase: $('fErase').checked, slow: $('fSlow').checked });
}

async function setUpFlash() {
  const port = chosenPort();
  if (port) await flashJob('/setup', port);
}

async function joinFlash() {
  const network = F.networks[$('fSsid').value];
  const ssid = network ? network.ssid : $('fSsid').value === ESP_OTHER ? $('fOther').value : '';
  const password = network && network.open ? '' : $('fPassword').value;
  if (!ssid || (password && password.length < 8)) { toast(t('settings.esp_wifi_invalid'), true); return; }
  await flashJob('/wifi', { ssid, password });
}

// ------------------------------------------------------------------ result of a board test

let reportFor = null;   // address of the board whose window is open
let reportSeen = '';    // what the shown text was made from
let reportFile = null;  // {text, url}

const reportBoard = () => (S.esp_adapters || []).find((b) => b.address === reportFor);

function openReport(address) {
  closeModals();
  reportFor = address;
  reportSeen = '';
  reportFile = null;
  show('reportModal');
  $('reportModal').scrollTop = 0;
  drawReport();
}

const minutes = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

function drawReport() {
  const board = reportBoard();
  if (!board || !$('reportModal').classList.contains('show')) return;
  const trial = board.trial;
  const role = { wifi: 'Wi-Fi', radio: 'Bluetooth', single: 'Wi-Fi + Bluetooth' };
  $('rBoards').innerHTML = board.boards.map((b) => `<div class="adapter"><div class="grow">${role[b.role]}:
    ${b.name ? `<b>${esc(b.name)}</b>` : esc(t('esp_report.unknown'))}<div class="sub">${esc(b.chip || '')}</div></div></div>`).join('');
  $('rUnknown').hidden = board.boards.every((b) => b.name);
  $('rStart').textContent = t(trial ? 'esp_report.again' : 'esp_report.start');
  $('rState').innerHTML = !trial ? '' : `${esc(trial.seconds || trial.breaks || trial.done
    ? t('esp_report.music', { time: `${minutes(trial.seconds)} / ${minutes(trial.total)}`, count: trial.breaks }) : t('esp_report.wait'))}
    <progress max="${Number(trial.total)}" value="${Number(trial.seconds)}"></progress>
    ${trial.done ? `<b class="${trial.good ? 'good' : 'bad'}">${esc(t(trial.good ? 'esp_report.good' : 'esp_report.bad'))}</b>` : ''}`;
  $('rFile').hidden = !reportFile;
  // Once a minute: the board also sends its log then, while it carries the music.
  const seen = trial && JSON.stringify([Math.floor(trial.seconds / 60), trial.done]);
  if (trial && seen !== reportSeen) {
    reportSeen = seen;
    loadReport().catch((e) => toast(e.message, true));
  }
}

async function loadReport() {
  const address = reportFor;
  const file = await api(`/api/v1/esp/${encodeURIComponent(address)}/report`);
  if (address !== reportFor) return;
  reportFile = file;
  $('rText').textContent = file.text;
  $('rForm').href = file.url;
  $('rFile').hidden = false;
}

async function startTrial() {
  reportSeen = '';
  await api(`/api/v1/esp/${encodeURIComponent(reportFor)}/trial`, { method: 'POST' });
}

async function saveBeta(on) {
  await api('/api/v1/settings', json('PUT', { esp_beta: on }));
  await loadCatalog();
}

async function saveSettings(extra = {}) {
  if (showBadNumber()) return;
  const adapterNames = { ...(S.settings || {}).adapter_names };  // keeps the names of unplugged adapters
  document.querySelectorAll('[data-adapter-address]').forEach((el) => {
    if (el.dataset.adapterAddress) adapterNames[el.dataset.adapterAddress.toUpperCase()] = el.value;
  });
  const body = {
    snapserver_host: $('sHost').value.trim(), snapserver_port: numOrNull($('sPort').value),
    snapserver_control_port: numOrNull($('sCtrl').value), music_assistant_url: $('sMaUrl').value.trim(),
    player_name_suffix: $('sSuffix').value.trim(),
    reconnect_interval: numOrNull($('sReconnect').value), scan_seconds: numOrNull($('sScan').value),
    resume_after_ma_restart: $('sResume').checked, allow_lan_api: $('sAllowLan').checked,
    signal_unit: $('sSignal').value, single_device_per_adapter: $('sSingle').checked,
    ha_entities: $('sHaEntities').checked, adapter_names: adapterNames, ...phoneSettings(), ...extra,
  };
  if ($('sMaToken').value.trim()) body.music_assistant_token = $('sMaToken').value.trim();
  await api('/api/v1/settings', json('PUT', body));
  closeModals();
  toast(t('settings.saved'));
}

async function testSnapserver(prefix) {
  const out = $(prefix + 'Test');
  const host = $(prefix + 'Host').value.trim() || $(prefix + 'Host').placeholder;
  const port = $(prefix + 'Port').value || $(prefix + 'Port').placeholder || 1704;
  out.className = 'test muted';
  out.textContent = t('common.checking');
  const r = await api(`/api/v1/snapserver/test?host=${encodeURIComponent(host)}&port=${encodeURIComponent(port)}`);
  out.className = 'test ' + (r.ok ? 'good' : 'bad');
  out.textContent = r.ok ? `✓ ${r.latency_ms} ms` : `✕ ${r.error}`;
}

// ------------------------------------------------------------------ actions

async function forget(mac, adapterId, label) {
  if (!confirm(t('forget.confirm', { name: label, adapter: adapterName(adapterId) }))) return;
  const q = `/api/v1/devices/${encodeURIComponent(mac)}`;
  await api(`${q}/forget/arm?adapter_id=${adapterId}`, { method: 'POST' });
  try {
    await api(`${q}/forget/confirm?adapter_id=${adapterId}&remove_zone=false`, { method: 'POST' });
  } catch (e) {
    if (!confirm(t('forget.confirm_zone'))) return;
    await api(`${q}/forget/confirm?adapter_id=${adapterId}&remove_zone=true`, { method: 'POST' });
  }
  toast(t('forget.done'));
}

async function pair(mac, adapterId) {
  pairing = mac;
  renderAddModal();
  try {
    const r = await api(`/api/v1/devices/${encodeURIComponent(mac)}/pair?adapter_id=${adapterId}`, { method: 'POST' });
    closeModals();
    toast(r.connected ? t('pair.connected') : t('pair.later'));
  } finally {
    pairing = null;
    await load();
  }
}

async function enableZone(item) {
  // The zone name also fixes the snapclient id (= the MA player id), so ask for it right away.
  const suffix = ((S.settings || {}).player_name_suffix || '').trim();
  const example = t('enable.example_zone');
  const name = prompt(t('enable.prompt', { example, player: `${example} ${suffix}`.trim() }), '');
  if (name === null) return;
  await api('/api/v1/zones', json('POST', { adapter_id: item.dataset.adapter, device_mac: item.dataset.mac, name }));
  toast(t('enable.done'));
}

async function changeLanguage(value) {
  if (value === 'auto') localStorage.removeItem(LANG_KEY);
  else localStorage.setItem(LANG_KEY, value);
  await loadLanguage(chosenLanguage());
  render();
  fillSettings();  // the dynamic texts of the open settings window
}

async function importConfig(input) {
  const file = input.files[0];
  input.value = ''; // so the same file can be picked again
  if (!file) return;
  let data;
  try { data = JSON.parse(await file.text()); } catch (e) { toast(t('settings.import_bad_file'), true); return; }
  if (!confirm(t('settings.import_confirm', { zones: (data.zones || []).length }))) return;
  try {
    await api('/api/v1/config/import', json('POST', data));
  } catch (e) {
    toast(t('settings.import_failed', { error: e.message }), true);
    return;
  }
  closeModals();
  toast(t('settings.imported'));
}

const actions = {
  'open-add': () => { addAdapter = null; renderAddModal(); show('addModal'); },
  'open-phone': () => { phoneAdapter = null; phoneCount = (S.phones || []).length; renderPhoneModal(); show('phoneModal'); },
  'phone-pairing': togglePhonePairing,
  'forget-phone': (el, card) => forgetPhone(card),
  'open-settings': openSettings,
  'settings-category': (el) => goToCategory(el.closest('.set').dataset.section),
  'settings-back': () => goToCategory(null),
  'open-events': () => { renderEvents(); show('eventsModal'); },
  close: closeModals,
  menu: (el, card) => { openMenu = openMenu === card.dataset.key ? null : card.dataset.key; renderSpeakers(); renderPhones(); },
  'zone-settings': (el, card) => openZoneSettings(card.dataset.zone),
  connect: (el, card) => api(`/api/v1/devices/${encodeURIComponent(card.dataset.mac)}/connect?adapter_id=${card.dataset.adapter}`, { method: 'POST' }),
  disconnect: (el, card) => api(`/api/v1/devices/${encodeURIComponent(card.dataset.mac)}/disconnect?adapter_id=${card.dataset.adapter}`, { method: 'POST' }),
  repair: async (el, card) => { await api(`/api/v1/zones/${card.dataset.zone}/repair`, { method: 'POST' }); toast(t('repair.done')); },
  'test-sound': async (el, card) => {
    toast(t('card.test_sound_playing'));
    await api(`/api/v1/devices/${encodeURIComponent(card.dataset.mac)}/test-sound?adapter_id=${card.dataset.adapter}`, { method: 'POST' });
  },
  release: async (el, card) => { await api(`/api/v1/zones/${card.dataset.zone}/release`, { method: 'POST' }); toast(t('release.done')); },
  'release-hour': async (el, card) => { await api(`/api/v1/zones/${card.dataset.zone}/release?minutes=60`, { method: 'POST' }); toast(t('release.done')); },
  'take-back': (el, card) => api(`/api/v1/zones/${card.dataset.zone}/take-back`, { method: 'POST' }),
  forget: (el, card) => forget(card.dataset.mac, card.dataset.adapter, card.querySelector('.card-title').textContent),
  enable: (el, card) => enableZone(card),
  play: (el, card) => api(`/api/v1/zones/${card.dataset.zone}/playback/play`, { method: 'POST' }),
  pause: (el, card) => api(`/api/v1/zones/${card.dataset.zone}/playback/pause`, { method: 'POST' }),
  next: (el, card) => api(`/api/v1/zones/${card.dataset.zone}/playback/next`, { method: 'POST' }),
  previous: (el, card) => api(`/api/v1/zones/${card.dataset.zone}/playback/previous`, { method: 'POST' }),
  'latency-down': (el, card) => stepLatency(card, -10),
  'latency-up': (el, card) => stepLatency(card, 10),
  scan: () => api(`/api/v1/discovery/sessions?adapter_id=${addAdapter}`, { method: 'POST' }),
  'stop-scan': () => api(`/api/v1/discovery/sessions/${(S.discovery || {}).session_id}`, { method: 'DELETE' }),
  pair: (el) => { const row = el.closest('.device'); return pair(row.dataset.mac, row.dataset.adapter); },
  'save-zone': saveZone,
  'delete-zone': deleteZone,
  'open-esp': openFlash,
  'open-report': (el) => openReport(el.closest('[data-esp]').dataset.esp),
  'report-start': startTrial,
  'report-save': () => download(`bt-audio-board-test-${today()}.txt`, reportFile.text, 'text/plain'),
  'flash-write': (el) => writeFlash(el.dataset.role),
  'flash-setup': setUpFlash,
  'flash-join': joinFlash,
  'flash-again': () => flashJob('/networks'),
  'flash-keep': () => flashJob('/keep-wifi'),
  'esp-forget': (el) => api(`/api/v1/esp/expected/${encodeURIComponent(el.closest('.adapter').dataset.name)}`, { method: 'DELETE' }),
  'esp-search': searchEsp,
  'esp-add': (el) => addEsp(el.closest('.adapter').dataset.host),
  'esp-add-host': () => addEsp($('espHost').value.trim()),
  'esp-update': (el) => updateEsp(el.closest('[data-esp]').dataset.esp),
  'esp-wifi': (el) => openEspWifi(el.closest('[data-esp]').dataset.esp),
  'esp-wifi-send': sendEspWifi,
  'esp-wifi-close': () => openEspWifi(null),
  'esp-remove': (el) => removeEsp(el.closest('[data-esp]').dataset.esp),
  'save-settings': () => saveSettings(),
  'clear-token': async () => {
    if (!confirm(t('settings.clear_token_confirm'))) return;
    await api('/api/v1/settings', json('PUT', { music_assistant_token: '' }));
    closeModals();
    toast(t('settings.token_removed'));
  },
  'test-snap': (el) => testSnapserver(el.dataset.prefix),
  'export-config': async () => downloadJson(`bt-audio-settings-${today()}.json`, await api('/api/v1/config/export')),
  'import-config': () => $('sImportFile').click(),
  'download-diagnostics': async () => downloadJson(`bt-audio-diagnostics-${S.version}-${today()}.json`, await api('/api/v1/diagnostics/bundle')),
};

document.addEventListener('click', async (event) => {
  const el = event.target.closest('[data-action]');
  if (event.target.classList.contains('overlay')) closeModals();
  if (!el || el.dataset.action === 'volume') {
    if (openMenu && !event.target.closest('.menu-wrap')) { openMenu = null; renderSpeakers(); renderPhones(); }
    return;
  }
  const card = el.closest('.card');
  if (el.dataset.action !== 'menu' && openMenu) { openMenu = null; renderSpeakers(); renderPhones(); }
  try {
    await actions[el.dataset.action](el, card);
  } catch (e) {
    toast(e.message, true);
  }
});

// Volume slider: live label, send on release; no redraw while dragging.
document.addEventListener('pointerdown', (e) => { if (e.target.dataset.action === 'volume') dragging = true; });
document.addEventListener('focusin', (e) => { if ('phoneZone' in e.target.dataset) choosing = true; });
document.addEventListener('focusout', () => { choosing = false; });
document.addEventListener('pointerup', () => { dragging = false; });
document.addEventListener('input', (e) => {
  if (e.target.dataset.action === 'volume') e.target.nextElementSibling.textContent = e.target.value + '%';
  if ('adapterAddress' in e.target.dataset) typedNames[e.target.dataset.adapterAddress] = e.target.value;
});
document.addEventListener('toggle', (e) => {
  const id = e.target.dataset.box;
  if (id) openBoxes[e.target.open ? 'add' : 'delete'](id);
}, true);  // it does not bubble
document.addEventListener('change', async (e) => {
  if (e.target.id === 'addAdapter') { addAdapter = e.target.value; renderAddModal(); return; }
  if (e.target.id === 'phoneAdapter') { phoneAdapter = e.target.value; return; }
  if ('phoneZone' in e.target.dataset) { await savePhoneZone(e.target); return; }
  if (e.target.id === 'espNetwork') {
    chooseEspNetwork();
    if (!$('espSsid').hidden) $('espSsid').focus();
    return;
  }
  if (e.target.name === 'fCount') { fillBoards(); return; }
  if (e.target.id === 'fWifi' || e.target.id === 'fRadio') { drawBoards(); return; }
  if (e.target.id === 'fSsid') { chooseFlashNetwork(); return; }
  if (e.target.id === 'fBeta') {
    try { await saveBeta(e.target.checked); } catch (err) { toast(err.message, true); }
    return;
  }
  if ('espSetting' in e.target.dataset) { await saveEspSetting(e.target); return; }
  if (e.target.id === 'zIdle') { updateIdleMinutes(); return; }
  if (e.target.id === 'evFilter') { renderEvents(); return; }
  if (e.target.id === 'sLang') { await changeLanguage(e.target.value); return; }
  if (e.target.id === 'sImportFile') { await importConfig(e.target); return; }
  if (e.target.dataset.action !== 'volume') return;
  dragging = false;
  try {
    await api(`/api/v1/zones/${e.target.closest('.card').dataset.zone}/volume/${e.target.value}`, { method: 'POST' });
  } catch (err) {
    toast(err.message, true);
  }
});
$('zName').addEventListener('input', updateMaNamePlaceholder);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeModals(); });

// ------------------------------------------------------------------ data

async function load() {
  S = await api('/api/v1/status');
  render();
}

function connect() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const ws = new WebSocket(proto + '//' + location.host + base + '/ws');
  ws.onopen = () => { showLive('connected'); };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.data) { S = msg.data; render(); }
  };
  ws.onclose = () => {
    showLive('reconnecting');
    setTimeout(connect, 3000);
  };
}

// Links to windows: #add, #phone, #esp, #report, #settings, #settings=<category>, #adapter=<address>, #events, #zone=<id> (e.g. a browser bookmark or a
// screenshot).
function openFromHash() {
  if (location.hash.startsWith('#zone=')) return openZoneSettings(location.hash.slice(6));
  if (location.hash.startsWith('#settings=')) {
    openSettings();
    return goToCategory(location.hash.slice(10));
  }
  if (location.hash.startsWith('#adapter=')) {
    openBoxes.add(location.hash.slice(9).toUpperCase());
    openSettings();
    return goToCategory('adapters');
  }
  const target = { '#add': 'open-add', '#settings': 'open-settings', '#events': 'open-events', '#phone': 'open-phone', '#esp': 'open-esp' }[location.hash];
  if (target) actions[target]();
  if (location.hash === '#report' && (S.esp_adapters || []).length) return openReport(S.esp_adapters[0].address);
}

loadLanguage(chosenLanguage())
  .catch((e) => toast(e.message, true))  // without en.json the panel still works, showing the keys
  .then(() => { connect(); return load(); })
  .then(openFromHash)
  .catch((e) => toast(e.message, true));
