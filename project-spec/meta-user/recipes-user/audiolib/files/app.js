// The library page. Three rules keep it from flickering or jumping:
// - the address (#/...) says which page is open, so Back, reload and
//   bookmarks work;
// - every answer of the box is filed under what was asked (cache), and a page
//   draws only what is filed under its own address: a late answer for a page
//   already left can't show up on another;
// - Preact changes only the elements that differ, so a new song touches the
//   player and two rows, not the page.
import {html, render, useState, useEffect, useLayoutEffect, useRef} from "/preact.js";

const TABS = [["Radio", "#/radio"], ["★ Starred", "#/starred"], ["Albums", "#/browse/1$7"],
              ["Artists", "#/browse/1$6"], ["Genres", "#/browse/1$5"], ["Folders", "#/browse/1$14"],
              ["Playlists", "#/browse/1$F"], ["All tracks", "#/browse/1$4"]];
const FRESH_MS = 60000;                 // a listing this young isn't asked again

// ---------------------------------------------------------------- helpers ---

const secs = t => (t || "").split(":").reduce((a, b) => a * 60 + (+b || 0), 0);
const mmss = n => { n = Math.floor(n); const h = Math.floor(n / 3600), m = Math.floor(n % 3600 / 60);
  return n > 0 ? (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(n % 60).padStart(2, "0") : ""; };
const khz = r => r ? (r % 1000 ? (r / 1000).toFixed(1) : r / 1000) + " kHz" : "";
const bg = u => u ? {backgroundImage: `url(${JSON.stringify(u)})`} : {backgroundImage: ""};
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
function say(text) { toast.set(text); clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.set(null), 5000); }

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
  return {page: page === "starred" ? "starred" : "radio"};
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
  const sp = s.spotify || {}, so = (s.output || {}).source;
  // Spotify (Soloist): while it holds the output, or plays, or is paused
  // and nothing else does
  if (sp.title && (so === "spotify" || (!so && sp.active && ["playing", "paused"].includes(sp.status))))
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
  return {on: !!t.title, state: s.state, track: t, title: t.title, artist: t.artist, album: t.album, art: t.art,
    time: secs(s.time), duration: secs(s.duration)};
}
// both the title and, where known, artist and album: "Intro" is on many albums
const isPlaying = (x, p) => !!p.track && x.title === p.title &&
  (!x.artist || !p.artist || x.artist === p.artist) && (!x.album || !p.album || x.album === p.album);

async function play(want, body) {
  if (wanted.get()) return;             // one at a time: impatient clicks would restart it
  wanted.set(want);
  clearTimeout(wantedTimer);
  try { await api("/api/play", body); wantedTimer = setTimeout(() => wanted.set(null), 1500); setTimeout(poll.now, 700); }
  catch (e) { wanted.set(null); say("Could not play: " + e.message); }
}

// ------------------------------------------------------------------- parts ---

const Icon = ({d}) => html`<svg viewBox="0 0 24 24" aria-hidden="true"><path d=${d}/></svg>`;
const I = {
  star: "M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4L2.8 9.5l6.4-.8z",
  prev: "M6 5h2.2v14H6zM20 5.6v12.8a.8.8 0 0 1-1.2.7L9.6 12.7a.8.8 0 0 1 0-1.4l9.2-6.4a.8.8 0 0 1 1.2.7z",
  next: "M15.8 5H18v14h-2.2zM4 5.6v12.8a.8.8 0 0 0 1.2.7l9.2-6.4a.8.8 0 0 0 0-1.4L5.2 4.9a.8.8 0 0 0-1.2.7z",
  stop: "M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z",
  play: "M8 5.1v13.8a.9.9 0 0 0 1.4.8l10.6-6.9a.9.9 0 0 0 0-1.6L9.4 4.3A.9.9 0 0 0 8 5.1z",
  pause: "M6.2 5h1.8a1.2 1.2 0 0 1 1.2 1.2v11.6A1.2 1.2 0 0 1 8 19H6.2A1.2 1.2 0 0 1 5 17.8V6.2A1.2 1.2 0 0 1 6.2 5zM16 5h1.8A1.2 1.2 0 0 1 19 6.2v11.6a1.2 1.2 0 0 1-1.2 1.2H16a1.2 1.2 0 0 1-1.2-1.2V6.2A1.2 1.2 0 0 1 16 5z"};

const Loading = () => html`<div class="msg wait">Loading…</div>`;
const Failed = ({what, error, retry}) => html`<div class="msg">${what} unavailable: ${error}
  <div><button class="btn" onClick=${retry}>Try again</button></div></div>`;

function Badge({rate, bits}) {
  if (!rate) return null;
  const cls = rate >= 176400 ? "ultra" : rate > 48000 ? "hires" : "";
  return html`<span class="badge ${cls}">${khz(rate)}${bits ? ` / ${bits}-bit` : ""}</span>`;
}

