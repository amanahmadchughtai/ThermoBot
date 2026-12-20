"""Algorithms lab: every DAA algorithm of the proposal, running live inside ThermoBot."""
import math
import random
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import daa_algorithms as daa
import thermobot_core as core
from thermobot_core import state
from ui_app import Page
from ui_kit import FONT, Card, FlatButton, Segmented, LineChart, label, frame, entry, table, draw_hbars, mix
from ui_pages import ScrollFrame

TABS = [("sort", "Sorting"), ("search", "Searching"), ("hot", "Hottest period"), ("voice", "Voice matcher"),
        ("route", "Escape route"), ("sched", "Alert scheduler"), ("bench", "Benchmark")]


def ms(sec):
    if sec < 1e-3:
        return f"{sec * 1e6:.0f} µs"
    if sec < 1:
        return f"{sec * 1e3:.1f} ms"
    return f"{sec:.2f} s"


class LogChart(tk.Canvas):
    """log-log line chart: runtime against input size."""
    COLORS = ["accent", "good", "warn", "bad", "accent2", "sub"]

    def __init__(self, th, parent, height=300):
        super().__init__(parent, highlightthickness=0, height=height)
        th.reg(self, bg="card")
        self.th, self.series = th, {}
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, series):
        self.series = series
        self.draw()

    def draw(self):
        T = self.th.T
        c = self
        c.delete("all")
        W, H = c.winfo_width(), c.winfo_height()
        pts = [p for s in self.series.values() for p in s if p[1] > 0]
        if W < 200 or H < 100 or not pts:
            if W > 100:
                c.create_text(W / 2, H / 2, text="Press Run to measure", fill=T["mute"], font=(FONT, 10))
            return
        L, R, Tp, B = 62, 200, 14, 34
        xs = [math.log10(p[0]) for p in pts]
        ys = [math.log10(p[1]) for p in pts]
        x0, x1 = math.floor(min(xs)), math.ceil(max(xs))
        y0, y1 = math.floor(min(ys)), math.ceil(max(ys))
        if x1 == x0:
            x1 += 1
        if y1 == y0:
            y1 += 1
        X = lambda v: L + (math.log10(v) - x0) / (x1 - x0) * (W - L - R)
        Y = lambda v: Tp + (y1 - math.log10(v)) / (y1 - y0) * (H - Tp - B)
        for e in range(y0, y1 + 1):
            y = Y(10 ** e)
            c.create_line(L, y, W - R, y, fill=T["border"])
            lab = (f"{10 ** e * 1e6:g} µs" if e < -3 else f"{10 ** e * 1e3:g} ms" if e < 0 else f"{10 ** e:g} s")
            c.create_text(L - 8, y, text=lab, fill=T["mute"], font=(FONT, 8), anchor="e")
        for e in range(x0, x1 + 1):
            x = X(10 ** e)
            c.create_line(x, Tp, x, H - B, fill=mix(T["border"], T["card"], 0.5))
            c.create_text(x, H - B + 14, text=f"{10 ** e:,.0f}", fill=T["mute"], font=(FONT, 8))
        c.create_text(L + (W - L - R) / 2, H - 6, text="input size n", fill=T["sub"], font=(FONT, 8))
        for i, (name, s) in enumerate(self.series.items()):
            s = [p for p in s if p[1] > 0]
            col = T[self.COLORS[i % len(self.COLORS)]]
            if len(s) > 1:
                c.create_line(*[v for p in s for v in (X(p[0]), Y(p[1]))], fill=col, width=2)
            for p in s:
                c.create_oval(X(p[0]) - 3, Y(p[1]) - 3, X(p[0]) + 3, Y(p[1]) + 3, fill=col, outline="")
            ly = Tp + 8 + i * 18
            c.create_rectangle(W - R + 14, ly - 4, W - R + 26, ly + 4, fill=col, outline="")
            c.create_text(W - R + 32, ly, text=name, fill=T["fg"], font=(FONT, 8), anchor="w")


class LabPage(Page):
    def build(self):
        th = self.th
        self.tab = None
        self.built = {}
        top = frame(th, self.f)
        top.pack(fill="x")
        self.seg = Segmented(th, top, [(n, k) for k, n in TABS], "sort", self.show_tab, size=10)
        self.seg.pack(side="left")
        self.holder = frame(th, self.f)
        self.holder.pack(fill="both", expand=True, pady=(12, 0))
        self.tabs = {}
        for k, _n in TABS:
            sf = ScrollFrame(th, self.holder)
            self.tabs[k] = sf

    def on_show(self):
        if self.tab is None:
            self.show_tab("sort")

    def on_theme(self):
        for k in ("route", "sched"):
            if k in self.built:
                self.built[k].redraw()
        if "bench" in self.built:
            self.built["bench"].chart.draw()

    def on_second(self):
        r = self.built.get("route")
        if r and self.tab == "route":
            r.redraw()

    def show_tab(self, k):
        if self.tab:
            self.tabs[self.tab].pack_forget()
        self.tab = k
        self.seg.select(k)
        self.tabs[k].pack(fill="both", expand=True)
        if k not in self.built:
            cls = {"sort": SortTab, "search": SearchTab, "hot": HotTab, "voice": VoiceTab, "route": RouteTab,
                   "sched": SchedTab, "bench": BenchTab}[k]
            self.built[k] = cls(self, self.tabs[k].inner)


def run_bg(page, work, done):
    """Runs work() in a thread and calls done(result_or_exception) in the window thread."""
    def go():
        try:
            res = work()
        except Exception as e:                    # show the problem instead of crashing
            res = e
        page.th.root.after(0, lambda: done(res))
    threading.Thread(target=go, daemon=True).start()


def explain(th, parent, title, text):
    c = Card(th, parent, title)
    c.pack(fill="x", pady=(0, 14))
    label(th, c.body, text, fg="sub", size=9, anchor="w", wraplength=1050, justify="left").pack(fill="x")
    return c


