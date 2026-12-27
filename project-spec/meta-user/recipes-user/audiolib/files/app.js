// The library page. Three rules keep it from flickering or jumping:
// - the address (#/...) says which page is open, so Back, reload and
//   bookmarks work;
// - every answer of the box is filed under what was asked (cache), and a page
//   draws only what is filed under its own address: a late answer for a page
//   already left can't show up on another;
// - Preact changes only the elements that differ, so a new song touches the
//   player and two rows, not the page.
import {html, render, useState, useEffect, useLayoutEffect, useRef} from "/preact.js";

const ALL = "1$4";                      // the media server's "All Music"
const TABS = [["Radio", "#/radio"], ["★ Starred", "#/starred"], ["Kept", "#/kept"], ["Albums", "#/browse/1$7"],
              ["Artists", "#/browse/1$6"], ["Genres", "#/browse/1$5"], ["Folders", "#/browse/1$14"]];
const FRESH_MS = 60000;                 // a listing this young isn't asked again

// ---------------------------------------------------------------- helpers ---

const secs = t => (t || "").split(":").reduce((a, b) => a * 60 + (+b || 0), 0);
const mmss = n => { n = Math.floor(n); const h = Math.floor(n / 3600), m = Math.floor(n % 3600 / 60);
  return n > 0 ? (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(n % 60).padStart(2, "0") : ""; };
const khz = r => r ? (r % 1000 ? (r / 1000).toFixed(1) : r / 1000) + " kHz" : "";
const long = n => { const h = Math.floor(n / 3600), m = Math.round(n % 3600 / 60); return h ? `${h} h ${m} min` : `${m} min`; };
const format = x => /flac/.test(x.mime) ? "FLAC" : /mpeg|mp3/.test(x.mime) ? "MP3" : /wav|L16/i.test(x.mime) ? "WAV" : /mp4|aac/.test(x.mime) ? "AAC" : "";
// one picture over the other: the first shows once it's there, if it ever is
const bg = (...u) => ({backgroundImage: u.filter(Boolean).map(x => `url(${JSON.stringify(x)})`).join(", ")});
// the cover inside the music file, sharper than the media server's thumbnail
const cover = (kind, id, name) => id ? `/api/cover?${kind}=${encodeURIComponent(id)}&n=${encodeURIComponent(name || "")}` : "";
const when = t => new Date(t * 1000).toLocaleString([], {dateStyle: "medium", timeStyle: "short"});
const join = (sep, ...x) => x.filter(Boolean).join(sep);
const quality = r => r.codec === "FLAC" ? "FLAC lossless" : `${r.codec} ${r.kbps} kbit/s`;
const saved = (k, d) => { try { return JSON.parse(sessionStorage.getItem(k)) ?? d; } catch { return d; } };
const save = (k, v) => { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch { /* full or off */ } };

async function api(path, body) {
  const r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"},
                                      body: JSON.stringify(body)} : {});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `error ${r.status}`);
  return j;
}

// a value that components follow
function signal(v) {
  const subs = new Set();
  return {get: () => v, set(x) { v = x; subs.forEach(f => f()); },
    use() { const [, tick] = useState(0);
      useLayoutEffect(() => { const f = () => tick(n => n + 1); subs.add(f); return () => subs.delete(f); }, []);
      return v; }};
}

const toast = signal(null);
let toastTimer;
// undo: the box's number for a queue that was just replaced or emptied
function say(text, undo) { toast.set({text, undo}); clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.set(null), undo ? 10000 : 5000); }

// calls f now and then every f()'s answer in ms; rests while the page is hidden
function every(f) {
  let timer, stopped = false, running = false, again = false;
  const run = async () => {
    clearTimeout(timer);
    if (running) { again = true; return; }
    running = true;
    const ms = await f();
    running = false;
    if (stopped) return;
    if (again) { again = false; return run(); }
    if (!document.hidden) timer = setTimeout(run, ms);
  };
  const seen = () => document.hidden ? clearTimeout(timer) : run();
  document.addEventListener("visibilitychange", seen);
  run();
  return {now: run, stop() { stopped = true; clearTimeout(timer); document.removeEventListener("visibilitychange", seen); }};
}

// ------------------------------------------------------- address and scroll ---

function parse(hash) {
  const [, page, ...rest] = hash.split("/");
  const args = rest.map(x => { try { return decodeURIComponent(x); } catch { return x; } });
  if (page === "browse" && args[0]) return {page, ids: args};
  if (page === "search" && args[0]) return {page, q: args.join("/")};
  return {page: ["starred", "kept", "now", "cd"].includes(page) ? page : "radio"};
}
const browseUrl = ids => "#/browse/" + ids.map(x => encodeURIComponent(x).replace(/%24/g, "$")).join("/");
const searchUrl = q => "#/search/" + encodeURIComponent(q);

// Each history entry has a number, and its scroll position is kept under it.
history.scrollRestoration = "manual";
const scrolls = saved("scrolls", {});
let entry, restoreY = null;             // where to scroll once the page is drawn
function enter() {
  entry = history.state?.entry;
  if (!entry) { entry = Date.now(); history.replaceState({entry}, ""); }
  restoreY = scrolls[entry] || 0;
}
enter();
const route = signal(parse(location.hash));
addEventListener("popstate", () => { clearTimeout(typing); enter(); route.set(parse(location.hash)); });
addEventListener("scroll", () => { if (restoreY === null) scrolls[entry] = Math.round(scrollY); }, {passive: true});
addEventListener("pagehide", () => save("scrolls", Object.fromEntries(Object.entries(scrolls).slice(-200))));

// for pages: once their content is there, go to where the reader was
function useScroll(ready) {
  useLayoutEffect(() => { if (ready && restoreY !== null) { scrollTo(0, restoreY); restoreY = null; } });
}
const again = e => { if (e.currentTarget.hash === location.hash) { e.preventDefault(); scrollTo({top: 0, behavior: "smooth"}); } };

// ------------------------------------------------------------ data of the box ---

const cache = new Map();                // what was asked -> {data, at, error}
const asking = new Map();
const changed = signal(0);
const put = (key, v) => { cache.set(key, v); changed.set(changed.get() + 1); };

function ask(key, get) {
  if (!asking.has(key)) asking.set(key, get(cache.get(key)?.data)
    .then(data => put(key, {data, at: Date.now()}),
          e => put(key, {...cache.get(key), error: e.message}))
    .finally(() => asking.delete(key)));
  return asking.get(key);
}

// what is known at once, and asked again if older than `fresh` ms
function useData(key, get, fresh = FRESH_MS) {
  changed.use();
  useEffect(() => { const c = cache.get(key); if (!c?.data || Date.now() - c.at > fresh) ask(key, get); }, [key]);
  return cache.get(key) || {};
}

const titles = saved("titles", {});     // of containers, for the path line
function name(id, t) { if (t && titles[id] !== t) { titles[id] = t; save("titles", titles); } }

const same = (a, b) => a.every((x, i) => x.id === b[i]?.id);
const lister = url => async old => {
  const r = await api(url + "&start=0");
  if (r.id) name(r.id, r.title);
  // more was loaded and it's still the same list: keep it
  return old && old.total === r.total && same(r.containers, old.containers) && same(r.items, old.items) ? old : r;
};
const listing = {
  browse: id => ["browse " + id, `/api/browse?id=${encodeURIComponent(id)}`],
  search: q => ["search " + q, `/api/search?q=${encodeURIComponent(q)}`]};
const useListing = ([key, url]) => useData(key, lister(url));

async function more([key, url]) {
  const old = cache.get(key).data, start = old.containers.length + old.items.length;
  const r = await api(`${url}&start=${start}`);
  if (cache.get(key).data !== old) return;
  if (!r.containers.length && !r.items.length) r.total = start;     // the list got shorter
  put(key, {data: {...old, total: r.total, containers: [...old.containers, ...r.containers],
                   items: [...old.items, ...r.items]}, at: Date.now()});
}

