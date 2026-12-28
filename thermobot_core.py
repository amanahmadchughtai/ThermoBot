"""
ThermoBot core - serial link, data logging, voice assistant, notifications and the DAA engine.
(The window is in thermobot_ui.py, start the program with temp_monitor.py.)
"""
import json
import math
import os
import queue
import re
import smtplib
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from email.message import EmailMessage

try:
    import serial
    import serial.tools.list_ports
except ImportError:                       # the app still opens (demo mode) without pyserial
    serial = None
try:
    import speech_recognition as sr
except ImportError:
    sr = None
try:
    import audioop
except ImportError:
    try:
        import audioop_lts as audioop
    except ImportError:
        audioop = None

import daa_algorithms as daa
try:
    import lstm_predict                  # trained LSTM (numpy only); the old straight-line prediction is the fallback
except Exception:
    lstm_predict = None
from thermobot_store import Store, APP_DIR

BAUD = 9600
DEMO = "--demo" in sys.argv
STALE_SECONDS = 5
LIMIT_C = 40.0                # default alarm limit (the Arduino reports the real one)
LIMIT_MIN = 30.0
LIMIT_MAX = 60.0
ALERT_GAP = 3.0               # seconds of silence between repeated alarm warnings
LIVE_GAP = 3
BOT_NAME = "ThermoBot"
CREATORS = "Aman and Alishba"

ui_q = queue.Queue()          # messages for the window
speak_q = queue.Queue()       # sentences to speak
send_q = queue.Queue()        # commands to the Arduino, e.g. "L:45.0"
speaking = threading.Event()
history = deque(maxlen=3700)  # (time, temp, alarm) for the live graph, about 1 hour (reloaded from the database)
recent = deque(maxlen=120)    # (time, temp) for the trend
alarms = []                   # newest first: {"id", "start", "end", "peak"}
STORE = None                  # permanent storage (SQLite), see init_store()
extremes = {}      # (kept empty: window_text() reads the highest and lowest value from the history)
skipped_alerts = deque(maxlen=30)   # alerts the greedy scheduler did not speak (still shown on the dashboard)
state = {"spoke_at": 0.0, "mute_until": 0.0, "temp": None, "last": 0.0, "alert": False,
         "port": None, "auto": True, "live": False, "awake": False, "hearing": False, "thinking": False,
         "limit": LIMIT_C, "limit_pending": None, "limit_seen": None,
         "min": None, "max": None, "sum": 0.0, "n": 0, "started": time.time(),
         "alarm_count": 0, "connected": False, "port_name": "", "last_notify": 0.0,
         "day_start": 0.0, "sensor_error": False, "sensor_error_at": 0.0, "sensor_room": "Lab",
         "blocked": set(), "warn_margin": 3.0, "rise_alert_at": 0.0, "open_alarm": None, "voice_on": True,
         "baseline": None, "keep_days": 90}      # baseline None = automatic (median of the period)
DB_FILE = os.environ.get("THERMOBOT_DB", "")

WAKE_WORDS = ("thermobot", "thermo bot", "thermal bot", "thermo but", "thermo bought", "thermobots",
              "hey thermo", "termo bot", "tharmo", "ٹھرمو", "تھرمو", "ٹرمو")
THANKS_WORDS = ("thank", "thanks", "shukriya", "shukria", "شکریہ", "شکریا")
CELSIUS_WORDS = ("celsius", "celcius", "centigrade", "سیلسیس", "سیلسئس", "سینٹی گریڈ")
FAHRENHEIT_WORDS = ("fahrenheit", "farenheit", "forenheit", "fahrenhight", "fahrenheight", "foreignheight", "foreign height", "farenhight", "fahrenhite", "فارن ہائیٹ", "فارنہائیٹ", "فارن ہیٹ")
STOP_WORDS = ("stop", "بند کرو", "بس کرو")
LIVE_WORDS = ("keep telling", "keep saying", "keep updating", "keep speaking", "continuously", "live update",
              "every few seconds", "لگاتار", "مسلسل")

# ---------------------------------------------------------------- speaking
_ps = {"proc": None}
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_PS_LOOP = ("Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "while ($true) { $l = [Console]::In.ReadLine(); if ($l -eq $null) { break }; "
            "try { $s.Speak($l) } catch { }; [Console]::Out.WriteLine('done'); [Console]::Out.Flush() }")


def say_fast(text):
    """One PowerShell process stays open, so speech starts almost instantly."""
    pr = _ps["proc"]
    if pr is None or pr.poll() is not None:
        pr = subprocess.Popen(["powershell", "-NoProfile", "-Command", _PS_LOOP], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                              encoding="utf-8", creationflags=_NOWIN)
        _ps["proc"] = pr
    pr.stdin.write(text.replace("\n", " ") + "\n")
    pr.stdin.flush()
    if not pr.stdout.readline():
        _ps["proc"] = None
        raise RuntimeError("speech process closed")


def say_windows(text):
    """Speak with Windows' built-in voice (no extra install needed)."""
    try:
        say_fast(text)
        return
    except Exception:
        _ps["proc"] = None
    safe = text.replace("'", "''")
    script = ("Add-Type -AssemblyName System.Speech; "
              "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.Speak('{safe}')")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True, creationflags=_NOWIN)
    if r.returncode != 0:
        ui_q.put(("log", "Speech error: " + (r.stderr.strip()[:200] or "unknown")))


def speaker_worker():
    while True:
        text = speak_q.get()
        state["spoke_at"] = time.time()
        try:
            if state["voice_on"]:
                say_windows(text)
        except Exception as e:
            ui_q.put(("log", f"Speech error: {e}"))
        finally:
            state["spoke_at"] = time.time()
            if speak_q.empty():
                speaking.clear()


def run_safe(fn):
    """Start a background thread; show any crash in the log box."""
    def runner():
        try:
            fn()
        except Exception as e:
            ui_q.put(("log", f"{fn.__name__} stopped: {e}"))
    threading.Thread(target=runner, daemon=True).start()


def speak(text, log=True):
    if log:
        ui_q.put(("log", "AI: " + text))
    speaking.set()
    speak_q.put(text)


# ----------------------------------------------------------- permanent storage
def midnight(ts=None):
    lt = time.localtime(ts or time.time())
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


def init_store():
    """Opens the database, reloads the last hour for the graph and today's statistics."""
    global STORE
    path = DB_FILE or (os.path.join(APP_DIR, "thermobot_demo.db") if DEMO else None)
    STORE = Store(path) if path else Store()
    STORE.close_open_alarms()
    STORE.session_start()
    now = time.time()
    state["day_start"] = midnight()
    for ts, t, a in STORE.readings(now - 3600, now):
        history.append((ts, t, a))
        for w in extremes.values():
            w.add(ts, t)
    load_today()
    alarms[:] = STORE.alarms(limit=200)
    try:
        state["keep_days"] = int(STORE.get_pref("keep_days", 90))
        b = STORE.get_pref("baseline", "auto")
        state["baseline"] = None if b in ("auto", "", None, "None") else float(b)
        state["sensor_room"] = STORE.get_pref("sensor_room", "Lab")
        state["blocked"] = set(json.loads(STORE.get_pref("blocked", "[]")))
        state["warn_margin"] = float(STORE.get_pref("warn_margin", 3.0))
        if state["keep_days"]:
            STORE.prune(state["keep_days"])
    except Exception:
        pass
    if STORE.error:
        ui_q.put(("log", STORE.error))
    return STORE


def load_today():
    n, mn, mx, avg = STORE.stats(state["day_start"])
    state["n"], state["min"], state["max"] = n, mn, mx
    state["sum"] = (avg or 0.0) * n
    state["alarm_count"] = STORE.alarm_count(state["day_start"])


def today_points():
    """[(timestamp, temperature)] since midnight, oldest first, from the database."""
    return [(ts, t) for ts, t, _ in STORE.readings(state["day_start"], time.time() + 5)] if STORE else []


# ----------------------------------------------------------- helpers
def fresh_temp():
    if state["temp"] is None or time.time() - state["last"] > STALE_SECONDS:
        return None
    return state["temp"]


def c2f(c):
    return c * 9 / 5 + 32


def unit_from(t):
    c = any(w in t for w in CELSIUS_WORDS)
    f = any(w in t for w in FAHRENHEIT_WORDS)
    if c and not f:
        return "c"
    if f and not c:
        return "f"
    return "both"


