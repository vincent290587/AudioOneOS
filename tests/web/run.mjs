// The library page in a real browser (headless Chrome) against a made-up box
// whose answers can be slow: node tests/web/run.mjs [part of a test's name]
// Needs node 22+ and google-chrome or chromium; nothing else, no AudioOne.
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {spawn} from "node:child_process";

const FILES = process.env.AUDIOLIB_FILES || path.join(import.meta.dirname, "../../project-spec/meta-user/recipes-user/audiolib/files");
const sleep = ms => new Promise(r => setTimeout(r, ms));

// ------------------------------------------------------------ the made-up box ---

let box;
const cd = (more = {}) => ({state: "disc", id: "D", title: "The Album", artist: "The Band", year: "2004", names: "found", sure: true,
  items: [287, 240, 154].map((s, i) => ({id: "cd/D/" + (i + 1), cd: i + 1, title: "Song " + (i + 1), artist: "The Band", album: "The Album", art: "", seconds: s})), ...more});
const reset = () => box = {recent: [], lists: [], queue: {pos: -1, length: 0, items: []}, delay: {}, posts: [], gets: [], fail: {}, status: song("Nothing yet", "STOPPED"),
  radios: ["fip", "nts1", "rp"].map(id => ({id, group: id === "rp" ? "Paradise" : "Live", name: id.toUpperCase(), codec: "AAC",
    kbps: 192, rate: 48000, now: {title: "Song on " + id, artist: "Someone"}, pending: false}))};
const song = (title, state = "PLAYING", more = {}) => ({state, time: "0:00:20", duration: "0:03:00", server: "Testlib",
  track: {title, artist: "Artist", album: "Album 3", art: "", rate: 44100, bits: 16}, queue: {pos: 0, length: 9},
  output: {source: "upnp", tx: {rate: 44100}}, monitor: {}, spotify: {}, starred: false, ...more});
const tracks = (n, what, start) => Array.from({length: Math.max(0, Math.min(200, n - start))}, (_, i) => ({id: `${what}$t${start + i}`,
  title: `${what} track ${start + i}`, artist: "Artist", album: "Album 3", track: start + i + 1, rate: 44100, bits: 16, duration: "0:03:00"}));
function browse(id, start) {
  const list = (n, kind, title) => ({id, title, start, total: n, items: [],
    containers: Array.from({length: n}, (_, i) => ({id: `${id}$${i}`, title: `${title.replace(/s$/, "")} ${i}`, artist: "Artist", count: 4, art: "", kind}))});
  if (id === "1$7") return list(65, "musicAlbum", "Albums");
  if (id === "1$5") return list(12, "genre", "Genres");
  if (id === "1$4") return {id, title: "All Music", start, total: 450, containers: [], items: tracks(450, "all", start)};
  return {id, title: "Album " + id.split("$").pop(), start, total: 9, containers: [], items: tracks(9, "a" + id.split("$").pop(), start)};
}
function answer(u) {
  const q = u.searchParams;
  switch (u.pathname) {
    case "/api/status": return box.status;
    case "/api/radios": return box.radios;
    case "/api/queue": return box.queue;
    case "/api/recent": return box.recent;
    case "/api/keep": return box.keep;
    case "/api/kept": return box.kept;
    case "/api/playlists": return box.lists;
    case "/api/cd": return box.cd;
    case "/api/starred": return [{id: "s1", title: "Starred song", artist: "Someone", source: "Library", at: 1798000000}];
    case "/api/browse": return browse(q.get("id"), +q.get("start") || 0);
    case "/api/search": return {id: null, title: "", start: 0, total: 3, containers: [], items: tracks(3, "found " + q.get("q"), 0)};
  }
}
const server = http.createServer(async (req, res) => {
  const u = new URL(req.url, "http://x"), key = decodeURIComponent(req.url);
  const send = (code, type, body) => { res.writeHead(code, {"Content-Type": type, "Cache-Control": "no-store"}); res.end(body); };
  if (req.method === "POST") {
    let b = ""; for await (const c of req) b += c;
    box.posts.push([u.pathname, JSON.parse(b)]);
    return send(box.fail[u.pathname] ? 502 : 200, "application/json", JSON.stringify(box.fail[u.pathname] ? {error: "made-up fault"} : {ok: true, added: true, ...box.reply}));
  }
  const file = {"/": "index.html", "/app.js": "app.js", "/preact.js": "preact.js"}[u.pathname];
  if (file) return send(200, file.endsWith("js") ? "text/javascript" : "text/html", fs.readFileSync(path.join(FILES, file)));
  box.gets.push(key);
  const now = JSON.stringify(answer(u) ?? null);      // as it was when asked
  const d = Object.keys(box.delay).find(k => key.startsWith(k));
  if (d) await sleep(box.delay[d]);
  if (now === "null") return send(404, "application/json", "{}");
  if (box.fail[u.pathname]) return send(502, "application/json", '{"error": "made-up fault"}');
  send(200, "application/json", now);
});

// ------------------------------------------------------------------ browser ---

