"""
ThermoBot - permanent storage (SQLite, built into Python, nothing to install).

Every reading, every alarm and the app preferences are saved in ONE file:
    C:\\Users\\<you>\\.thermobot_lite\\thermobot.db
so nothing is lost when the laptop or the Arduino is switched off.
"""
import csv
import os
import sqlite3
import threading
import time

APP_DIR = os.path.join(os.path.expanduser("~"), ".thermobot_lite")
DB_PATH = os.path.join(APP_DIR, "thermobot.db")


class Store:
    def __init__(self, path=DB_PATH):
        self.lock = threading.RLock()
        self.buf = []
        self.last_flush = time.time()
        self.error = None
        self.path = path
        try:
            if path != ":memory:":
                os.makedirs(os.path.dirname(path), exist_ok=True)
            self.db = sqlite3.connect(path, check_same_thread=False, timeout=15)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
        except Exception as e:                         # disk problem: keep working in memory
            self.error = f"Could not open {path}: {e}"
            self.path = ":memory:"
            self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS readings(ts REAL NOT NULL, temp REAL NOT NULL, alarm INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings(ts);
            CREATE TABLE IF NOT EXISTS alarms(id INTEGER PRIMARY KEY AUTOINCREMENT, start REAL NOT NULL,
                                              end REAL, peak REAL, limit_c REAL);
            CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY AUTOINCREMENT, start REAL, end REAL, port TEXT);
            CREATE TABLE IF NOT EXISTS prefs(k TEXT PRIMARY KEY, v TEXT);
        """)
        self.db.commit()
        self.session_id = None

    # ---------------------------------------------------------------- readings
    def add_reading(self, ts, temp, alarm):
        with self.lock:
            self.buf.append((ts, temp, 1 if alarm else 0))
            if len(self.buf) >= 30 or ts - self.last_flush >= 5:
                self.flush()

    def flush(self):
        with self.lock:
            if not self.buf:
                return
            rows, self.buf = self.buf, []
            self.last_flush = time.time()
            try:
                self.db.executemany("INSERT INTO readings(ts,temp,alarm) VALUES(?,?,?)", rows)
                self.db.commit()
            except Exception as e:
                self.error = f"Save failed: {e}"

    def _q(self, sql, args=()):
        with self.lock:
            self.flush()
            try:
                return self.db.execute(sql, args).fetchall()
            except Exception as e:
                self.error = f"Database error: {e}"
                return []

    def readings(self, t1, t2):
        """[(ts, temp, alarm)] with t1 <= ts <= t2, oldest first."""
        return self._q("SELECT ts,temp,alarm FROM readings WHERE ts BETWEEN ? AND ? ORDER BY ts", (t1, t2))

    def last_readings(self, n):
        rows = self._q("SELECT ts,temp,alarm FROM readings ORDER BY ts DESC LIMIT ?", (n,))
        rows.reverse()
        return rows

    def series(self, t1, t2, max_points=700):
        """Down-sampled series for long graphs: [(ts, avg, min, max)] using time buckets."""
        span = max(1.0, t2 - t1)
        bucket = max(1.0, span / max_points)
        return self._q("SELECT MIN(ts), AVG(temp), MIN(temp), MAX(temp) FROM readings WHERE ts BETWEEN ? AND ? "
                       "GROUP BY CAST((ts - ?) / ? AS INTEGER) ORDER BY 1", (t1, t2, t1, bucket))

    def daily_summary(self, days=60):
        """[(date, readings, min, avg, max)] newest day first."""
        return self._q("SELECT date(ts,'unixepoch','localtime') d, COUNT(*), MIN(temp), AVG(temp), MAX(temp) "
                       "FROM readings GROUP BY d ORDER BY d DESC LIMIT ?", (days,))

    def count_between(self, t1, t2):
        r = self._q("SELECT COUNT(*) FROM readings WHERE ts BETWEEN ? AND ?", (t1, t2))
        return r[0][0] if r else 0

    def count(self):
        r = self._q("SELECT COUNT(*) FROM readings")
        return r[0][0] if r else 0

    def span(self):
        r = self._q("SELECT MIN(ts), MAX(ts) FROM readings")
        return (r[0][0], r[0][1]) if r and r[0][0] is not None else (None, None)

    def stats(self, t1, t2=None):
        """(count, min, max, avg) of the readings since t1."""
        t2 = t2 or time.time() + 5
        r = self._q("SELECT COUNT(*), MIN(temp), MAX(temp), AVG(temp) FROM readings WHERE ts BETWEEN ? AND ?", (t1, t2))
        return r[0] if r and r[0][0] else (0, None, None, None)

    # ---------------------------------------------------------------- alarms
    def alarm_start(self, ts, peak, limit):
        with self.lock:
            cur = self.db.execute("INSERT INTO alarms(start,end,peak,limit_c) VALUES(?,?,?,?)", (ts, None, peak, limit))
            self.db.commit()
            return cur.lastrowid

    def alarm_update(self, aid, peak):
        with self.lock:
            self.db.execute("UPDATE alarms SET peak=? WHERE id=?", (peak, aid))
            self.db.commit()

    def alarm_end(self, aid, ts):
        with self.lock:
            self.db.execute("UPDATE alarms SET end=? WHERE id=?", (ts, aid))
            self.db.commit()

    def close_open_alarms(self):
        """An alarm that was running when the app was closed ends at the last reading."""
        with self.lock:
            self.flush()
            r = self.db.execute("SELECT MAX(ts) FROM readings").fetchone()
            last = r[0] if r and r[0] else time.time()
            self.db.execute("UPDATE alarms SET end=? WHERE end IS NULL", (last,))
            self.db.commit()

    def alarms(self, since=0.0, limit=500):
        rows = self._q("SELECT id,start,end,peak,limit_c FROM alarms WHERE start >= ? ORDER BY start DESC LIMIT ?",
                       (since, limit))
        return [{"id": r[0], "start": r[1], "end": r[2], "peak": r[3] or 0.0, "limit": r[4]} for r in rows]

    def alarm_count(self, since=0.0):
        r = self._q("SELECT COUNT(*) FROM alarms WHERE start >= ?", (since,))
        return r[0][0] if r else 0

    # ---------------------------------------------------------------- sessions and prefs
    def session_start(self, port=""):
        with self.lock:
            cur = self.db.execute("INSERT INTO sessions(start,end,port) VALUES(?,?,?)", (time.time(), None, port))
            self.db.commit()
            self.session_id = cur.lastrowid

    def session_end(self):
        with self.lock:
            self.flush()
            if self.session_id:
                self.db.execute("UPDATE sessions SET end=? WHERE id=?", (time.time(), self.session_id))
                self.db.commit()

    def session_count(self):
        r = self._q("SELECT COUNT(*) FROM sessions")
        return r[0][0] if r else 0

    def get_pref(self, k, default=None):
        r = self._q("SELECT v FROM prefs WHERE k=?", (k,))
        return r[0][0] if r else default

    def set_pref(self, k, v):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO prefs(k,v) VALUES(?,?)", (k, str(v)))
            self.db.commit()

    # ---------------------------------------------------------------- maintenance
    def export_csv(self, path, t1=0.0, t2=None):
        t2 = t2 or time.time() + 5
        n = 0
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["date_time", "unix_time", "temperature_c", "temperature_f", "alarm"])
            for ts, t, a in self.readings(t1, t2):
                w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)), f"{ts:.0f}",
                            f"{t:.1f}", f"{t * 9 / 5 + 32:.1f}", a])
                n += 1
        return n

    def prune(self, keep_days):
        """Deletes readings older than keep_days (0 = keep everything)."""
        if keep_days <= 0:
            return 0
        with self.lock:
            cur = self.db.execute("DELETE FROM readings WHERE ts < ?", (time.time() - keep_days * 86400,))
            self.db.commit()
            return cur.rowcount

    def clear_all(self):
        with self.lock:
            self.buf = []
            self.db.executescript("DELETE FROM readings; DELETE FROM alarms; DELETE FROM sessions;")
            self.db.commit()

    def size_bytes(self):
        try:
            return os.path.getsize(self.path)
        except Exception:
            return 0

    def close(self):
        self.session_end()
        self.flush()
        try:
            self.db.close()
        except Exception:
            pass