def has(t, *words):
    """True if any word / phrase is in the text. Short words must match a whole word;
    longer words also match their endings (alarm -> alarms)."""
    tokens = re.findall(r"[a-z']+", t)
    tokset = set(tokens)
    for w in words:
        if not w.isascii():
            if w in t:
                return True
        elif " " in w:
            if re.search(r"\b" + re.escape(w), t):
                return True
        elif len(w) <= 3:
            if w in tokset:
                return True
        elif any(tok.startswith(w) for tok in tokens):
            return True
    return False


def get_number(t):
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    return float(m.group(1)) if m else None


def fmt(c, unit, joiner="which is"):
    f = c2f(c)
    if unit == "c":
        return f"{c:.1f} degree Celsius"
    if unit == "f":
        return f"{f:.1f} degree Fahrenheit"
    return f"{c:.1f} degree Celsius, {joiner} {f:.1f} degree Fahrenheit"


def fmt_dur_words(sec):
    sec = int(round(sec))
    if sec < 60:
        return f"{sec} second" + ("" if sec == 1 else "s")
    m, r = divmod(sec, 60)
    base = f"{m} minute" + ("" if m == 1 else "s")
    return base if r == 0 else f"{base} and {r} second" + ("" if r == 1 else "s")


# ----------------------------------------------------------- live answers
def temp_text(unit):
    c = fresh_temp()
    if c is None:
        return "I am not receiving any reading from the device."
    return "The temperature right now is " + fmt(c, unit) + "."


def limit_text(unit):
    c = state["limit"]
    if unit == "c":
        return f"The maximum normal temperature is {c:g} degree Celsius."
    if unit == "f":
        return f"The maximum normal temperature is {c2f(c):g} degree Fahrenheit."
    return f"The maximum normal temperature is {c:g} degree Celsius, which is {c2f(c):g} degree Fahrenheit."


def status_text():
    c = fresh_temp()
    if c is None:
        return "I am not receiving any reading from the device."
    lim = state["limit"]
    if state["alert"]:
        return (f"The alarm is on. The temperature is {c:.1f} degree Celsius, which is above the limit of "
                f"{lim:g} degree Celsius. The red LED and the buzzer are on.")
    return (f"Everything is normal. The temperature is {c:.1f} degree Celsius, which is below the limit of "
            f"{lim:g} degree Celsius. The green LED is on.")


def trend_info():
    if len(recent) < 5:
        return "→", "Stable", 0.0
    now_ts, now_t = recent[-1]
    ref = recent[0]
    for ts, tv in recent:
        if now_ts - ts <= 30:
            ref = (ts, tv)
            break
    delta = now_t - ref[1]
    if delta > 0.3:
        return "↑", "Rising", delta
    if delta < -0.3:
        return "↓", "Falling", delta
    return "→", "Stable", delta


def trend_text(unit):
    if state["n"] < 5:
        return "I need a few more readings before I can tell the trend."
    _, word, delta = trend_info()
    if word == "Stable":
        return "The temperature is stable. It changed by less than half a degree in the last 30 seconds."
    verb = "risen" if delta > 0 else "fallen"
    return f"The temperature is {word.lower()}. It has {verb} by {abs(delta):.1f} degree Celsius in the last 30 seconds."


def stats_text(t, unit):
    if state["n"] == 0:
        return "I have not received any readings yet."
    lo, hi, avg = state["min"], state["max"], state["sum"] / state["n"]
    want_lo = has(t, "lowest", "minimum", "min", "coldest")
    want_hi = has(t, "highest", "maximum", "max", "hottest")
    want_avg = has(t, "average")
    parts = []
    if want_lo or not (want_hi or want_avg):
        parts.append("the lowest was " + fmt(lo, unit, "or"))
    if want_hi or not (want_lo or want_avg):
        parts.append("the highest was " + fmt(hi, unit, "or"))
    if want_avg or not (want_lo or want_hi):
        parts.append("the average was " + fmt(avg, unit, "or"))
    return "Today, " + ", ".join(parts) + "."


def alarm_history_text():
    n = state["alarm_count"]
    if n == 0 or not alarms:
        return "There has been no alarm today."
    ev = alarms[0]
    when = time.strftime("%I:%M %p", time.localtime(ev["start"]))
    dur = fmt_dur_words((ev["end"] or time.time()) - ev["start"])
    word = "alarm" if n == 1 else "alarms"
    ongoing = " It is still going on." if ev["end"] is None else ""
    return (f"There have been {n} {word} today. The last one began at {when}, lasted {dur} "
            f"and reached {ev['peak']:.1f} degree Celsius.{ongoing}")


def connection_text():
    if fresh_temp() is not None:
        where = f" on {state['port_name']}" if state["port_name"] else ""
        return f"Yes, the Arduino is connected{where} and sending a new reading every second."
    return "I am not receiving data from the Arduino. Check the USB cable and press Connect."


