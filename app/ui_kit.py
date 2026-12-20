"""ThermoBot UI kit - theme, flat widgets, gauge, charts. (Pure tkinter, nothing to install.)"""
import time
import tkinter as tk
from tkinter import ttk

import daa_algorithms as daa

FONT = "Segoe UI"

THEMES = {
    "dark": dict(bg="#0a0f1c", side="#0d1424", card="#111a2e", card2="#17233d", border="#212f4d", fg="#e8eef9",
                 sub="#8b9bb8", mute="#5b6b88", accent="#4f8cff", accent2="#22d3ee", good="#22c55e", warn="#f59e0b",
                 bad="#ef4444", input="#0c1426", hover="#1c2b4a", on_accent="#ffffff"),
    "light": dict(bg="#eef2f9", side="#ffffff", card="#ffffff", card2="#f3f6fc", border="#dbe3f0", fg="#0f1b33",
                  sub="#5b6b88", mute="#94a3b8", accent="#2563eb", accent2="#0891b2", good="#16a34a", warn="#d97706",
                  bad="#dc2626", input="#f3f6fc", hover="#e6eefc", on_accent="#ffffff"),
}


def mix(c1, c2, a):
    """Blend colour c1 over c2 with strength a (0..1). Colours are '#rrggbb'."""
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    return "#%02x%02x%02x" % (int(r1 * a + r2 * (1 - a)), int(g1 * a + g2 * (1 - a)), int(b1 * a + b2 * (1 - a)))


def c2f(c):
    return c * 9 / 5 + 32


def fmt_dur(sec):
    sec = int(max(0, sec))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m {sec % 60:02d}s"
    return f"{sec // 3600}h {(sec % 3600) // 60:02d}m"


class Theme:
    """Holds the colours and re-colours every registered widget when the theme changes."""

    def __init__(self, name="dark"):
        self.name = name
        self.T = dict(THEMES[name])
        self.items = []          # (widget, {option: colour key})
        self.objs = []           # objects with .restyle()

    def reg(self, w, **opts):
        self.items.append((w, opts))
        self._apply(w, opts)
        return w

    def reg_obj(self, o):
        self.objs.append(o)
        return o

    def _apply(self, w, opts):
        try:
            w.configure(**{o: self.T.get(k, k) for o, k in opts.items()})
        except tk.TclError:
            pass

    def set(self, name):
        self.name = name
        self.T = dict(THEMES[name])
        self.items = [(w, o) for w, o in self.items if _alive(w)]
        for w, o in self.items:
            self._apply(w, o)
        self.objs = [o for o in self.objs if _alive(getattr(o, "widget", o))]
        for o in self.objs:
            o.restyle()


def _alive(w):
    try:
        return bool(w.winfo_exists())
    except Exception:
        return False


# ============================================================================ basic widgets
def label(th, parent, text="", bg="card", fg="fg", size=10, bold=False, **kw):
    kw.setdefault("font", (FONT, size, "bold" if bold else "normal"))
    lb = tk.Label(parent, text=text, **kw)
    th.reg(lb, bg=bg, fg=fg)
    return lb


def frame(th, parent, bg="bg", **kw):
    f = tk.Frame(parent, **kw)
    th.reg(f, bg=bg)
    return f


class Card(tk.Frame):
    """A panel with a thin border and an optional title row. Put children in card.body."""

    def __init__(self, th, parent, title=None, subtitle=None, pad=14, bg="card", **kw):
        super().__init__(parent, highlightthickness=1, bd=0, **kw)
        th.reg(self, bg=bg, highlightbackground="border", highlightcolor="border")
        self.th = th
        if title:
            head = tk.Frame(self)
            th.reg(head, bg=bg)
            head.pack(fill="x", padx=pad, pady=(pad - 2, 0))
            label(th, head, title.upper(), bg=bg, fg="sub", size=8, bold=True).pack(side="left")
            if subtitle:
                self.subtitle = label(th, head, subtitle, bg=bg, fg="mute", size=8)
                self.subtitle.pack(side="right")
        self.body = tk.Frame(self)
        th.reg(self.body, bg=bg)
        self.body.pack(fill="both", expand=True, padx=pad, pady=(6 if title else pad, pad))
        self.head_right = None