# ================================================================================ sorting
class SortTab:
    ALGOS = [("Selection sort", "selection", "O(n²)"), ("Insertion sort", "insertion", "O(n²)"),
             ("Merge sort", "merge", "O(n log n)"), ("Quick sort (random pivot)", "quick", "O(n log n) avg"),
             ("Quick sort (first element pivot)", "quick_first", "O(n²) worst"), ("Python sorted() - reference", "py", "O(n log n)")]

    def __init__(self, page, parent):
        self.page, th = page, page.th
        self.size, self.kind, self.busy = 5000, "random", False
        explain(th, parent, "Stage 1 - Sorting",
                "ThermoBot sorts the temperature log by temperature, so the lowest, highest and median reading are known at once "
                "(Analytics page). Merge sort always takes O(n log n). Quick sort is O(n log n) on average but O(n²) if the pivot is "
                "chosen badly - try 'Sorted' data with the first-element pivot. Selection and insertion sort are the slow baselines.")
        ctl = Card(th, parent, pad=12)
        ctl.pack(fill="x", pady=(0, 14))
        row = frame(th, ctl.body, bg="card")
        row.pack(fill="x")
        label(th, row, "Readings", fg="sub", size=9, bold=True).pack(side="left", padx=(0, 8))
        Segmented(th, row, [("1,000", 1000), ("5,000", 5000), ("10,000", 10000), ("20,000", 20000), ("50,000", 50000)], 5000,
                  lambda v: setattr(self, "size", v)).pack(side="left")
        label(th, row, "Data", fg="sub", size=9, bold=True).pack(side="left", padx=(24, 8))
        Segmented(th, row, [("Random", "random"), ("Already sorted", "sorted"), ("Reverse sorted", "reverse"), ("Real log", "real")],
                  "random", lambda v: setattr(self, "kind", v)).pack(side="left")
        self.btn = FlatButton(th, row, "Run", self.run, kind="primary", pady=5)
        self.btn.pack(side="left", padx=(20, 0))
        self.lbl = label(th, row, "", fg="sub", size=9)
        self.lbl.pack(side="left", padx=12)
        rc = Card(th, parent, "Measured running time", "shorter bar = faster")
        rc.pack(fill="x")
        self.bars = tk.Canvas(rc.body, height=230, highlightthickness=0)
        th.reg(self.bars, bg="card")
        self.bars.pack(fill="x")
        self.tv = table(th, rc.body, ["Algorithm", "Time", "Comparisons (1,000 readings)", "Complexity", "Result"],
                        [250, 100, 190, 130, 220], height=6)
        self.tv.box.pack(fill="x", pady=(10, 0))

    def data(self):
        if self.kind == "real":
            vals = [r[1] for r in core.STORE.last_readings(self.size)] if core.STORE else []
            if len(vals) < 20:
                raise ValueError("The saved log has too few readings yet - use another data type.")
            return vals
        return daa.make_log(self.size, self.kind)

    def run(self):
        if self.busy:
            return
        try:
            data = self.data()
        except Exception as e:
            self.lbl.configure(text=str(e), fg=self.page.th.T["bad"])
            return
        self.busy = True
        self.btn.set_enabled(False)
        self.lbl.configure(text="Running ...", fg=self.page.th.T["warn"])
        kind = self.kind
        run_bg(self.page, lambda: self.work(data, kind), self.done)

    def work(self, data, kind):
        n = len(data)
        ref = daa.merge_sort(data)
        small = daa.make_log(1000, kind if kind != "real" else "random")
        fns = {"selection": lambda a: daa.selection_sort(a), "insertion": lambda a: daa.insertion_sort(a),
               "merge": lambda a: daa.merge_sort(a), "quick": lambda a: daa.quick_sort(a, pivot="random"),
               "quick_first": lambda a: daa.quick_sort(a, pivot="first"), "py": lambda a: sorted(a)}
        out = []
        for name, key, cx in self.ALGOS:
            if key == "selection" and n > 10000 or key == "insertion" and n > 20000 or (
                    key == "quick_first" and kind in ("sorted", "reverse") and n > 20000):
                out.append((name, None, None, cx, "skipped (would take too long)"))
                continue
            t = daa.timeit(fns[key], data, repeats=1 if n >= 10000 else 3)
            res = fns[key](data)
            cmp_ = "-"
            if key != "py":
                kw = {"pivot": "first"} if key == "quick_first" else {}
                fn = {"selection": daa.selection_sort, "insertion": daa.insertion_sort, "merge": daa.merge_sort,
                      "quick": daa.quick_sort, "quick_first": daa.quick_sort}[key]
                cmp_ = f"{daa.count_comparisons(fn, small, **kw):,}"
            out.append((name, t, cmp_, cx, "correct" if res == ref else "WRONG"))
        return out

    def done(self, res):
        self.busy = False
        self.btn.set_enabled(True)
        T = self.page.th.T
        if isinstance(res, Exception):
            self.lbl.configure(text=f"Failed: {res}", fg=T["bad"])
            return
        self.lbl.configure(text="Done", fg=T["good"])
        rows = [(n, t, "bad" if "O(n²)" in cx else "good" if t == min(x[1] for x in res if x[1]) else "accent", ms(t))
                for n, t, _c, cx, _r in res if t is not None]
        self.bars_rows = rows
        draw_hbars(self.bars, self.page.th, rows)
        self.tv.delete(*self.tv.get_children())
        for n, t, cm, cx, r in res:
            self.tv.insert("", "end", values=(n, ms(t) if t is not None else "-", cm, cx, r))