// ------------------------------------------------------------------ status ---

const status = signal(null), offline = signal(false);
const wanted = signal(null);            // the station or track just clicked, until the box plays it
let misses = 0, wantedTimer;
const poll = every(async () => {
  try { status.set(await api("/api/status")); misses = 0; } catch { misses++; }
  if (offline.get() !== misses > 2) offline.set(misses > 2);
  return 2000;
});

const hms = x => x == null ? "" : [Math.floor(x / 3600), Math.floor(x % 3600 / 60), Math.floor(x % 60)].join(":");
// what the player shows: Spotify, a station or a track
function playing(s) {
  if (!s) return {state: "", on: false};
  const sp = s.spotify || {}, so = (s.output || {}).source, a = s.airplay;
  // AirPlay: while it has the output, or paused and nothing played since
  if (so === "airplay" || a) return {on: true, state: !a || a.playing !== false ? "PLAYING" : "PAUSED_PLAYBACK", airplay: a || {},
    title: a?.title || "AirPlay", artist: a?.artist, album: a?.album, art: a?.art, time: a?.position || 0, duration: a?.duration || 0};
  // Spotify (Soloist): while it holds the output, or plays, or is paused
  // and nothing else is (a paused track came after it, or it had been stopped)
  if (sp.title && (so === "spotify" || (!so && sp.active && !s.queue?.first && (sp.status === "playing" ||
      (sp.status === "paused" && s.state !== "PAUSED_PLAYBACK")))))
    return {on: true, state: sp.status === "playing" ? "PLAYING" : "PAUSED_PLAYBACK", spotify: sp,
      title: sp.title, artist: sp.artist, album: sp.album, art: sp.art,
      time: secs(hms(sp.position)), duration: secs(hms(sp.duration))};
  const on = s.state === "PLAYING" || s.state === "PAUSED_PLAYBACK";
  if (!on) return {state: s.state, on};
  if (s.radio) {
    const n = s.radio.now || {};
    return {on, state: s.state, radio: s.radio, title: n.title || s.radio.name,
      artist: n.title ? n.artist : "", album: s.radio.name, art: n.art};
  }
  const t = s.track || {};
  return {on: !!t.title, state: s.state, track: t, cd: s.cd, title: t.title, artist: t.artist, album: t.album, art: t.art, big: s.cd ? "" : cover("item", t.id, t.title),
    time: secs(s.time), duration: secs(s.duration)};
}
// both the title and, where known, artist and album: "Intro" is on many albums
const isPlaying = (x, p) => !!p.track && x.title === p.title &&
  (!x.artist || !p.artist || x.artist === p.artist) && (!x.album || !p.album || x.album === p.album);

async function play(want, body) {
  if (wanted.get()) return;             // one at a time: impatient clicks would restart it
  wanted.set(want);
  clearTimeout(wantedTimer);
  try { const r = await api("/api/play", body); if (r.undo) say("Your queue was replaced", r.undo); queueChanged(); wantedTimer = setTimeout(() => wanted.set(null), 1500); setTimeout(poll.now, 700); }
  catch (e) { wanted.set(null); say("Could not play: " + e.message); }
}

// The box tells the time every 2 s in whole seconds: between, the clock runs
// on by itself, and small differences don't make it jump back.
const clock = {title: null, base: 0, at: 0, run: false};
function elapsed(p) {
  const now = performance.now() / 1000, run = p.state === "PLAYING";
  const guess = clock.base + (clock.run ? now - clock.at : 0);
  if (clock.from !== p.time || clock.title !== p.title || clock.run !== run) {
    const jump = clock.title !== p.title || Math.abs(p.time - guess) > 2.5;
    Object.assign(clock, {title: p.title, base: jump ? p.time : guess, at: now, run, from: p.time});
  }
  return Math.min(p.duration || Infinity, clock.base + (run ? now - clock.at : 0));
}

const getQueue = () => api("/api/queue");
const queueChanged = () => ask("queue", getQueue);

// what: {item}, {container} or {search}; soon: right after the current track
async function add(what, name, soon) {
  const slow = setTimeout(() => say(`Adding “${name}”…`), 600);
  try {
    const r = await api("/api/queue", {add: what, soon});
    const n = r.added > 1 ? `${r.added} tracks` : `“${name}”`;
    say(r.how === "started" ? `Playing ${n}` : r.how === "waiting" ? `${n} in the queue, waiting for you to press Play`
      : soon ? `${n} will play next` : `${n} added to the queue`);
  } catch (e) { say("Not added: " + e.message); }
  clearTimeout(slow); queueChanged(); poll.now();
}
async function edit(change) {
  try { const r = await api("/api/queue", change); if (r.undo) say("Queue cleared", r.undo); } catch (e) { say(e.message); }
  await queueChanged(); poll.now();
}

// ------------------------------------------------------------------- parts ---

// true once the picture at `url` is known to exist
const pictures = new Set();
function usePicture(url) {
  const [, tick] = useState(0);
  useEffect(() => { if (!url || pictures.has(url)) return;
    let on = true; const i = new Image(); i.onload = () => { pictures.add(url); if (on) tick(n => n + 1); }; i.src = url;
    return () => { on = false; }; }, [url]);
  return pictures.has(url);
}
// a cover, or the name on a colour of its own (always the same for a name)
function Cover({art, big, name, cls = ""}) {
  let h = 0; for (const c of name || "") h = (h * 31 + c.charCodeAt(0)) % 360;
  // as large as its longest word allows
  const size = Math.min(13, 128 / Math.max(6, ...(name || "").split(/[\s-]+/).map(w => w.length)));
  const seen = usePicture(art ? "" : big);      // no thumbnail, but maybe one in the file
  return art || seen ? html`<span class="art ${cls}" style=${bg(big, art)}></span>`
    : html`<span class="art none ${cls}" style=${{backgroundImage: `linear-gradient(150deg, hsl(${h} 26% 27%), hsl(${(h + 40) % 360} 30% 15%))`}}><span style=${{fontSize: `clamp(8px, ${size.toFixed(1)}cqw, 30px)`}}>${name || "♪"}</span></span>`;
}
// "+" and "play next" on a row or a cover; not a click on what is under them
function Adders({what, name}) {
  const b = (t, d, soon, cls) => html`<button class=${cls} title=${t} aria-label=${`${t}: ${name}`}
    onClick=${e => { e.preventDefault(); e.stopPropagation(); add(what, name, soon); }} onKeyDown=${e => e.stopPropagation()}><${Icon} d=${d}/></button>`;
  return html`<span class="adders">${b("Play next", I.soon, true, "soon")}${b("Add to the queue", I.add, false, "add")}</span>`;
}
// a button that asks once more before it does something for good
function Sure({onYes, title, children}) {
  const [ask, setAsk] = useState(false);
  useEffect(() => { if (ask) { const t = setTimeout(() => setAsk(false), 3000); return () => clearTimeout(t); } }, [ask]);
  return html`<button title=${title} aria-label=${title} class=${ask ? "sure" : ""} onClick=${() => ask ? onYes() : setAsk(true)}>${ask ? "Remove?" : children}</button>`;
}