const profile = fs.mkdtempSync(path.join(os.tmpdir(), "audioone-web-"));
let chrome, ws, seq = 0;
const waiting = {}, faults = [];
async function start() {
  await new Promise(r => server.listen(0, "127.0.0.1", r));
  // no sandbox: it needs rights a container lacks, and only our own page is opened
  for (const bin of ["google-chrome", "chromium", "chromium-browser"]) {
    chrome = spawn(bin, ["--headless=new", "--no-sandbox", "--remote-debugging-port=0", "--user-data-dir=" + profile, "--no-first-run",
      "--password-store=basic", "about:blank"],
      {stdio: ["ignore", "ignore", "pipe"]});
    const port = await new Promise(r => { let t = ""; chrome.on("error", () => r()); chrome.on("exit", () => r());
      chrome.stderr.on("data", d => { t += d; const m = t.match(/127\.0\.0\.1:(\d+)\/devtools/); if (m) r(m[1]); }); });
    if (!port) continue;
    const page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === "page");
    ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise(r => ws.onopen = r);
    ws.onmessage = m => { const j = JSON.parse(m.data);
      if (j.id) waiting[j.id](j); else if (j.method === "Runtime.exceptionThrown") faults.push(j.params.exceptionDetails.exception?.description); };
    await cdp("Runtime.enable"); await cdp("Page.enable");
    return true;
  }
}
const cdp = (method, params = {}) => new Promise(r => { waiting[++seq] = r; ws.send(JSON.stringify({id: seq, method, params})); });
async function js(expression) {
  const r = (await cdp("Runtime.evaluate", {expression, awaitPromise: true, returnByValue: true})).result;
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description + "\n" + expression);
  return r.result.value;
}
async function until(what, expression, ms = 3000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await js(expression)) return; await sleep(25); }
  throw new Error(`not within ${ms} ms: ${what} (page: ${await shown()}, ${await js("location.hash")})`);
}
const open = async (hash = "") => { await cdp("Page.navigate", {url: "about:blank"}); await cdp("Page.navigate", {url: `http://127.0.0.1:${server.address().port}/${hash}`});
  await until("the page", "!!document.querySelector('nav a')"); };
const tab = t => js(`[...document.querySelectorAll('nav a')].find(a => a.textContent.includes('${t}')).click()`);
const shown = () => js(`(m => !m ? 'nothing' : m.querySelector('.radio') ? 'radio' : m.querySelector('.stars') ? 'starred' : m.querySelector('.card') ? 'albums' :
  m.querySelector('a.row') ? 'folders' : m.querySelector('.row') ? 'tracks' : m.textContent.trim())(document.querySelector('main'))`);