# ================================================================================ searching
class SearchTab:
    def __init__(self, page, parent):
        self.page, th = page, page.th
        self.size, self.busy = 200000, False
        explain(th, parent, "Stage 1 - Searching the sorted log",
                "After sorting, binary search halves the search range at every step, so 'how many readings were between 35 and 40 °C?' "
                "needs only O(log n) steps plus the size of the answer. Linear search must look at every reading, O(n). "
                "Ask the assistant: \"how many readings between 35 and 40\".")
        ctl = Card(th, parent, pad=12)
        ctl.pack(fill="x", pady=(0, 14))
        row = frame(th, ctl.body, bg="card")
        row.pack(fill="x")
        label(th, row, "Log size", fg="sub", size=9, bold=True).pack(side="left", padx=(0, 8))
        Segmented(th, row, [("10,000", 10000), ("100,000", 100000), ("200,000", 200000), ("500,000", 500000)], 200000,
                  lambda v: setattr(self, "size", v)).pack(side="left")
        self.btn = FlatButton(th, row, "Compare 300 range queries", self.run, kind="primary", pady=5)
        self.btn.pack(side="left", padx=(20, 0))
        self.lbl = label(th, row, "", fg="sub", size=9)
        self.lbl.pack(side="left", padx=12)
        rc = Card(th, parent, "Linear search against binary search")
        rc.pack(fill="x", pady=(0, 14))
        self.bars = tk.Canvas(rc.body, height=110, highlightthickness=0)
        th.reg(self.bars, bg="card")
        self.bars.pack(fill="x")
        self.lbl_res = label(th, rc.body, "", size=10, bold=True, anchor="w")
        self.lbl_res.pack(fill="x", pady=(6, 0))
        tc = Card(th, parent, "Binary search step by step", "finds the first reading >= a value")
        tc.pack(fill="x")
        row = frame(th, tc.body, bg="card")
        row.pack(fill="x")
        label(th, row, "Look for", fg="sub", size=9).pack(side="left")
        self.var = tk.StringVar(value="31.5")
        entry(th, row, self.var, width=7).pack(side="left", padx=8, ipady=3)
        label(th, row, "°C in a sorted list of 40 readings", fg="sub", size=9).pack(side="left")
        FlatButton(th, row, "Trace", self.trace, pady=3, padx=10, size=9).pack(side="left", padx=10)
        self.tv = table(th, tc.body, ["Step", "low", "high", "middle", "value at middle", "decision"], [60, 70, 70, 80, 140, 260], height=7)
        self.tv.box.pack(fill="x", pady=(10, 0))
        self.trace()

    def run(self):
        if self.busy:
            return
        self.busy = True
        self.btn.set_enabled(False)
        self.lbl.configure(text="Building the log and measuring ...", fg=self.page.th.T["warn"])
        n = self.size
        run_bg(self.page, lambda: self.work(n), self.done)

    def work(self, n):
        data = daa.make_log(n, "random")
        log = daa.SortedLog([(i, t, 0) for i, t in enumerate(data)])
        rnd = random.Random(4)
        qs = []
        for _ in range(300):
            a = rnd.uniform(20, 50)
            qs.append((a, a + rnd.uniform(0.5, 5)))
        t0 = time.perf_counter()
        r1 = [len(daa.linear_search_range(data, a, b)) for a, b in qs]
        t_lin = (time.perf_counter() - t0) / len(qs)
        t0 = time.perf_counter()
        r2 = [log.count_between(a, b) for a, b in qs]
        t_bin = (time.perf_counter() - t0) / len(qs)
        return n, t_lin, t_bin, r1 == r2

    def done(self, res):
        self.busy = False
        self.btn.set_enabled(True)
        T = self.page.th.T
        if isinstance(res, Exception):
            self.lbl.configure(text=f"Failed: {res}", fg=T["bad"])
            return
        n, tl, tb, same = res
        self.lbl.configure(text="Done", fg=T["good"])
        draw_hbars(self.bars, self.page.th, [("Linear search  O(n)", tl, "bad", ms(tl)), ("Binary search  O(log n)", tb, "good", ms(tb))])
        self.lbl_res.configure(text=f"Binary search was about {tl / tb:,.0f}× faster on {n:,} readings (per query). "
                                    f"Both gave {'the same answers' if same else 'DIFFERENT answers'}.")

    def trace(self):
        try:
            x = float(self.var.get())
        except ValueError:
            return
        a = sorted(daa.make_log(40, "random", seed=2))
        self.tv.delete(*self.tv.get_children())
        lo, hi, step = 0, len(a), 0
        while lo < hi:
            mid = (lo + hi) // 2
            step += 1
            if a[mid] < x:
                dec, lo = f"{a[mid]:.1f} < {x:g}  →  search the right half", mid + 1
            else:
                dec, hi = f"{a[mid]:.1f} >= {x:g}  →  search the left half", mid
            self.tv.insert("", "end", values=(step, lo if False else "", "", mid, f"{a[mid]:.1f}", dec))
        self.tv.insert("", "end", values=("end", lo, hi, "", "", f"first value >= {x:g} is at position {lo}"
                                          + (f"  ({a[lo]:.1f})" if lo < len(a) else "  (none)")))