class FlatButton(tk.Label):
    """Flat button with hover effect. kind: primary | soft | ghost | danger | good"""

    def __init__(self, th, parent, text, cmd=None, kind="soft", bgkey="card", size=10, padx=14, pady=7, width=None):
        super().__init__(parent, text=text, font=(FONT, size, "bold"), padx=padx, pady=pady, cursor="hand2")
        if width:
            self.configure(width=width)
        self.th, self.kind, self.bgkey, self.cmd, self.hover = th, kind, bgkey, cmd, False
        self.enabled = True
        self.widget = self
        self.bind("<Enter>", lambda e: self._h(True))
        self.bind("<Leave>", lambda e: self._h(False))
        self.bind("<Button-1>", self._click)
        th.reg_obj(self)
        self.restyle()

    def _h(self, v):
        self.hover = v
        self.restyle()

    def _click(self, _e):
        if self.enabled and self.cmd:
            self.cmd()

    def set_text(self, t):
        self.configure(text=t)

    def set_kind(self, kind):
        self.kind = kind
        self.restyle()

    def set_enabled(self, on):
        self.enabled = on
        self.configure(cursor="hand2" if on else "arrow")
        self.restyle()

    def restyle(self):
        T = self.th.T
        k = self.kind
        if k == "primary":
            bg, fg = (mix("#ffffff", T["accent"], 0.12) if self.hover else T["accent"]), T["on_accent"]
        elif k == "danger":
            bg, fg = (mix("#ffffff", T["bad"], 0.12) if self.hover else T["bad"]), "#ffffff"
        elif k == "good":
            bg, fg = (mix("#ffffff", T["good"], 0.12) if self.hover else T["good"]), "#ffffff"
        elif k == "ghost":
            bg, fg = (T["hover"] if self.hover else T[self.bgkey]), T["sub"] if not self.hover else T["fg"]
        else:
            bg, fg = (T["hover"] if self.hover else T["card2"]), T["fg"]
        if not self.enabled:
            bg, fg = T["card2"], T["mute"]
        self.configure(bg=bg, fg=fg)


class Segmented(tk.Frame):
    """Row of options; exactly one is selected. command(value)."""

    def __init__(self, th, parent, options, value=None, command=None, bgkey="card", size=9):
        super().__init__(parent)
        th.reg(self, bg="card2")
        self.th, self.command, self.value, self.btns = th, command, value, {}
        self.configure(padx=3, pady=3)
        for lab, val in options:
            b = tk.Label(self, text=lab, font=(FONT, size, "bold"), padx=12, pady=4, cursor="hand2")
            b.pack(side="left", padx=1)
            b.bind("<Button-1>", lambda e, v=val: self.select(v, True))
            self.btns[val] = b
        self.widget = self
        th.reg_obj(self)
        self.restyle()

    def select(self, v, fire=False):
        self.value = v
        self.restyle()
        if fire and self.command:
            self.command(v)

    def restyle(self):
        T = self.th.T
        self.configure(bg=T["card2"])
        for v, b in self.btns.items():
            on = v == self.value
            b.configure(bg=T["accent"] if on else T["card2"], fg=T["on_accent"] if on else T["sub"])


class Toggle(tk.Canvas):
    """On/off switch."""

    def __init__(self, th, parent, value=False, command=None, bgkey="card"):
        super().__init__(parent, width=44, height=24, highlightthickness=0, cursor="hand2")
        self.th, self.value, self.command, self.bgkey = th, value, command, bgkey
        self.widget = self
        self.bind("<Button-1>", self._tap)
        th.reg_obj(self)
        self.restyle()

    def _tap(self, _e):
        self.value = not self.value
        self.restyle()
        if self.command:
            self.command(self.value)

    def set(self, v):
        self.value = bool(v)
        self.restyle()

    def restyle(self):
        T = self.th.T
        self.configure(bg=T[self.bgkey])
        self.delete("all")
        col = T["accent"] if self.value else T["border"]
        self.create_oval(1, 1, 23, 23, fill=col, outline=col)
        self.create_oval(21, 1, 43, 23, fill=col, outline=col)
        self.create_rectangle(12, 1, 32, 23, fill=col, outline=col)
        x = 32 if self.value else 12
        self.create_oval(x - 9, 3, x + 9, 21, fill="#ffffff", outline="")


def entry(th, parent, var=None, width=20, show=None, size=10, **kw):
    e = tk.Entry(parent, textvariable=var, width=width, show=show or "", relief="flat", font=(FONT, size),
                 highlightthickness=1, bd=0, **kw)
    th.reg(e, bg="input", fg="fg", insertbackground="fg", highlightbackground="border", highlightcolor="accent")
    return e