const Icon = ({d}) => html`<svg viewBox="0 0 24 24" aria-hidden="true"><path d=${d}/></svg>`;
const I = {
  star: "M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4L2.8 9.5l6.4-.8z",
  keep: "M11 3.5h2v8.3l2.9-2.9 1.4 1.4-5.3 5.3-5.3-5.3 1.4-1.4 2.9 2.9zM4 14.5h2v4h12v-4h2v6H4z",
  prev: "M6 5h2.2v14H6zM20 5.6v12.8a.8.8 0 0 1-1.2.7L9.6 12.7a.8.8 0 0 1 0-1.4l9.2-6.4a.8.8 0 0 1 1.2.7z",
  next: "M15.8 5H18v14h-2.2zM4 5.6v12.8a.8.8 0 0 0 1.2.7l9.2-6.4a.8.8 0 0 0 0-1.4L5.2 4.9a.8.8 0 0 0-1.2.7z",
  stop: "M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z",
  play: "M8 5.1v13.8a.9.9 0 0 0 1.4.8l10.6-6.9a.9.9 0 0 0 0-1.6L9.4 4.3A.9.9 0 0 0 8 5.1z",
  add: "M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z",
  soon: "M4 6h11v2H4zM4 11h7v2H4zM4 16h7v2H4zM14 11.2v7.6a.7.7 0 0 0 1.1.6l5.6-3.8a.7.7 0 0 0 0-1.2l-5.6-3.8a.7.7 0 0 0-1.1.6z",
  shuffle: "M16.5 4 20.5 7.5 16.5 11V8.6h-1.6c-1 0-1.9.5-2.4 1.3l-3.1 4.7A4.9 4.9 0 0 1 5.300 16.800H3.500v-2.200h1.800c1 0 1.900-.5 2.400-1.300l3.100-4.700a4.900 4.900 0 0 1 4.100-2.200h1.600zM16.500 13v2.400h-1.600c-.7 0-1.400-.3-1.900-.8l-1.300 1.900a4.900 4.900 0 0 0 3.200 1.100h1.600V20l4-3.500zM3.500 6.400v2.200h1.800c.7 0 1.300.200 1.800.7l1.300-1.900a4.900 4.900 0 0 0-3.100-1z",
  eject: "M12 5l7.500 9h-15zM4.500 16.500h15v2.200h-15z",
  list: "M4 6h16v2H4zM4 11h16v2H4zM4 16h10v2H4z",
  grip: "M9 5h2v2H9zM13 5h2v2h-2zM9 11h2v2H9zM13 11h2v2h-2zM9 17h2v2H9zM13 17h2v2h-2z",
  pause: "M6.2 5h1.8a1.2 1.2 0 0 1 1.2 1.2v11.6A1.2 1.2 0 0 1 8 19H6.2A1.2 1.2 0 0 1 5 17.8V6.2A1.2 1.2 0 0 1 6.2 5zM16 5h1.8A1.2 1.2 0 0 1 19 6.2v11.6a1.2 1.2 0 0 1-1.2 1.2H16a1.2 1.2 0 0 1-1.2-1.2V6.2A1.2 1.2 0 0 1 16 5z"};

const Loading = () => html`<div class="msg wait">Loading…</div>`;
const Failed = ({what, error, retry}) => html`<div class="msg">${what} unavailable: ${error}
  <div><button class="btn" onClick=${retry}>Try again</button></div></div>`;

function Badge({x}) {
  const {rate, bits} = x;
  if (!rate) return null;
  const cls = rate >= 176400 ? "ultra" : rate > 48000 ? "hires" : "";
  return html`<span class="badge ${cls}">${join(" ", format(x), khz(rate))}${bits ? ` / ${bits}-bit` : ""}</span>`;
}

function Header() {
  const r = route.use(), s = status.use(), off = offline.use();
  const root = r.page === "browse" ? "#/browse/" + r.ids[0] : "#/" + r.page;
  const nav = useRef(), tabs = [...TABS];
  // the CD's tab is there while there is a drive
  if (r.page === "cd" || (s?.disc && s.disc.state !== "nodrive")) tabs.splice(2, 0, ["CD", "#/cd"]);
  // on a phone the tabs scroll: bring the open one into view
  useEffect(() => { const a = nav.current.querySelector(".on"); if (a) nav.current.scrollLeft = a.offsetLeft - 60; }, [root]);
  return html`<header>
    <h1><a href="#/radio" onClick=${again}>AudioOne</a></h1>
    <nav ref=${nav}>${tabs.map(([t, url]) => html`<a key=${url} href=${url} class=${url === root ? "on" : ""} onClick=${again}>${t}</a>`)}</nav>
    <${Search}/>
    <a class="link" href=${"http://" + location.hostname + ":8099/"} title="Choose what Spotify plays next on a map of genres">Map</a>
    <a class="link ${off || s?.attention ? "bad" : ""}" href="/status" title="The box's state">${off ? "Not answering" : s?.attention ? "Needs attention" : "Status"}</a>
  </header>`;
}

let typing;                             // the search about to start; any navigation cancels it
function Search() {
  const r = route.use(), [text, setText] = useState(r.q || ""), box = useRef();
  // the box follows the address, unless it's being typed in
  useEffect(() => { if (r.page !== "search") setText(""); else if (document.activeElement !== box.current) setText(r.q); }, [r]);
  const go = q => { clearTimeout(typing); q = q.trim();
    if (q.length < 2 || (r.page === "search" && r.q === q)) return;
    // one entry in the history for a search, not one per letter
    if (r.page === "search") location.replace(searchUrl(q)); else location.hash = searchUrl(q); };
  return html`<input id="q" ref=${box} type="search" placeholder="Search title, artist, album" aria-label="Search"
    autocomplete="off" value=${text}
    onInput=${e => { const q = e.target.value; setText(q); clearTimeout(typing); typing = setTimeout(() => go(q), 350); }}
    onKeyDown=${e => { if (e.key === "Enter") go(e.target.value); }}/>`;
}

// ------------------------------------------------------------------- pages ---

// Spotify playlists and albums: the box plays them by itself, no phone needed
const getLists = () => api("/api/playlists");
function Playlists({p}) {
  const {data: list} = useData("playlists", getLists, 60000), sp = status.use()?.spotify || {};
  const [open, setOpen] = useState(false), [busy, setBusy] = useState(false), box = useRef();
  if (!list || (!list.length && !sp.installed)) return null;
  const change = async body => { setBusy(true);
    try { const r = await api("/api/playlists", body); await ask("playlists", getLists);
      if (body.add) { say(r.added ? `“${r.entry.name}” added` : "Already there"); if (box.current) box.current.value = ""; } }
    catch (e) { say((body.add ? "Not added: " : "Not removed: ") + e.message); }
    setBusy(false); };
  const here = /^spotify:(playlist|album):/.test(sp.context_uri) && sp.context && !list.some(x => x.id === sp.context_uri);
  return html`<section class="lists"><h2 class="rgroup"><span>Spotify</span>
      <button class="btn" aria-expanded=${open} onClick=${() => setOpen(!open)}>${open ? "Done" : list.length ? "Edit" : "Add a playlist"}</button></h2>
    ${open ? html`<form class="addlist" onSubmit=${e => { e.preventDefault(); const link = box.current.value.trim(); if (link && !busy) change({add: link}); }}>
        <input ref=${box} type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Link of a Spotify playlist or album" placeholder="Paste a playlist or album link"/>
        <button class="btn" disabled=${busy}>${busy ? "Adding…" : "Add"}</button>
        ${here ? html`<button type="button" class="btn here" disabled=${busy} onClick=${() => change({add: "playing"})}>Add “${sp.context}”</button>` : ""}
        <div class="hint">In Spotify: Share, then Copy link.</div></form>` : ""}
    ${list.length ? html`<div class="grid">${list.map(x => {
      const on = !!p.spotify && sp.context_uri === x.id, soon = wanted.get() === x.id, kind = x.id.includes(":album:") ? "Album" : "Playlist";
      const start = shuffle => play(x.id, {spotify: x.id, shuffle});
      return html`<div key=${x.id} class="card radio list ${on || soon ? "on" : ""}">
        <button class="go" title=${x.name} onClick=${() => start(false)}>
          <span class="pic"><${Cover} art=${x.art} name=${x.name}/>${soon ? html`<span class="live soon">STARTING</span>` : on ? html`<span class="live">${p.state === "PLAYING" ? "PLAYING" : "PAUSED"}</span>` : ""}</span>
          <span class="t">${x.name}</span><span class="s">${on && sp.context && sp.context !== x.name ? sp.context : kind}</span></button>
        <span class="corner">${open ? html`<${Sure} title=${"Remove " + x.name} onYes=${() => change({remove: x.id})}>✕</${Sure}>`
          : html`<button title="Play shuffled" aria-label=${"Play shuffled: " + x.name} onClick=${() => start(true)}><${Icon} d=${I.shuffle}/></button>`}</span></div>`; })}</div>` : ""}</section>`;
}

