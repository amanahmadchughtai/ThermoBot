"""ThermoBot window: shell (sidebar, top bar), Dashboard and Assistant pages."""
import queue
import time
import sys
import tkinter as tk
from tkinter import ttk, messagebox

import thermobot_core as core
from thermobot_core import state, ui_q, c2f
from ui_kit import (FONT, Theme, Card, FlatButton, Segmented, Toggle, Gauge, LineChart, label, frame, entry,
                    style_ttk, table, mix, fmt_dur)

PAGES = [("dashboard", "Dashboard", "Live temperature, alarm limit and today at a glance"),
         ("analytics", "Analytics", "Sorting, searching and the hottest period of your log"),
         ("lab", "Algorithms", "The DAA algorithms of ThermoBot, running live"),
         ("history", "History", "Everything that is saved on this laptop"),
         ("assistant", "Assistant", "Talk to ThermoBot or type a question"),
         ("settings", "Settings", "Alarm, voice, notifications and data")]


# ============================================================================ status helpers
def status_info():
    """(colour key, text) for the whole system."""
    if state["sensor_error"]:
        return "bad", "SENSOR ERROR"
    c = core.fresh_temp()
    if c is None:
        return "mute", "NO SIGNAL"
    if state["alert"]:
        return "bad", "ALARM"
    if c >= state["limit"] - state["warn_margin"]:
        return "warn", "WARNING"
    return "good", "NORMAL"