const page = want => until(want, `(${"m => " + `m.querySelector('.radio') ? 'radio' : m.querySelector('.stars') ? 'starred' : m.querySelector('.card') ? 'albums' : m.querySelector('a.row') ? 'folders' : m.querySelector('.row') ? 'tracks' : ''`})(document.querySelector('main')) === '${want}'`);
const type = t => js(`(q => { q.focus(); q.value = ${JSON.stringify(t)}; q.dispatchEvent(new Event('input', {bubbles: true})); })(document.querySelector('#q'))`);
const equal = (a, b, what) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${what}: ${JSON.stringify(a)}, not ${JSON.stringify(b)}`); };
// the page must stay `want` all this time, not just at the end
async function stays(want, ms) { const end = Date.now() + ms; while (Date.now() < end) { equal(await shown(), want, "the page"); await sleep(30); } }

// -------------------------------------------------------------------- tests ---

const tests = {
  async "a slow Radio answer doesn't replace Albums"() {
    box.delay["/api/radios"] = 800;
    await open(); await tab("Albums"); await page("albums"); await stays("albums", 1200);
  },
  async "a slow Albums answer doesn't replace Genres"() {
    await open(); box.delay["/api/browse?id=1$7"] = 700;
    await tab("Albums"); await sleep(50); await tab("Genres"); await page("folders"); await stays("folders", 1000);
  },
  async "the next song leaves Radio and Starred alone"() {
    await open(); await tab("Albums"); await page("albums");
    for (const [t, p] of [["Radio", "radio"], ["Starred", "starred"]]) {
      await tab(t); await page(p);
      box.status = song("Next on " + t);
      await until("the new song", `document.querySelector('.np .t').textContent === 'Next on ${t}'`); await stays(p, 300);
    }
  },
  async "the next song changes two rows, not the page"() {
    box.status = song("a3 track 0"); await open("#/browse/1$7/1$7$3"); await page("tracks");
    await until("the highlight", "document.querySelector('.row.playing')?.textContent.includes('a3 track 0')");
    await js(`window.rows = [...document.querySelectorAll('.row')]; window.n = 0;
      new MutationObserver(l => n += l.filter(x => !x.target.closest('.row .n')).length).observe(document.querySelector('main'), {subtree: true, childList: true})`);
    box.status = song("a3 track 1");
    await until("the highlight", "document.querySelector('.row.playing')?.textContent.includes('a3 track 1')");
    equal(await js("[document.querySelectorAll('.row.playing').length, rows.every(r => document.contains(r)), n]"), [1, true, 0], "rows highlighted, kept, rebuilt");
  },
  async "impatient tab clicks end on the last one"() {
    box.delay = {"/api/radios": 300, "/api/browse?id=1$7": 200, "/api/browse?id=1$5": 100};
    await open();
    for (let i = 0; i < 6; i++) for (const t of ["Radio", "Albums", "Genres", "Starred"]) { await tab(t); await sleep(20); }
    await page("starred"); await stays("starred", 600);
    equal(await js("document.querySelector('nav .on').textContent"), "★ Starred", "the tab");
  },
  async "search: a late answer for fewer letters is not shown"() {
    await open(); box.delay["/api/search?q=ho&"] = 900;
    await type("ho"); await sleep(400); await type("hobbit");
    await until("the results", "document.querySelector('.row')?.textContent.includes('found hobbit')");
    const end = Date.now() + 1000;
    while (Date.now() < end) { equal(await js("document.querySelector('.row').textContent.includes('found hobbit')"), true, "hobbit shown"); await sleep(30); }
  },
  async "search: a tab clicked while typing wins"() {
    await open(); await type("hobbit"); await sleep(100); await tab("Albums"); await page("albums"); await stays("albums", 700);
    equal(await js("document.querySelector('#q').value"), "", "the search box");
  },
  async "search: one Back leaves it, however many letters"() {
    await open(); await tab("Albums"); await page("albums");
    for (const t of ["ho", "hob", "hobbit"]) { await type(t); await sleep(420); }
    await until("the results", "document.querySelector('.row')?.textContent.includes('found hobbit')");
    await js("history.back()"); await page("albums");
  },
  async "Back returns to the same place in Albums"() {
    await open(); await tab("Albums"); await page("albums"); await js("scrollTo(0, 900)"); await sleep(100);
    await js("document.querySelectorAll('.card')[30].click()"); await page("tracks");
    equal(await js("scrollY"), 0, "an album opens at its top");
    await js("history.back()"); await page("albums"); equal(await js("scrollY"), 900, "scroll");
    await js("history.forward()"); await page("tracks"); await js("history.back()"); await page("albums"); equal(await js("scrollY"), 900, "scroll, again");
    await tab("Genres"); await page("folders"); await tab("Albums"); await page("albums"); equal(await js("scrollY"), 0, "a tab opens at its top");
  },
  async "reload keeps the page, the path and the place"() {
    await open("#/browse/1$4"); await page("tracks"); await js("scrollTo(0, 700)"); await sleep(100);
    await cdp("Page.reload"); await sleep(200); await page("tracks"); await sleep(50); equal(await js("scrollY"), 700, "scroll");
    await open("#/browse/1$5/1$5$2/1$5$2$1"); await page("tracks");
    await until("the path", "document.querySelector('.crumbs').textContent === 'Genres › Album 2 › Album 1'");
  },
  async "a page seen before appears at once"() {
    await open(); await tab("Albums"); await page("albums"); await tab("Genres"); await page("folders"); box.delay["/api/"] = 1500;
    await tab("Albums"); await sleep(60); equal(await shown(), "albums", "the page after 60 ms");
  },
  async "a long list loads on by itself, each track once"() {
    await open("#/browse/1$4"); await page("tracks");
    for (let i = 0; i < 40 && await js("document.querySelectorAll('.row').length") < 450; i++) { await js("scrollTo(0, 1e6)"); await sleep(60); }
    equal(await js("(r => [r.length, new Set(r).size])([...document.querySelectorAll('.row .main > div:first-child')].map(x => x.textContent))"), [450, 450], "rows, different ones");
  },
  async "Radio: the stations at once, their songs as they come"() {
    const full = box.radios; box.radios = full.map(r => ({...r, now: {}, pending: true}));
    await open(); await page("radio"); box.radios = full;
    await until("the songs", "document.querySelector('.radio .w').textContent.includes('Song on fip')");
  },
  async "impatient clicks play once; a failure is told without a pop-up"() {
    await open("#/browse/1$7/1$7$3"); await page("tracks");
    await js("for (let i = 0; i < 5; i++) document.querySelectorAll('.row')[2].click()"); await sleep(200);
    equal(box.posts, [["/api/play", {container: "1$7$3", item: "a3$t2"}]], "requests");
    await sleep(1600); box.fail["/api/play"] = true; await js("document.querySelector('.row').click()");
    await until("the message", "document.querySelector('.toast')?.textContent.includes('made-up fault')");
  },
  async "a failed page can be tried again"() {
    box.fail["/api/browse"] = true; await open("#/browse/1$7"); await until("the button", "!!document.querySelector('.msg .btn')");
    box.fail = {}; await js("document.querySelector('.msg .btn').click()"); await page("albums");
  },
  async "keyboard: a station, an album and a track"() {
    const enter = async () => { for (const type of ["keyDown", "keyUp"]) await cdp("Input.dispatchKeyEvent", {type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: type === "keyDown" ? "\r" : undefined}); };
    await open(); await page("radio"); await js("document.querySelector('.radio').focus()"); await enter(); await sleep(150);
    equal(box.posts[0], ["/api/play", {radio: "fip"}], "the station");
    await sleep(1600); await tab("Albums"); await page("albums"); await js("document.querySelector('.card').focus()"); await enter(); await page("tracks");
    await js("document.querySelector('.row').focus()"); await enter(); await sleep(150); equal(box.posts.length, 2, "requests");
  },
  async "an album: named once, and played from its button"() {
    await open("#/browse/1$7/1$7$3"); await until("the album", "document.querySelector('.album h2')?.textContent === 'Album 3'");
    equal(await js("[document.querySelectorAll('.row .sub').length, document.querySelector('.facts').textContent.trim()]"), [0, "9 tracks · 27 min 44.1 kHz / 16-bit"], "the rows' second lines, the facts");
    await js("document.querySelector('.btn.go').click()"); await sleep(150);
    equal(box.posts, [["/api/play", {container: "1$7$3", item: "a3$t0"}]], "requests");
  },
  async "now playing: queue, jump in it and in the song, Back"() {
    box.status = song("Two"); box.queue = {pos: 1, length: 3, items: ["One", "Two", "Three"].map((title, pos) => ({id: "q" + pos, qid: 10 + pos, title, artist: "A", duration: "0:03:00", pos}))};
    await open(); await tab("Albums"); await page("albums"); await until("the song", "document.querySelector('.np .t').textContent === 'Two'");
    await js("document.querySelector('.np .what').click()"); await until("the queue", "document.querySelectorAll('.queue .row').length === 3");
    await js("document.querySelectorAll('.queue .row')[2].click()"); await sleep(150);
    await js(`(b => { const r = b.getBoundingClientRect(); b.dispatchEvent(new MouseEvent('click', {bubbles: true, clientX: r.left + r.width / 2})); })(document.querySelector('.now .bar'))`); await sleep(150);
    equal(box.posts[0], ["/api/play", {queue: 12}], "the queue"); equal([box.posts[1][1].action, Math.round(box.posts[1][1].time)], ["seek", 90], "the jump");
    await js("document.querySelector('.back').click()"); await page("albums");
  },
  async "+ on a track, an album, a folder and a search: queued, nothing opened or played"() {
    await open("#/browse/1$7/1$7$3"); await page("tracks");
    await js("document.querySelectorAll('.row')[1].querySelector('.adders .add').click()"); await js("document.querySelectorAll('.row')[2].querySelector('.adders .soon').click()"); await sleep(100);
    await js("[...document.querySelectorAll('.whole .btn')].find(b => b.textContent.includes('Add to queue')).click()"); await sleep(100);
    await tab("Albums"); await page("albums"); await js("document.querySelectorAll('.card')[4].querySelector('.add').click()"); await sleep(100); equal(await shown(), "albums", "the page");
    await tab("Genres"); await page("folders"); await js("document.querySelectorAll('a.row')[2].querySelector('.add').click()"); await sleep(100); equal(await shown(), "folders", "the page");
    await open("#/search/hobbit"); await until("the results", "!!document.querySelector('.whole')"); await js("document.querySelector('.whole .btn:last-child').click()"); await sleep(100);
    equal(box.posts, [[{item: "a3$t1"}, false], [{item: "a3$t2"}, true], [{container: "1$7$3"}, false], [{container: "1$7$4"}, false], [{container: "1$5$2"}, false], [{search: "hobbit"}, false]]
      .map(([add, soon]) => ["/api/queue", {add, soon}]), "requests");
  },
  async "the queue: dragged, removed, cleared; the current track stays"() {
    box.status = song("T1"); const items = Array.from({length: 6}, (_, pos) => ({id: "i" + pos, qid: 20 + pos, title: "T" + pos, artist: "A", duration: "0:03:00", pos})); box.queue = {pos: 1, length: 6, items};
    await open("#/now"); await until("the queue", "document.querySelectorAll('.queue .row').length === 6");
    equal(await js("document.querySelectorAll('.queue .grip').length"), 4, "rows that can move");
    const at = async i => js(`(r => { const b = (r.querySelector('.grip') || r.querySelector('.n')).getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; })(document.querySelectorAll('.queue .row')[${i}])`);
    const mouse = (type, [x, y]) => cdp("Input.dispatchMouseEvent", {type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1});
    const names = () => js("[...document.querySelectorAll('.queue .main > div:first-child')].map(x => x.textContent).join(' ')");
    const drag = async (from, to) => { const a = await at(from), b = [a[0], (await at(to))[1]]; await mouse("mousePressed", a); for (const f of [.3, .6, 1]) await mouse("mouseMoved", [a[0], a[1] + (b[1] - a[1]) * f]); await sleep(60); };
    const [x0] = await at(5); await drag(5, 0); await mouse("mouseReleased", [x0, 60]); await sleep(150);
    equal(await names(), "T0 T1 T2 T3 T4 T5", "as the box has it, which here changes nothing"); equal(box.posts.pop(), ["/api/queue", {move: 25, before: 22}], "up");
    const end = await at(5); await drag(2, 5); await mouse("mouseReleased", end); await sleep(150); equal(box.posts.pop(), ["/api/queue", {move: 22, before: null}], "down to the end");
    await js("document.querySelectorAll('.queue .x')[1].click()"); await sleep(100); equal(box.posts.pop(), ["/api/queue", {remove: 23}], "removed");
    await js("document.querySelector('.qhead .btn:not(.mix)').click()"); await sleep(100); equal(box.posts, [["/api/queue", {clear: true}]], "cleared, and nothing played");
  },
  async "undo: offered when a queue is lost, takes it back, once"() {
    box.status = song("T1"); box.reply = {undo: 77}; await open("#/browse/1$7/1$7$3"); await page("tracks");
    await js("document.querySelectorAll('.row')[2].click()"); await until("the offer", "document.querySelector('.toast button')?.textContent === 'Undo'");
    box.reply = {}; await js("document.querySelector('.toast button').click()"); await sleep(150);
    equal(box.posts.at(-1), ["/api/queue", {undo: 77}], "request"); equal(await js("!!document.querySelector('.toast')"), false, "offer still there");
    await js("document.querySelector('.ctl .stop').click()"); await sleep(150); equal(await js("!!document.querySelector('.toast')"), false, "offer without a loss");
  },
  async "shuffle: an album, all music, and the switch"() {
    await open("#/browse/1$7/1$7$3"); await page("tracks"); await js("document.querySelector('.whole [title=Shuffle]').click()"); await sleep(150);
    equal(box.posts.pop(), ["/api/play", {container: "1$7$3", shuffle: true}], "album");
    box.status = song("old", "STOPPED", {output: {source: null}, queue: {pos: -1, length: 0, rev: 1, shuffle: false}});
    await open("#/now"); await until("the offer", "!!document.querySelector('.queue.empty .btn')"); await js("document.querySelector('.queue.empty .btn').click()"); await sleep(150);
    equal(box.posts.pop(), ["/api/play", {container: "1$4", shuffle: true}], "all music");
    await open("#/radio"); await until("off", "document.querySelector('.np .mix')?.getAttribute('aria-pressed') === 'false'"); await js("document.querySelector('.np .mix').click()"); await sleep(150);
    equal(box.posts.pop(), ["/api/queue", {shuffle: true}], "switch"); box.status = song("T", "PLAYING", {queue: {pos: 0, length: 9, rev: 2, shuffle: true}}); await until("on", "document.querySelector('.np .mix').getAttribute('aria-pressed') === 'true'");
    await js("location.hash = '#/browse/1$7/1$7$3'"); await page("tracks"); await js("document.querySelector('.whole .go').click()"); await sleep(150);
    equal(box.posts.pop(), ["/api/play", {container: "1$7$3", shuffle: true}], "Play album while it's on");
  },
  async "a waiting queue shows before a paused Spotify"() {
    const spotify = {active: true, status: "paused", title: "Spotify song", artist: "S"}, queue = {pos: 0, length: 3, rev: 1, waiting: "Mine"};
    box.status = song("old", "STOPPED", {output: {source: null}, spotify, queue}); await open("#/radio"); await until("Spotify", "document.querySelector('.np .t').textContent === 'Spotify song'");
    box.status = song("old", "STOPPED", {output: {source: null}, spotify, queue: {...queue, first: true}}); await until("the queue", "document.querySelector('.np .t').textContent === 'Mine'");
  },
  async "a queue that waits says so, and changes made elsewhere show"() {
    box.status = song("old", "STOPPED", {output: {source: null}, queue: {pos: -1, length: 1, rev: 1, waiting: "First"}}); box.queue = {pos: -1, length: 1, rev: 1, items: [{id: "a", qid: 1, title: "First", pos: 0, duration: ""}]};
    await open("#/now"); await until("what waits", "document.querySelector('.now h2').textContent === 'First' && document.querySelectorAll('.queue .row').length === 1");
    box.queue = {...box.queue, length: 2, items: [...box.queue.items, {id: "b", qid: 2, title: "Second", pos: 1, duration: ""}]}; box.status = song("old", "STOPPED", {output: {source: null}, queue: {pos: -1, length: 2, rev: 2, waiting: "First"}});
    await until("the added one", "document.querySelectorAll('.queue .row').length === 2");
  },
  async "recently played: on the playing page, new ones show, a star keeps one"() {
    const old = (n, more) => ({id: "r" + n, title: "Old " + n, artist: "X", album: "Y", source: "Spotify", art: "", at: 1798000000 + n, starred: false, ...more});
    const names = () => js("[...document.querySelectorAll('.recent .main > div:first-child')].map(x => x.textContent).join()");
    const at = (recent, more) => song("S", "PLAYING", {output: {source: "spotify"}, spotify: {title: "S", active: true, status: "playing"}, queue: {pos: -1, length: 0}, recent, ...more});
    box.status = at(""); await open("#/now"); await until("the song", "document.querySelector('.now h2').textContent === 'S'");
    equal(await js("!!document.querySelector('.recent')"), false, "an empty list");
    box.recent = [old(1, {source: "Radio", station: "FIP"})]; box.status = at("r1"); await until("the first", "document.querySelectorAll('.recent .row').length === 1");
    equal(await js("document.querySelector('.recent').textContent.includes('FIP')"), true, "the station");
    box.recent = [old(2), ...box.recent]; box.status = at("r2"); await until("the second", "document.querySelectorAll('.recent .row').length === 2"); equal(await names(), "Old 2,Old 1", "newest first");
    box.recent = [old(2), old(1, {starred: true})];
    await js("document.querySelectorAll('.recent .star')[1].click()"); await until("the star", "document.querySelectorAll('.recent .star')[1].disabled");
    equal(box.posts, [["/api/star", {recent: "r1"}]], "requests"); await js("document.querySelector('.recent .row').click()"); await sleep(100); equal(box.posts.length, 1, "a click on a song plays nothing");
    box.fail["/api/recent"] = true; box.status = at("r3"); await sleep(2300); equal(await names(), "Old 2,Old 1", "kept when the box doesn't answer");
  },
  async "the clock runs on between answers and doesn't jump back"() {
    box.status = song("S"); await open(); await until("the song", "document.querySelector('.np .t').textContent === 'S'");
    const seen = []; const times = [20, 22, 23, 26];      // whole seconds, a little early or late
    for (let i = 0; i < 24; i++) { if (i % 8 === 0) box.status = song("S", "PLAYING", {time: "0:00:" + times[i / 8]}); seen.push(await js("parseFloat(document.querySelector('.np .bar b').style.width)")); await sleep(250); }
    if (seen.some((x, i) => i && x < seen[i - 1])) throw new Error("went back: " + seen);
    if (seen.at(-1) - seen[0] < 2) throw new Error("stood still: " + seen);
  },
  async "on a phone: how far the song is, as a thin line on the bar"() {
    await cdp("Emulation.setDeviceMetricsOverride", {width: 390, height: 800, deviceScaleFactor: 2, mobile: true});
    box.status = song("S", "PLAYING", {time: "0:01:30"}); await open(); await until("the song", "document.querySelector('.np .t').textContent === 'S'");
    const [np, bar, part] = await js(`['.np', '.np .bar i', '.np .bar b'].map(x => { const r = document.querySelector(x).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })`);
    equal([bar[0], bar[2], bar[3]], [0, 390, 3], "the line's left, width and height"); equal(Math.abs(bar[1] - np[1]) <= 1, true, "at the top edge");
    if (Math.abs(part[2] - 195) > 6) throw new Error("not half way: " + part[2]);
    equal(await js("document.elementFromPoint(100, " + (np[1] + 1) + ").closest('.bar')"), null, "a touch goes past it");
    box.status = {...song("Radio", "PLAYING"), duration: "0:00:00", radio: {id: "fip", name: "FIP", now: {title: "On air"}}};
    await until("no line for a radio", "!document.querySelector('.np .bar')");
  },
  async "Spotify playlists: play, shuffle, add, remove"() {
    const P = "spotify:playlist:" + "a".repeat(22), Q = "spotify:playlist:" + "b".repeat(22), sect = "document.querySelector('.lists')";
    const plays = (uri, more) => ({...song("x", "STOPPED"), output: {source: "spotify", tx: {rate: 44100}}, spotify: {installed: true, active: true, status: "playing", title: "S", context_uri: uri, context: "sunny morning", position: 1, duration: 100, ...more}});
    await open(); await page("radio"); equal(await js("!!" + sect), false, "shown without Spotify");
    box.status = song("x", "STOPPED", {spotify: {installed: true}}); await until("the section", "!!" + sect);
    equal(await js("document.querySelector('main').lastElementChild.className"), "lists", "the last section");
    await js(sect + ".querySelector('.rgroup .btn').click()"); await until("the form", "!!document.querySelector('.addlist input')");
    box.reply = {entry: {name: "daylist"}}; box.lists = [{id: P, name: "daylist", art: ""}];
    await js("(document.querySelector('.addlist input').value = ' https://open.spotify.com/playlist/x ', document.querySelector('.addlist .btn').click())");
    await until("the card", sect + ".querySelectorAll('.card').length === 1"); equal(box.posts.at(-1), ["/api/playlists", {add: "https://open.spotify.com/playlist/x"}], "added");
    equal(await js("document.querySelector('.addlist input').value"), "", "the field after it");
    box.status = plays(Q); await until("the one that plays", "!!document.querySelector('.addlist .here')"); await js("document.querySelector('.addlist .here').click()"); await sleep(150);
    equal(box.posts.at(-1), ["/api/playlists", {add: "playing"}], "added while playing");
    await js(sect + ".querySelector('.rgroup .btn').click()"); await sleep(50);
    await js(sect + ".querySelector('.go').click()"); await sleep(100); equal(box.posts.at(-1), ["/api/play", {spotify: P, shuffle: false}], "played");
    box.status = plays(P); await until("the mark", sect + ".querySelector('.live')?.textContent === 'PLAYING'"); equal(await js(sect + ".querySelector('.card .s').textContent"), "sunny morning", "today's name");
    await sleep(1600); await js(sect + ".querySelector('.corner button').click()"); await sleep(100); equal(box.posts.at(-1), ["/api/play", {spotify: P, shuffle: true}], "shuffled");
    await js(sect + ".querySelector('.rgroup .btn').click()"); await sleep(50); const n = box.posts.length;
    await js(sect + ".querySelector('.corner button').click()"); await sleep(50); equal(box.posts.length, n, "asks once more"); box.lists = [];
    await js(sect + ".querySelector('.corner button').click()"); await until("gone", "!document.querySelector('.lists .card')"); equal(box.posts.at(-1), ["/api/playlists", {remove: P}], "removed");
  },
  async "AirPlay: its song, and its buttons if the sender can be reached"() {
    box.status = song("old", "STOPPED", {output: {source: "airplay", tx: {rate: 44100}}, airplay: {title: "From the phone", artist: "X", album: "Y", art: ""}});
    await open(); await until("the song", "document.querySelector('.np .t').textContent === 'From the phone'");
    const off = () => js("[...document.querySelectorAll('.np .ctl button')].map(b => b.disabled)");
    equal(await off(), [false, true, true, true, true], "buttons off");
    // the sender can be controlled, and is paused: the output is idle then
    box.status = song("old", "STOPPED", {output: {source: null}, airplay: {title: "Paused one", art: "", remote: true, playing: false},
      spotify: {title: "Spotify song", active: true, status: "paused"}});
    await until("the paused song", "document.querySelector('.np .t').textContent === 'Paused one'"); equal(await off(), Array(5).fill(false), "buttons off");
    await js("document.querySelector('.np .main').click()"); await sleep(100); equal(box.posts, [["/api/control", {action: "resume"}]], "requests");
  },
  async "a paused track stays, though Spotify is paused under it"() {
    const spotify = {title: "Spotify song", active: true, status: "paused", position: 5, duration: 100};
    box.status = song("My track", "PAUSED_PLAYBACK", {output: {source: null}, spotify});
    await open(); await until("the track", "document.querySelector('.np .t').textContent === 'My track'");
    box.status = song("My track", "STOPPED", {output: {source: null}, spotify});
    await until("Spotify, once the track is over", "document.querySelector('.np .t').textContent === 'Spotify song'");
  },
  async "the sound: one line, its measurements on a click"() {
    const mon = {locked: true, rate: 44100.4, bits: 16, track: {title: "S", state: "verified", source: {format: "flac", rate: 44100, bits: 16}}};
    box.status = song("S", "PLAYING", {monitor: mon}); await open();
    await until("the line", "document.querySelector('.np .sound button')?.textContent === '✓ Bit-perfect44.1 kHz / 16-bit'");
    equal(await js("!!document.querySelector('.sound dl')"), false, "open"); await js("document.querySelector('.np .sound button').click()");
    await until("the measurements", "document.querySelector('.sound dl')?.textContent.includes('44100.40 Hz')");
    await js("document.body.dispatchEvent(new Event('pointerdown', {bubbles: true}))"); await until("closed again", "!document.querySelector('.sound dl')");
    box.status = song("S", "PLAYING", {monitor: {...mon, track: {...mon.track, state: "mismatch"}}});
    await until("the fault", "document.querySelector('.np .sound .bad')?.textContent === '✗ Not bit-perfect'");
  },
  async "nothing hangs over the edge, from phone to desktop"() {
    box.cd = cd({title: "A very long album title that goes on and on"});
    box.radios[0].name = "A station with quite a long name"; box.status = song("A very long title that goes on and on and on and doesn't seem to end anywhere");
    box.lists = [{id: "spotify:playlist:" + "a".repeat(22), name: "A playlist with quite a long name to it", art: ""}];
    box.recent = [{id: "r1", title: "Another long title that goes on and on and on and doesn't seem to end anywhere", artist: "An artist", album: "Album", source: "Library", art: "", at: 1798000000}];
    for (const w of [360, 390, 700, 701, 900, 1120, 1121, 1440, 1920]) {
      await cdp("Emulation.setDeviceMetricsOverride", {width: w, height: 800, deviceScaleFactor: 1, mobile: w < 500});
      for (const h of ["#/radio", "#/starred", "#/browse/1$7", "#/browse/1$7/1$7$3", "#/browse/1$5", "#/now", "#/cd"]) {
        await open(h); await sleep(40);
        equal(await js("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), true, `${h} at ${w}`);
      }
    }
  },
  async "the CD: its tab, its tracks, play, add and eject"() {
    await open(); await page("radio");
    equal(await js("document.querySelector('nav').textContent.includes('CD')"), false, "a tab without a drive");
    box.cd = cd(); box.status = song("Nothing yet", "STOPPED", {disc: {state: "disc", id: "D", title: "The Album"}});
    await until("the tab", "document.querySelector('nav').textContent.includes('CD')"); await tab("CD");
    await until("the tracks", "document.querySelectorAll('.row').length === 3");
    equal(await js("[document.querySelector('.album h2').textContent, document.querySelector('.by').textContent, document.querySelector('.row .d').textContent]"), ["The Album", "The Band · 2004", "4:47"], "the disc");
    await js("document.querySelectorAll('.row')[1].click()");
    await until("play", "true"); await sleep(100); equal(box.posts.at(-1), ["/api/play", {cd: 2}], "asked");
    box.status = {...song("Song 2"), cd: 2, disc: {state: "disc", id: "D", title: "The Album"}}; box.status.track.id = "cd/D/2";
    await until("the highlight", "document.querySelector('.row.playing')?.textContent.includes('Song 2')");
    await until("the verdict", "document.querySelector('.np .sound').textContent.includes('Lossless')");
    await js("document.querySelector('.row .add').click()"); await sleep(100); equal(box.posts.at(-1), ["/api/queue", {add: {cd: 1}, soon: false}], "added");
    box.cd = {state: "open", items: []}; await js("document.querySelector('[title=Eject]').click()");
    await until("the open drive", "document.querySelector('main').textContent.includes('drive is open')");
    equal(box.posts.at(-1), ["/api/cd/eject", {}], "ejected");
  },
  async "the CD's titles may come late or never"() {
    box.cd = cd({title: "", artist: "", names: "waiting"}); box.status = song("Nothing yet", "STOPPED", {disc: {state: "disc", id: "D", title: ""}});
    await open("#/cd"); await until("no titles", "document.querySelector('main').textContent.includes('titles come later')");
    box.cd = cd(); await until("titles", "document.querySelector('.album h2').textContent === 'The Album'", 5000);
    box.cd = cd({title: "", names: "unknown", reading: {skips: 2}}); box.status = song("x", "STOPPED", {disc: {state: "disc", id: "E", title: ""}});
    await until("the notes", "/know this disc[^]*2 places/.test(document.querySelector('main').textContent)", 5000);
  },
  async "a CD with pre-emphasis says so, for the tracks that have it"() {
    const text = "(document.querySelector('.album .facts')?.textContent || '')", flag = (...on) => { const d = cd(); d.items.forEach(x => x.emphasis = on.includes(x.cd)); return d; };
    const disc = {state: "disc", id: "D", title: "The Album"};
    box.cd = flag(); box.status = song("Nothing yet", "STOPPED", {disc});
    await open("#/cd"); await until("the disc", "document.querySelectorAll('.row').length === 3");
    equal(await js(`${text}.includes('Pre-emphasis')`), false, "a normal disc");
    box.cd = flag(1, 3); await open("#/cd"); await until("two tracks", `${text}.includes('Pre-emphasis on tracks 1, 3: ')`);
    box.cd = flag(1, 2, 3); await open("#/cd"); await until("the whole disc", `${text}.includes('Pre-emphasis: ')`);
    box.status = {...song("Song 2"), cd: 2, disc}; Object.assign(box.status.track, {id: "cd/D/2", emphasis: true});
    await until("playing", "document.querySelector('.np .sound').textContent.includes('Lossless')");
    await js("document.querySelector('.np .sound button').click()"); await until("the details", "document.querySelector('.np .sound dl')?.textContent.includes('Pre-emphasis')");
  },
  async "Keep: beside the star, only for a station, and it says how far it is"() {
    const radio = (id, title) => song(id, "PLAYING", {track: undefined, radio: {id, name: id.toUpperCase(), codec: "AAC", kbps: 192, rate: 48000, now: {title, artist: "Someone"}}});
    box.status = song("A track"); await open(); await sleep(300);
    equal([await js("!!document.querySelector('.np .keep')"), box.gets.includes("/api/keep")], [false, false], "with a track: button, question");
    box.keep = {station: "fip", timed: true, minutes: 9, songs: [{title: "Now", artist: "Someone", state: ""}, {title: "Before", artist: "Someone", state: ""}]};
    box.status = radio("fip", "Now"); await until("the button", "document.querySelector('.np .keep:enabled')", 5000);
    await js("document.querySelector('.np .keep').click()"); await sleep(150);
    equal(box.posts.at(-1), ["/api/keep", {title: "Now", artist: "Someone"}], "asked");
    box.keep.songs[0].state = "waiting"; box.recent = [{id: "r2", title: "Now", artist: "Someone", source: "Radio", station: "FIP", at: 1798000000}, {id: "r1", title: "Before", artist: "Someone", source: "Radio", station: "FIP", at: 1798000000},
      {id: "r0", title: "Gone", artist: "Someone", source: "Radio", station: "FIP", at: 1798000000}];
    await js("location.hash = '#/now'"); await until("the songs before", "document.querySelectorAll('.recent .row').length === 3");
    await js("dispatchEvent(new Event('x'))"); await until("waiting", "document.querySelector('.now .keep.waits:disabled')", 12000);
    equal(await js("[...document.querySelectorAll('.recent .row')].map(r => r.querySelectorAll('.star').length)"), [2, 2, 1], "Keep on the songs still there");
    await js("document.querySelectorAll('.recent .row')[1].querySelectorAll('.star')[1].click()"); await sleep(150);
    equal(box.posts.at(-1), ["/api/keep", {title: "Before", artist: "Someone"}], "the one before");
    box.fail["/api/keep"] = true; await sleep(100); box.status = radio("fip", "Next");
    await until("no button without the service", "!document.querySelector('.now .keep')", 5000);
  },
  async "Keep: the last minutes where a station names no songs"() {
    box.keep = {station: "nts1", timed: false, minutes: 7, songs: []};
    box.status = song("x", "PLAYING", {track: undefined, radio: {id: "nts1", name: "NTS 1", codec: "MP3", kbps: 256, rate: 44100, now: {title: "A show"}}});
    await open(); await until("the button", "document.querySelector('.np .keep')", 5000); await js("document.querySelector('.np .keep').click()");
    await until("the choice", "document.querySelectorAll('.np .pick button').length === 3");
    equal(await js("[...document.querySelectorAll('.np .pick button')].map(b => b.disabled)"), [false, true, true], "what there isn't yet");
    equal(await js("(r => r.top > 0 && r.left > 0 && document.elementFromPoint(r.left + 9, r.top + 9)?.textContent)(document.querySelector('.np .pick button').getBoundingClientRect())"), "Last 5 min", "in sight");
    await cdp("Emulation.setDeviceMetricsOverride", {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
    await open("#/now"); await until("the button", "document.querySelector('.now .keep')", 5000); await js("document.querySelector('.now .keep').click()");
    await until("the choice", "document.querySelectorAll('.now .pick button').length === 3");
    equal(await js("[...document.querySelectorAll('.now .pick button')].every(b => b.scrollWidth <= b.clientWidth && b.getBoundingClientRect().right <= b.parentNode.getBoundingClientRect().right)"), true, "the words fit their box on a phone");
    await cdp("Emulation.setDeviceMetricsOverride", {width: 1440, height: 810, deviceScaleFactor: 1, mobile: false}); await open();
    await until("the button", "document.querySelector('.np .keep')", 5000); await js("document.querySelector('.np .keep').click()"); await until("the choice", "document.querySelector('.np .pick button')");
    await js("document.querySelector('.np .pick button').click()"); await sleep(150);
    equal(box.posts.at(-1), ["/api/keep", {minutes: 5}], "asked");
  },
  async "Kept songs: play, download, delete, and a warning when full"() {
    const k = (id, title, more) => ({id, title, artist: "Someone", album: "An album", year: 2004, station: "FIP", codec: "AAC", kbps: 192, rate: 48000, seconds: 215, bytes: 5.2e6, at: 1798000000, art: "", missing: [], ...more});
    box.kept = {items: [], bytes: 0, full: 1e10, troubles: []}; await open("#/kept"); await until("empty", "document.querySelector('main').textContent.includes('Nothing kept yet')");
    box.kept = {items: [k("b", "Second", {missing: ["beginning"]}), k("a", "First")], bytes: 9.5e9, full: 1e10, troubles: [{title: "Third", why: "made-up", at: Date.now() / 1000}]};
    await open(); await tab("Kept"); await until("two songs", "document.querySelectorAll('.kept .row').length === 2");
    equal(await js("['nearly full', 'beginning is missing', 'Third” was not kept', '3:35', '9.5 GB of 10.0 GB'].filter(t => !document.querySelector('main').textContent.includes(t))"), [], "missing on the page");
    equal(await js("document.querySelector('.kept .acts a').getAttribute('href')"), "/api/kept/b/song?save=1", "download");
    await js("document.querySelectorAll('.kept .row')[1].click()"); await sleep(150); equal(box.posts.at(-1), ["/api/play", {kept: "a"}], "play");
    box.posts = []; await js("document.querySelector('.kept [title=Delete]').click()"); await sleep(100); equal(box.posts, [], "one click deletes nothing");
    await js("document.querySelector('.kept [title=Delete]').click()"); await sleep(150); equal(box.posts, [["/api/unkeep", {id: "b"}]], "deleted");
    await cdp("Emulation.setDeviceMetricsOverride", {width: 375, height: 700, deviceScaleFactor: 1, mobile: true});
    equal(await js("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), true, "fits a phone");
  },
  async "names with HTML or quotes in them are only text"() {
    box.radios[0].now = {title: `<img src=x onerror="window.bad=1"> & 'co'`, artist: "", art: `x'"); } body { display: none`};
    await open(); await page("radio"); await sleep(200);
    equal(await js("[window.bad, document.querySelector('.radio .w').textContent, getComputedStyle(document.body).display]"), [null, `<img src=x onerror="window.bad=1"> & 'co'`, "block"].map(x => x ?? undefined), "text");
  },
};

if (!await start()) { console.log("SKIP  no Chrome found"); process.exit(0); }
let failed = 0, n = 0;
for (const [name, f] of Object.entries(tests)) {
  if (process.argv[2] && !name.includes(process.argv[2])) continue;
  reset(); faults.length = 0; n++;
  await cdp("Emulation.setDeviceMetricsOverride", {width: 1440, height: 810, deviceScaleFactor: 1, mobile: false});
  const t = Date.now();
  try { await f(); if (faults.length) throw new Error("error in the page: " + faults[0]); console.log(`PASS  ${name} (${((Date.now() - t) / 1000).toFixed(1)} s)`); }
  catch (e) { failed++; console.log(`FAIL  ${name}: ${e.message}`); }
}
console.log(`${n - failed} passed, ${failed} failed`);
chrome.on("exit", () => { fs.rmSync(profile, {recursive: true, force: true, maxRetries: 5}); process.exit(failed ? 1 : 0); });
chrome.kill();