function Radio() {
  changed.use(); wanted.use();
  const p = playing(status.use()), c = cache.get("radio") || {}, list = c.data;
  useEffect(() => {
    // songs the box is still asking the stations for come a moment later
    const t = every(async () => { await ask("radio", () => api("/api/radios"));
      return cache.get("radio").data?.some(r => r.pending) ? 1200 : 15000; });
    return t.stop; }, []);
  useScroll(!!list);
  if (!list) return c.error ? html`<${Failed} what="Radio" error=${c.error} retry=${() => ask("radio", () => api("/api/radios"))}/>` : html`<${Loading}/>`;
  const groups = [...new Set(list.map(r => r.group))];
  return html`${groups.map((g, i) => html`<section key=${g}><h2 class="rgroup">${g}</h2>
    <div class="grid">${list.filter(r => r.group === g).map(r => {
      const n = r.now || {}, on = p.radio?.id === r.id, soon = wanted.get() === r.id, what = join(" – ", n.artist, n.title);
      return html`<button key=${r.id} class="card radio ${on || soon ? "on" : ""}" title=${what || r.name} onClick=${() => play(r.id, {radio: r.id})}>
        <span class="pic"><${Cover} art=${n.art} name=${r.name}/>${on ? html`<span class="live">ON AIR</span>` : soon ? html`<span class="live soon">STARTING</span>` : ""}</span>
        <span class="t">${r.name}</span><span class="s w">${what || "\u00a0"}</span>
        <span class="q">${quality(r)} · ${khz(r.rate)}</span></button>`; })}</div></section>`)}<${Playlists} key="lists" p=${p}/>`;
}

function Starred() {
  const get = () => api("/api/starred"), {data: list, error} = useData("starred", get, 0);
  useScroll(!!list);
  if (!list) return error ? html`<${Failed} what="Starred list" error=${error} retry=${() => ask("starred", get)}/>` : html`<${Loading}/>`;
  if (!list.length) return html`<div class="msg">Nothing starred yet. Press ☆ below, or K1 twice on the board.</div>`;
  const change = async (path, x) => {
    try { await api(path, {id: x.id}); } catch (e) { say(e.message); }
    ask("starred", get); poll.now(); };
  return html`<div class="starbar"><span>${list.length} song${list.length > 1 ? "s" : ""}</span>
      <a href="/api/starred.txt" download="starred.txt">Download as text</a></div>
    <div class="rows stars">${list.map(x => {
      const v = x.previous, q = join(" ", x.artist, x.title);
      return html`<div class="row" key=${x.id}>
        <${Cover} art=${x.art} name=${x.title} cls="thumb"/>
        <div class="main"><div>${x.title}</div>
          <div class="sub">${join(" · ", x.artist, x.album, x.year)}</div>
          <div class="sub">${join(" · ", x.source === "Radio" ? x.station : x.source, when(x.at))}</div>
          ${v?.title ? html`<div class="prev">Starred right after a change: meant <button
            onClick=${() => change("/api/starred/swap", x)}>${join(" – ", v.artist, v.title)}</button>?</div>` : ""}</div>
        <div class="acts">
          <a href=${searchUrl(x.title)} title="Search the library">Library</a>
          <a href=${"https://duckduckgo.com/?q=" + encodeURIComponent(q)} target="_blank" rel="noopener" title="Search the web">Web</a>
          <${Sure} title="Remove" onYes=${() => change("/api/unstar", x)}>✕</${Sure}></div></div>`; })}</div>`;
}

const getCd = () => api("/api/cd");
function Cd() {
  const s = status.use(), p = playing(s), want = wanted.use(), now = s?.disc || {};
  const {data: d, error} = useData("cd", getCd, 0), [busy, setBusy] = useState(false);
  // titles and the cover come a little after the disc
  useEffect(() => { ask("cd", getCd); }, [now.state, now.id, now.title]);
  const late = d?.names === "asking" || d?.names === "waiting" || d?.state !== now.state;
  useEffect(() => { if (!late) return; const t = setInterval(() => ask("cd", getCd), 3000); return () => clearInterval(t); }, [late]);
  useScroll(!!d);
  if (!d) return error ? html`<${Failed} what="CD" error=${error} retry=${() => ask("cd", getCd)}/>` : html`<${Loading}/>`;
  const eject = async () => { setBusy(true);
    try { await api("/api/cd/eject", {}); } catch (e) { say("Not ejected: " + e.message); }
    setBusy(false); ask("cd", getCd); queueChanged(); poll.now(); };
  const open = html`<button class="btn" title="Eject" aria-label="Eject" disabled=${busy} onClick=${eject}><${Icon} d=${I.eject}/><span>${busy ? "Ejecting…" : "Eject"}</span></button>`;
  if (d.state !== "disc") return html`<div class="msg">${{nodrive: "No CD drive. Connect one to the USB port.", empty: "No disc in the drive.", open: "The drive is open. Put a CD in.",
    busy: "Reading the disc…", data: "This disc has no music on it."}[d.state] || "The disc can't be read."}
    ${d.state === "data" ? html`<div class="whole one">${open}</div>` : ""}</div>`;
  const it = d.items, title = d.title || "Audio CD", artist = d.artist || "", various = it.some(x => x.artist !== it[0].artist);
  const note = d.title ? d.sure ? "" : "Titles of a disc with the same track lengths"
    : {asking: "Looking for the titles…", waiting: "MusicBrainz doesn't answer: titles come later", unknown: "MusicBrainz doesn't know this disc"}[d.names];
  const start = x => play(x.id, {cd: x.cd}), all = {cd: 0};
  // recorded with boosted treble, for the player to undo; we don't
  const pre = it.filter(x => x.emphasis).map(x => x.cd);
  return html`<div class="album"><${Cover} art=${it[0].art} name=${title}/>
      <div><h2>${title}</h2><div class="by">${join(" · ", artist, d.year)}</div>
        <div class="facts">${it.length} track${it.length > 1 ? "s" : ""} · ${long(it.reduce((a, x) => a + x.seconds, 0))}${note ? ` · ${note}` : ""}
          ${d.reading?.skips ? html`<div class="bad">${d.reading.skips} place${d.reading.skips > 1 ? "s" : ""} on the disc could not be read right</div>` : ""}
          ${pre.length ? html`<div class="bad">Pre-emphasis${pre.length < it.length ? ` on track${pre.length > 1 ? "s" : ""} ${pre.join(", ")}` : ""}: the treble is not corrected and sounds too bright</div>` : ""}</div>
        <${Whole} what=${all} name=${title} all="Play CD" onPlay=${() => play("all", all)} extra=${open}/></div></div>
    <div class="rows">${it.map(x => { const on = p.track?.id === x.id || want === x.id; return html`<div key=${x.id} role="button" tabindex="0"
        class="row ${on ? "playing" : ""}" onClick=${() => start(x)}
        onKeyDown=${e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); start(x); } }}>
      <div class="n">${on ? html`<${Icon} d=${I.play}/>` : x.cd}</div>
      <div class="main"><div>${x.title}</div>${various ? html`<div class="sub">${x.artist}</div>` : ""}</div>
      <${Adders} what=${{cd: x.cd}} name=${x.title}/><div class="d">${mmss(x.seconds)}</div></div>`; })}</div>`;
}

function Browse({ids}) {
  const id = ids[ids.length - 1], what = listing.browse(id), {data, error} = useListing(what);
  return html`${ids.length > 1 ? html`<${Path} ids=${ids}/>` : ""}
    <${List} data=${data} error=${error} what=${what} open=${x => browseUrl([...ids, x.id])} from=${{container: id, deep: ids.length > 1}}/>`;
}