# ============================================================================ robot face
class Face(tk.Canvas):
    COLORS = {"sleeping": "sub", "listening": "good", "hearing": "accent", "thinking": "warn",
              "speaking": "accent", "alert": "bad"}
    TEXT = {"sleeping": ("Sleeping", "Say \"Hey ThermoBot\" to wake me"),
            "listening": ("Listening", "Ask me about the project"),
            "hearing": ("Hearing you ...", ""), "thinking": ("Thinking ...", ""),
            "speaking": ("Speaking", ""), "alert": ("ALERT", "Temperature is above the limit")}

    def __init__(self, th, parent, **kw):
        super().__init__(parent, highlightthickness=0, **kw)
        th.reg(self, bg="card")
        self.th = th
        self.k = 0

    @staticmethod
    def state_name():
        if core.speaking.is_set():
            return "speaking"
        if state["hearing"]:
            return "hearing"
        if state["thinking"]:
            return "thinking"
        if state["alert"]:
            return "alert"
        if state["awake"]:
            return "listening"
        return "sleeping"

    def draw(self):
        T = self.th.T
        W, H = self.winfo_width(), self.winfo_height()
        if W < 40 or H < 40:
            return
        st = self.state_name()
        col = T["bad"] if (st == "speaking" and state["alert"]) else T[self.COLORS[st]]
        S = min(W / 230.0, H / 165.0)
        ox, oy = (W - 230 * S) / 2, (H - 165 * S) / 2
        P = lambda x, y: (ox + x * S, oy + y * S)
        c = self
        c.delete("all")
        k = self.k
        cx = 115

        def rect(x0, y0, x1, y1, **kw):
            a, b = P(x0, y0)
            d, e = P(x1, y1)
            if "width" in kw:
                kw["width"] = max(1, kw["width"] * S)
            c.create_rectangle(a, b, d, e, **kw)

        def oval(x0, y0, x1, y1, **kw):
            a, b = P(x0, y0)
            d, e = P(x1, y1)
            if "width" in kw:
                kw["width"] = max(1, kw["width"] * S)
            c.create_oval(a, b, d, e, **kw)

        def line(x0, y0, x1, y1, w=4):
            a, b = P(x0, y0)
            d, e = P(x1, y1)
            c.create_line(a, b, d, e, fill=col, width=max(1, w * S), capstyle="round")

        def arc(x0, y0, x1, y1, start, extent, w=4):
            a, b = P(x0, y0)
            d, e = P(x1, y1)
            c.create_arc(a, b, d, e, start=start, extent=extent, style="arc", outline=col, width=max(1, w * S))

        line(cx, 14, cx, 38, 3)
        lit = st == "sleeping" or k % 4 < 2
        oval(cx - 8, 4, cx + 8, 20, fill=col if lit else T["border"], outline="")
        rect(cx - 65, 38, cx + 65, 142, outline=col, width=4, fill=T["input"])
        rect(cx - 77, 76, cx - 67, 108, fill=col, outline="")
        rect(cx + 67, 76, cx + 77, 108, fill=col, outline="")
        if st == "sleeping":
            line(cx - 45, 80, cx - 21, 80)
            line(cx + 21, 80, cx + 45, 80)
            line(cx - 16, 118, cx + 16, 118)
        else:
            if st == "thinking":
                r, ey = 9, 72
            elif st == "hearing":
                r, ey = 14, 80
            else:
                r, ey = (3 if k % 25 == 0 else 11), 80
            for ex in (cx - 33, cx + 33):
                oval(ex - r, ey - r, ex + r, ey + r, fill=col, outline="")
            if st == "speaking":
                h = 6 if k % 2 == 0 else 22
                oval(cx - 18, 108, cx + 18, 108 + h, fill=col, outline="")
            elif st == "listening":
                arc(cx - 26, 92, cx + 26, 132, 200, 140)
            elif st == "hearing":
                oval(cx - 9, 110, cx + 9, 128, outline=col, width=3)
                arc(cx + 78, 66, cx + 104, 114, -45, 90, 3)
                arc(cx - 104, 66, cx - 78, 114, 135, 90, 3)
            elif st == "thinking":
                for i in range(3):
                    rr = 5 if (k // 2) % 3 == i else 3
                    oval(cx - 16 + i * 16 - rr, 118 - rr, cx - 16 + i * 16 + rr, 118 + rr, fill=col, outline="")
            else:
                line(cx - 18, 120, cx + 18, 120)
                line(cx - 52, 60, cx - 20, 70)
                line(cx + 52, 60, cx + 20, 70)
        return st, col


# ============================================================================ pages
class Page:
    def __init__(self, app):
        self.app, self.th = app, app.th
        self.f = tk.Frame(app.content)
        app.th.reg(self.f, bg="bg")
        self.build()

    def build(self):
        pass

    def on_show(self):
        pass

    def on_tick(self):
        pass


class DashboardPage(Page):
    ZOOMS = (("1 min", 60), ("5 min", 300), ("1 hour", 3600), ("24 hours", 86400))

    def build(self):
        th, f = self.th, self.f
        self.zoom = 60
        self.ctrl = {"target": int(state["limit"]), "dirty": False, "sync": ("sub", "Waiting for the Arduino ...")}
        self.last_day_fetch = 0.0
        self.day_pts = []
        f.grid_columnconfigure(1, weight=1)
        f.grid_rowconfigure(0, weight=1)
        left = frame(th, f)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        left.configure(width=370)
        right = frame(th, f)
        right.grid(row=0, column=1, sticky="nsew")

        # ---- gauge
        gc = Card(th, left, "Live temperature")
        gc.pack(fill="x")
        self.gauge = Gauge(th, gc.body, height=270)
        self.gauge.pack(fill="x")
        self.lbl_pred = label(th, gc.body, "", fg="sub", size=9)
        self.lbl_pred.pack(pady=(2, 0))

        # ---- limit
        lc = Card(th, left, "Alarm limit", "saved in the Arduino")
        lc.pack(fill="x", pady=(14, 0))
        row = frame(th, lc.body, bg="card")
        row.pack(fill="x")
        FlatButton(th, row, "−", lambda: self.step(-1), size=14, padx=16, pady=2).pack(side="left")
        self.lbl_target = label(th, row, "40 °C", size=24, bold=True)
        self.lbl_target.pack(side="left", padx=14)
        FlatButton(th, row, "+", lambda: self.step(1), size=14, padx=16, pady=2).pack(side="left")
        self.lbl_target_f = label(th, row, "= 104 °F", fg="sub", size=10)
        self.lbl_target_f.pack(side="left", padx=14)
        pre = frame(th, lc.body, bg="card")
        pre.pack(fill="x", pady=(10, 0))
        for v in (35, 40, 45, 50):
            FlatButton(th, pre, f"{v}°", lambda v=v: self.set_target(v), size=9, padx=12, pady=3).pack(side="left", padx=(0, 6))
        self.apply_btn = FlatButton(th, lc.body, "Apply to Arduino", self.apply, kind="primary", pady=8)
        self.apply_btn.pack(fill="x", pady=(10, 0))
        self.lbl_sync = label(th, lc.body, "", fg="sub", size=8, bold=True, anchor="w", justify="left", wraplength=320)
        self.lbl_sync.pack(anchor="w", pady=(6, 0))

        # ---- quick actions
        qa = Card(th, left, "Quick actions")
        qa.pack(fill="x", pady=(14, 0))
        r2 = frame(th, qa.body, bg="card")
        r2.pack(fill="x")
        self.silence_btn = FlatButton(th, r2, "Silence voice 5 min", self.silence, size=9)
        self.silence_btn.pack(side="left", padx=(0, 6))
        FlatButton(th, r2, "Export CSV", self.app.export_csv, size=9).pack(side="left")

        # ---- tiles
        tiles = frame(th, right)
        tiles.pack(fill="x")
        self.tiles = {}
        for i, (key, title) in enumerate((("status", "Status"), ("trend", "Trend"), ("low", "Low today"),
                                          ("high", "High today"), ("avg", "Avg today"), ("alarms", "Alarms"))):
            tiles.grid_columnconfigure(i, weight=1, uniform="t")
            t = Card(th, tiles, title, pad=11)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            v = label(th, t.body, "--", size=14, bold=True, anchor="w")
            v.pack(fill="x")
            s = label(th, t.body, " ", fg="sub", size=8, anchor="w")
            s.pack(fill="x")
            self.tiles[key] = (v, s)

        # ---- chart
        cc = Card(th, right, "Temperature history")
        cc.pack(fill="both", expand=True, pady=(14, 0))
        top = frame(th, cc.body, bg="card")
        top.pack(fill="x")
        Segmented(th, top, [(a, b) for a, b in self.ZOOMS], 60, self.set_zoom).pack(side="left")
        self.lbl_chart = label(th, top, "hover the line to read a value", fg="mute", size=8)
        self.lbl_chart.pack(side="right")
        self.chart = LineChart(th, cc.body, height=200)
        self.chart.pack(fill="both", expand=True, pady=(8, 0))

        # ---- bottom row
        bot = frame(th, right)
        bot.pack(fill="x", pady=(14, 0))
        bot.grid_columnconfigure(0, weight=3, uniform="b")
        bot.grid_columnconfigure(1, weight=2, uniform="b")
        ac = Card(th, bot, "Recent alarms", "last 5")
        ac.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.tv = table(th, ac.body, ["Started", "Duration", "Peak", "Limit"], [150, 90, 90, 70], height=4)
        self.tv.box.pack(fill="x")
        self.lbl_skip = label(th, ac.body, "", fg="warn", size=8, anchor="w", wraplength=480, justify="left")
        self.lbl_skip.pack(fill="x", pady=(4, 0))
        mc = Card(th, bot, "Assistant")
        mc.grid(row=0, column=1, sticky="nsew")
        inner = frame(th, mc.body, bg="card")
        inner.pack(fill="x")
        self.face = Face(th, inner, width=120, height=100)
        self.face.pack(side="left")
        txt = frame(th, inner, bg="card")
        txt.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.face_lbl = label(th, txt, "", size=11, bold=True, anchor="w")
        self.face_lbl.pack(fill="x")
        self.face_sub = label(th, txt, "", fg="sub", size=8, anchor="w", wraplength=170, justify="left")
        self.face_sub.pack(fill="x")
        FlatButton(th, txt, "Ask a question", self.app.ask, kind="primary", size=9, pady=5).pack(anchor="w", pady=(6, 0))
        self.lbl_mic = label(th, mc.body, "", fg="warn", size=8, bold=True, anchor="w", wraplength=330, justify="left")
        self.lbl_mic.pack(fill="x", pady=(4, 0))
        self.refresh_limit_ui()

    # ---- limit control
    def refresh_limit_ui(self):
        v = self.ctrl["target"]
        self.lbl_target.configure(text=f"{v} °C")
        self.lbl_target_f.configure(text=f"= {c2f(v):.0f} °F")
        k, t = self.ctrl["sync"]
        self.lbl_sync.configure(text="●  " + t, fg=self.th.T.get(k, k))

    def set_target(self, v):
        v = max(int(core.LIMIT_MIN), min(int(core.LIMIT_MAX), v))
        self.ctrl["target"] = v
        self.ctrl["dirty"] = abs(v - state["limit"]) > 0.05
        self.ctrl["sync"] = ("warn", "Not applied yet - press Apply") if self.ctrl["dirty"] else ("good", "Synced with Arduino")
        self.refresh_limit_ui()

    def step(self, d):
        self.set_target(self.ctrl["target"] + d)

    def apply(self):
        self.ctrl["dirty"] = False
        self.ctrl["sync"] = ("warn", "Sending to the Arduino ...")
        self.refresh_limit_ui()
        ui_q.put(("log", f"Setting alarm limit to {self.ctrl['target']} °C ..."))
        core.send_limit(float(self.ctrl["target"]))

    def silence(self):
        state["mute_until"] = time.time() + 300
        ui_q.put(("log", "Spoken alarm warnings are silenced for 5 minutes."))
        self.silence_btn.set_text("Silenced ✓")
        self.th.root.after(2500, lambda: self.silence_btn.set_text("Silence voice 5 min"))

    def set_zoom(self, sec):
        self.zoom = sec
        self.last_day_fetch = 0
        self.update_chart()

    # ---- updates
    def on_limit(self, val):
        if not self.ctrl["dirty"] and state["limit_pending"] is None:
            self.ctrl["target"] = int(round(val))
            self.ctrl["sync"] = ("good", "Synced with Arduino")
            self.refresh_limit_ui()

    def on_limit_sent(self):
        self.ctrl["sync"] = ("warn", "Sending to the Arduino ...")
        self.refresh_limit_ui()

    def on_limit_result(self, v, ok):
        if ok:
            self.ctrl["target"] = int(round(v))
            self.ctrl["sync"] = ("good", "Arduino confirmed the new limit")
            ui_q.put(("log", f"Arduino confirmed: alarm limit is now {v:g} °C"))
        else:
            self.ctrl["sync"] = ("bad", "Arduino did not confirm - upload the new Arduino code")
            ui_q.put(("log", "Arduino did not confirm the new limit. Upload temp_monitor.ino first."))
        self.refresh_limit_ui()

    def update_chart(self):
        now = time.time()
        if self.zoom <= 3600:
            pts = [p for p in core.history if p[0] >= now - self.zoom]
            self.chart.set_data(pts, state["limit"], span=(now - self.zoom, now))
        else:
            if now - self.last_day_fetch > 20 or not self.day_pts:
                self.last_day_fetch = now
                rows = core.STORE.series(now - self.zoom, now, 600) if core.STORE else []
                self.day_pts = [(r[0], r[1], 0) for r in rows]
            self.chart.set_data(self.day_pts, state["limit"], span=(now - self.zoom, now))

    def update_all(self):
        T = self.th.T
        key, text = status_info()
        c = core.fresh_temp()
        eta, per_min = core.predict_info()
        sub = text
        self.gauge.set(c if not state["sensor_error"] else None, state["limit"], key if key != "mute" else "sub",
                       state["warn_margin"], sub)
        if state["alert"]:
            self.lbl_pred.configure(text="Alarm is ON  ·  red LED and buzzer active", fg=T["bad"])
        elif eta is not None and eta < 7200:
            self.lbl_pred.configure(text=f"Rising {per_min:.1f} °C/min  ·  limit in about {fmt_dur(eta)}", fg=T["warn"])
        else:
            self.lbl_pred.configure(text="Stable  ·  no alarm expected", fg=T["sub"])
        # tiles
        v, s = self.tiles["status"]
        v.configure(text=text, fg=T[key])
        s.configure(text=f"limit {state['limit']:g} °C")
        arrow, word, delta = core.trend_info()
        v, s = self.tiles["trend"]
        v.configure(text=f"{arrow}  {word}", fg=T["bad"] if word == "Rising" else T["good"] if word == "Falling" else T["fg"])
        s.configure(text=f"{delta:+.1f} °C in 30 s")
        n = state["n"]
        for k, val in (("low", state["min"]), ("high", state["max"]), ("avg", (state["sum"] / n) if n else None)):
            v, s = self.tiles[k]
            if val is None:
                v.configure(text="--", fg=T["fg"])
                s.configure(text=" ")
            else:
                v.configure(text=f"{val:.1f} °C", fg=T["fg"])
                s.configure(text=f"{c2f(val):.1f} °F")
        v, s = self.tiles["alarms"]
        v.configure(text=str(state["alarm_count"]), fg=T["warn"] if state["alarm_count"] else T["fg"])
        s.configure(text=("last " + time.strftime("%H:%M", time.localtime(core.alarms[0]["start"]))) if core.alarms and state["alarm_count"] else "none today")
        self.update_chart()
        self.refresh_alarms()

    def refresh_alarms(self):
        self.tv.delete(*self.tv.get_children())
        for a in core.alarms[:5]:
            end = a["end"] or time.time()
            self.tv.insert("", "end", values=(time.strftime("%d %b  %H:%M:%S", time.localtime(a["start"])),
                                              fmt_dur(end - a["start"]) + ("  (on)" if a["end"] is None else ""),
                                              f"{a['peak']:.1f} °C", f"{a.get('limit') or 0:g} °C"))
        if core.skipped_alerts:
            self.lbl_skip.configure(text="Not spoken (overlapping alert): " + "; ".join(
                a["text"] for a in list(core.skipped_alerts)[:2]))
        else:
            self.lbl_skip.configure(text="")

    def on_show(self):
        self.update_all()

    def on_tick(self):
        st, col = self.face.draw() or ("sleeping", None)
        self.face_lbl.configure(text=Face.TEXT[st][0], fg=col)
        self.face_sub.configure(text=Face.TEXT[st][1])
        self.gauge.step()


class AssistantPage(Page):
    CHIPS = ["What's the temperature?", "Temperature in Fahrenheit", "What's the alarm limit?", "Is everything normal?",
             "Highest in the last 5 minutes", "When was it hottest today?", "How many readings between 30 and 35?",
             "Show me the escape route", "When will it reach the limit?", "How many alarms today?",
             "Tell me about yourself", "Who made you?"]

    def build(self):
        th, f = self.th, self.f
        f.grid_columnconfigure(1, weight=1)
        f.grid_rowconfigure(0, weight=1)
        left = frame(th, f)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        fc = Card(th, left, "ThermoBot")
        fc.pack(fill="x")
        fc.configure(width=330)
        self.face = Face(th, fc.body, width=290, height=220)
        self.face.pack()
        self.face_lbl = label(th, fc.body, "", size=14, bold=True)
        self.face_lbl.pack()
        self.face_sub = label(th, fc.body, "", fg="sub", size=9, wraplength=280)
        self.face_sub.pack(pady=(0, 8))
        FlatButton(th, fc.body, "Ask a question", self.app.ask, kind="primary", pady=9).pack(fill="x")
        self.lbl_mic = label(th, fc.body, "", fg="warn", size=9, bold=True, wraplength=280)
        self.lbl_mic.pack(pady=(8, 0))
        oc = Card(th, left, "Voice options")
        oc.pack(fill="x", pady=(14, 0))
        self.toggles = {}
        for key, text, init in (("auto", "Always listening (\"Hey ThermoBot\")", state["auto"]),
                                ("voice_on", "Speak answers and alerts", state["voice_on"]),
                                ("live", "Live updates (keep speaking)", state["live"])):
            row = frame(th, oc.body, bg="card")
            row.pack(fill="x", pady=4)
            label(th, row, text, size=9).pack(side="left")
            tg = Toggle(th, row, init, lambda v, k=key: self.app.set_flag(k, v))
            tg.pack(side="right")
            self.toggles[key] = tg
        # chat
        right = frame(th, f)
        right.grid(row=0, column=1, sticky="nsew")
        chips = Card(th, right, "Try asking (click to ask)")
        chips.pack(side="bottom", fill="x", pady=(14, 0))
        cc = Card(th, right, "Conversation and events")
        cc.pack(fill="both", expand=True)
        wrap = frame(th, cc.body, bg="card")
        wrap.pack(fill="both", expand=True)
        self.log = tk.Text(wrap, wrap="word", relief="flat", highlightthickness=0, bd=0, state="disabled",
                           font=(FONT, 10), padx=10, pady=8, spacing1=3, spacing3=3)
        th.reg(self.log, bg="input", fg="fg")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, key in (("you", "accent2"), ("ai", "good"), ("sys", "mute"), ("alert", "bad")):
            self.log.tag_configure(tag, foreground=th.T[key])
        self.tag_keys = {"you": "accent2", "ai": "good", "sys": "mute", "alert": "bad"}
        row = frame(th, cc.body, bg="card")
        row.pack(fill="x", pady=(10, 0))
        self.var = tk.StringVar()
        self.entry = entry(th, row, self.var, width=40, size=11)
        self.entry.pack(side="left", fill="x", expand=True, ipady=7)
        self.entry.bind("<Return>", lambda e: self.send())
        FlatButton(th, row, "Send", self.send, kind="primary", pady=8).pack(side="left", padx=(8, 0))
        grid = frame(th, chips.body, bg="card")
        grid.pack(fill="x")
        for i, q in enumerate(self.CHIPS):
            grid.grid_columnconfigure(i % 3, weight=1, uniform="c")
            FlatButton(th, grid, q, lambda q=q: self.ask_text(q), size=9, pady=5).grid(row=i // 3, column=i % 3, sticky="ew", padx=3, pady=3)

    def restyle_tags(self):
        for tag, key in self.tag_keys.items():
            self.log.tag_configure(tag, foreground=self.th.T[key])

    def add(self, msg):
        tag = "sys"
        if msg.startswith("You:"):
            tag = "you"
        elif msg.startswith("AI:"):
            tag = "ai"
        elif msg.startswith(("ALERT", "SENSOR", "Early")):
            tag = "alert"
        self.log.configure(state="normal")
        self.log.insert("end", time.strftime("%H:%M:%S  ") + msg + "\n", tag)
        if int(self.log.index("end-1c").split(".")[0]) > 400:
            self.log.delete("1.0", "50.0")
        self.log.configure(state="disabled")
        self.log.see("end")

    def send(self):
        q = self.var.get().strip()
        if q:
            self.var.set("")
            self.ask_text(q)

    def ask_text(self, q):
        ui_q.put(("log", "You: " + q))
        state["awake"] = True
        threading_run(lambda: self._answer(q))

    def _answer(self, q):
        t = q.lower()
        if core.has(t, *core.THANKS_WORDS):
            core.set_awake(False)
            core.speak("You are welcome.")
            return
        if not core.handle_command(t):
            core.speak("Sorry, I did not understand. Try asking about the temperature, the alarm limit or the hottest period.")

    def on_tick(self):
        st, col = self.face.draw() or ("sleeping", None)
        self.face_lbl.configure(text=Face.TEXT[st][0], fg=col)
        self.face_sub.configure(text=Face.TEXT[st][1])


def threading_run(fn):
    import threading
    threading.Thread(target=fn, daemon=True).start()


# ============================================================================ application shell
class App:
    def __init__(self, root):
        self.root = root
        core.load_cfg()
        core.init_store()
        self.theme_name = core.STORE.get_pref("theme", "dark")
        self.th = Theme(self.theme_name)
        self.th.root = root
        root.title("ThermoBot  -  AI Temperature Monitor")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1440, sw - 40), min(880, sh - 80)
        root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        root.minsize(1120, 680)
        self.th.reg(root, bg="bg")
        style_ttk(root, self.th)
        self.tick_n = 0
        self.pill = ("Not connected", "mute")
        self.cur = None
        self.pages = {}
        self.build_shell()
        from ui_pages import AnalyticsPage, HistoryPage, SettingsPage
        from ui_lab import LabPage
        self.pages = {"dashboard": DashboardPage(self), "analytics": AnalyticsPage(self), "lab": LabPage(self),
                      "history": HistoryPage(self), "assistant": AssistantPage(self), "settings": SettingsPage(self)}
        self.dash, self.assist = self.pages["dashboard"], self.pages["assistant"]
        self.apply_prefs()
        self.show("dashboard")
        self.start_workers()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self.poll)
        self.root.after(40, self.anim)
        self.root.after(1000, self.second)

    # ------------------------------------------------------------- shell
    def build_shell(self):
        th, root = self.th, self.root
        side = tk.Frame(root, width=214)
        th.reg(side, bg="side")
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        sep = tk.Frame(root, width=1)
        th.reg(sep, bg="border")
        sep.pack(side="left", fill="y")
        logo = tk.Frame(side)
        th.reg(logo, bg="side")
        logo.pack(fill="x", padx=18, pady=(22, 22))
        self.logo = tk.Canvas(logo, width=40, height=40, highlightthickness=0)
        th.reg(self.logo, bg="side")
        self.logo.pack(side="left")
        tt = tk.Frame(logo)
        th.reg(tt, bg="side")
        tt.pack(side="left", padx=10)
        label(th, tt, "ThermoBot", bg="side", size=14, bold=True).pack(anchor="w")
        label(th, tt, "AI monitor", bg="side", fg="mute", size=8).pack(anchor="w")
        self.nav = {}
        for key, name, _ in PAGES:
            row = tk.Frame(side, cursor="hand2")
            th.reg(row, bg="side")
            row.pack(fill="x", padx=12, pady=2)
            bar = tk.Frame(row, width=3)
            th.reg(bar, bg="side")
            bar.pack(side="left", fill="y")
            lb = tk.Label(row, text=name, font=(FONT, 11, "bold"), anchor="w", padx=12, pady=9)
            lb.pack(side="left", fill="x", expand=True)
            for wdg in (row, lb, bar):
                wdg.bind("<Button-1>", lambda e, k=key: self.show(k))
                wdg.bind("<Enter>", lambda e, k=key: self.nav_hover(k, True))
                wdg.bind("<Leave>", lambda e, k=key: self.nav_hover(k, False))
            self.nav[key] = (row, bar, lb)
        bottom = tk.Frame(side)
        th.reg(bottom, bg="side")
        bottom.pack(side="bottom", fill="x", padx=14, pady=16)
        self.lbl_side = label(th, bottom, "", bg="side", fg="mute", size=8, anchor="w", justify="left", wraplength=180)
        self.lbl_side.pack(fill="x", pady=(0, 8))
        self.theme_btn = FlatButton(th, bottom, "Switch theme", self.toggle_theme, bgkey="side", size=9, pady=6)
        self.theme_btn.pack(fill="x")
        # main column
        main = tk.Frame(root)
        th.reg(main, bg="bg")
        main.pack(side="left", fill="both", expand=True)
        top = tk.Frame(main, height=84)
        th.reg(top, bg="bg")
        top.pack(fill="x", padx=24)
        top.pack_propagate(False)
        tl = tk.Frame(top)
        th.reg(tl, bg="bg")
        tl.pack(side="left", fill="y", pady=14)
        self.lbl_title = label(th, tl, "", bg="bg", size=19, bold=True)
        self.lbl_title.pack(anchor="w")
        self.lbl_sub = label(th, tl, "", bg="bg", fg="sub", size=9)
        self.lbl_sub.pack(anchor="w")
        tr = tk.Frame(top)
        th.reg(tr, bg="bg")
        tr.pack(side="right", fill="y")
        self.pill_lbl = tk.Label(tr, text="●  Not connected", font=(FONT, 9, "bold"), padx=14, pady=5)
        self.pill_lbl.pack(side="right", pady=22)
        if not core.DEMO:
            FlatButton(th, tr, "Connect", self.connect, kind="primary", bgkey="bg", size=9, pady=5).pack(side="right", padx=(8, 8), pady=22)
            FlatButton(th, tr, "Refresh", self.refresh_ports, bgkey="bg", size=9, pady=5).pack(side="right", pady=22)
            self.combo = ttk.Combobox(tr, width=30, state="readonly")
            self.combo.pack(side="right", padx=8, pady=22)
        self.content = tk.Frame(main)
        th.reg(self.content, bg="bg")
        self.content.pack(fill="both", expand=True, padx=24, pady=(0, 20))

    def draw_logo(self):
        T = self.th.T
        c = self.logo
        c.delete("all")
        c.create_oval(1, 1, 39, 39, fill=T["accent"], outline="")
        c.create_rectangle(17, 7, 23, 24, fill="#ffffff", outline="")
        c.create_oval(17, 7, 23, 13, fill="#ffffff", outline="")
        c.create_oval(13, 21, 27, 35, fill="#ffffff", outline="")
        c.create_rectangle(18.5, 15, 21.5, 26, fill=T["bad"], outline="")
        c.create_oval(15.5, 23.5, 24.5, 32.5, fill=T["bad"], outline="")

    def nav_hover(self, key, on):
        if key != self.cur:
            self.style_nav(key, on)

    def style_nav(self, key, hover=False):
        T = self.th.T
        row, bar, lb = self.nav[key]
        sel = key == self.cur
        bg = T["card2"] if sel else (T["hover"] if hover else T["side"])
        row.configure(bg=bg)
        lb.configure(bg=bg, fg=T["fg"] if (sel or hover) else T["sub"])
        bar.configure(bg=T["accent"] if sel else bg)

    def show(self, key):
        if self.cur and self.cur in self.pages:
            self.pages[self.cur].f.pack_forget()
        self.cur = key
        for k in self.nav:
            self.style_nav(k)
        page = self.pages[key]
        page.f.pack(fill="both", expand=True)
        for _k, name, sub in PAGES:
            if _k == key:
                self.lbl_title.configure(text=name)
                self.lbl_sub.configure(text=sub)
        page.on_show()

    # ------------------------------------------------------------- theme / prefs
    def toggle_theme(self):
        self.set_theme("light" if self.th.name == "dark" else "dark")

    def set_theme(self, name):
        self.th.set(name)
        core.STORE.set_pref("theme", name)
        style_ttk(self.root, self.th)
        self.draw_logo()
        for k in self.nav:
            self.style_nav(k)
        self.assist.restyle_tags()
        self.set_pill(*self.pill)
        for p in self.pages.values():
            if hasattr(p, "on_theme"):
                p.on_theme()
        for w in self.root.winfo_children():
            pass
        self.redraw_canvases(self.root)

    def redraw_canvases(self, w):
        for ch in w.winfo_children():
            if hasattr(ch, "_redo"):
                ch._redo()
            elif hasattr(ch, "draw") and ch.__class__.__name__ in ("LineChart", "Gauge", "LogChart"):
                ch.draw()
            self.redraw_canvases(ch)

    def apply_prefs(self):
        S = core.STORE
        state["auto"] = S.get_pref("auto", "1") == "1"
        state["voice_on"] = S.get_pref("voice_on", "1") == "1"
        for k in ("auto", "voice_on"):
            self.assist.toggles[k].set(state[k])
        self.draw_logo()
        self.set_pill(*self.pill)

    def set_flag(self, key, val):
        state[key] = bool(val)
        if key in ("auto", "voice_on"):
            core.STORE.set_pref(key, "1" if val else "0")

    # ------------------------------------------------------------- connection
    def refresh_ports(self):
        if core.DEMO:
            return
        ports = [f"{d}  ({desc})" for d, desc in core.list_ports()]
        self.combo["values"] = ports
        if ports and not self.combo.get():
            self.combo.current(0)

    def connect(self):
        if not core.DEMO and self.combo.get():
            state["port"] = self.combo.get().split()[0]

    def set_pill(self, text, kind):
        self.pill = (text, kind)
        self.pill_lbl.configure(text="●  " + text, bg=self.th.T[kind], fg="#ffffff")

    # ------------------------------------------------------------- workers
    def start_workers(self):
        run = core.run_safe
        run(core.speaker_worker)
        run(core.demo_worker if core.DEMO else core.serial_worker)
        run(core.voice_worker)
        run(core.live_worker)
        run(core.alert_worker)
        run(core.reminder_worker)
        if core.DEMO:
            self.set_pill("DEMO MODE", "accent")
        else:
            self.refresh_ports()
            port = core.find_arduino_port()
            if port and not state["port"]:
                state["port"] = port
                for i, v in enumerate(self.combo["values"]):
                    if v.startswith(port):
                        self.combo.current(i)

    def ask(self):
        state.update(mute_until=time.time() + 9)
        core.set_awake(True)

    def export_csv(self):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="thermobot_today.csv",
                                            filetypes=[("CSV file", "*.csv")], title="Save today's readings")
        if path:
            n = core.STORE.export_csv(path, state["day_start"])
            messagebox.showinfo("ThermoBot", f"Saved {n} readings to\n{path}")

    # ------------------------------------------------------------- event loops
    def poll(self):
        try:
            while True:
                kind, val = ui_q.get_nowait()
                if kind == "temp":
                    if self.cur == "dashboard":
                        self.dash.update_all()
                    elif self.cur == "analytics":
                        pass
                elif kind in ("alert", "sensor", "skipped", "rise"):
                    self.dash.update_all()
                elif kind == "limit":
                    self.dash.on_limit(val)
                    self.dash.update_all()
                elif kind == "limit_sent":
                    self.dash.on_limit_sent()
                elif kind == "limit_result":
                    self.dash.on_limit_result(*val)
                elif kind == "status":
                    if val.startswith("Connected"):
                        self.set_pill(val, "good")
                    elif val.startswith("DEMO"):
                        self.set_pill("DEMO MODE", "accent")
                    else:
                        self.set_pill(val, "bad")
                elif kind == "log":
                    self.assist.add(val)
                elif kind == "live":
                    self.assist.toggles["live"].set(val)
                elif kind == "mic":
                    self.dash.lbl_mic.configure(text=val)
                    self.assist.lbl_mic.configure(text=val)
        except queue.Empty:
            pass
        if state["temp"] is not None and time.time() - state["last"] > core.STALE_SECONDS and not core.DEMO:
            if self.pill[0] != "No signal from device":
                self.set_pill("No signal from device", "bad")
        self.root.after(100, self.poll)

    def anim(self):
        self.tick_n += 1
        self.dash.face.k = self.assist.face.k = self.tick_n // 5
        if self.cur == "dashboard":
            self.dash.on_tick()
        elif self.cur == "assistant":
            self.assist.on_tick()
        self.root.after(40, self.anim)

    def second(self):
        pg = self.pages.get(self.cur)
        if pg is not None and hasattr(pg, "on_second"):
            pg.on_second()
        if self.cur == "dashboard":
            self.dash.update_all()
        self.sec_n = getattr(self, "sec_n", 0) + 1
        if self.sec_n % 5 == 1:
            self._cnt = f"Saved: {core.STORE.count():,} readings"
        self.lbl_side.configure(text=getattr(self, "_cnt", "") + "\nData folder: .thermobot_lite")
        self.root.after(1000, self.second)

    def close(self):
        try:
            core.STORE.close()
        except Exception:
            pass
        self.root.destroy()


def _crisp_windows():
    """Windows: draw the window at the real screen resolution (otherwise Windows stretches it and it looks blurry)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def main():
    _crisp_windows()
    root = tk.Tk()
    if sys.platform == "win32":
        try:
            root.tk.call("tk", "scaling", 96 / 72)      # fixed text size, so the layout looks the same on every screen
        except Exception:
            pass
    App(root)
    root.mainloop()