def uptime_text():
    mins = int((time.time() - state["started"]) // 60)
    if mins < 1:
        return "I started less than a minute ago."
    return f"I have been running for {mins} minutes."


def convert_text(t, num):
    if num is None:
        return None
    c_at = min([t.find(w) for w in CELSIUS_WORDS if w in t] or [-1])
    f_at = min([t.find(w) for w in FAHRENHEIT_WORDS if w in t] or [-1])
    if not has(t, "convert", "conversion", "equal", "equals", "how much is", "what is"):
        return None
    if c_at < 0 and f_at < 0:
        return None
    to_f = ("to fahrenheit" in t or "in fahrenheit" in t or "into fahrenheit" in t)
    to_c = ("to celsius" in t or "in celsius" in t or "into celsius" in t)
    if to_f and not to_c:
        return f"{num:g} degree Celsius is {c2f(num):.1f} degree Fahrenheit."
    if to_c and not to_f:
        return f"{num:g} degree Fahrenheit is {(num - 32) * 5 / 9:.1f} degree Celsius."
    if c_at >= 0 and (f_at < 0 or c_at < f_at):
        return f"{num:g} degree Celsius is {c2f(num):.1f} degree Fahrenheit."
    return f"{num:g} degree Fahrenheit is {(num - 32) * 5 / 9:.1f} degree Celsius."


def send_limit(v, announce=False):
    """Send a new alarm limit to the Arduino and check that it was accepted."""
    state["limit_pending"] = (v, time.time())
    send_q.put(f"L:{v:.1f}\n")
    ui_q.put(("limit_sent", v))

    def check():
        ok = abs(state["limit"] - v) < 0.05
        state["limit_pending"] = None
        ui_q.put(("limit_result", (v, ok)))
        if announce:
            speak("Done. The Arduino confirmed the new alarm limit." if ok else
                  "The Arduino did not confirm. Please upload the new Arduino code.")
    threading.Timer(3.5, check).start()


def set_limit_by_voice(v):
    if v < LIMIT_MIN or v > LIMIT_MAX:
        return f"The alarm limit can only be set between {LIMIT_MIN:g} and {LIMIT_MAX:g} degrees Celsius."
    send_limit(v, announce=True)
    return f"Okay, setting the alarm limit to {v:g} degrees Celsius."



# ----------------------------------------------------------- DAA features used by the assistant and the windows
MAP = {  # a simulated building: the real sensor is in ONE room; the others are only graph nodes
    "rooms": {"Lab": (0.10, 0.30), "Store": (0.10, 0.74), "Office": (0.38, 0.12), "Server Room": (0.36, 0.90),
              "Corridor A": (0.30, 0.50), "Corridor B": (0.62, 0.28), "Hall": (0.58, 0.58),
              "Library": (0.80, 0.12), "Canteen": (0.78, 0.86), "Main Exit": (0.94, 0.52),
              "Fire Exit": (0.94, 0.20), "Back Exit": (0.05, 0.96)},
    "exits": ["Main Exit", "Fire Exit", "Back Exit"],
    "corridors": [("Lab", "Corridor A", 6), ("Store", "Corridor A", 8), ("Lab", "Store", 11),
                  ("Corridor A", "Office", 7), ("Corridor A", "Hall", 10), ("Corridor A", "Server Room", 12),
                  ("Office", "Corridor B", 9), ("Hall", "Corridor B", 6), ("Hall", "Main Exit", 12),
                  ("Hall", "Canteen", 9), ("Corridor B", "Library", 7), ("Corridor B", "Fire Exit", 14),
                  ("Server Room", "Back Exit", 8), ("Canteen", "Main Exit", 10), ("Library", "Fire Exit", 9)],
}


def build_graph():
    g = {r: [] for r in MAP["rooms"]}
    for a, b, w in MAP["corridors"]:
        g[a].append((b, float(w)))
        g[b].append((a, float(w)))
    return g


def escape_route(src=None, blocked=None):
    """Dijkstra (own min-heap): shortest way from the sensor room to the nearest exit.
    Returns (exit, metres, [rooms]) or None."""
    src = src or state["sensor_room"]
    blocked = set(state["blocked"] if blocked is None else blocked) - {src}
    return daa.nearest_exit(build_graph(), src, MAP["exits"], blocked)


def route_text():
    r = escape_route()
    src = state["sensor_room"]
    if r is None:
        return f"No safe way out was found from {src}. Every route is blocked."
    ex, dist, path = r
    steps = ", then ".join(path[1:-1]) if len(path) > 2 else ""
    via = f" through {steps}" if steps else ""
    return f"The shortest escape route from {src} is{via} to the {ex}. It is about {dist:g} metres."


def hottest_text(unit):
    pts = today_points()
    if len(pts) < 10:
        return "I do not have enough readings today to find the hottest period."
    base = state["baseline"] if state["baseline"] is not None else sorted_today().median() + 1.0
    hp = daa.hottest_period(pts, base)
    if hp is None:
        return f"Today the temperature never went above the baseline of {base:g} degree Celsius."
    f = lambda ts: time.strftime("%I:%M %p", time.localtime(ts))
    return (f"The hottest period today was from {f(hp['start'])} to {f(hp['end'])}, about {fmt_dur_words(hp['seconds'])}. "
            f"The average was {fmt(hp['avg'], unit, 'or')} and the peak was {fmt(hp['peak'], unit, 'or')}.")


_sorted_cache = {"key": None, "log": None}


def sorted_today():
    """The log of today, sorted by temperature with merge sort (cached until new readings arrive)."""
    key = (state["day_start"], state["n"] // 20)
    if _sorted_cache["key"] != key:
        rows = [(ts, t, a) for ts, t, a in STORE.readings(state["day_start"], time.time() + 5)] if STORE else []
        _sorted_cache.update(key=key, log=daa.SortedLog(rows))
    return _sorted_cache["log"]


def range_text(t, unit):
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if len(nums) < 2:
        return "Please say two temperatures, for example, how many readings between 35 and 40."
    lo, hi = sorted((float(nums[0]), float(nums[1])))
    if unit == "f":
        lo, hi = (lo - 32) * 5 / 9, (hi - 32) * 5 / 9
    log = sorted_today()
    if not len(log):
        return "I do not have any readings today."
    n = log.count_between(lo, hi)
    mins = n / 60.0
    return (f"Today there were {n} readings between {lo:g} and {hi:g} degree Celsius, which is about "
            f"{mins:.1f} minutes.")


def median_text(unit):
    log = sorted_today()
    if not len(log):
        return "I do not have any readings today."
    return (f"Today the median temperature is {fmt(log.median(), unit, 'or')}. The lowest is {log.minimum()[1]:.1f} "
            f"and the highest is {log.maximum()[1]:.1f} degree Celsius.")


def above_text(unit):
    pts = today_points()
    if len(pts) < 2:
        return "I do not have enough readings today."
    secs = daa.time_above(pts, state["limit"])
    if secs < 1:
        return f"Today the temperature has not been at or above {state['limit']:g} degree Celsius."
    return f"Today the temperature was at or above {state['limit']:g} degree Celsius for {fmt_dur_words(secs)}."


def window_span(t):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(second|sec|minute|min|hour|hr)", t)
    if m:
        n, u = float(m.group(1)), m.group(2)
        return n * (1 if u.startswith("sec") else 3600 if u.startswith(("hour", "hr")) else 60)
    if "hour" in t:
        return 3600
    return 60 if "minute" in t else None


def window_text(t, unit):
    span = window_span(t)
    if span is None:
        return None
    if span in extremes and extremes[span].high() is not None and len(history):
        hi, lo = extremes[span].high(), extremes[span].low()
    else:
        now = time.time()
        vals = [x for ts, x, _ in history if ts >= now - span]
        if not vals:
            return "I do not have readings for that period yet."
        hi, lo = max(vals), min(vals)
    name = fmt_dur_words(span) if span < 3600 else ("1 hour" if span == 3600 else f"{span / 3600:g} hours")
    return f"In the last {name}, the highest was {fmt(hi, unit, 'or')} and the lowest was {fmt(lo, unit, 'or')}."


def slope_per_sec(points):
    """Least-squares slope (degree Celsius per second) of [(t, temp), ...]."""
    n = len(points)
    if n < 5 or points[-1][0] - points[0][0] < 10:
        return 0.0
    mt = sum(p[0] for p in points) / n
    mv = sum(p[1] for p in points) / n
    den = sum((p[0] - mt) ** 2 for p in points)
    return sum((p[0] - mt) * (p[1] - mv) for p in points) / den if den else 0.0


def predict_info():
    """(seconds until the limit is reached, slope per minute) or (None, slope)."""
    now = time.time()
    pts = [p for p in recent if now - p[0] <= 90]
    sl = slope_per_sec(pts)
    c = fresh_temp()
    if c is None or state["alert"]:
        return None, sl * 60
    if slope_per_sec([p for p in recent if now - p[0] <= 30]) <= 0.004:      # not rising right now: no countdown
        return None, sl * 60
    if lstm_predict and lstm_predict.available() and len(recent) >= 60:      # AI model: LSTM neural network
        try:
            eta = lstm_predict.seconds_to_limit([p[1] for p in recent], state["limit"])
            if eta is not None:
                return eta, sl * 60
            if sl <= 0.004:
                return None, sl * 60
        except Exception:
            pass
    if sl <= 0.004:
        return None, sl * 60
    return (state["limit"] - c) / sl, sl * 60


def predict_text(unit):
    eta, per_min = predict_info()
    if fresh_temp() is None:
        return "I am not receiving any reading from the device."
    if state["alert"]:
        return "The alarm is already on."
    if eta is None:
        return "The temperature is not rising, so it will not reach the alarm limit soon."
    return (f"The temperature is rising by {per_min:.1f} degree per minute. At this rate it will reach the alarm limit "
            f"in about {fmt_dur_words(eta)}.")


def database_text():
    n = STORE.count() if STORE else 0
    return (f"Every reading is saved in a database file on this laptop, so nothing is lost when you switch it off. "
            f"I have {n} readings stored so far.")


def check_early_warning(c):
    """Warns when the temperature is climbing fast, before the alarm limit is reached."""
    now = time.time()
    if state["alert"] or now - state["rise_alert_at"] < 120:
        return
    pts = [p for p in recent if now - p[0] <= 30]
    if len(pts) >= 15 and slope_per_sec(pts) * 30 >= 2.0 and c < state["limit"]:
        state["rise_alert_at"] = now
        ui_q.put(("log", "Early warning: temperature is rising fast."))
        ui_q.put(("rise", c))
        say_alert("rise", "Early warning. The temperature is rising fast.")


# ----------------------------------------------------------- greedy alert scheduler (activity selection)
_alock = threading.Lock()
_abatch = []
_atimer = [None]


def say_alert(kind, text, critical=False):
    """Alerts that arrive together overlap in time. Critical alerts (alarm ON) are always spoken; of the
    others, the greedy earliest-finish-first rule keeps the largest number that do not overlap."""
    now = time.time()
    dur = max(1.0, len(text) * 0.07)
    with _alock:
        _abatch.append({"kind": kind, "text": text, "start": now, "finish": now + dur, "critical": critical})
        if _atimer[0] is None:
            _atimer[0] = threading.Timer(0.4, _flush_alerts)
            _atimer[0].daemon = True
            _atimer[0].start()


def plan_alerts(batch):
    """Returns (spoken, skipped) for a list of alert dicts (pure function, used by the Algorithms window too)."""
    crit = [a for a in batch if a["critical"]]
    rest = [a for a in batch if not a["critical"]]
    free = [a for a in rest if not any(a["start"] < c["finish"] and c["start"] < a["finish"] for c in crit)]
    blocked = [a for a in rest if a not in free]
    acts = [(i, a["start"], a["finish"]) for i, a in enumerate(free)]
    chosen, skipped = daa.activity_selection(acts)
    spoken = crit + [free[c[0]] for c in chosen]
    spoken = daa.merge_sort(spoken, key=lambda a: a["start"])
    return spoken, blocked + [free[c[0]] for c in skipped]


def _flush_alerts():
    with _alock:
        batch = _abatch[:]
        _abatch.clear()
        _atimer[0] = None
    if not batch:
        return
    spoken, skipped = plan_alerts(batch)
    for a in spoken:
        speak(a["text"], log=(a["kind"] != "high_repeat"))
    for a in skipped:
        skipped_alerts.appendleft({"time": a["start"], "text": a["text"], "kind": a["kind"]})
        ui_q.put(("skipped", a))
        ui_q.put(("log", "Alert not spoken (overlap): " + a["text"]))


# ----------------------------------------------------------- fixed knowledge about the project
ABOUT_WORDS = ("about yourself", "about your self", "about you", "introduce yourself", "introduction",
               "what can you do", "what do you do", "اپنے بارے", "اپنا تعارف")
NAME_WORDS = ("your name", "who are you", "what are you", "تمہارا نام", "آپ کا نام")
WHO_VERBS = ("made", "make", "build", "built", "creat", "design", "train", "develop", "program", "invent", "behind")
WHO_URDU = ("کس نے",)

ABOUT_TEXT = (f"I am {BOT_NAME}, a smart temperature assistant, built and trained by {CREATORS}. "
              "I measure the temperature with a thermistor connected to an Arduino, show it in Celsius and Fahrenheit, "
              "and warn you with a buzzer and a spoken alert when it gets too high. You can simply talk to me, "
              "so it is hands free. This is very useful today, because overheating is a real risk in homes, labs, "
              "server rooms and medicine storage, and an early warning prevents damage and fires. "
              "My software is written in Python on the laptop, together with Arduino code for the sensor.")
NAME_TEXT = f"I am {BOT_NAME}, the smart temperature assistant, built and trained by {CREATORS}."
CREATOR_TEXT = f"I was designed, built and trained by {CREATORS}."
HELP_TEXT = ("You can ask me about the current temperature in Celsius or Fahrenheit, the alarm limit, the lowest, "
             "highest and average readings, the trend, the alarm history, whether everything is normal, how the project "
             "works, its components, and who built it. You can also say, set the limit to 45.")
REFUSAL = ("I can only answer questions about this temperature monitoring project, such as the current temperature, "
           "the alarm limit, how the system works, or its components.")


def info_alarm():
    lim = state["limit"]
    return (f"The alarm turns on when the temperature reaches {lim:g} degree Celsius, which is {c2f(lim):g} degree "
            f"Fahrenheit, and turns off again at {lim - 1:g} degree. This one degree gap is called hysteresis, and it "
            "stops the alarm from switching on and off again and again. When it is on, the red LED and the buzzer turn on, "
            "the green LED turns off, and I repeat a spoken warning until the temperature is normal.")


def info_leds():
    return ("The green LED is on while the temperature is normal. When the temperature reaches the alarm limit of "
            f"{state['limit']:g} degree Celsius, the green LED turns off, and the red LED and the buzzer turn on.")


DAA_INFO = [
    (("merge sort", "sorting", "sort the", "sort algorithm"),
     lambda: ("I sort the temperature log with merge sort, written from scratch. Merge sort takes "
              "n log n time in every case. After sorting, the minimum, maximum and "
              "median are known immediately.")),
    (("hottest period", "hottest time", "peak period"),
     lambda: ("To find the hottest period, I cut the day into 10-minute parts. Every reading adds how far it is above a baseline, "
              "by default the typical median temperature of the day, to its part. The part with the biggest total is the hottest period.")),
    (("edit distance", "levenshtein", "dynamic programming", "misheard", "mis-heard", "wrong word"),
     lambda: ("Edit distance counts the fewest letter changes needed to turn one phrase into another. I use it so that a "
              "mis-heard command, like temprature, still matches the correct command.")),
    (("dijkstra", "shortest path", "escape route", "evacuation", "exit"),
     lambda: ("Dijkstra's algorithm with a binary min-heap finds the shortest route from the room in alarm to the nearest "
              "exit on a map of rooms and corridors. The room map is a simulation, because there is one sensor.")),
    (("greedy", "activity selection", "overlapping alert", "schedule"),
     lambda: ("When several spoken alerts overlap in time, the greedy activity selection rule, earliest finish first, picks "
              "the largest number of alerts that can be spoken one after another. Alerts that are not spoken stay on the screen.")),
    (("daa", "algorithms", "analysis of algorithms", "complexity"),
     lambda: ("This project uses merge sort, edit distance for voice commands, Dijkstra with a min-heap for the escape "
              "route, and a greedy alert scheduler.")),
    (("database", "saved", "save the data", "stored", "storage", "history", "export", "csv"),
     database_text),
]

INFO = [
    (("what should i do", "what do i do", "what to do", "safety", "dangerous", "danger", "emergency"),
     lambda: ("If the alarm is on, the temperature is above the limit. Move away from or switch off the heat source, ventilate "
              "or cool the area, and wait until the green LED comes back on and I say the temperature is normal.")),
    (("sensor error", "error mean", "error message", "not working", "problem"),
     lambda: ("Sensor error appears when the Arduino reads an impossible value, usually because the thermistor wire is loose or "
              "broken. Check the screw terminal and the resistor.")),
    (("whatsapp", "email", "notification", "notifications", "message", "notify", "sms"),
     lambda: ("When the alarm starts, I can send an email and a WhatsApp message with the temperature and the limit, and "
              "another message when it is back to normal. You set this up in the Notifications window.")),
    (("hysteresis", "alarm", "alert", "when does the buzzer", "when will the buzzer"), info_alarm),
    (("buzzer", "led", "leds", "light", "beep"), info_leds),
    (("sensor", "thermistor", "ntc", "probe"),
     lambda: ("The sensor is a 10 kilo-ohm NTC thermistor. NTC means its resistance falls as the temperature rises. "
              "It is connected with a 10 kilo-ohm resistor as a voltage divider, and the Arduino reads the voltage on pin A zero.")),
    (("arduino", "microcontroller", "controller", "board", "brain", "atmega", "processor"),
     lambda: ("The brain of the project is an Arduino Uno with an ATmega328P microcontroller. It reads the sensor with its "
              "10-bit analog to digital converter, calculates the temperature, controls the LCD, the LEDs and the buzzer, "
              "and sends the data to the laptop over USB.")),
    (("lcd", "display", "screen"),
     lambda: ("A 16 by 2 character LCD shows the word Temperature on the first line, and the temperature in Celsius and "
              "Fahrenheit on the second line. It runs in 4-bit mode on Arduino pins 2 to 7.")),
    (("component", "components", "parts", "hardware", "made of", "made from", "materials", "equipment"),
     lambda: ("The hardware has an Arduino Uno, a 10 kilo-ohm NTC thermistor, a 10 kilo-ohm resistor, a 16 by 2 LCD, a green LED, "
              "a red LED, a buzzer, resistors, a perfboard and an 8 volt battery pack, all inside a plastic box. "
              "The laptop runs this Python application.")),
    (("accurate", "accuracy", "precision", "precise", "calibrate", "calibration", "error margin"),
     lambda: ("The Arduino averages twenty readings every second, and the display resolution is about one tenth of a degree. "
              "The real accuracy depends on the thermistor tolerance, so for the best result it can be calibrated against a "
              "reference thermometer.")),
    (("formula", "equation", "steinhart", "beta", "calculate", "calculation", "math", "maths", ),
     lambda: ("I use the Beta equation, a simple form of the Steinhart-Hart equation. The Arduino first calculates the thermistor "
              "resistance from the analog value, then converts it to kelvin with a Beta constant of 3950, and finally to "
              "Celsius and Fahrenheit.")),
    (("how often", "refresh", "update rate", "every second", "how fast", "frequency"),
     lambda: "The Arduino measures and sends a new reading every second, and the LCD and this screen update at the same time."),
    (("voice", "speech", "recognition", "microphone", "wake word", "listen", "listening"),
     lambda: ("I listen through the laptop microphone. When you say Hey ThermoBot, I wake up and answer your questions in "
              "English or Urdu, until you say Thanks ThermoBot. Speech recognition uses the internet, and my answers are "
              "spoken with the Windows voice.")),
    (("python", "language", "software", "code", "programming", "programmed", "coded"),
     lambda: "The Arduino program is written in C plus plus using the Arduino IDE, and this laptop application is written in Python."),
    (("power", "battery", "usb", "supply", "voltage", "powered"),
     lambda: ("The circuit is powered through the USB cable from the laptop. For stand-alone use, an 8 volt battery pack "
              "connected through a push button can power it.")),
    (("range", "how hot can", "how cold can", "measurable", "maximum measurable"),
     lambda: (f"The thermistor can measure from below zero to about 100 degrees, but the circuit is most accurate near room "
              f"temperature up to about 80 degrees Celsius. The alarm limit can be set between {LIMIT_MIN:g} and "
              f"{LIMIT_MAX:g} degrees Celsius.")),
    (("limitation", "limitations", "future", "improve", "improvement", "upgrade", "enhancement"),
     lambda: ("Right now speech recognition needs the internet, and the laptop features need the USB cable. In the future it could "
              "use Wi-Fi, save the data to a file and use a smarter AI model.")),
    (("use", "uses", "benefit", "benefits", "advantage", "advantages", "application", "applications", "useful", "purpose", "why"),
     lambda: ("It watches the temperature all the time and warns you early by light, buzzer and voice. This is useful in homes, "
              "labs, workshops, server rooms and medicine storage, because early warning prevents damage and fires, and "
              "you can check it simply by talking.")),
    (("project", "system", "works", "work", "working", "principle", "how does"),
     lambda: ("The thermistor changes its resistance with temperature. The Arduino converts the voltage to a number, calculates "
              "degrees Celsius with the Beta equation, shows it on the LCD, and sends it to this laptop every second. "
              "If the temperature reaches the limit, the red LED and the buzzer turn on and I speak a warning.")),
    (("difference between", "what is celsius", "what is fahrenheit", "what is kelvin", "celsius scale",
      "fahrenheit scale", "what are the units", "which units"),
     lambda: ("Celsius is the metric temperature scale, where water freezes at zero and boils at 100. Fahrenheit freezes at "
              "32 and boils at 212. To convert, multiply Celsius by 9, divide by 5 and add 32. This project shows both.")),
]

QUESTION_WORDS = ("what", "who", "how", "when", "where", "why", "which", "tell", "can", "could", "is", "are",
                  "do", "does", "will", "explain", "describe", "give", "show")


def route(t):
    """Returns the answer text for a project question, or None."""
    unit = unit_from(t)
    num = get_number(t)
    if "limit" in t and has(t, "set", "change", "make", "adjust", "increase", "decrease", "update", "put", "raise", "lower") \
            and num is not None:
        return set_limit_by_voice(num)
    conv = convert_text(t, num)
    if conv:
        return conv
    if has(t, "hottest period", "hottest time", "when was it hottest", "peak period", "hottest part", "hottest hour"):
        return hottest_text(unit)
    if has(t, "escape route", "nearest exit", "get out", "evacuation", "way out", "exit route", "emergency exit"):
        return route_text()
    if has(t, "how many readings", "readings between", "range of", "readings in the range") and num is not None:
        return range_text(t, unit)
    if has(t, "median"):
        return median_text(unit)
    if has(t, "how long", "how much time", "for how long") and has(t, "above", "over", "exceed", "higher than", "hot"):
        return above_text(unit)
    if has(t, "when will", "how long until", "how long before", "time to alarm", "will it reach", "prediction", "predict", "time left", "alarm ring soon", "will the alarm ring", "alarm go off", "alarm soon"):
        return predict_text(unit)
    if has(t, "last", "past") and has(t, "highest", "lowest", "maximum", "minimum", "hottest", "coldest", "max", "min") \
            and has(t, "minute", "minutes", "hour", "hours", "second", "seconds"):
        w = window_text(t, unit)
        if w:
            return w
    if has(t, *ABOUT_WORDS):
        return ABOUT_TEXT
    if has(t, *NAME_WORDS):
        return NAME_TEXT
    if (("who" in t and has(t, *WHO_VERBS)) or has(t, *WHO_URDU, "your creator", "your maker", "your developer")):
        return CREATOR_TEXT
    if has(t, "what can i ask", "what can you answer", "what can you tell", "help", "commands", "what questions", "what do you know"):
        return HELP_TEXT
    if has(t, "alarm on", "alert on", "is it safe", "is it normal", "any alert", "any alarm", "status", "is everything",
           "all ok", "all okay", "too hot", "is it hot", "is the alarm"):
        return status_text()
    if has(t, "how many alarm", "how many alert", "last alarm", "last alert", "alarm history", "when did the alarm",
           "alarms so far", "number of alarm", "times has the alarm", "alert history"):
        return alarm_history_text()
    if has(t, "trend", "rising", "falling", "going up", "going down", "increasing", "decreasing", "getting hotter",
           "getting colder", "getting hot", "getting cold"):
        return trend_text(unit)
    stats = has(t, "highest", "lowest", "minimum", "average", "so far", "recorded", "since you started",
                "since start", "today", "coldest", "hottest")
    stats = stats or (has(t, "max", "maximum", "min") and has(t, "reading", "readings", "recorded", "so far", "today"))
    if stats and not has(t, "limit", "threshold"):
        return stats_text(t, unit)
    if has(t, "limit", "threshold", "normal temperature", "alarm temperature", "max", "maximum", "زیادہ سے زیادہ"):
        return limit_text(unit)
    if has(t, "connected", "connection", "which port", "com port", "is the arduino"):
        return connection_text()
    if has(t, "how long", "uptime", "running for") and has(t, "running", "uptime", "working", "on", "you", "been"):
        return uptime_text()
    for words, fn in DAA_INFO + INFO:
        if has(t, *words):
            return fn()
    if has(t, "temp", "how hot", "how cold", "degree", "degrees", "درجہ", "حرارت", "ٹیمپریچر", "ٹمپریچر", "گرمی") \
            or has(t, *CELSIUS_WORDS) or has(t, *FAHRENHEIT_WORDS):
        return temp_text(unit)
    return None


INTENTS = {
    "temperature": lambda t: temp_text(unit_from(t)),
    "limit": lambda t: limit_text(unit_from(t)),
    "status": lambda t: status_text(),
    "trend": lambda t: trend_text(unit_from(t)),
    "stats": lambda t: stats_text(t, unit_from(t)),
    "alarms": lambda t: alarm_history_text(),
    "hottest": lambda t: hottest_text(unit_from(t)),
    "route": lambda t: route_text(),
    "predict": lambda t: predict_text(unit_from(t)),
    "help": lambda t: HELP_TEXT,
    "about": lambda t: ABOUT_TEXT,
}
_vocab = {}


def vocabulary():
    """All single words that the keyword router knows (used to repair mis-heard words)."""
    if not _vocab:
        words = set()
        for ph in [p for v in daa.COMMANDS.values() for p in v]:
            words.update(w for w in ph.split() if w.isascii())
        for kws, _ in DAA_INFO + INFO:
            for k in kws:
                words.update(w for w in k.split() if w.isascii() and len(w) >= 4)
        words.update(("temperature", "fahrenheit", "celsius", "maximum", "minimum", "average", "highest", "lowest",
                      "alarm", "limit", "status", "trend", "sensor", "buzzer", "arduino", "thermistor", "hottest"))
        _vocab["w"] = sorted(words)
    return _vocab["w"]


def correct_text(t):
    """Replaces mis-heard words by the closest known word (edit distance)."""
    voc = vocabulary()
    known = set(voc)
    out = []
    for w in t.split():
        if len(w) >= 6 and w.isascii() and w.isalpha() and w not in known:
            best, d = daa.closest_word(w, [v for v in voc if len(v) >= 6], 1 if len(w) < 9 else 2)
            out.append(best if best else w)
        else:
            out.append(w)
    return " ".join(out)


def fuzzy_wake(t):
    """True if a word (or two words joined) is within edit distance 2 of 'thermobot'."""
    toks = re.findall(r"[a-z]+", t)
    cands = [w for w in toks if len(w) >= 6]
    cands += [toks[i] + toks[i + 1] for i in range(len(toks) - 1)]
    return any(7 <= len(w) <= 11 and daa.edit_distance(w, "thermobot") <= 2 for w in cands)



# ----------------------------------------------------------- flexible understanding (synonyms + typos + Roman Urdu)
CONCEPTS = {
    "TEMP": ("temp", "temperature", "degree", "degrees", "hot", "warm", "cold", "heat", "heated", "thermometer", "reading",
             "celsius", "fahrenheit", "garmi", "garam", "thand", "thanda", "tapman", "درجہ", "حرارت", "گرمی", "ٹمپریچر", "ٹمپریچر"),
    "NOW": ("now", "current", "currently", "moment", "presently", "abhi", "filhal", "right", "اب", "ابھی"),
    "LIMIT": ("limit", "threshold", "maximum", "ceiling", "cutoff", "setpoint", "boundary", "safe", "upper", "had", "حد"),
    "ALARM": ("alarm", "alert", "buzzer", "beep", "siren", "warning", "ring", "rang", "bajna", "بزر", "الارم"),
    "STATUS": ("normal", "ok", "okay", "fine", "danger", "dangerous", "problem", "wrong", "safe", "status", "condition",
               "theek", "thik", "sahi", "خطرہ", "ٹھیک"),
    "COUNT": ("many", "count", "number", "times", "total", "kitni", "kitne", "کتنی", "کتنے"),
    "TREND": ("rising", "falling", "increasing", "decreasing", "trend", "climbing", "dropping", "heating", "cooling",
              "up", "down", "barh", "ghat"),
    "HIGH": ("highest", "maximum", "peak", "hottest", "top", "biggest", "max", "zyada", "ziada", "sabse", "زیادہ"),
    "LOW": ("lowest", "minimum", "coldest", "smallest", "min", "kam", "least", "کم"),
    "AVG": ("average", "mean", "typical", "avg", "ausat", "اوسط"),
    "WHEN": ("when", "period", "time", "hour", "which", "kab", "kaunsa", "کب"),
    "ROUTE": ("exit", "escape", "evacuate", "evacuation", "route", "path", "run", "nikal", "bahar", "باہر"),
    "PREDICT": ("reach", "until", "before", "soon", "predict", "prediction", "eta", "left", "pohanch", "countdown"),
    "ABOUT": ("yourself", "introduce", "introduction", "تعارف"),
    "ACTIVE": ("ring", "ringing", "rang", "active", "going", "sounding", "buzzing"),
    "POINT": ("point", "level", "upto"),
    "HELP": ("help", "commands", "ask", "able", "madad"),
    "DAY": ("today", "day", "aaj", "آج"),
}
# (intent, groups that must ALL be present). The rule with the most groups wins.
SMART_RULES = [
    ("hottest", ("HIGH", "WHEN")), ("hottest", ("TEMP", "HIGH", "WHEN")),
    ("route", ("ROUTE",)),
    ("predict", ("PREDICT", "TEMP")), ("predict", ("PREDICT", "LIMIT")), ("predict", ("PREDICT", "ALARM")),
    ("alarms", ("ALARM", "COUNT")), ("alarms", ("ALARM", "DAY")), ("alarms", ("ALARM", "WHEN")),
    ("limit", ("ALARM", "TEMP", "ACTIVE")), ("limit", ("LIMIT", "POINT")), ("limit", ("LIMIT", "TEMP")), ("limit", ("LIMIT", "ALARM")), ("limit",  ("LIMIT",)),
    ("stats", ("HIGH", "TEMP")), ("stats", ("LOW", "TEMP")), ("stats", ("AVG", "TEMP")),
    ("stats", ("HIGH", "DAY")), ("stats", ("LOW", "DAY")), ("stats", ("AVG", "DAY")),
    ("trend", ("TREND",)),
    ("status", ("ALARM", "ACTIVE")), ("status", ("STATUS", "NOW")), ("status", ("STATUS", "ALARM")), ("status", ("STATUS", "TEMP")), ("status", ("ALARM",)), ("status", ("STATUS",)),
    ("temperature", ("TEMP", "NOW")), ("temperature", ("TEMP",)),
    ("about", ("ABOUT",)), ("help", ("HELP",)),
]


def concept_hits(t):
    """Which concept groups appear in the sentence (typos within edit distance 1 are tolerated)."""
    toks = re.findall(r"[a-z']+|[\u0600-\u06ff]+", t.lower())
    hits = set()
    for g, words in CONCEPTS.items():
        for w in words:
            for tok in toks:
                if tok == w or (w.isascii() and len(w) >= 4 and len(tok) > len(w) and tok.startswith(w) and len(tok) - len(w) <= 3) or (
                        w.isascii() and len(w) >= 5 and len(tok) >= 5 and abs(len(tok) - len(w)) <= 1
                        and daa.edit_distance(tok, w) <= 1):
                    hits.add(g)
                elif not w.isascii() and w in tok:
                    hits.add(g)
    return hits


def smart_pick(t):
    hits = concept_hits(t)
    best, bn = None, 0
    for intent, groups in SMART_RULES:
        if all(g in hits for g in groups) and len(groups) > bn:
            best, bn = intent, len(groups)
    return best, bn, hits


def smart_understand(t, min_groups=1):
    best, bn, hits = smart_pick(t)
    if best is None or bn < min_groups:
        return None
    ui_q.put(("log", f"(understood as: {best})"))
    extra = (" highest" if "HIGH" in hits else "") + (" lowest" if "LOW" in hits else "") + (" average" if "AVG" in hits else "")
    return INTENTS[best](t + extra)


def project_words(t):
    return bool(concept_hits(t) & {"TEMP", "LIMIT", "ALARM", "STATUS", "TREND", "ROUTE", "PREDICT", "HIGH", "LOW", "AVG"})


def understand(t):
    """Exact keywords first; if that fails, repair mis-heard words and try again; then edit-distance matching of
    whole command phrases. Returns the answer text or None."""
    if has(t, "alarm ring soon", "will the alarm ring", "alarm go off", "alarm soon", "when will the alarm",
           "how long until", "will it reach", "time to alarm"):
        return predict_text(unit_from(t))                    # clear prediction wording always wins
    if not re.search(r"\d", t) and not has(t, "who", "made", "built", "convert", "set"):
        reply = smart_understand(t, min_groups=2)           # a clear, specific meaning wins over loose keywords
        if reply is not None:
            return reply
    reply = route(t)
    if reply is not None:
        return reply
    reply = smart_understand(t)
    if reply is not None:
        return reply
    t2 = correct_text(t)
    if t2 != t:
        reply = route(t2)
        if reply is not None:
            ui_q.put(("log", f"(understood as: {t2})"))
            return reply
    m = daa.match_command(t2, daa.COMMANDS)
    if m:
        ui_q.put(("log", f"(closest command: '{m[1]}', edit distance {m[2]})"))
        return INTENTS[m[0]](t)
    return None


def looks_like_question(t):
    words = t.split()
    return len(words) >= 3 and (has(t, *QUESTION_WORDS) or "?" in t)


# ----------------------------------------------------------- LLM (fine-tuned small model, runs offline in Ollama)
LLM_URL = "http://localhost:11434/api/chat"
LLM_MODEL = "thermobot"


def ask_llm(question):
    """Sends the question and the live readings to the local ThermoBot LLM (Ollama). Returns text or None
    (None when Ollama is not running, so the normal rule-based assistant keeps working)."""
    try:
        c = fresh_temp()
        eta, per_min = predict_info()
        live = {"temp": None if c is None else round(c, 1), "limit": state["limit"], "alarm": bool(state["alert"]),
                "rate": round(per_min / 60, 2), "hot_room": None, "eta": None if eta is None else round(eta, 1),
                "sensor_ok": c is not None}
        if c is None:
            facts = "The sensor is not connected."
        else:
            gap = state["limit"] - c
            facts = ("The alarm is ON, the room is above the limit." if state["alert"] else
                     f"The room is {gap:.1f} degrees below the limit, so it is safe." if gap > 5 else
                     f"The room is only {gap:.1f} degrees below the limit, be careful." if gap > 0 else
                     "The room is at the limit.")
        msgs = [{"role": "system", "content": "You are ThermoBot, a temperature monitoring assistant. Answer in one or "
                 "two short sentences using only the readings given. " + facts + " Live readings: " + json.dumps(live)},
                {"role": "user", "content": question}]
        body = json.dumps({"model": LLM_MODEL, "messages": msgs, "stream": False,
                           "options": {"temperature": 0.2, "num_predict": 80, "num_gpu": 0}}).encode()
        req = urllib.request.Request(LLM_URL, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            ans = json.loads(r.read().decode())["message"]["content"].strip()
        return ans or None
    except Exception:
        return None


def handle_command(t):
    """t = recognised text in lower case. Returns True if it was handled."""
    if has(t, *STOP_WORDS):
        state["live"] = False
        ui_q.put(("live", False))
        speak("Okay, live updates stopped.")
        return True
    if has(t, *LIVE_WORDS):
        state["live"] = True
        ui_q.put(("live", True))
        speak("Okay, I will keep telling you the temperature.")
        return True
    reply = None
    if looks_like_question(t) and len(t.split()) >= 6 and not re.search(r"\d", t) and project_words(t):
        # a long, open question that the keyword rules would only match loosely: the LLM answers it first
        if route(t) is None and smart_pick(t)[1] < 3:
            reply = ask_llm(t)
            if reply:
                ui_q.put(("log", "(answered by the LLM)"))
    if reply is None:
        reply = understand(t)
    if reply is None and looks_like_question(t):
        llm = ask_llm(t) if project_words(t) else None       # the LLM only answers ThermoBot questions the rules missed
        ui_q.put(("log", "(answered by the LLM)")) if llm else None
        reply = llm or (("I did not fully understand that. " + HELP_TEXT) if project_words(t) else REFUSAL)
    if reply is None:
        return False
    speak(reply)
    return True


def set_awake(on):
    state["awake"] = on
    ui_q.put(("mic", "Listening ...  say \"Thanks ThermoBot\" when done" if on else "Say: \"Hey ThermoBot\""))


def process_text(text):
    """Wake-word state machine. Returns True if the text was used."""
    t = text.lower()
    woke = has(t, *WAKE_WORDS) or fuzzy_wake(t)
    if not state["awake"]:
        if not woke:
            return False
        ui_q.put(("log", f"You: {text}"))
        set_awake(True)
        if not handle_command(t):
            speak("Yes?")
        return True
    if has(t, *THANKS_WORDS):
        ui_q.put(("log", f"You: {text}"))
        set_awake(False)
        speak("You are welcome.")
        return True
    if handle_command(t):
        ui_q.put(("log", f"You: {text}"))
        return True
    if woke:
        ui_q.put(("log", f"You: {text}"))
        speak("Yes?")
        return True
    return False


# ----------------------------------------------------------- background workers
def live_worker():
    """When live mode is ON, keeps speaking the latest reading."""
    while True:
        time.sleep(1)
        if (not state["live"] or state["alert"] or speaking.is_set() or state["hearing"]):
            continue
        c = fresh_temp()
        if c is None:
            continue
        speak(f"{c:.1f} degree Celsius, {c2f(c):.1f} degree Fahrenheit.")
        time.sleep(LIVE_GAP)


def alert_worker():
    """While the alarm is ON, keeps saying 'Temperature high alert' until it is normal again."""
    while True:
        time.sleep(0.4)
        if (state["alert"] and not speaking.is_set() and time.time() >= state["mute_until"]
                and time.time() - state["last"] <= STALE_SECONDS):
            speak("Temperature high alert.", log=False)
            time.sleep(ALERT_GAP)


def set_alert(on):
    now = time.time()
    if on and not state["alert"]:
        peak = state["temp"] or 0.0
        aid = STORE.alarm_start(now, peak, state["limit"]) if STORE else None
        alarms.insert(0, {"id": aid, "start": now, "end": None, "peak": peak, "limit": state["limit"]})
        state["alarm_count"] += 1
        ui_q.put(("log", "ALERT: temperature above limit (buzzer ON)"))
        say_alert("high", "Warning! Temperature is too high.", critical=True)
        notify_event("alarm")
    if not on and state["alert"]:
        if alarms and alarms[0]["end"] is None:
            alarms[0]["end"] = now
            if STORE and alarms[0].get("id"):
                STORE.alarm_end(alarms[0]["id"], now)
        ui_q.put(("log", "Temperature is back to normal."))
        say_alert("normal", "Temperature is back to normal.", critical=True)
        notify_event("normal")
    if on != state["alert"]:
        ui_q.put(("alert", on))
    state["alert"] = on


def record_reading(c, alarm=False):
    now = time.time()
    if STORE and now >= state["day_start"] + 86400:        # a new day began: restart today's statistics
        state["day_start"] = midnight(now)
        load_today()
    state["temp"] = c
    state["last"] = now
    recent.append((now, c))
    history.append((now, c, 1 if alarm else 0))
    for w in extremes.values():
        w.add(now, c)
    if STORE:
        STORE.add_reading(now, c, alarm)
    state["min"] = c if state["min"] is None else min(state["min"], c)
    state["max"] = c if state["max"] is None else max(state["max"], c)
    state["sum"] += c
    state["n"] += 1


def handle_line(line):
    if line.startswith("E:"):
        if not state["sensor_error"]:
            state["sensor_error"] = True
            ui_q.put(("log", "SENSOR ERROR: check the thermistor wire."))
            say_alert("sensor", "Sensor error. Please check the thermistor wire.", critical=True)
            notify_event("sensor")
        state["sensor_error_at"] = time.time()
        ui_q.put(("sensor", True))
        return
    m = re.match(r"T:\s*(-?\d+(?:\.\d+)?)\s*,\s*A:\s*([01])(?:\s*,\s*L:\s*(\d+(?:\.\d+)?))?", line)
    if not m:
        return
    is_alert = m.group(2) == "1"
    if state["sensor_error"]:
        state["sensor_error"] = False
        ui_q.put(("log", "Sensor is working again."))
        ui_q.put(("sensor", False))
    record_reading(float(m.group(1)), is_alert)
    if m.group(3):
        lim = float(m.group(3))
        state["limit"] = lim
        if lim != state["limit_seen"]:
            state["limit_seen"] = lim
            ui_q.put(("limit", lim))
    set_alert(is_alert)
    if is_alert and alarms and alarms[0]["end"] is None and state["temp"] > alarms[0]["peak"]:
        alarms[0]["peak"] = state["temp"]
        if STORE and alarms[0].get("id"):
            STORE.alarm_update(alarms[0]["id"], state["temp"])
    check_early_warning(state["temp"])
    ui_q.put(("temp", (state["temp"], is_alert)))


def list_ports():
    if serial is None:
        return []
    return [(p.device, p.description or "") for p in serial.tools.list_ports.comports()]


def find_arduino_port():
    """The port that looks like an Arduino (or its USB chip), or the only port if there is just one."""
    ports = list_ports()
    for dev, desc in ports:
        d = desc.lower()
        if any(k in d for k in ("arduino", "ch340", "ch341", "usb serial", "usb-serial", "wch", "ftdi", "cp210")):
            return dev
    return ports[0][0] if len(ports) == 1 else None


def serial_worker():
    if serial is None:
        ui_q.put(("status", "pyserial is not installed"))
        return
    ser = None
    opened = None
    while True:
        port = state["port"]
        if port != opened:
            if ser:
                ser.close()
                ser = None
            opened = port
            if port:
                try:
                    ser = serial.Serial(port, BAUD, timeout=1)
                    state["port_name"] = port
                    ui_q.put(("status", f"Connected: {port}"))
                except serial.SerialException:
                    ui_q.put(("status", f"Cannot open {port}"))
                    opened = None
                    time.sleep(2)
                    continue
        if ser:
            try:
                while not send_q.empty():          # commands for the Arduino, e.g. "L:45.0"
                    ser.write(send_q.get_nowait().encode())
                line = ser.readline().decode(errors="ignore").strip()
            except serial.SerialException:
                ser = None
                opened = None
                ui_q.put(("status", "Disconnected, retrying..."))
                continue
            if line:
                handle_line(line)
        else:
            time.sleep(0.2)


def demo_worker():
    import random
    t = 30.0
    state["port_name"] = "DEMO"
    ui_q.put(("status", "DEMO mode (fake data)"))
    step = 0
    while True:
        step += 1
        while not send_q.empty():
            m = re.match(r"L:\s*(\d+(?:\.\d+)?)", send_q.get_nowait())
            if m:
                state["limit"] = float(m.group(1))
        drift = 0.9 if (step // 70) % 2 == 0 else -0.8        # warm up for a while, then cool down
        t = max(25.0, min(48.0, t + random.uniform(-0.6, 0.6) * 0.8 + drift * 0.24))
        handle_line(f"T:{t:.1f},A:{1 if t >= state['limit'] else 0},L:{state['limit']:.1f}")
        time.sleep(1)


# ----------------------------------------------------------- notifications (free: Gmail + CallMeBot WhatsApp)
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".thermobot_lite")
CONFIG_FILE = os.path.join(CONFIG_DIR, "settings.json")
cfg = {"email_on": False, "email_from": "", "email_pass": "", "email_to": "",
       "wa_on": False, "wa_phone": "", "wa_key": "", "repeat_min": 10}


def load_cfg():
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k in cfg:
            if k in data:
                cfg[k] = data[k]
    except Exception:
        pass


def save_cfg():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def send_email(subject, body):
    sender = cfg["email_from"].strip()
    password = cfg["email_pass"].replace(" ", "")
    to = [x for x in re.split(r"[,; ]+", cfg["email_to"]) if x.strip()]
    if not (sender and password and to):
        raise ValueError("fill in the Gmail address, the App Password and the receiver")
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=25) as s:
        s.login(sender, password)
        s.send_message(msg)


def send_whatsapp(text):
    phone = re.sub(r"[^\d+]", "", cfg["wa_phone"])
    key = cfg["wa_key"].strip()
    if not (phone and key):
        raise ValueError("fill in the WhatsApp number and the CallMeBot key")
    url = ("https://api.callmebot.com/whatsapp.php?"
           + urllib.parse.urlencode({"phone": phone, "text": text, "apikey": key}))
    with urllib.request.urlopen(url, timeout=25) as r:
        reply = r.read().decode("utf-8", "ignore")
        if r.status != 200:
            raise RuntimeError(re.sub(r"<[^>]+>", " ", reply).strip()[:120])


def _run(name, fn, *args):
    try:
        fn(*args)
        ui_q.put(("log", f"{name} message sent."))
    except Exception as e:
        ui_q.put(("log", f"{name} failed: {e}"))


def send_all(subject, text, test=False):
    if DEMO and not test:
        ui_q.put(("log", "Demo mode: notification not sent."))
        return
    if cfg["email_on"]:
        threading.Thread(target=_run, args=("Email", send_email, subject, text), daemon=True).start()
    if cfg["wa_on"]:
        threading.Thread(target=_run, args=("WhatsApp", send_whatsapp, text), daemon=True).start()


def notify_event(kind):
    """kind: 'alarm', 'reminder', 'normal' or 'sensor'."""
    if not (cfg["email_on"] or cfg["wa_on"]):
        return
    c = state["temp"] if state["temp"] is not None else 0.0
    lim = state["limit"]
    when = time.strftime("%d %b %Y, %H:%M:%S")
    if kind == "sensor":
        subject = "ThermoBot: SENSOR ERROR"
        text = f"ThermoBot ALERT\nThe Arduino reports a sensor error. Check the thermistor wire.\nTime: {when}"
    elif kind == "normal":
        subject = f"ThermoBot: temperature back to normal ({c:.1f} °C)"
        text = f"ThermoBot: the temperature is back to normal.\nTemperature: {c:.1f} °C ({c2f(c):.1f} °F)\nTime: {when}"
    else:
        head = "ThermoBot ALERT" if kind == "alarm" else "ThermoBot ALERT (still high)"
        subject = f"{head}: {c:.1f} °C"
        text = (f"{head}\nTemperature: {c:.1f} °C ({c2f(c):.1f} °F)\nAlarm limit: {lim:g} °C\nTime: {when}")
    state["last_notify"] = time.time()
    send_all(subject, text)


def reminder_worker():
    """While the alarm lasts, repeats the message every few minutes (0 = off)."""
    while True:
        time.sleep(5)
        mins = cfg.get("repeat_min", 0)
        try:
            mins = float(mins)
        except Exception:
            mins = 0
        if (state["alert"] and mins > 0 and fresh_temp() is not None
                and time.time() - state.get("last_notify", 0.0) >= mins * 60):
            notify_event("reminder")


# ------------------------------------------------------------ voice input
audio_q = queue.Queue()
END_SILENCE_IDLE = 0.35   # seconds of silence that end a short phrase while waiting for the wake word
END_SILENCE_AWAKE = 0.55  # a little longer while a conversation is going on
MAX_PHRASE = 8.0          # longest question, seconds
MIN_ENERGY = 250          # lowest microphone loudness treated as speech


def recognise(rec, audio, lang):
    try:
        return rec.recognize_google(audio, language=lang)
    except sr.UnknownValueError:
        return None


def recog_worker():
    """Turns recorded audio into text (English and Urdu at the same time)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    rec = sr.Recognizer()
    pool = ThreadPoolExecutor(max_workers=4)
    while True:
        audio = audio_q.get()
        state["thinking"] = True
        try:
            futs = [pool.submit(recognise, rec, audio, lang) for lang in ("en-US", "ur-PK")]
            for f in as_completed(futs):
                try:
                    text = f.result()
                except sr.RequestError:
                    ui_q.put(("log", "Internet is needed for speech recognition."))
                    continue
                except Exception as e:
                    ui_q.put(("log", f"Recognition error: {e}"))
                    continue
                if text and process_text(text):
                    break
        except Exception as e:
            ui_q.put(("log", f"Voice error: {e}"))
        finally:
            state["thinking"] = False


def capture_loop(rec, src):
    """Listens all the time. Audio is thrown away while the laptop is speaking,
    and a new question is picked up the moment the laptop stops."""
    chunk_s = src.CHUNK / float(src.SAMPLE_RATE)
    width = src.SAMPLE_WIDTH
    base = max(rec.energy_threshold, MIN_ENERGY)
    ui_q.put(("log", f"Microphone ready (sound level threshold {base:.0f})."))
    preroll = deque(maxlen=6)
    frames, started, silent, voiced, total = [], False, 0.0, 0.0, 0.0
    while True:
        buf = src.stream.read(src.CHUNK)
        now = time.time()
        if speaking.is_set() or now - state["spoke_at"] < 0.35 or not (state["auto"] or state["awake"]):
            frames, started, silent, voiced, total = [], False, 0.0, 0.0, 0.0
            state["hearing"] = False
            preroll.clear()
            continue
        thresh = base * (1.6 if state["alert"] else 1.0)     # the buzzer is loud, so be less sensitive
        loud = audioop.rms(buf, width) > thresh
        if not started:
            if loud:
                started = True
                frames = list(preroll) + [buf]
                voiced, total, silent = chunk_s, chunk_s, 0.0
                state["hearing"] = True
            else:
                preroll.append(buf)
            continue
        frames.append(buf)
        total += chunk_s
        if loud:
            voiced += chunk_s
            silent = 0.0
        else:
            silent += chunk_s
        end_after = END_SILENCE_AWAKE if state["awake"] else END_SILENCE_IDLE
        if silent >= end_after or total >= MAX_PHRASE:
            state["hearing"] = False
            if voiced >= 0.25:
                audio_q.put(sr.AudioData(b"".join(frames), src.SAMPLE_RATE, width))
            frames, started, silent, voiced, total = [], False, 0.0, 0.0, 0.0
            preroll.clear()


def simple_loop(rec, mic):
    """Fallback: the standard (slower) way of listening."""
    while True:
        if not (state["auto"] or state["awake"]) or speaking.is_set():
            time.sleep(0.1)
            continue
        t_start = time.time()
        try:
            with mic as src:
                audio = rec.listen(src, timeout=5, phrase_time_limit=7)
        except sr.WaitTimeoutError:
            continue
        if speaking.is_set() or state["spoke_at"] >= t_start - 0.5:
            continue
        audio_q.put(audio)


def voice_worker():
    if sr is None or audioop is None:
        ui_q.put(("log", "Voice input needs SpeechRecognition and PyAudio (see the install steps)."))
        return
    rec = sr.Recognizer()
    try:
        try:
            mic = sr.Microphone(sample_rate=16000)   # smaller audio = faster recognition
            src = mic.__enter__()
        except Exception:
            mic = sr.Microphone()
            src = mic.__enter__()
        rec.adjust_for_ambient_noise(src, 1)
    except Exception as e:
        ui_q.put(("log", f"Microphone error: {e}"))
        return
    set_awake(False)
    run_safe(recog_worker)
    try:
        capture_loop(rec, src)
    except Exception as e:
        ui_q.put(("log", f"Fast listening stopped ({e}); using standard listening."))
        try:
            mic.__exit__(None, None, None)
        except Exception:
            pass
        simple_loop(rec, mic)