function Path({ids}) {
  const tab = id => (TABS.find(t => t[1] === "#/browse/" + id) || [])[0];
  changed.use();
  return html`<div class="crumbs">${ids.map((id, i) => {
    const t = tab(id) || titles[id] || html`<${Name} id=${id}/>`;
    return i < ids.length - 1 ? html`<a key=${id} href=${browseUrl(ids.slice(0, i + 1))}>${t}</a> › ` : html`<b key=${id}>${t}</b>`; })}</div>`;
}
// a folder on the path of a bookmark, never opened here: ask its name
function Name({id}) { return useListing(listing.browse(id)).data?.title || "…"; }

function Found({q}) {
  const what = listing.search(q), {data, error} = useListing(what), last = useRef();
  if (data) last.current = data;
  // the results so far stay, dimmed, until the new ones are there
  const shown = data || (error ? null : last.current);
  return html`<div class="crumbs">${data ? `${data.total} result${data.total === 1 ? "" : "s"} for ` : "Searching "}<b>${q}</b></div>
    <div class=${data ? "" : "stale"}><${List} data=${shown} error=${error} what=${what} from=${{search: q}}/></div>`;
}

function List({data, error, what, open, from}) {
  const p = playing(status.use()), want = wanted.use();
  useScroll(!!data);
  if (!data) return error ? html`<${Failed} what="Library" error=${error} retry=${() => ask(what[0], lister(what[1]))}/>` : html`<${Loading}/>`;
  const c = data.containers, it = data.items, left = data.total - c.length - it.length;
  const covers = c.some(x => x.art || x.kind === "musicAlbum");
  const start = x => play(x.id, {...(from.search !== undefined ? {search: from.search} : {container: from.container}), item: x.id});
  // all of one album: its cover and name on top, and not again in each row
  const album = from.container && !c.length && it.length && left <= 0 && it[0].album && it.every(x => x.album === it[0].album) && it[0];
  const artist = album && it.every(x => x.artist === album.artist) ? album.artist : "";
  const alike = album && it.every(x => x.rate === album.rate && x.bits === album.bits && x.mime === album.mime);
  return html`
    ${!c.length && !it.length ? html`<div class="msg">Nothing here</div>` : ""}
    ${album ? html`<div class="album"><${Cover} art=${it.find(x => x.art)?.art} big=${cover("album", from.container, album.album)} name=${album.album}/>
      <div><h2>${album.album}</h2><div class="by">${artist || "Several artists"}</div>
        <div class="facts">${it.length} track${it.length > 1 ? "s" : ""} · ${long(it.reduce((a, x) => a + secs(x.duration), 0))} ${alike ? html`<${Badge} x=${album}/>` : ""}</div>
        <${Whole} what=${{container: from.container}} name=${album.album} all="Play album" onPlay=${() => start(it[0])}/></div></div>`
      : from.search !== undefined ? it.length ? html`<${Whole} what=${from} name=${from.search} all="Play all" onPlay=${() => start(it[0])}/>` : ""
      // not for the tabs' own lists: nobody queues "Albums"
      : from.deep && (c.length || it.length) ? html`<${Whole} what=${{container: from.container}} name=${titles[from.container] || "all"} all="Play all" onPlay=${() => play("all", {container: from.container})}/>` : ""}
    ${c.length ? covers
      ? html`<div class="grid">${c.map(x => html`<a class="card" key=${x.id} href=${open(x)} title=${x.title} onClick=${() => name(x.id, x.title)}>
          <span class="pic"><${Cover} art=${x.art} big=${x.kind === "musicAlbum" ? cover("album", x.id, x.title) : ""} name=${x.title}/><${Adders} what=${{container: x.id}} name=${x.title}/></span>
          <div class="t">${x.title || "Unknown"}</div><div class="s">${x.artist || `${x.count} items`}</div></a>`)}</div>`
      : html`<div class="rows cols">${c.map(x => html`<a class="row" key=${x.id} href=${open(x)} onClick=${() => name(x.id, x.title)}>
          <div class="main"><div>${x.title || "Unknown"}</div></div><${Adders} what=${{container: x.id}} name=${x.title || "Unknown"}/><div class="d">${x.count}</div></a>`)}</div>` : ""}
    ${it.length ? html`<div class="rows">${it.map((x, i) => { const on = isPlaying(x, p) || want === x.id; return html`<div key=${x.id} role="button" tabindex="0"
          class="row ${on ? "playing" : ""}" onClick=${() => start(x)}
          onKeyDown=${e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); start(x); } }}>
        <div class="n">${on ? html`<${Icon} d=${I.play}/>` : x.track || i + 1}</div>
        <div class="main"><div>${x.title}</div>${album ? artist ? "" : html`<div class="sub">${x.artist}</div>` : html`<div class="sub">${join(" · ", x.artist, x.album)}</div>`}</div>
        <${Adders} what=${{item: x.id}} name=${x.title}/>${alike ? "" : html`<${Badge} x=${x}/>`}<div class="d">${mmss(secs(x.duration))}</div></div>`; })}</div>` : ""}
    ${left > 0 ? html`<${More} key=${c.length + it.length} what=${what} left=${left}/>` : ""}`;
}

// play or queue everything on the page
function Whole({what, name, all, onPlay, extra}) {
  const mixed = () => play("all", {...what, shuffle: true});
  return html`<div class="whole"><button class="btn go" onClick=${() => status.get()?.queue?.shuffle ? mixed() : onPlay()}><${Icon} d=${I.play}/><span>Play<span class="more">${all.slice(4)}</span></span></button>
    <button class="btn" title="Shuffle" aria-label=${"Shuffle " + name} onClick=${mixed}><${Icon} d=${I.shuffle}/><span>Shuffle</span></button>
    <button class="btn" title="Play next" aria-label="Play next" onClick=${() => add(what, name, true)}><${Icon} d=${I.soon}/><span>Play next</span></button>
    <button class="btn" title="Add to queue" aria-label="Add to queue" onClick=${() => add(what, name, false)}><${Icon} d=${I.add}/><span>Add to queue</span></button>${extra}</div>`;
}

// loads the rest as the reader comes near the end
function More({what, left}) {
  const el = useRef(), [error, setError] = useState(null);
  const go = () => { setError(null); more(what).catch(e => setError(e.message)); };
  useEffect(() => { const o = new IntersectionObserver(e => { if (e[0].isIntersecting) { o.disconnect(); go(); } }, {rootMargin: "1200px"});
    o.observe(el.current); return () => o.disconnect(); }, []);
  return html`<div class="msg" ref=${el}>${error ? html`${error} <button class="btn" onClick=${go}>Try again</button>` : `${left} more…`}</div>`;
}

// ------------------------------------------------------------------ player ---