def style_ttk(root, th):
    """Dark / light styling for Treeview, Combobox and Scrollbar."""
    T = th.T
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.layout("TV.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    st.configure("TV.Treeview", background=T["card"], fieldbackground=T["card"], foreground=T["fg"], borderwidth=0,
                 rowheight=27, font=(FONT, 9), relief="flat")
    st.configure("TV.Treeview.Heading", background=T["card2"], foreground=T["sub"], relief="flat",
                 font=(FONT, 8, "bold"), borderwidth=0, padding=(8, 6))
    st.map("TV.Treeview", background=[("selected", T["accent"])], foreground=[("selected", "#ffffff")])
    st.map("TV.Treeview.Heading", background=[("active", T["hover"])])
    st.configure("TCombobox", fieldbackground=T["input"], background=T["card2"], foreground=T["fg"],
                 arrowcolor=T["sub"], bordercolor=T["border"], lightcolor=T["input"], darkcolor=T["input"],
                 selectbackground=T["input"], selectforeground=T["fg"], padding=4)
    st.map("TCombobox", fieldbackground=[("readonly", T["input"])], foreground=[("readonly", T["fg"])],
           selectbackground=[("readonly", T["input"])], selectforeground=[("readonly", T["fg"])])
    for sb in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        st.configure(sb, background=T["border"], troughcolor=T["card"], bordercolor=T["card"], arrowcolor=T["sub"],
                     lightcolor=T["border"], darkcolor=T["border"], relief="flat", gripcount=0, arrowsize=12)
        st.map(sb, background=[("active", T["mute"]), ("pressed", T["mute"]), ("!active", T["border"])],
               lightcolor=[("active", T["mute"]), ("!active", T["border"])],
               darkcolor=[("active", T["mute"]), ("!active", T["border"])])
    st.configure("TProgressbar", troughcolor=T["card2"], background=T["accent"], bordercolor=T["card"],
                 lightcolor=T["accent"], darkcolor=T["accent"])
    root.option_add("*TCombobox*Listbox.background", T["card"])
    root.option_add("*TCombobox*Listbox.foreground", T["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", T["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    root.option_add("*TCombobox*Listbox.font", (FONT, 9))


def table(th, parent, columns, widths, height=8, anchors=None):
    """Styled Treeview with a scrollbar. columns = ['Start', ...]. Returns the Treeview."""
    box = tk.Frame(parent)
    th.reg(box, bg="card")
    tv = ttk.Treeview(box, columns=list(range(len(columns))), show="headings", height=height, style="TV.Treeview",
                      selectmode="browse")
    for i, (c, w) in enumerate(zip(columns, widths)):
        tv.heading(i, text=c, anchor=(anchors[i] if anchors else "w"))
        tv.column(i, width=w, minwidth=40, anchor=(anchors[i] if anchors else "w"), stretch=True)
    sb = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    tv.box = box
    return tv


# ============================================================================ gauge
class Gauge(tk.Canvas):
    """Round temperature gauge with a smooth animated needle."""
    LO, HI = 0.0, 70.0
    START, SWEEP = 210.0, -240.0

    def __init__(self, th, parent, **kw):
        super().__init__(parent, highlightthickness=0, **kw)
        th.reg(self, bg="card")
        self.th = th
        self.target = None
        self.shown = None
        self.limit = 40.0
        self.margin = 3.0
        self.state_key = "good"
        self.sub_text = ""
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, value, limit, state_key, margin=3.0, sub=""):
        self.target, self.limit, self.state_key, self.margin, self.sub_text = value, limit, state_key, margin, sub
        if value is None:
            self.shown = None
        elif self.shown is None:
            self.shown = value
        self.draw()

    def step(self):
        """called every ~40 ms: moves the displayed value towards the real one."""
        if self.target is None or self.shown is None:
            return
        d = self.target - self.shown
        if abs(d) > 0.02:
            self.shown += d * 0.25
            self.draw()

    def _ang(self, v):
        v = max(self.LO, min(self.HI, v))
        return self.START + self.SWEEP * (v - self.LO) / (self.HI - self.LO)

    def draw(self):
        T = self.th.T
        c = self
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60 or h < 60:
            return
        cx, cy = w / 2, h * 0.52
        r = min(w / 2 - 26, h * 0.46 - 6)
        r = max(r, 40)
        box = (cx - r, cy - r, cx + r, cy + r)
        lw = max(10, int(r * 0.13))
        # track
        c.create_arc(*box, start=self.START, extent=self.SWEEP, style="arc", outline=T["card2"], width=lw)
        # coloured zones (thin outer ring)
        ro = r + lw / 2 + 7
        zbox = (cx - ro, cy - ro, cx + ro, cy + ro)
        z1, z2 = max(self.LO, self.limit - self.margin), self.limit
        for a, b, col in ((self.LO, z1, T["good"]), (z1, z2, T["warn"]), (z2, self.HI, T["bad"])):
            c.create_arc(*zbox, start=self._ang(a), extent=self._ang(b) - self._ang(a), style="arc",
                         outline=mix(col, T["card"], 0.55), width=3)
        # ticks + labels
        import math
        for v in range(0, 71, 10):
            a = math.radians(self._ang(v))
            r1, r2 = r - lw / 2 - 5, r - lw / 2 - 12
            c.create_line(cx + r1 * math.cos(a), cy - r1 * math.sin(a), cx + r2 * math.cos(a), cy - r2 * math.sin(a),
                          fill=T["mute"], width=1)

        col = T[self.state_key]
        if self.shown is not None:
            c.create_arc(*box, start=self.START, extent=self._ang(self.shown) - self.START, style="arc",
                         outline=col, width=lw)
            for v in (self.LO, self.shown):            # round ends
                a = math.radians(self._ang(v))
                x, y = cx + r * math.cos(a), cy - r * math.sin(a)
                c.create_oval(x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2, fill=col, outline=col)
            a = math.radians(self._ang(self.shown))
            x, y = cx + r * math.cos(a), cy - r * math.sin(a)
            c.create_oval(x - lw / 4, y - lw / 4, x + lw / 4, y + lw / 4, fill="#ffffff", outline="")
            main = f"{self.shown:.1f}"
        else:
            main = "--.-"
        c.create_text(cx, cy - r * 0.10, text=main, fill=T["fg"], font=(FONT, int(max(20, r * 0.40)), "bold"))
        f = f"°C    ·    {c2f(self.shown):.1f} °F" if self.shown is not None else "no signal"
        c.create_text(cx, cy + r * 0.24, text=f, fill=T["sub"], font=(FONT, int(max(9, r * 0.13)), "bold"))
        if self.sub_text:
            c.create_text(cx, cy + r * 0.68, text=self.sub_text, fill=col, font=(FONT, int(max(10, r * 0.14)), "bold"))


# ============================================================================ time-series chart
class LineChart(tk.Canvas):
    """Time-series line chart with limit line, highlighted band, gaps and a hover read-out
    (the hover finds the nearest reading with binary search)."""

    def __init__(self, th, parent, height=220, **kw):
        super().__init__(parent, highlightthickness=0, height=height, **kw)
        th.reg(self, bg="card")
        self.th = th
        self.pts = []          # (ts, value, alarm)
        self.limit = None
        self.band = None       # (t1, t2, label)
        self.span = None       # (t1, t2) fixed x range
        self.xs = []
        self.hover = None
        self.empty_text = "Waiting for data ..."
        self.px = []
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", lambda e: self._set_hover(None))

    def set_data(self, pts, limit=None, span=None, band=None):
        self.pts, self.limit, self.span, self.band = pts, limit, span, band
        self.xs = [p[0] for p in pts]
        self.draw()

    def _set_hover(self, x):
        self.hover = x
        self.draw()

    def _move(self, e):
        self._set_hover(e.x)

    def _fmt_time(self, ts, span):
        lt = time.localtime(ts)
        if span <= 3600 * 3:
            return time.strftime("%H:%M:%S" if span <= 900 else "%H:%M", lt)
        if span <= 3600 * 30:
            return time.strftime("%H:%M", lt)
        return time.strftime("%d %b %H:%M", lt)

    def draw(self):
        T = self.th.T
        c = self
        c.delete("all")
        W, H = c.winfo_width(), c.winfo_height()
        if W < 120 or H < 80:
            return
        L, R, Tp, B = 46, 14, 12, 26
        pw, ph = W - L - R, H - Tp - B
        pts = self.pts
        if not pts:
            c.create_text(W / 2, H / 2, text=self.empty_text, fill=T["mute"], font=(FONT, 11))
            return
        t0, t1 = self.span if self.span else (pts[0][0], pts[-1][0])
        if t1 - t0 < 5:
            t1 = t0 + 5
        vals = [p[1] for p in pts]
        lo, hi = min(vals), max(vals)
        if self.limit is not None:
            hi = max(hi, self.limit + 1)
        pad = max(1.0, (hi - lo) * 0.12)
        lo, hi = lo - pad, hi + pad
        if hi - lo < 6:
            mid = (hi + lo) / 2
            lo, hi = mid - 3, mid + 3
        X = lambda ts: L + (ts - t0) / (t1 - t0) * pw
        Y = lambda v: Tp + (hi - v) / (hi - lo) * ph
        # grid + y labels
        step = max(1, round((hi - lo) / 5))
        for cand in (1, 2, 5, 10, 20):
            if (hi - lo) / cand <= 6:
                step = cand
                break
        v = int(lo // step + 1) * step
        while v < hi:
            y = Y(v)
            c.create_line(L, y, W - R, y, fill=T["border"])
            c.create_text(L - 8, y, text=f"{v:g}", fill=T["mute"], font=(FONT, 8), anchor="e")
            v += step
        span = t1 - t0
        for i in range(5):
            ts = t0 + span * i / 4
            x = X(ts)
            c.create_line(x, Tp, x, Tp + ph, fill=mix(T["border"], T["card"], 0.5))
            c.create_text(min(max(x, L + 24), W - R - 24), H - 10, text=self._fmt_time(ts, span), fill=T["mute"],
                          font=(FONT, 8))
        # highlighted band
        if self.band:
            b1, b2 = max(t0, self.band[0]), min(t1, self.band[1])
            if b2 >= b1:
                x1, x2 = X(b1), max(X(b2), X(b1) + 3)
                c.create_rectangle(x1, Tp, x2, Tp + ph, fill=mix(T["warn"], T["card"], 0.10), outline=T["warn"], dash=(3, 3))
                c.create_text(x1 + 4, Tp + 8, text=self.band[2], fill=T["warn"], font=(FONT, 8, "bold"), anchor="w")
        # limit line
        if self.limit is not None and lo < self.limit < hi:
            y = Y(self.limit)
            c.create_line(L, y, W - R, y, fill=T["bad"], dash=(6, 4), width=1)
            c.create_text(W - R - 4, y - 8, text=f"limit {self.limit:g}°C", fill=T["bad"], font=(FONT, 8, "bold"), anchor="e")
        # decimate to ~1 point per pixel
        n = len(pts)
        sx = []
        gap = max(6.0, span / 120)
        if n > pw * 1.5:
            buckets = {}
            for ts, val, al in pts:
                if ts < t0 or ts > t1:
                    continue
                k = int((ts - t0) / span * pw)
                b = buckets.get(k)
                if b is None:
                    buckets[k] = [ts, val, 1, al]
                else:
                    b[0] += ts
                    b[1] += val
                    b[2] += 1
                    b[3] = max(b[3], al)
            pts = [(b[0] / b[2], b[1] / b[2], b[3]) for _, b in sorted(buckets.items())]
            gap = max(gap, span / pw * 3)
        runs, cur = [], []
        for p in pts:
            if p[0] < t0 or p[0] > t1:
                continue
            if cur and p[0] - cur[-1][0] > gap:
                runs.append(cur)
                cur = []
            cur.append(p)
        if cur:
            runs.append(cur)
        line = T["accent"]
        fill = mix(T["accent"], T["card"], 0.16)
        base = Tp + ph
        for run in runs:
            flat = []
            for ts, val, al in run:
                flat += [X(ts), Y(val)]
            if len(run) >= 2:
                c.create_polygon([flat[0], base] + flat + [flat[-2], base], fill=fill, outline="")
                c.create_line(*flat, fill=line, width=2, smooth=False, joinstyle="round")
                # alarm stretches in red
                seg = []
                for ts, val, al in run:
                    if al:
                        seg += [X(ts), Y(val)]
                    elif len(seg) >= 4:
                        c.create_line(*seg, fill=T["bad"], width=2)
                        seg = []
                    else:
                        seg = []
                if len(seg) >= 4:
                    c.create_line(*seg, fill=T["bad"], width=2)
            else:
                c.create_oval(flat[0] - 2, flat[1] - 2, flat[0] + 2, flat[1] + 2, fill=line, outline="")
        # last point marker
        if not self.span or True:
            last = pts[-1]
            if t0 <= last[0] <= t1:
                x, y = X(last[0]), Y(last[1])
                c.create_oval(x - 4, y - 4, x + 4, y + 4, fill=T["bad"] if last[2] else line, outline=T["card"], width=2)
        # hover
        if self.hover is not None and L <= self.hover <= W - R and self.xs:
            ts = t0 + (self.hover - L) / pw * span
            i = daa.lower_bound(self.xs, ts)                    # binary search for the nearest reading
            if i >= len(self.xs) or (i > 0 and abs(self.xs[i - 1] - ts) < abs(self.xs[i] - ts)):
                i -= 1
            if 0 <= i < len(self.pts) and abs(self.pts[i][0] - ts) <= max(gap, 10):
                pt = self.pts[i]
                x, y = X(pt[0]), Y(pt[1])
                c.create_line(x, Tp, x, Tp + ph, fill=T["mute"], dash=(2, 3))
                c.create_oval(x - 5, y - 5, x + 5, y + 5, fill=T["accent2"], outline=T["card"], width=2)
                txt = f"{pt[1]:.1f} °C  ·  {c2f(pt[1]):.1f} °F\n{time.strftime('%d %b  %H:%M:%S', time.localtime(pt[0]))}"
                tw, th_ = 150, 40
                bx = x + 12 if x + 12 + tw < W - R else x - 12 - tw
                by = max(Tp + 2, min(y - th_ - 8, Tp + ph - th_))
                c.create_rectangle(bx, by, bx + tw, by + th_, fill=T["card2"], outline=T["border"])
                c.create_text(bx + 8, by + 6, text=txt, fill=T["fg"], font=(FONT, 8, "bold"), anchor="nw")


# ============================================================================ bar charts
def draw_histogram(c, th, bins, color_key="accent", unit="°C"):
    """bins = [(lo, hi, count)]"""
    T = th.T
    c._redo = lambda: draw_histogram(c, th, bins, color_key, unit)
    c.delete("all")
    W, H = c.winfo_width(), c.winfo_height()
    if W < 80 or H < 60 or not bins:
        if W > 80:
            c.create_text(W / 2, H / 2, text="No data", fill=T["mute"], font=(FONT, 10))
        return
    L, R, Tp, B = 10, 10, 14, 30
    mx = max(b[2] for b in bins) or 1
    bw = (W - L - R) / len(bins)
    for i, (lo, hi, n) in enumerate(bins):
        x0 = L + i * bw + 3
        x1 = L + (i + 1) * bw - 3
        h = (H - Tp - B) * n / mx
        y0 = H - B - h
        c.create_rectangle(x0, y0, x1, H - B, fill=T[color_key], outline="")
        if n:
            c.create_text((x0 + x1) / 2, y0 - 7, text=str(n), fill=T["sub"], font=(FONT, 7))
        if len(bins) <= 8 or i % 2 == 0:
            c.create_text((x0 + x1) / 2, H - B + 12, text=f"{lo:.0f}", fill=T["mute"], font=(FONT, 8))
    c.create_line(L, H - B, W - R, H - B, fill=T["border"])


def draw_hbars(c, th, rows, unit="ms", max_label=24):
    """rows = [(label, value, color_key, text)] horizontal bars scaled to the largest value."""
    T = th.T
    c._redo = lambda: draw_hbars(c, th, rows, unit, max_label)
    c.delete("all")
    W, H = c.winfo_width(), c.winfo_height()
    if W < 120 or not rows:
        return
    mx = max(r[1] for r in rows) or 1
    lab_w = 235
    rh = min(34, (H - 10) / len(rows))
    for i, (lab, val, col, txt) in enumerate(rows):
        y = 6 + i * rh
        c.create_text(lab_w - 8, y + rh / 2, text=lab, fill=T["fg"], font=(FONT, 9), anchor="e")
        bw = max(2, (W - lab_w - 110) * val / mx)
        c.create_rectangle(lab_w, y + 4, lab_w + bw, y + rh - 4, fill=T[col], outline="")
        c.create_text(lab_w + bw + 8, y + rh / 2, text=txt, fill=T["sub"], font=(FONT, 9, "bold"), anchor="w")
