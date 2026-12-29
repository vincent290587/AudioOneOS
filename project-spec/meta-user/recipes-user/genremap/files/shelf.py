"""The songs known by their Spotify address, so that nothing is searched twice.

Two files, each with one writer: songs.db comes with the map from the PC
(songsdb.py) and is only read here; finds.db is what this box had to search for
since. The next map brings them home, and then they leave finds.db.
Nothing in them says what was heard or liked."""
import json, logging, os, sqlite3, threading, time
import songs

AGAIN = 30 * 86400      # not on Spotify, or few songs: look again after this long (s)
LEAST = 3               # so many songs of an artist will do without a search
SPOTIFY, COVERS = "spotify:track:", "https://coverartarchive.org/release/"
# k, n: artist and title as songs.key and songs.title write them. id: Spotify's, "" if it
# hasn't the song. r: the best known first. at: when the address was filled in (s); sure 0: then or
# earlier. src: "box", by a search on Spotify, or "listenbrainz"
SCHEMA = """create table if not exists song (k text, n text, t text, id text, img text, r integer, at integer, src text, sure integer, primary key (k, n)) without rowid;
create table if not exists looked (k text primary key, at integer) without rowid;"""
log = logging.getLogger("route")


def short(img):
    return img[len(COVERS):-len("-250.jpg")] if img.startswith(COVERS) and img.endswith("-250.jpg") else img


def whole(img):
    return img if not img or "://" in img else COVERS + img + "-250.jpg"


class Shelf:
    """known: songs.db; finds: finds.db. Either may be missing."""

    def __init__(self, known=None, finds=None):
        self.lock, self.files, self.finds = threading.RLock(), [], None
        if known and os.path.exists(known):
            try:
                c = sqlite3.connect("file:%s?mode=ro" % known, uri=True, check_same_thread=False)
                c.execute("select 1 from song, looked limit 1").fetchone()
                self.files.append(c)
            except sqlite3.Error as e:
                log.warning("%s: %s", known, e)
        if finds:
            try:
                self.finds = self.open(finds)
            except sqlite3.DatabaseError as e:
                log.warning("%s can't be read (%s): starting anew", finds, e)
                try:
                    os.replace(finds, finds + ".broken")
                    self.finds = self.open(finds)
                except (OSError, sqlite3.Error) as e:
                    log.warning("%s: %s", finds, e)
            if self.finds:
                self.files.append(self.finds)       # the last word is the box's
                self.home()

    @staticmethod
    def open(file):
        c = sqlite3.connect(file, check_same_thread=False, timeout=5)
        c.executescript(SCHEMA)
        c.execute("select 1 from song limit 1").fetchone()
        return c

    def home(self):
        """What the PC has got by now needn't stay here."""
        if len(self.files) < 2:
            return
        try:
            with self.lock, self.finds as f:
                for k, n, at in f.execute("select k, n, at from song").fetchall():
                    if self.files[0].execute("select 1 from song where k = ? and n = ? and at >= ? and src = 'box'", (k, n, at)).fetchone():
                        f.execute("delete from song where k = ? and n = ?", (k, n))
                for k, at in f.execute("select k, at from looked").fetchall():
                    if self.files[0].execute("select 1 from looked where k = ? and at >= ?", (k, at)).fetchone():
                        f.execute("delete from looked where k = ?", (k,))
        except sqlite3.Error as e:
            log.warning("finds: %s", e)

    def ask(self, q, a):
        out = []
        with self.lock:
            for c in self.files:
                try:
                    out += c.execute(q, a).fetchall()
                except sqlite3.Error as e:
                    log.warning("songs: %s", e)
        return out

    def rows(self, k):
        """title -> (t, id, img, r, at) of an artist"""
        return {x[0]: x[1:] for x in self.ask("select n, t, id, img, r, at from song where k = ?", (k,))}

    def songs(self, k):
        """The artist's songs that Spotify has, the best known first."""
        l = sorted((x for x in self.rows(k).values() if x[1]), key=lambda x: x[3])
        return [{"t": t, "uri": SPOTIFY + i, "img": whole(img)} for t, i, img, _, _ in l]

    def uri(self, k, name):
        """A song's address; "": Spotify hasn't got it; None: not known."""
        x = self.rows(k).get(songs.title(name))
        if not x or not x[1] and time.time() - x[4] > AGAIN:
            return None
        return SPOTIFY + x[1] if x[1] else ""

    def looked(self, k):
        """Was the artist searched for lately?"""
        return any(time.time() - at < AGAIN for at, in self.ask("select at from looked where k = ?", (k,)))

    def put(self, k, l, looked=False):
        """l: songs as Spotify gave them, uri "" for one it hasn't got.
        looked: these are all that a search for the artist gave."""
        now = int(time.time())
        if not self.finds or now < 1.7e9:           # the clock isn't set
            return
        have = self.rows(k)
        try:
            with self.lock, self.finds as f:
                for r, s in enumerate(l):
                    n, i = songs.title(s["t"]), (s.get("uri") or "").rpartition(":")[2]
                    was = have.get(n)
                    if was and was[1] and (was[1] == i or not i):
                        continue                    # known already
                    f.execute("insert or replace into song values (?, ?, ?, ?, ?, ?, ?, 'box', 1)", (k, n, s["t"], i, short(s.get("img") or ""), r if looked else 60, now))
                if looked:
                    f.execute("insert or replace into looked values (?, ?)", (k, now))
        except sqlite3.Error as e:                  # a full card: it goes on
            log.warning("finds: %s", e)