// Is the sound what it should be? One line; the measurements behind it open
// with a click.
function sound(s, p) {
  const o = s?.output || {}, tx = o.tx, m = s?.monitor || {}, rows = [];
  const add = (k, v, cls) => { if (v) rows.push([k, v, cls]); };
  let verdict = null;                   // [text, "ok" | "bad" | "k"]
  if (!tx && !o.bypass) return null;
  if (p.radio) {
    add("Stream", join(" · ", quality(p.radio), khz(p.radio.rate)));
    verdict = tx.rate !== p.radio.rate ? ["Resampled", "bad"] : p.radio.codec === "FLAC" ? ["✓ Lossless", "ok"] : null;
  } else if (o.bypass) { add("Source", "USB, straight to the output"); verdict = ["✓ Bit-perfect", "ok"]; }
  else if (p.spotify) {
    const q = p.spotify.quality || {}, c = p.spotify.check || {}, n = Math.max(1, Math.round((c.changed || 0) / 88200));
    add("Source", q.tier === "lossless" ? `Spotify lossless, ${khz(q.rate || 44100)} / ${q.bits || 16}-bit` : join(" ", "Spotify", q.tier));
    if (c.verdict === "partly") add("Mixed", `${n} s of this song, as with Spotify's crossfade`);
    verdict = {clean: ["✓ Bit-perfect", "ok"], partly: ["✓ Bit-perfect now", "ok"], altered: ["✗ Altered by Spotify", "bad"], checking: ["Checking…", "k"]}[c.verdict];
  } else if (p.cd) {
    add("Source", "Audio CD, 44.1 kHz / 16-bit");
    if (p.track.emphasis) add("Pre-emphasis", "not corrected: the treble sounds too bright", "bad");
    verdict = tx.rate !== 44100 ? ["Resampled", "bad"] : ["✓ Lossless", "ok"];
  } else if (p.airplay) add("Source", "AirPlay, 44.1 kHz / 16-bit");
  else if (p.track && o.source === "upnp") {
    const v = m.track?.title === p.title ? m.track : {}, src = v.source || {};
    add("File", join(" · ", (src.format || "").toUpperCase(), khz(p.track.rate)) + (src.bits ? ` / ${src.bits}-bit` : ""));
    if (tx.rate !== p.track.rate) verdict = ["Resampled", "bad"];
    else if (v.state === "verified") { verdict = ["✓ Bit-perfect", "ok"]; add("Checked", "every sample, against the file"); }
    else if (v.state === "mismatch") { verdict = ["✗ Not bit-perfect", "bad"]; add("Checked", "differs from the file", "bad"); }
    else if (["waiting", "hashing", "playing"].includes(v.state)) {
      verdict = m.last?.state === "verified" ? ["✓ Bit-perfect so far", "ok"] : ["Checking…", "k"];
      add("Checked", "this track at its end" + (m.last?.state === "verified" ? "; the last one was bit-perfect" : ""));
    } else verdict = ["✓ Native rate", "ok"];
  } else if (!o.source) return null;
  else add("Source", {spdif: "USB", h1: "USB", bt: "Bluetooth"}[o.source] || o.source);
  // spdifmon: what the S/PDIF output really carries
  if (tx) add("Output", khz(tx.rate));
  if (m.locked) {
    add("Measured", (m.rate ? m.rate.toFixed(2) + " Hz" : "?") + (m.dop ? ", DoP" : m.bits ? `, ${m.bits}-bit` : ""));
    // the channel status tells the DAC another rate than it gets
    if (m.announced_ok === false && m.announced?.rate) { add("Announced", khz(m.announced.rate) + ": wrong", "bad"); verdict = ["✗ Wrong rate announced", "bad"]; }
  }
  const rate = khz(tx?.rate || m.nominal), bits = m.dop ? "DSD" : p.spotify?.quality?.bits || (m.track?.title === p.title && m.track?.source?.bits) || m.bits;
  return {verdict, facts: rate && rate + (bits === "DSD" ? " / DSD" : bits ? ` / ${bits}-bit` : ""), rows};
}

function Sound({s, p}) {
  const [open, setOpen] = useState(false), box = useRef(), q = sound(s, p);
  useLayoutEffect(() => { if (!open) return;     // at once: a quick click must not slip through
    const f = e => { if (e.key === "Escape" || (e.type === "pointerdown" && !box.current?.contains(e.target))) setOpen(false); };
    addEventListener("pointerdown", f); addEventListener("keydown", f);
    return () => { removeEventListener("pointerdown", f); removeEventListener("keydown", f); }; }, [open]);
  if (!q || !p.on) return html`<div class="sound"></div>`;
  return html`<div class="sound" ref=${box}>
    <button aria-expanded=${open} title="How this is measured" onClick=${() => setOpen(!open)}>
      ${q.verdict ? html`<span class=${q.verdict[1]}>${q.verdict[0]}</span>` : ""}<span class="k">${q.facts}</span></button>
    ${open ? html`<dl>${q.rows.map(([k, v, cls]) => html`<dt key=${k}>${k}</dt><dd class=${cls || ""}>${v}</dd>`)}</dl>` : ""}</div>`;
}

const control = action => async () => {
  try { const r = await api("/api/control", {action}); if (r.undo) say("Stopped, and the queue is empty", r.undo); } catch (e) { say("The player didn't take that: " + e.message); }
  setTimeout(poll.now, 400); queueChanged(); };
async function star() {
  try { const r = await api("/api/star", {}); if (!r.added) say("Already starred"); }
  catch (e) { say("Nothing to star: " + e.message); return; }
  poll.now(); ask("starred", () => api("/api/starred")); }

// Keeping a song of the radio. The box says which it still has from the
// beginning; stations that don't say when a song begins offer the last minutes.
const getKeep = () => api("/api/keep"), getKept = () => api("/api/kept");
const keepable = (title, artist) => { const c = cache.get("keep");
  return c?.data && !c.error ? c.data.songs.find(x => x.title === title && (x.artist || "") === (artist || "")) : null; };
const keepWord = {kept: "Kept", waiting: "Being kept: waits for the end of the song"};
async function keep(body, what) {
  try {
    const r = await api("/api/keep", body);
    say(!r.added ? "Already kept" : body.minutes ? `Keeping ${what}` : what?.late ? "Kept from where the box tuned in: the beginning is missing"
      : `“${body.title}” will be under Kept once it has ended`);
  } catch (e) { say("Not kept: " + e.message); }
  ask("keep", getKeep); ask("kept", getKept); }

function Keep({p}) {
  changed.use();
  const [open, setOpen] = useState(false), c = cache.get("keep"), k = c?.data;
  useEffect(() => { if (open) { const t = setTimeout(() => setOpen(false), 8000); return () => clearTimeout(t); } }, [open]);
  if (!p.radio || !k || c.error || k.station !== p.radio.id) return "";
  const x = keepable(p.title, p.artist);
  if (k.timed) return html`<button key="keep" class="keep ${x?.state ? "on" : ""} ${x?.state === "waiting" ? "waits" : ""}" disabled=${!x || x.state}
    title=${!x ? "Nothing to keep right now" : keepWord[x.state] || "Keep this song"} aria-label=${keepWord[x?.state] || "Keep this song"}
    onClick=${() => keep({title: x.title, artist: x.artist}, x)}><${Icon} d=${I.keep}/></button>`;
  return html`<span key="keep" class="keepmenu"><button class="keep" title="Keep the last minutes" aria-label="Keep the last minutes" aria-expanded=${open}
      onClick=${() => setOpen(!open)}><${Icon} d=${I.keep}/></button>${open ? html`<span class="pick">${[5, 10, 15].map(n =>
      html`<button key=${n} disabled=${k.minutes < n - .5 && !(n === 5 && k.minutes >= 1)} onClick=${() => { setOpen(false); keep({minutes: n}, `the last ${Math.min(n, Math.ceil(k.minutes))} minutes`); }}>Last ${n} min</button>`)}</span>` : ""}</span>`;
}