function Header() {
  const r = route.use(), s = status.use(), off = offline.use();
  const root = r.page === "browse" ? "#/browse/" + r.ids[0] : "#/" + r.page;
  return html`<header>
    <div class="top">
      <h1>AudioOne <small class=${off ? "bad" : ""}>${off ? "not answering" : s?.server || "library"}</small></h1>
      <${Search}/>
      <a class="link" href="/status">Status</a>
    </div>
    <nav>${TABS.map(([t, url]) => html`<a key=${url} href=${url} class=${url === root ? "on" : ""} onClick=${again}>${t}</a>`)}</nav>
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
  return groups.map((g, i) => html`<section key=${g}><h2 class="rgroup">${g}</h2>
    <div class="rgrid ${i ? "" : "big"}">${list.filter(r => r.group === g).map(r => {
      const n = r.now || {}, on = p.radio?.id === r.id, soon = wanted.get() === r.id;
      return html`<button key=${r.id} class="radio ${on || soon ? "on" : ""}" onClick=${() => play(r.id, {radio: r.id})}>
        <span class="art" style=${bg(n.art)}>${n.art ? "" : r.name}</span>
        <span class="txt"><span class="n">${r.name}${on ? html`<span class="live">ON AIR</span>` : soon ? html`<span class="live soon">STARTING</span>` : ""}</span>
          <span class="w">${join(" – ", n.artist, n.title) || "\u00a0"}</span>
          <span class="q">${quality(r)} · ${khz(r.rate)}</span></span></button>`; })}</div></section>`);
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
        <div class="thumb" style=${bg(x.art)}>${x.art ? "" : "★"}</div>
        <div class="main"><div>${x.title}</div>
          <div class="sub">${join(" · ", x.artist, x.album, x.year)}</div>
          <div class="sub">${join(" · ", x.source === "Radio" ? x.station : x.source, when(x.at))}</div>
          ${v?.title ? html`<div class="prev">Starred right after a change: meant <button
            onClick=${() => change("/api/starred/swap", x)}>${join(" – ", v.artist, v.title)}</button>?</div>` : ""}</div>
        <div class="acts">
          <a href=${searchUrl(x.title)} title="Search the library">Library</a>
          <a href=${"https://duckduckgo.com/?q=" + encodeURIComponent(q)} target="_blank" rel="noopener" title="Search the web">Web</a>
          <button title="Remove" onClick=${() => confirm(`Remove “${x.title}”?`) && change("/api/unstar", x)}>✕</button></div></div>`; })}</div>`;
}

function Browse({ids}) {
  const id = ids[ids.length - 1], what = listing.browse(id), {data, error} = useListing(what);
  return html`${ids.length > 1 ? html`<${Path} ids=${ids}/>` : ""}
    <${List} data=${data} error=${error} what=${what} open=${x => browseUrl([...ids, x.id])} from=${{container: id}}/>`;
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
  const start = x => play(x.id, {...from, item: x.id});
  return html`
    ${!c.length && !it.length ? html`<div class="msg">Nothing here</div>` : ""}
    ${c.length ? covers
      ? html`<div class="grid">${c.map(x => html`<a class="card" key=${x.id} href=${open(x)} onClick=${() => name(x.id, x.title)}>
          <div class="art" style=${bg(x.art)}>${x.art ? "" : "♪"}</div>
          <div class="t">${x.title}</div><div class="s">${x.artist || `${x.count} items`}</div></a>`)}</div>`
      : html`<div class="rows">${c.map(x => html`<a class="row" key=${x.id} href=${open(x)} onClick=${() => name(x.id, x.title)}>
          <div class="main"><div>${x.title}</div></div><div class="d">${x.count}</div></a>`)}</div>` : ""}
    ${it.length ? html`<div class="rows">${it.map((x, i) => html`<div key=${x.id} role="button" tabindex="0"
          class="row ${isPlaying(x, p) || want === x.id ? "playing" : ""}" onClick=${() => start(x)}
          onKeyDown=${e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); start(x); } }}>
        <div class="n">${x.track || i + 1}</div>
        <div class="main"><div>${x.title}</div><div class="sub">${join(" · ", x.artist, x.album)}</div></div>
        <${Badge} rate=${x.rate} bits=${x.bits}/><div class="d">${mmss(secs(x.duration))}</div></div>`)}</div>` : ""}
    ${left > 0 ? html`<${More} key=${c.length + it.length} what=${what} left=${left}/>` : ""}`;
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

// where the sound comes from and whether it leaves unchanged
function Chain({s, p}) {
  const o = s?.output || {}, tx = o.tx, m = s?.monitor || {}, out = [];
  const k = t => html`<span class="k">${t}</span>`, ok = t => html`<span class="ok">${t}</span>`, bad = t => html`<span class="bad">${t}</span>`;
  if (p.radio && tx) out.push(html`${k("Stream")} ${p.radio.codec} ${khz(p.radio.rate)} → ${k("Out")} ${khz(tx.rate)} ${
      tx.rate === p.radio.rate ? ok("✓ native rate" + (p.radio.codec === "FLAC" ? ", lossless" : "")) : bad("resampled")}`);
  else if (o.bypass) out.push(html`${k("Output")} USB S/PDIF bypass ${ok("bit-perfect")}`);
  else if (p.spotify) {
    const q = p.spotify.quality || {}, v = (p.spotify.check || {}).verdict;
    out.push(html`${k("Spotify")} ${q.tier === "lossless" ? `lossless ${q.bits || 16}-bit ${khz(q.rate || 44100)}` : q.tier || ""}${
      tx ? html` → ${k("Out")} ${khz(tx.rate)}` : ""} ${v === "clean" ? ok("✓ bit-perfect") : v === "altered" ? bad("✗ altered") : v === "checking" ? k("checking…") : ""}`);
  } else if (p.on && p.track && o.source === "upnp" && tx) out.push(html`${k("Track")} ${khz(p.track.rate)} → ${k("Out")} ${khz(tx.rate)} ${
      tx.rate === p.track.rate ? ok("✓ native rate") : bad("resampled")}`);
  else if (o.source && tx) out.push(html`${k("Output")} ${o.source} · ${khz(tx.rate)}`);
  // spdifmon: what the S/PDIF output really carries, and the verdict
  if (m.locked && (p.on || o.source)) {
    const v = m.track || {}, mine = o.source === "upnp" && p.track && v.title === p.title;
    out.push(html`${out.length ? " · " : ""}${k("Wire")} ${m.rate ? m.rate.toFixed(2) + " Hz" : "?"}${m.dop ? " · DoP" : m.bits ? ` · ${m.bits}-bit` : ""} ${
      // the channel status tells the DAC another rate than it gets
      m.announced_ok === false && m.announced?.rate ? bad(`announced as ${khz(m.announced.rate)} `) : ""}${
      !mine ? "" : v.state === "verified" ? ok("✓ bit-perfect, verified against the file")
      : v.state === "mismatch" ? bad("✗ not bit-perfect")
      : ["waiting", "hashing", "playing"].includes(v.state)
        ? k("checking…" + (m.last?.state === "verified" ? " (last track ✓ bit-perfect)" : "")) : ""}`);
  }
  return html`<div class="chain">${out}</div>`;
}

const control = action => async () => {
  try { await api("/api/control", {action}); } catch (e) { say("The player didn't take that: " + e.message); }
  setTimeout(poll.now, 400); };
async function star() {
  try { const r = await api("/api/star", {}); if (!r.added) say("Already starred"); }
  catch (e) { say("Nothing to star: " + e.message); return; }
  poll.now(); ask("starred", () => api("/api/starred")); }

function Player() {
  const s = status.use(), p = playing(s), go = p.state === "PLAYING", b = (cls, t, d, f) =>
    html`<button class=${cls} title=${t} aria-label=${t} onClick=${f}><${Icon} d=${d}/></button>`;
  const width = p.radio ? 100 : p.on && p.duration ? Math.min(100, 100 * p.time / p.duration) : 0;
  return html`<div class="np">
    <div class="art" style=${bg(p.art)}>${p.art ? "" : "♪"}</div>
    <div class="info">
      <div class="t">${p.on ? p.title : "Nothing playing"}</div>
      <div class="s">${join(" · ", p.artist, p.album)}</div>
      <div class="bar"><i key=${p.title} style=${{width: width + "%"}}></i></div>
      <div class="times"><span>${p.radio ? html`<span class="live">LIVE</span>` : p.on ? mmss(p.time) || "0:00" : ""}</span>
        <span>${p.radio ? quality(p.radio) : p.on ? mmss(p.duration) : ""}</span></div>
    </div>
    <div class="ctl">
      ${b("star" + (s?.starred ? " on" : ""), s?.starred ? "Starred" : "Star this song", I.star, star)}
      ${b("", "Previous", I.prev, control("prev"))}
      ${b("main", go ? "Pause" : "Play", go ? I.pause : I.play, control(go ? "pause" : "resume"))}
      ${b("", "Stop", I.stop, control("stop"))}
      ${b("", "Next", I.next, control("next"))}
    </div>
    <${Chain} s=${s} p=${p}/></div>`;
}

function Toast() { const t = toast.use(); return t ? html`<div class="toast" role="status">${t}</div>` : null; }

function App() {
  const r = route.use();
  useEffect(() => { document.title = join(" · ", {radio: "Radio", starred: "Starred", search: r.q && `“${r.q}”`,
    browse: r.ids && (titles[r.ids.at(-1)] || "Library")}[r.page], "AudioOne"); });
  const page = r.page === "browse" ? html`<${Browse} key=${r.ids.join("/")} ids=${r.ids}/>`
    : r.page === "search" ? html`<${Found} key="search" q=${r.q}/>`
    : r.page === "starred" ? html`<${Starred} key="starred"/>` : html`<${Radio} key="radio"/>`;
  return html`<${Header}/><main>${page}</main><${Player}/><${Toast}/>`;
}

render(html`<${App}/>`, document.getElementById("app"));