# ================================================================================ hottest period
class HotTab:
    def __init__(self, page, parent):
        self.page, th = page, page.th
        self.source, self.busy = "today", False
        explain(th, parent, "Stage 2 - Divide and conquer: the hottest period",
                "Every reading becomes (temperature − baseline) × seconds. The hottest continuous period is the stretch with the largest "
                "total - the maximum-subarray problem. The list is split in two halves, each half is solved recursively, and the best "
                "stretch crossing the middle is checked: T(n) = 2T(n/2) + O(n) = O(n log n). Kadane's algorithm is O(n); brute force is O(n²).")
        ctl = Card(th, parent, pad=12)
        ctl.pack(fill="x", pady=(0, 14))
        row = frame(th, ctl.body, bg="card")
        row.pack(fill="x")
        label(th, row, "Data", fg="sub", size=9, bold=True).pack(side="left", padx=(0, 8))
        Segmented(th, row, [("Today's saved log", "today"), ("Synthetic day (3 hot periods)", "synthetic")], "today",
                  lambda v: setattr(self, "source", v)).pack(side="left")
        label(th, row, "Baseline °C", fg="sub", size=9, bold=True).pack(side="left", padx=(20, 8))
        self.var = tk.StringVar(value="auto" if state["baseline"] is None else f"{state['baseline']:g}")
        entry(th, row, self.var, width=6).pack(side="left", ipady=3)
        self.btn = FlatButton(th, row, "Run", self.run, kind="primary", pady=5)
        self.btn.pack(side="left", padx=(20, 0))
        self.lbl = label(th, row, "", fg="sub", size=9)
        self.lbl.pack(side="left", padx=12)
        cc = Card(th, parent, "Result")
        cc.pack(fill="x", pady=(0, 14))
        self.chart = LineChart(th, cc.body, height=230)
        self.chart.pack(fill="x")
        self.lbl_res = label(th, cc.body, "", size=10, bold=True, anchor="w", wraplength=1000, justify="left")
        self.lbl_res.pack(fill="x", pady=(8, 0))
        tc = Card(th, parent, "Three algorithms, the same total heat")
        tc.pack(fill="x")
        self.tv = table(th, tc.body, ["Algorithm", "Readings used", "Time", "Complexity", "Found period"], [200, 110, 90, 100, 420], height=3)
        self.tv.box.pack(fill="x")

    def points(self):
        if self.source == "today":
            pts = core.today_points()
            if len(pts) < 30:
                raise ValueError("Today's log has too few readings yet - use the synthetic day.")
            return pts
        rnd = random.Random(8)
        t0, pts = time.time() - 86400, []
        for i in range(0, 86400, 5):                         # one reading every 5 s for a day
            h = i / 3600
            bump = sum(8 * math.exp(-((h - c) ** 2) / 0.4) for c in (6.5, 13.0, 19.5))
            pts.append((t0 + i, 24 + bump + rnd.uniform(-0.4, 0.4)))
        return pts

    def run(self):
        if self.busy:
            return
        try:
            txt = self.var.get().strip().lower()
            base = None if txt in ("", "auto") else float(txt)
            pts = self.points()
        except Exception as e:
            self.lbl.configure(text=str(e), fg=self.page.th.T["bad"])
            return
        self.busy = True
        self.btn.set_enabled(False)
        self.lbl.configure(text="Running ...", fg=self.page.th.T["warn"])
        run_bg(self.page, lambda: self.work(pts, base), self.done)

    def work(self, pts, base):
        if base is None:                                   # automatic: the median temperature of the data
            srt = daa.merge_sort([p[1] for p in pts])
            base = srt[len(srt) // 2] + 1.0
        out = {"pts": pts, "base": base, "rows": []}
        sub = pts[:3000]
        for name, fn, data, cx in (("Divide and conquer", daa.max_subarray_dc, pts, "O(n log n)"),
                                   ("Kadane (linear scan)", daa.max_subarray_kadane, pts, "O(n)"),
                                   ("Brute force", daa.max_subarray_brute, sub, "O(n²)")):
            t = daa.timeit(daa.hottest_period, data, base, method=fn, repeats=1)
            hp = daa.hottest_period(data, base, method=fn)
            out["rows"].append((name, len(data), t, cx, hp))
        return out

    def done(self, res):
        self.busy = False
        self.btn.set_enabled(True)
        T = self.page.th.T
        if isinstance(res, Exception):
            self.lbl.configure(text=f"Failed: {res}", fg=T["bad"])
            return
        self.lbl.configure(text="Done", fg=T["good"])
        pts = res["pts"]
        step = max(1, len(pts) // 800)
        sm = [(p[0], p[1], 0) for p in pts[::step]]
        hp = res["rows"][0][4]
        f = lambda ts: time.strftime("%H:%M:%S", time.localtime(ts))
        if hp:
            self.chart.set_data(sm, None, span=(pts[0][0], pts[-1][0]), band=(hp["start"], hp["end"], "hottest period"))
            self.lbl_res.configure(text=f"Hottest period: {f(hp['start'])} → {f(hp['end'])}  ·  {hp['seconds'] / 60:.1f} min  ·  "
                                        f"average {hp['avg']:.1f} °C  ·  peak {hp['peak']:.1f} °C  ·  heat {hp['heat'] / 60:.0f} °C·min above {res['base']:g} °C")
        else:
            self.chart.set_data(sm, None, span=(pts[0][0], pts[-1][0]))
            self.lbl_res.configure(text=f"The temperature never went above the baseline of {res['base']:g} °C.")
        self.tv.delete(*self.tv.get_children())
        for name, n, t, cx, h in res["rows"]:
            self.tv.insert("", "end", values=(name, f"{n:,}", ms(t), cx, (f"{f(h['start'])} → {f(h['end'])}   ·   heat {h['heat'] / 60:.1f} °C·min") if h else "none"))


# ================================================================================ voice matcher
class VoiceTab:
    def __init__(self, page, parent):
        self.page, th = page, page.th
        explain(th, parent, "Stage 3 - Dynamic programming: edit distance",
                "Speech recognition sometimes returns a slightly wrong phrase. The edit distance between two phrases is the smallest number of "
                "letter insertions, deletions and replacements that turns one into the other, found with a table in O(m × p) time. ThermoBot "
                "compares the heard phrase with every known command and runs the closest one if it is close enough (distance ≤ 34% of its length).")
        mc = Card(th, parent, "Try it: type what the microphone might hear")
        mc.pack(fill="x", pady=(0, 14))
        row = frame(th, mc.body, bg="card")
        row.pack(fill="x")
        self.var = tk.StringVar(value="what is the temprature right now")
        e = entry(th, row, self.var, width=50, size=11)
        e.pack(side="left", ipady=6)
        e.bind("<Return>", lambda ev: self.match())
        FlatButton(th, row, "Match", self.match, kind="primary", pady=6).pack(side="left", padx=8)
        for s in ("tel me the hotest period", "escape rout", "alarm limmit", "is it rizing"):
            FlatButton(th, row, s, lambda s=s: (self.var.set(s), self.match()), size=8, pady=4, padx=8).pack(side="left", padx=3)
        self.lbl = label(th, mc.body, "", size=11, bold=True, anchor="w", wraplength=1000, justify="left")
        self.lbl.pack(fill="x", pady=(10, 4))
        self.tv = table(th, mc.body, ["Command", "Closest phrase", "Edit distance", "Distance / length"], [140, 300, 110, 130], height=6)
        self.tv.box.pack(fill="x")
        ac = Card(th, parent, "Accuracy test", f"{len(daa.MISHEARD)} deliberately mis-recognised phrases")
        ac.pack(fill="x", pady=(0, 14))
        row = frame(th, ac.body, bg="card")
        row.pack(fill="x")
        FlatButton(th, row, "Run accuracy test", lambda: self.page.th.root.after(30, self.accuracy), kind="primary", pady=5).pack(side="left")
        self.lbl_acc = label(th, row, "", fg="sub", size=9)
        self.lbl_acc.pack(side="left", padx=12)
        self.bars = tk.Canvas(ac.body, height=80, highlightthickness=0)
        th.reg(self.bars, bg="card")
        self.bars.pack(fill="x", pady=(8, 0))
        self.lbl_miss = label(th, ac.body, "", fg="mute", size=8, anchor="w", wraplength=1000, justify="left")
        self.lbl_miss.pack(fill="x")
        dc = Card(th, parent, "The dynamic-programming table", "each cell = best distance for the two prefixes")
        dc.pack(fill="x")
        row = frame(th, dc.body, bg="card")
        row.pack(fill="x")
        self.va, self.vb = tk.StringVar(value="temprature"), tk.StringVar(value="temperature")
        entry(th, row, self.va, width=14).pack(side="left", ipady=3)
        label(th, row, "→", fg="sub", size=11).pack(side="left", padx=8)
        entry(th, row, self.vb, width=14).pack(side="left", ipady=3)
        FlatButton(th, row, "Show table", self.table, pady=3, padx=10, size=9).pack(side="left", padx=10)
        self.cv = tk.Canvas(dc.body, height=300, highlightthickness=0)
        th.reg(self.cv, bg="card")
        self.cv.pack(fill="x", pady=(8, 0))
        self.cv.bind("<Configure>", lambda e: self.table())
        self.match()

    def match(self):
        s = " ".join(self.var.get().lower().split())
        if not s:
            return
        T = self.page.th.T
        rows = []
        for name, phrases in daa.COMMANDS.items():
            best = min(((daa.phrase_distance(s, p), p) for p in phrases), key=lambda x: (x[0] / max(1, len(x[1])), -len(x[1])))
            rows.append((best[0] / max(1, len(best[1])), name, best[1], best[0]))
        rows = daa.merge_sort(rows, key=lambda r: r[0])                 # own merge sort
        m = daa.match_command(s, daa.COMMANDS)
        ex = daa.exact_match(s, daa.COMMANDS)
        if m:
            self.lbl.configure(text=f"Edit distance understood:  {m[0].upper()}   (closest phrase '{m[1]}', distance {m[2]})      "
                                    f"Exact keywords: {ex.upper() if ex else 'not understood'}", fg=T["good"] if m else T["bad"])
        else:
            self.lbl.configure(text=f"Not close enough to any command - ThermoBot would ask again.      Exact keywords: {ex or 'not understood'}", fg=T["warn"])
        self.tv.delete(*self.tv.get_children())
        for ratio, name, ph, d in rows:
            self.tv.insert("", "end", values=(name, ph, d, f"{ratio:.2f}" + ("   ✓ chosen" if m and m[0] == name else "")))

    def accuracy(self):
        ex, ed, n, miss = daa.accuracy_test()
        draw_hbars(self.bars, self.page.th, [("Exact keyword matching", ex, "bad", f"{ex}/{n}  ({ex * 100 / n:.0f}%)"),
                                             ("Edit distance (DP)", ed, "good", f"{ed}/{n}  ({ed * 100 / n:.0f}%)")])
        self.lbl_acc.configure(text="Test phrases are all spelled wrongly on purpose, so exact matching is expected to fail.")
        self.lbl_miss.configure(text=("Still wrong with edit distance: " + "; ".join(f"'{h}' (meant {w}, got {g})" for h, w, g in miss)) if miss else "")

    def table(self):
        a, b = self.va.get().lower()[:14], self.vb.get().lower()[:14]
        c, T = self.cv, self.page.th.T
        c.delete("all")
        if not a or not b:
            return
        t = daa.edit_distance_table(a, b)
        W = c.winfo_width()
        cw = max(30, min(48, (W - 60) // (len(b) + 2)))
        ch = 30
        c.create_text(20, 20, text="", fill=T["fg"])
        for j, chb in enumerate(" " + b):
            c.create_text(60 + (j + 1) * cw + cw / 2, 14, text=chb, fill=T["accent2"], font=(FONT, 11, "bold"))
        # the path of the optimal alignment
        path, i, j = {(len(a), len(b))}, len(a), len(b)
        while i > 0 or j > 0:
            if i > 0 and j > 0 and t[i][j] == t[i - 1][j - 1] + (0 if a[i - 1] == b[j - 1] else 1):
                i, j = i - 1, j - 1
            elif i > 0 and t[i][j] == t[i - 1][j] + 1:
                i -= 1
            else:
                j -= 1
            path.add((i, j))
        for i, row in enumerate(t):
            y = 30 + i * ch
            c.create_text(40, y + ch / 2, text=(" " + a)[i], fill=T["accent2"], font=(FONT, 11, "bold"))
            for j, v in enumerate(row):
                x = 60 + (j + 1) * cw
                on = (i, j) in path
                c.create_rectangle(x + 2, y + 2, x + cw - 2, y + ch - 2, fill=T["accent"] if on else T["card2"], outline="")
                c.create_text(x + cw / 2, y + ch / 2, text=str(v), fill="#ffffff" if on else T["fg"], font=(FONT, 10, "bold" if on else "normal"))
        c.configure(height=40 + len(t) * ch)
        c.create_text(W - 20, 18, text=f"edit distance = {t[-1][-1]}", fill=T["good"], font=(FONT, 11, "bold"), anchor="e")


# ================================================================================ escape route
class RouteTab:
    def __init__(self, page, parent):
        self.page, th = page, page.th
        self.tick = 0
        explain(th, parent, "Stage 4 - Graph: Dijkstra's shortest path with a min-heap",
                "Rooms are the vertices of a weighted graph and corridors are its edges (metres). When the sensor room goes into alarm, Dijkstra's "
                "algorithm with a binary min-heap finds the shortest route to the nearest exit in O((V + E) log V). The map is a SIMULATION - "
                "there is one real sensor, in the room you choose in Settings; the other rooms are only graph nodes. Click a room to mark it "
                "as blocked (too hot or on fire) and watch the route change.")
        row = frame(th, parent)
        row.pack(fill="both", expand=True)
        row.grid_columnconfigure(0, weight=3)
        row.grid_columnconfigure(1, weight=1, minsize=330)
        mc = Card(th, row, "Building map", "click a room to block it")
        mc.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.cv = tk.Canvas(mc.body, height=430, highlightthickness=0)
        th.reg(self.cv, bg="card")
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<Button-1>", self.click)
        side = frame(th, row)
        side.grid(row=0, column=1, sticky="nsew")
        ic = Card(th, side, "Route")
        ic.pack(fill="x")
        self.lbl_route = label(th, ic.body, "", size=10, bold=True, anchor="w", wraplength=300, justify="left")
        self.lbl_route.pack(fill="x")
        label(th, ic.body, "Sensor room", fg="sub", size=8, bold=True, anchor="w").pack(fill="x", pady=(10, 0))
        self.var = tk.StringVar(value=state["sensor_room"])
        cb = ttk.Combobox(ic.body, textvariable=self.var, values=[r for r in core.MAP["rooms"] if r not in core.MAP["exits"]], state="readonly")
        cb.pack(fill="x", ipady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: self.set_room(self.var.get()))
        FlatButton(th, ic.body, "Clear blocked rooms", self.clear, pady=5, size=9).pack(anchor="w", pady=(10, 0))
        tc = Card(th, side, "Heap against array", "same graph")
        tc.pack(fill="x", pady=(14, 0))
        self.lbl_time = label(th, tc.body, "Press the button to compare.", fg="sub", size=9, anchor="w", wraplength=300, justify="left")
        self.lbl_time.pack(fill="x")
        FlatButton(th, tc.body, "Compare on a 3,000-room graph", self.compare, kind="primary", pady=5, size=9).pack(anchor="w", pady=(10, 0))
        self.redraw()

    def set_room(self, r):
        state["sensor_room"] = r
        core.STORE.set_pref("sensor_room", r)
        state["blocked"].discard(r)
        self.redraw()

    def clear(self):
        state["blocked"].clear()
        core.STORE.set_pref("blocked", "[]")
        self.redraw()

    def layout(self):
        W, H = self.cv.winfo_width(), self.cv.winfo_height()
        m = 70
        return {r: (m + x * (W - 2 * m), 34 + y * (H - 68)) for r, (x, y) in core.MAP["rooms"].items()}

    def click(self, e):
        for r, (x, y) in self.layout().items():
            if abs(e.x - x) < 55 and abs(e.y - y) < 20 and r not in core.MAP["exits"] and r != state["sensor_room"]:
                if r in state["blocked"]:
                    state["blocked"].discard(r)
                else:
                    state["blocked"].add(r)
                import json
                core.STORE.set_pref("blocked", json.dumps(sorted(state["blocked"])))
                self.redraw()
                return

    def redraw(self):
        T, c = self.page.th.T, self.cv
        c.delete("all")
        if c.winfo_width() < 200:
            return
        pos = self.layout()
        res = core.escape_route()
        on_path = set()
        if res:
            ex, dist, path = res
            on_path = {(path[i], path[i + 1]) for i in range(len(path) - 1)} | {(path[i + 1], path[i]) for i in range(len(path) - 1)}
            self.lbl_route.configure(text=f"From {state['sensor_room']}: " + "  →  ".join(path) + f"\n{dist:g} metres to the {ex}.", fg=T["good"])
        else:
            self.lbl_route.configure(text=f"No way out from {state['sensor_room']} - every route is blocked!", fg=T["bad"])
        for a, b, w in core.MAP["corridors"]:
            (x1, y1), (x2, y2) = pos[a], pos[b]
            hot = (a, b) in on_path
            c.create_line(x1, y1, x2, y2, fill=T["accent"] if hot else T["border"], width=5 if hot else 2)
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            c.create_rectangle(mx - 17, my - 8, mx + 17, my + 8, fill=T["card"], outline="")
            c.create_text(mx, my, text=f"{w} m", fill=T["accent"] if hot else T["mute"], font=(FONT, 8, "bold" if hot else "normal"))
        for r, (x, y) in pos.items():
            is_exit, sensor, blocked = r in core.MAP["exits"], r == state["sensor_room"], r in state["blocked"]
            fill = T["card2"]
            outline = T["border"]
            txt = T["fg"]
            if is_exit:
                fill, outline = mix(T["good"], T["card"], 0.22), T["good"]
            if sensor:
                fill, outline = mix(T["bad"] if state["alert"] else T["accent"], T["card"], 0.25), T["bad"] if state["alert"] else T["accent"]
            if blocked:
                fill, outline = mix(T["bad"], T["card"], 0.35), T["bad"]
            c.create_rectangle(x - 52, y - 17, x + 52, y + 17, fill=fill, outline=outline, width=2)
            c.create_text(x, y - 3 if (sensor or is_exit or blocked) else y, text=r, fill=txt, font=(FONT, 9, "bold"))
            tag = "EXIT" if is_exit else ("SENSOR" if sensor else ("BLOCKED" if blocked else ""))
            if sensor and core.fresh_temp() is not None:
                tag = f"SENSOR  {core.fresh_temp():.1f}°C"
            if tag:
                c.create_text(x, y + 9, text=tag, fill=outline, font=(FONT, 7, "bold"))
        if res:                                                     # a dot walks along the route
            path = res[2]
            pts = [pos[p] for p in path]
            seg = (self.tick // 12) % max(1, len(pts) - 1)
            f = (self.tick % 12) / 12
            x = pts[seg][0] + (pts[seg + 1][0] - pts[seg][0]) * f if len(pts) > 1 else pts[0][0]
            y = pts[seg][1] + (pts[seg + 1][1] - pts[seg][1]) * f if len(pts) > 1 else pts[0][1]
            c.create_oval(x - 6, y - 6, x + 6, y + 6, fill="#ffffff", outline=T["accent"], width=3)
        self.tick += 1

    def compare(self):
        self.lbl_time.configure(text="Measuring ...")
        run_bg(self.page, self.work, self.done)

    def work(self):
        g = daa.random_graph(3000, extra=2)
        t_heap = daa.timeit(daa.dijkstra, g, 0, repeats=2)
        t_arr = daa.timeit(daa.dijkstra_array, g, 0, repeats=1)
        same = daa.dijkstra(g, 0)[0] == daa.dijkstra_array(g, 0)[0]
        return t_heap, t_arr, same

    def done(self, r):
        if isinstance(r, Exception):
            self.lbl_time.configure(text=f"Failed: {r}")
            return
        th_, ta, same = r
        self.lbl_time.configure(text=f"Min-heap Dijkstra  O((V+E) log V):  {ms(th_)}\nArray Dijkstra  O(V²):  {ms(ta)}\n"
                                     f"The heap version was {ta / th_:.1f}× faster. Same distances: {'yes' if same else 'NO'}.")


# ================================================================================ scheduler
class SchedTab:
    NAMES = ["High temperature", "Rising fast", "Sensor error", "Back to normal", "Limit changed", "Door open", "Battery low",
             "Email sent", "Fan started", "Humidity high", "Filter dirty", "Night mode"]

    def __init__(self, page, parent):
        self.page, th = page, page.th
        self.alerts, self.res = [], None
        explain(th, parent, "Stage 4 - Greedy: activity selection for spoken alerts",
                "ThermoBot can speak only one alert at a time. When alerts overlap in time, the greedy rule 'earliest finish first' picks the "
                "largest possible number of alerts that fit one after another - provably optimal, O(n log n) because of the sort. "
                "Alerts that are not chosen stay visible on the dashboard. In the live program the alarm itself is always spoken (it is critical); "
                "the greedy rule schedules the other alerts around it.")
        ctl = Card(th, parent, pad=12)
        ctl.pack(fill="x", pady=(0, 14))
        row = frame(th, ctl.body, bg="card")
        row.pack(fill="x")
        FlatButton(th, row, "Simulate a burst of alerts", self.simulate, kind="primary", pady=5).pack(side="left")
        FlatButton(th, row, "Speak the chosen alerts", self.speak, pady=5).pack(side="left", padx=8)
        self.lbl = label(th, row, "", fg="sub", size=9)
        self.lbl.pack(side="left", padx=12)
        gc = Card(th, parent, "Timeline", "bright = spoken, outline = skipped")
        gc.pack(fill="x", pady=(0, 14))
        self.cv = tk.Canvas(gc.body, height=270, highlightthickness=0)
        th.reg(self.cv, bg="card")
        self.cv.pack(fill="x")
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.lbl_res = label(th, gc.body, "", size=10, bold=True, anchor="w", wraplength=1000, justify="left")
        self.lbl_res.pack(fill="x", pady=(8, 0))
        self.simulate()

    def simulate(self):
        rnd = random.Random(time.time())
        names = rnd.sample(self.NAMES, 9)
        self.alerts = []
        for n in names:
            s = rnd.uniform(0, 9)
            self.alerts.append((n, round(s, 2), round(s + rnd.uniform(1.0, 3.2), 2)))
        g, gs = daa.activity_selection(self.alerts)
        f, fs = daa.fcfs_selection(self.alerts)
        opt = daa.activity_selection_optimal(self.alerts)
        self.res = (g, gs, f, fs, opt)
        self.redraw()

    def redraw(self):
        if not self.res or self.cv.winfo_width() < 300:
            return
        g, gs, f, fs, opt = self.res
        T, c = self.page.th.T, self.cv
        c.delete("all")
        W = c.winfo_width()
        L, R = 160, 30
        end = max(a[2] for a in self.alerts) + 0.5
        X = lambda t: L + t / end * (W - L - R)
        order = daa.merge_sort(self.alerts, key=lambda a: a[1])
        lane_end, lane_of = [], {}
        for a in order:                                   # pack the bars into rows so that they never overlap on screen
            for k, e in enumerate(lane_end):
                if a[1] >= e:
                    lane_end[k], lane_of[a[0]] = a[2], k
                    break
            else:
                lane_of[a[0]] = len(lane_end)
                lane_end.append(a[2])
        n = len(lane_end)
        sec_h = 34 + n * 22
        c.configure(height=2 * sec_h + 30)
        for lane, (title, chosen, key) in enumerate((("Greedy (earliest finish)", g, "good"), ("First come, first served", f, "warn"))):
            y0 = 10 + lane * sec_h
            c.create_text(8, y0 + 8, text=title, fill=T["fg"], font=(FONT, 9, "bold"), anchor="w")
            ids = {a[0] for a in chosen}
            for a in order:
                y = y0 + 24 + lane_of[a[0]] * 22
                on = a[0] in ids
                c.create_rectangle(X(a[1]), y, X(a[2]), y + 18, fill=T[key] if on else T["card"], outline=T[key] if on else T["mute"])
                c.create_text(X(a[1]) + 4, y + 9, text=a[0], fill="#ffffff" if on else T["mute"], font=(FONT, 8, "bold"), anchor="w")
        for t in range(0, int(end) + 1):
            c.create_text(X(t), 2 * sec_h + 14, text=f"{t}s", fill=T["mute"], font=(FONT, 7))
        self.lbl_res.configure(text=f"{len(self.alerts)} alerts overlap.  Greedy speaks {len(g)}  ·  first-come-first-served speaks {len(f)}  ·  "
                                    f"best possible (checked by brute force over all {2 ** len(self.alerts):,} subsets) = {opt}  →  "
                                    f"greedy is {'optimal ✓' if len(g) == opt else 'NOT optimal'}.")
        self.lbl.configure(text="Not spoken (kept on the dashboard): " + (", ".join(a[0] for a in gs) or "none"))

    def speak(self):
        if self.res:
            core.speak("Alerts: " + ". ".join(a[0] for a in self.res[0]), log=False)


# ================================================================================ benchmark
class BenchTab:
    SUITES = {"sort": "Sorting algorithms", "search": "Range search", "sub": "Hottest period", "graph": "Dijkstra"}

    def __init__(self, page, parent):
        self.page, th = page, page.th
        self.suite, self.maxn, self.busy, self.rows = "sort", 20000, False, []
        explain(th, parent, "Empirical complexity",
                "Each algorithm is run on growing inputs and its measured time is plotted on a log-log chart: a straight line with slope 1 means "
                "O(n), slope 2 means O(n²), and O(n log n) is slightly steeper than 1. For the full 1,000-100,000 reading experiment run "
                "daa_benchmark.py (it also saves the charts and a CSV file).")
        ctl = Card(th, parent, pad=12)
        ctl.pack(fill="x", pady=(0, 14))
        row = frame(th, ctl.body, bg="card")
        row.pack(fill="x")
        label(th, row, "Experiment", fg="sub", size=9, bold=True).pack(side="left", padx=(0, 8))
        Segmented(th, row, [(v, k) for k, v in self.SUITES.items()], "sort", lambda v: setattr(self, "suite", v)).pack(side="left")
        label(th, row, "Largest input", fg="sub", size=9, bold=True).pack(side="left", padx=(20, 8))
        Segmented(th, row, [("5,000", 5000), ("20,000", 20000), ("50,000", 50000)], 20000, lambda v: setattr(self, "maxn", v)).pack(side="left")
        self.btn = FlatButton(th, row, "Run", self.run, kind="primary", pady=5)
        self.btn.pack(side="left", padx=(20, 0))
        FlatButton(th, row, "Save results (CSV)", self.save, pady=5).pack(side="left", padx=8)
        self.lbl = label(th, ctl.body, "", fg="sub", size=9, anchor="w")
        self.lbl.pack(fill="x", pady=(8, 0))
        cc = Card(th, parent, "Running time against input size", "log-log")
        cc.pack(fill="x")
        self.chart = LogChart(th, cc.body, 320)
        self.chart.pack(fill="x")
        self.tv = table(th, cc.body, ["Algorithm", "n", "Time"], [300, 120, 140], height=6)
        self.tv.box.pack(fill="x", pady=(10, 0))

    def sizes(self):
        base = [500, 1000, 2000, 5000, 10000, 20000, 50000]
        return [n for n in base if n <= self.maxn]

    def run(self):
        if self.busy:
            return
        self.busy = True
        self.btn.set_enabled(False)
        self.lbl.configure(text="Measuring ... (this can take up to a minute)", fg=self.page.th.T["warn"])
        suite, sizes = self.suite, self.sizes()
        run_bg(self.page, lambda: self.work(suite, sizes), self.done)

    def work(self, suite, sizes):
        S = {}
        add = lambda name, n, t: S.setdefault(name, []).append((n, t))
        rnd = random.Random(1)
        for n in sizes:
            if suite == "sort":
                d = daa.make_log(n, "random")
                add("Merge sort", n, daa.timeit(daa.merge_sort, d, repeats=1))
                add("Quick sort (random pivot)", n, daa.timeit(daa.quick_sort, d, repeats=1))
                add("Python sorted()", n, daa.timeit(sorted, d, repeats=1))
                if n <= 10000:
                    add("Insertion sort", n, daa.timeit(daa.insertion_sort, d, repeats=1))
                if n <= 5000:
                    add("Selection sort", n, daa.timeit(daa.selection_sort, d, repeats=1))
            elif suite == "search":
                d = daa.make_log(n * 10, "random")
                log = daa.SortedLog([(i, t, 0) for i, t in enumerate(d)])
                qs = [(rnd.uniform(20, 50),) for _ in range(100)]
                qs = [(a[0], a[0] + 3) for a in qs]
                add("Linear search", n * 10, daa.timeit(lambda: [daa.linear_search_range(d, a, b) for a, b in qs], repeats=1) / 100)
                add("Binary search", n * 10, max(1e-7, daa.timeit(lambda: [log.count_between(a, b) for a, b in qs], repeats=3) / 100))
            elif suite == "sub":
                pts = [(i, v) for i, v in enumerate(daa.make_log(n, "walk"))]
                add("Divide and conquer", n, daa.timeit(daa.hottest_period, pts, 25.0, repeats=1))
                add("Kadane", n, daa.timeit(daa.hottest_period, pts, 25.0, method=daa.max_subarray_kadane, repeats=1))
                if n <= 5000:
                    add("Brute force", n, daa.timeit(daa.hottest_period, pts, 25.0, method=daa.max_subarray_brute, repeats=1))
            else:
                v = max(50, n // 5)
                g = daa.random_graph(v)
                add("Dijkstra, min-heap", v, daa.timeit(daa.dijkstra, g, 0, repeats=1))
                if v <= 5000:
                    add("Dijkstra, array", v, daa.timeit(daa.dijkstra_array, g, 0, repeats=1))
        return S

    def done(self, res):
        self.busy = False
        self.btn.set_enabled(True)
        T = self.page.th.T
        if isinstance(res, Exception):
            self.lbl.configure(text=f"Failed: {res}", fg=T["bad"])
            return
        self.lbl.configure(text="Done", fg=T["good"])
        self.chart.set(res)
        self.rows = [(name, n, t) for name, s in res.items() for n, t in s]
        self.tv.delete(*self.tv.get_children())
        for name, n, t in self.rows:
            self.tv.insert("", "end", values=(name, f"{n:,}", ms(t)))

    def save(self):
        if not self.rows:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="thermobot_benchmark.csv", filetypes=[("CSV", "*.csv")])
        if path:
            import csv
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["algorithm", "n", "seconds"])
                w.writerows(self.rows)