const gb = n => n < 1e9 ? Math.max(1, Math.round(n / 1e6)) + " MB" : (n / 1e9).toFixed(1) + " GB";
function Kept() {
  const p = playing(status.use()), {data: k, error} = useData("kept", getKept, 0);
  useEffect(() => { const t = every(async () => { await ask("kept", getKept); return 15000; }); return () => t.stop(); }, []);
  useScroll(!!k);
  if (!k) return error ? html`<${Failed} what="Kept songs" error=${error} retry=${() => ask("kept", getKept)}/>` : html`<${Loading}/>`;
  const go = id => play("kept/" + id, {kept: id}), lost = k.troubles.filter(x => Date.now() / 1000 - x.at < 3600);
  const remove = async x => { try { await api("/api/unkeep", {id: x.id}); } catch (e) { say(e.message); } ask("kept", getKept); ask("keep", getKeep); };
  const notes = lost.map(x => html`<div class="msg bad" key=${x.at}>“${x.title}” was not kept: ${x.why}</div>`);
  if (!k.items.length) return html`${notes}<div class="msg">Nothing kept yet. While a radio station plays, the arrow beside ☆ keeps the song, from its beginning.</div>`;
  return html`${notes}<div class="starbar"><span class=${k.bytes > .9 * k.full ? "bad" : ""}>${k.items.length} song${k.items.length > 1 ? "s" : ""}, ${gb(k.bytes)} of ${gb(k.full)}${
      k.bytes >= k.full ? ": full, delete some to keep more" : k.bytes > .9 * k.full ? ": nearly full" : ""}</span>
      <button class="btn" onClick=${() => go("")}>Play all</button></div>
    <div class="rows stars kept">${k.items.map(x => { const on = p.track?.id === "kept/" + x.id;
      return html`<div class="row ${on ? "playing" : ""}" key=${x.id} role="button" tabindex="0" onClick=${() => go(x.id)}
          onKeyDown=${e => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); go(x.id); } }}>
        <${Cover} art=${x.art ? `/api/kept/${x.id}/art` : ""} name=${x.title} cls="thumb"/>
        <div class="main"><div>${x.title}</div>
          <div class="sub">${join(" · ", x.artist, x.album, x.year)}</div>
          <div class="sub">${join(" · ", x.station, when(x.at), mmss(x.seconds), quality(x), gb(x.bytes))}${x.missing.length ? html` · <span class="bad">the ${x.missing.join(" and the ")} is missing</span>` : ""}</div></div>
        <div class="acts" onClick=${e => e.stopPropagation()}>
          <a href=${`/api/kept/${x.id}/song?save=1`} download title="Save the file on this device">Download</a>
          <${Sure} title="Delete" onYes=${() => remove(x)}>✕</${Sure}></div></div>`; })}</div>`;
}

async function seek(p, time) {
  Object.assign(clock, {base: time, at: performance.now() / 1000, from: null});
  try { await api("/api/control", {action: "seek", time}); } catch (e) { say("Could not jump there: " + e.message); }
  setTimeout(poll.now, 700); }

// the time line; for tracks of the library also a place to jump from
function Time({p}) {
  const [, tick] = useState(0), can = !!p.track && p.duration > 0;
  useEffect(() => { if (p.state !== "PLAYING" || p.radio) return;
    const t = setInterval(() => { if (!document.hidden) tick(n => n + 1); }, 500); return () => clearInterval(t); }, [p.state, p.title]);
  if (!p.on || (p.airplay && !p.duration)) return html`<div class="time"></div>`;
  if (p.radio) return html`<div class="time"><span class="live">LIVE</span><span class="q">${quality(p.radio)}</span></div>`;
  const now = elapsed(p), part = p.duration ? 100 * now / p.duration : 0;
  return html`<div class="time"><span>${mmss(now) || "0:00"}</span>
    <div class="bar ${can ? "can" : ""}" role=${can ? "slider" : "progressbar"} tabindex=${can ? 0 : undefined} aria-label="Position"
      aria-valuemin="0" aria-valuemax=${Math.round(p.duration)} aria-valuenow=${Math.round(now)}
      onClick=${e => { if (!can) return; const b = e.currentTarget.getBoundingClientRect(); seek(p, Math.max(0, Math.min(p.duration - 1, (e.clientX - b.left) / b.width * p.duration))); }}
      onKeyDown=${e => { const d = {ArrowLeft: -10, ArrowRight: 10}[e.key]; if (can && d) { e.preventDefault(); seek(p, Math.max(0, Math.min(p.duration - 1, now + d))); } }}>
      <i><b style=${{width: part + "%"}}></b></i></div>
    <span>${mmss(p.duration)}</span></div>`;
}

function Controls({s, p}) {
  const far = p.airplay && !p.airplay.remote;   // the sender didn't say how to reach it
  const go = p.state === "PLAYING", b = (cls, t, d, f, off) =>
    html`<button key=${t} class=${cls} title=${off ? "Use your phone for AirPlay" : t} aria-label=${t} disabled=${off} onClick=${f}><${Icon} d=${d}/></button>`;
  return html`<div class="ctl">
    ${b("star" + (s?.starred ? " on" : ""), s?.starred ? "Starred" : "Star this song", I.star, star)}
    <${Keep} p=${p}/>
    ${b("prev", "Previous", I.prev, control("prev"), far)}
    ${b("main", go ? "Pause" : "Play", go ? I.pause : I.play, control(go ? "pause" : "resume"), far)}
    ${b("next", "Next", I.next, control("next"), far)}
    ${b("stop", "Stop", I.stop, control("stop"), far)}
  </div>`;
}

const openNow = () => { if (route.get().page === "now") history.length > 1 ? history.back() : location.hash = "#/radio"; else location.hash = "#/now"; };
function Player() {
  const s = status.use(), p = playing(s), q = s?.queue || {}, left = q.length ? q.length - q.pos - 1 : 0;
  // what can be kept: looked at only while a station plays, and never waited for
  useEffect(() => { if (!p.radio) return;
    const t = every(async () => { await ask("keep", getKeep); return cache.get("keep")?.error ? 60000 : 10000; }); return () => t.stop(); }, [p.radio?.id, p.title]);
  return html`<div class="np ${p.on ? "" : "idle"}">
    <button class="what" title="Now playing" onClick=${openNow}>
      <${Cover} art=${p.art} big=${p.big} name=${p.on ? p.album || p.title : ""}/>
      <span class="info"><span class="t">${p.on ? p.title : q.waiting || "Nothing playing"}</span>
        <span class="s">${p.on ? join(" · ", p.artist, p.album) : q.waiting ? "Waiting in the queue: press Play" : ""}</span></span></button>
    <div class="mid"><${Controls} s=${s} p=${p}/><${Time} p=${p}/></div>
    <div class="right"><${Sound} s=${s} p=${p}/><${Shuffle} on=${q.shuffle}/><button class="tolist" title="The queue" aria-label=${`The queue, ${left} to come`} onClick=${openNow}><${Icon} d=${I.list}/>${left > 0 ? html`<b>${left}</b>` : ""}</button></div></div>`;
}

// the switch: what's to come in random order, or as listed
function Shuffle({on, word}) {
  return html`<button class=${`${word ? "btn" : "tolist"} mix ${on ? "on" : ""}`} aria-pressed=${!!on} title=${on ? "Shuffle is on" : "Shuffle is off"} aria-label="Shuffle"
    onClick=${async () => { await edit({shuffle: !on}); say(on ? "Shuffle off: in the usual order" : "Shuffle on: in random order"); }}><${Icon} d=${I.shuffle}/>${word ? "Shuffle" : ""}</button>`;
}

// The queue: click plays, the grip drags, ✕ removes. While dragging, rows only
// glide aside (moved in the page, the grip would lose the pointer).
function Queue({q}) {
  const want = wanted.use(), [drag, setDrag] = useState(null), items = q.items;
  const first = items.findIndex(i => i.pos > q.pos);          // nothing goes before the current track
  const y = e => e.clientY + scrollY;
  const grab = (e, x) => {
    e.preventDefault(); e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId);
    const from = items.indexOf(x); setDrag({qid: x.qid, from, to: from, y0: y(e), dy: 0, h: e.currentTarget.closest(".row").offsetHeight}); };
  const move = e => { if (!drag) return;
    if (e.clientY < 90) scrollBy(0, -14); else if (e.clientY > innerHeight - 90) scrollBy(0, 14);
    const dy = Math.max((first - drag.from) * drag.h, Math.min((items.length - 1 - drag.from) * drag.h, y(e) - drag.y0));
    setDrag({...drag, dy, to: drag.from + Math.round(dy / drag.h)}); };
  const drop = e => { if (!drag) return;
    const {from, to} = drag;
    if (from !== to && e.type === "pointerup") {
      const l = [...items], [x] = l.splice(from, 1); l.splice(to, 0, x);
      put("queue", {...cache.get("queue"), data: {...q, items: l.map((x, i) => ({...x, pos: items[i].pos}))}});
      edit({move: x.qid, before: l[to + 1]?.qid ?? null});
    }
    setDrag(null); };
  const shift = i => !drag ? "" : i === drag.from ? `translateY(${drag.dy}px)` : i > drag.from && i <= drag.to ? `translateY(${-drag.h}px)`
    : i < drag.from && i >= drag.to ? `translateY(${drag.h}px)` : "";
  const step = (x, d) => { const to = items.indexOf(x) + d; if (to < first || to >= items.length) return;
    edit({move: x.qid, before: items[d < 0 ? to : to + 1]?.qid ?? null}); };
  const go = x => play("q" + x.qid, {queue: x.qid});
  return html`<div class="rows ${drag ? "dragging" : ""}">${items.map((x, i) => { const mine = x.pos === q.pos; return html`<div key=${x.qid} role="button" tabindex="0"
      class="row ${mine ? "playing" : x.pos < q.pos ? "past" : ""} ${drag?.qid === x.qid ? "drag" : ""}" style=${{transform: shift(i)}} onClick=${() => go(x)}
      onKeyDown=${e => { if (e.target !== e.currentTarget) return; if (e.key === "Enter") go(x);
        if (e.altKey && ["ArrowUp", "ArrowDown"].includes(e.key) && x.pos > q.pos) { e.preventDefault(); step(x, e.key === "ArrowUp" ? -1 : 1); } }}>
    <div class="n">${mine || want === "q" + x.qid ? html`<${Icon} d=${I.play}/>` : x.pos + 1}</div>
    <div class="main"><div>${x.title}</div><div class="sub">${join(" · ", x.artist, x.album)}</div></div><div class="d">${mmss(secs(x.duration))}</div>
    ${x.pos > q.pos ? html`<button class="x" title="Remove" aria-label=${"Remove " + x.title} onClick=${e => { e.stopPropagation(); edit({remove: x.qid}); }}>✕</button>
      <span class="grip" title="Drag to move" onPointerDown=${e => grab(e, x)} onPointerMove=${move} onPointerUp=${drop} onPointerCancel=${drop} onClick=${e => e.stopPropagation()}><${Icon} d=${I.grip}/></span>` : html`<span class="nogrip"></span>`}</div>`; })}</div>`;
}

// The last songs played, whatever the source. The box forgets them at a restart.
const getRecent = () => api("/api/recent");
const clockTime = t => { const d = new Date(t * 1000);
  return d.toDateString() === new Date().toDateString() ? d.toLocaleTimeString([], {timeStyle: "short"}) : when(t); };
function Recent({list}) {
  changed.use();
  const mark = async x => {
    try { const r = await api("/api/star", {recent: x.id}); say(r.added ? `“${x.title}” starred` : "Already starred"); } catch (e) { say("Not starred: " + e.message); }
    ask("recent", getRecent); ask("starred", () => api("/api/starred")); poll.now(); };
  return html`<section class="recent"><div class="qhead"><span class="rgroup">Recently played</span></div>
    <div class="rows">${list.map(x => html`<div class="row" key=${x.id}>
      <${Cover} art=${x.art} name=${x.title} cls="thumb"/>
      <div class="main"><div>${x.title}</div><div class="sub">${join(" · ", x.artist, x.album)}</div>
        <div class="sub">${join(" · ", x.source === "Radio" ? x.station : x.source, clockTime(x.at))}</div></div>
      <button class="star ${x.starred ? "on" : ""}" disabled=${x.starred} title=${x.starred ? "Starred" : "Star this song"} aria-label=${`${x.starred ? "Starred" : "Star"}: ${x.title}`}
        onClick=${() => mark(x)}><${Icon} d=${I.star}/></button>${(k => k ? html`<button class="star ${k.state ? "on" : ""}" disabled=${!!k.state} title=${keepWord[k.state] || "Keep this song"}
        aria-label=${`${keepWord[k.state] || "Keep"}: ${x.title}`} onClick=${() => keep({title: x.title, artist: x.artist || ""}, k)}><${Icon} d=${I.keep}/></button>` : "")(x.source === "Radio" && keepable(x.title, x.artist))}</div>`)}</div></section>`;
}

function Now() {
  const s = status.use(), p = playing(s), {data: q} = useData("queue", getQueue, 0), sq = s?.queue || {};
  useEffect(() => { ask("queue", getQueue); }, [sq.rev, sq.pos]);
  const {data: recent} = useData("recent", getRecent, 0), past = recent?.length > 0;
  useEffect(() => { ask("recent", getRecent); }, [s?.recent, s?.starred]);
  useScroll(true);
  const art = p.spotify?.art_large || p.art;
  return html`${art || p.big ? html`<div class="tint" key="tint" style=${bg(p.big, art)}></div>` : ""}<button class="back" onClick=${openNow}>← Back</button><div class="now">
    <section class="big"><${Cover} art=${art} big=${p.big} name=${p.on ? p.album || p.title : "♪"}/>
      <h2>${p.on ? p.title : sq.waiting || "Nothing playing"}</h2><div class="by">${join(" · ", p.artist, p.album)}</div>
      <${Time} p=${p}/><${Controls} s=${s} p=${p}/><${Sound} s=${s} p=${p}/></section>
    <div class="side ${past || q?.length > (p.radio ? 1 : 0) ? "" : "empty"}">
    ${q?.length > (p.radio ? 1 : 0) ? html`<section class="queue"><div class="qhead"><span class="rgroup">${q.pos < 0 ? `Queue: ${q.length} waiting` : `Queue: ${q.pos + 1} of ${q.length}`}</span>
      <span>${past && q.items.length > 8 ? html`<button class="btn" title="Recently played" onClick=${() => document.querySelector(".recent").scrollIntoView({behavior: "smooth", block: "center"})}>Recent ↓</button>` : ""}<${Shuffle} on=${sq.shuffle} word/>${q.length - q.pos > 1 ? html`<button class="btn" onClick=${() => edit({clear: true})}>Clear</button>` : ""}</span></div>
      <${Queue} q=${q}/>${q.length > q.items.at(-1).pos + 1 ? html`<div class="msg">and ${q.length - q.items.at(-1).pos - 1} more</div>` : ""}</section>`
      : html`<section class="queue empty"><div class="msg">The queue is empty. Add songs, albums or folders with +.</div>
        <button class="btn mix" onClick=${() => play("all", {container: ALL, shuffle: true})}><${Icon} d=${I.shuffle}/>Shuffle all music</button></section>`}
    ${past ? html`<${Recent} list=${recent}/>` : ""}</div>
  </div>`;
}

function Toast() { const t = toast.use(); return t ? html`<div class="toast" role="status">${t.text}${t.undo ? html`<button onClick=${() => { toast.set(null); edit({undo: t.undo}); }}>Undo</button>` : ""}</div>` : null; }

function App() {
  const r = route.use();
  useEffect(() => { document.title = join(" · ", {radio: "Radio", now: "Now playing", starred: "Starred", kept: "Kept", cd: "CD", search: r.q && `“${r.q}”`,
    browse: r.ids && (titles[r.ids.at(-1)] || "Library")}[r.page], "AudioOne"); });
  const page = r.page === "browse" ? html`<${Browse} key=${r.ids.join("/")} ids=${r.ids}/>`
    : r.page === "search" ? html`<${Found} key="search" q=${r.q}/>`
    : r.page === "now" ? html`<${Now} key="now"/>`
    : r.page === "cd" ? html`<${Cd} key="cd"/>`
    : r.page === "kept" ? html`<${Kept} key="kept"/>`
    : r.page === "starred" ? html`<${Starred} key="starred"/>` : html`<${Radio} key="radio"/>`;
  return html`<${Header}/><main class=${"p-" + r.page}>${page}</main><${Player}/><${Toast}/>`;
}

render(html`<${App}/>`, document.getElementById("app"));
