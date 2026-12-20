"""ThermoBot pages: Analytics (DAA on the saved log), History, Settings."""
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import daa_algorithms as daa
import thermobot_core as core
from thermobot_core import state, ui_q, c2f
from ui_app import Page
from ui_kit import (FONT, Card, FlatButton, Segmented, Toggle, LineChart, label, frame, entry, table, fmt_dur,
                    draw_histogram)


class ScrollFrame(tk.Frame):
    """Vertical scrolling container. Put widgets in .inner"""

    def __init__(self, th, parent):
        super().__init__(parent)
        th.reg(self, bg="bg")
        self.cv = tk.Canvas(self, highlightthickness=0, bd=0)
        th.reg(self.cv, bg="bg")
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.cv)
        th.reg(self.inner, bg="bg")
        self.win = self.cv.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(self.win, width=e.width))
        for w in (self, self.cv, self.inner):
            w.bind("<Enter>", self._wheel_on)
            w.bind("<Leave>", self._wheel_off)

    def _wheel_on(self, _e):
        self.cv.bind_all("<MouseWheel>", self._wheel)
        self.cv.bind_all("<Button-4>", lambda e: self.cv.yview_scroll(-3, "units"))
        self.cv.bind_all("<Button-5>", lambda e: self.cv.yview_scroll(3, "units"))

    def _wheel_off(self, _e):
        self.cv.unbind_all("<MouseWheel>")
        self.cv.unbind_all("<Button-4>")
        self.cv.unbind_all("<Button-5>")

    def _wheel(self, e):
        self.cv.yview_scroll(int(-e.delta / 120) * 3, "units")


def stat_tile(th, parent, title, col, pad=12):
    t = Card(th, parent, title, pad=pad)
    t.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 10, 0))
    v = label(th, t.body, "--", size=15, bold=True, anchor="w")
    v.pack(fill="x")
    s = label(th, t.body, " ", fg="sub", size=8, anchor="w")
    s.pack(fill="x")
    return v, s


def fdt(ts):
    return time.strftime("%d %b %Y  %H:%M:%S", time.localtime(ts))


# ============================================================================ Analytics
class AnalyticsPage(Page):
    RANGES = (("1 hour", 3600), ("Today", 0), ("24 hours", 86400), ("7 days", 7 * 86400), ("All", -1))

    def build(self):
        th = self.th
        self.range = 0
        self.sorter = "merge"
        self.busy = False
        self.sl = None          # SortedLog of the last analysis
        self.result = None
        sf = ScrollFrame(th, self.f)
        sf.pack(fill="both", expand=True)
        body = sf.inner
        # controls
        ctl = Card(th, body, pad=12)
        ctl.pack(fill="x")
        row = frame(th, ctl.body, bg="card")
        row.pack(fill="x")
        label(th, row, "Period", fg="sub", size=9, bold=True).pack(side="left", padx=(0, 8))
        self.seg_range = Segmented(th, row, [(a, b) for a, b in self.RANGES], 0, self.set_range)
        self.seg_range.pack(side="left")
        label(th, row, "Sorting", fg="sub", size=9, bold=True).pack(side="left", padx=(24, 8))
        Segmented(th, row, [("Merge sort", "merge"), ("Quick sort", "quick")], "merge", self.set_sorter).pack(side="left")
        label(th, row, "Baseline °C", fg="sub", size=9, bold=True).pack(side="left", padx=(24, 8))
        self.var_base = tk.StringVar(value="auto" if state["baseline"] is None else f"{state['baseline']:g}")
        entry(th, row, self.var_base, width=5).pack(side="left", ipady=4)
        FlatButton(th, row, "Analyze", self.run, kind="primary", pady=5).pack(side="left", padx=(12, 0))
        self.lbl_state = label(th, row, "", fg="sub", size=9)
        self.lbl_state.pack(side="right")
        # tiles
        tl = frame(th, body)
        tl.pack(fill="x", pady=(14, 0))
        self.tiles = {}
        for i, (k, t) in enumerate((("n", "Readings"), ("min", "Lowest"), ("med", "Median"), ("max", "Highest"),
                                    ("mean", "Mean"), ("sd", "Std deviation"), ("p95", "95th percentile"), ("above", "Time above limit"))):
            tl.grid_columnconfigure(i, weight=1, uniform="a")
            self.tiles[k] = stat_tile(th, tl, t, i)
        # chart + hottest
        mid = frame(th, body)
        mid.pack(fill="x", pady=(14, 0))
        mid.grid_columnconfigure(0, weight=3, uniform="m")
        mid.grid_columnconfigure(1, weight=1, uniform="m")
        cc = Card(th, mid, "Temperature and the hottest period", "divide and conquer")
        cc.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.chart = LineChart(th, cc.body, height=250)
        self.chart.pack(fill="both", expand=True)
        hc = Card(th, mid, "Hottest period")
        hc.grid(row=0, column=1, sticky="nsew")
        self.hot = {}
        for k, t in (("when", "Time"), ("dur", "Duration"), ("avg", "Average"), ("peak", "Peak"), ("heat", "Total heat above baseline")):
            label(th, hc.body, t, fg="sub", size=8, bold=True, anchor="w").pack(fill="x", pady=(6, 0))
            self.hot[k] = label(th, hc.body, "--", size=11, bold=True, anchor="w", wraplength=240, justify="left")
            self.hot[k].pack(fill="x")
        # histogram + range query + top
        low = frame(th, body)
        low.pack(fill="x", pady=(14, 0))
        low.grid_columnconfigure(0, weight=3, uniform="l")
        low.grid_columnconfigure(1, weight=2, uniform="l")
        hc2 = Card(th, low, "How the temperature was spread", "from the sorted log")
        hc2.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.hist = tk.Canvas(hc2.body, height=200, highlightthickness=0)
        th.reg(self.hist, bg="card")
        self.hist.pack(fill="both", expand=True)
        self.hist.bind("<Configure>", lambda e: self.draw_hist())
        rc = Card(th, low, "Range search", "binary search")
        rc.grid(row=0, column=1, sticky="nsew")
        r1 = frame(th, rc.body, bg="card")
        r1.pack(fill="x")
        self.var_lo, self.var_hi = tk.StringVar(value="30"), tk.StringVar(value="35")
        label(th, r1, "Readings between", size=9, fg="sub").pack(side="left")
        entry(th, r1, self.var_lo, width=5).pack(side="left", padx=6, ipady=3)
        label(th, r1, "and", size=9, fg="sub").pack(side="left")
        entry(th, r1, self.var_hi, width=5).pack(side="left", padx=6, ipady=3)
        label(th, r1, "°C", size=9, fg="sub").pack(side="left")
        FlatButton(th, r1, "Search", self.range_search, kind="primary", pady=3, padx=10, size=9).pack(side="left", padx=(8, 0))
        self.lbl_range = label(th, rc.body, "Run an analysis first.", size=10, bold=True, anchor="w", wraplength=330, justify="left")
        self.lbl_range.pack(fill="x", pady=(10, 4))
        self.tv = table(th, rc.body, ["Time", "Temperature"], [160, 90], height=5)
        self.tv.box.pack(fill="x")
        # footer
        self.lbl_algo = label(th, body, "", fg="mute", size=8, anchor="w", wraplength=1000, justify="left")
        self.lbl_algo.pack(fill="x", pady=(12, 6))

    def on_theme(self):
        self.chart.draw()
        self.draw_hist()

    def set_range(self, v):
        self.range = v
        self.run()

    def set_sorter(self, v):
        self.sorter = v
        self.run()

    def on_show(self):
        if self.result is None:
            self.run()

    def bounds(self):
        now = time.time()
        if self.range == 0:
            return state["day_start"], now
        if self.range == -1:
            a, _ = core.STORE.span()
            return (a or now - 60), now
        return now - self.range, now

    def run(self):
        if self.busy:
            return
        txt = self.var_base.get().strip().lower()
        try:
            base = None if txt in ("", "auto") else float(txt)
        except ValueError:
            base = state["baseline"]
            self.var_base.set("auto" if base is None else f"{base:g}")
        state["baseline"] = base
        core.STORE.set_pref("baseline", "auto" if base is None else base)
        self.busy = True
        self.lbl_state.configure(text="Analyzing ...", fg=self.th.T["warn"])
        t1, t2 = self.bounds()
        threading.Thread(target=self._work, args=(t1, t2, base, self.sorter), daemon=True).start()

    def _work(self, t1, t2, base, sorter):
        try:
            S = core.STORE
            n = S.count_between(t1, t2)
            note = ""
            if n > 400000:                                    # very long period: average into buckets first
                rows = [(r[0], r[1], 0) for r in S.series(t1, t2, 200000)]
                note = f"  (period is very long: {n:,} readings averaged into {len(rows):,} points)"
            else:
                rows = S.readings(t1, t2)
            res = {"n": len(rows), "t1": t1, "t2": t2, "note": note, "base": base}
            if rows:
                sort_fn = daa.merge_sort if sorter == "merge" else daa.quick_sort
                t0 = time.perf_counter()
                sl = daa.SortedLog(rows, sorter=sort_fn)
                res["t_sort"] = time.perf_counter() - t0
                temps = sl.temps
                mean = sum(temps) / len(temps)
                sd = (sum((x - mean) ** 2 for x in temps) / len(temps)) ** 0.5
                pts = [(r[0], r[1]) for r in rows]
                if base is None:                              # automatic baseline = median of the period
                    base = sl.median() + 1.0
                    res["base"] = base
                t0 = time.perf_counter()
                hp = daa.hottest_period(pts, base)
                res["t_hot"] = time.perf_counter() - t0
                res.update(sl=sl, mean=mean, sd=sd, hp=hp, sorter=sorter,
                           above=daa.time_above(pts, state["limit"]),
                           top=daa.top_k(temps, 5))
                series = S.series(t1, t2, 800)
                res["series"] = [(r[0], r[1], 0) for r in series]
            self.th.root.after(0, lambda: self.show_result(res))
        except Exception as e:                                   # never crash the window
            self.th.root.after(0, lambda: self.fail(e))

    def fail(self, e):
        self.busy = False
        self.lbl_state.configure(text=f"Analysis failed: {e}", fg=self.th.T["bad"])

    def show_result(self, res):
        self.busy = False
        self.result = res
        T = self.th.T
        if not res["n"]:
            self.lbl_state.configure(text="No readings in this period yet.", fg=T["sub"])
            self.sl = None
            self.chart.set_data([])
            for v, s in self.tiles.values():
                v.configure(text="--")
                s.configure(text=" ")
            self.draw_hist()
            return
        self.lbl_state.configure(text="Done", fg=T["good"])
        sl = self.sl = res["sl"]
        fmt = lambda x: f"{x:.1f} °C"
        sub = lambda x: f"{c2f(x):.1f} °F"
        tl = self.tiles
        tl["n"][0].configure(text=f"{res['n']:,}")
        tl["n"][1].configure(text=fdt(res["t1"])[:11] + " →" if res["t2"] - res["t1"] > 3600 else "selected period")
        lo, hi = sl.minimum(), sl.maximum()
        tl["min"][0].configure(text=fmt(lo[1]))
        tl["min"][1].configure(text=time.strftime("at %d %b %H:%M", time.localtime(lo[0])))
        tl["max"][0].configure(text=fmt(hi[1]))
        tl["max"][1].configure(text=time.strftime("at %d %b %H:%M", time.localtime(hi[0])))
        tl["med"][0].configure(text=fmt(sl.median()))
        tl["med"][1].configure(text=sub(sl.median()))
        tl["mean"][0].configure(text=fmt(res["mean"]))
        tl["mean"][1].configure(text=sub(res["mean"]))
        tl["sd"][0].configure(text=f"{res['sd']:.2f} °C")
        tl["sd"][1].configure(text="spread")
        tl["p95"][0].configure(text=fmt(sl.percentile(95)))
        tl["p95"][1].configure(text="95% were below this")
        tl["above"][0].configure(text=fmt_dur(res["above"]))
        tl["above"][1].configure(text=f"limit {state['limit']:g} °C")
        hp = res["hp"]
        band = None
        if hp:
            band = (hp["start"], hp["end"], "hottest period")
            f = lambda ts: time.strftime("%d %b %H:%M:%S", time.localtime(ts))
            self.hot["when"].configure(text=f"{f(hp['start'])}\n→ {f(hp['end'])}")
            self.hot["dur"].configure(text=fmt_dur(hp["seconds"]))
            self.hot["avg"].configure(text=fmt(hp["avg"]))
            self.hot["peak"].configure(text=fmt(hp["peak"]))
            self.hot["heat"].configure(text=f"{hp['heat'] / 60:.0f} °C·min  (above {res['base']:.1f} °C)")
        else:
            for k in self.hot:
                self.hot[k].configure(text="never above baseline" if k == "when" else "--")
        self.chart.set_data(res["series"], state["limit"], span=(res["t1"], max(res["t2"], res["series"][-1][0])), band=band)
        self.draw_hist()
        name = "Merge sort" if res["sorter"] == "merge" else "Quick sort"
        self.lbl_algo.configure(
            text=f"{name} of {res['n']:,} readings: {res['t_sort'] * 1000:.0f} ms   ·   maximum-subarray (divide and conquer) "
                 f"for the hottest period: {res['t_hot'] * 1000:.0f} ms   ·   range search: binary search, O(log n)   ·   "
                 f"top readings: min-heap.{res['note']}")
        self.range_search()

    def draw_hist(self):
        if self.sl is None:
            self.hist.delete("all")
            return
        from ui_kit import draw_histogram
        draw_histogram(self.hist, self.th, self.sl.histogram(12))

    def range_search(self):
        if self.sl is None:
            return
        try:
            lo, hi = sorted((float(self.var_lo.get()), float(self.var_hi.get())))
        except ValueError:
            self.lbl_range.configure(text="Type two numbers.")
            return
        t0 = time.perf_counter()
        n = self.sl.count_between(lo, hi)
        rows = self.sl.between(lo, hi, limit=6)
        dt = time.perf_counter() - t0
        self.lbl_range.configure(text=f"{n:,} readings ({n / 60:.1f} min) between {lo:g} and {hi:g} °C   [{dt * 1e6:.0f} µs]")
        self.tv.delete(*self.tv.get_children())
        for ts, t, a in rows:
            self.tv.insert("", "end", values=(fdt(ts), f"{t:.1f} °C"))


# ============================================================================ History
class HistoryPage(Page):
    def build(self):
        th, f = self.th, self.f
        tl = frame(th, f)
        tl.pack(fill="x")
        self.tiles = {}
        for i, (k, t) in enumerate((("n", "Readings saved"), ("first", "Since"), ("days", "Days with data"),
                                    ("sess", "Times the app was used"), ("size", "Database size"))):
            tl.grid_columnconfigure(i, weight=1, uniform="h")
            self.tiles[k] = stat_tile(th, tl, t, i)
        mid = frame(th, f)
        mid.pack(fill="both", expand=True, pady=(14, 0))
        mid.grid_columnconfigure(0, weight=1, uniform="x")
        mid.grid_columnconfigure(1, weight=1, uniform="x")
        mid.grid_rowconfigure(0, weight=1)
        dc = Card(th, mid, "Daily summary", "newest first")
        dc.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.tv_days = table(th, dc.body, ["Date", "Readings", "Lowest", "Average", "Highest"], [110, 80, 70, 70, 70], height=10,
                             anchors=["w", "e", "e", "e", "e"])
        self.tv_days.box.pack(fill="both", expand=True)
        ac = Card(th, mid, "All alarms", "kept forever")
        ac.grid(row=0, column=1, sticky="nsew")
        self.tv_al = table(th, ac.body, ["Started", "Ended", "Duration", "Peak", "Limit"], [150, 140, 80, 70, 60], height=10)
        self.tv_al.box.pack(fill="both", expand=True)
        bc = Card(th, f, pad=12)
        bc.pack(fill="x", pady=(14, 0))
        row = frame(th, bc.body, bg="card")
        row.pack(fill="x")
        FlatButton(th, row, "Export all readings (CSV)", lambda: self.export(0.0), kind="primary").pack(side="left")
        FlatButton(th, row, "Export today (CSV)", lambda: self.export(state["day_start"])).pack(side="left", padx=8)
        FlatButton(th, row, "Open report in browser", self.report).pack(side="left")
        FlatButton(th, row, "Open data folder", self.open_folder).pack(side="left", padx=8)
        FlatButton(th, row, "Delete all data", self.clear, kind="danger").pack(side="right")

    def on_show(self):
        self.refresh()

    def on_second(self):
        if int(time.time()) % 20 == 0:
            self.refresh()

    def refresh(self):
        S = core.STORE
        a, b = S.span()
        days = S.daily_summary(90)
        self.tiles["n"][0].configure(text=f"{S.count():,}")
        self.tiles["n"][1].configure(text="every second, automatically")
        self.tiles["first"][0].configure(text=time.strftime("%d %b %Y", time.localtime(a)) if a else "--")
        self.tiles["first"][1].configure(text=time.strftime("%H:%M", time.localtime(a)) if a else " ")
        self.tiles["days"][0].configure(text=str(len(days)))
        self.tiles["sess"][0].configure(text=str(S.session_count()))
        self.tiles["size"][0].configure(text=f"{S.size_bytes() / 1e6:.1f} MB")
        self.tiles["size"][1].configure(text="~3 MB per day")
        self.tv_days.delete(*self.tv_days.get_children())
        for d, n, lo, av, hi in days:
            self.tv_days.insert("", "end", values=(d, f"{n:,}", f"{lo:.1f}", f"{av:.1f}", f"{hi:.1f}"))
        self.tv_al.delete(*self.tv_al.get_children())
        for al in S.alarms(limit=300):
            end = al["end"]
            self.tv_al.insert("", "end", values=(fdt(al["start"]), fdt(end) if end else "running",
                                                 fmt_dur((end or time.time()) - al["start"]),
                                                 f"{al['peak']:.1f} °C", f"{al['limit'] or 0:g} °C"))

    def export(self, t1):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="thermobot_readings.csv",
                                            filetypes=[("CSV file", "*.csv")], title="Save readings")
        if path:
            n = core.STORE.export_csv(path, t1)
            messagebox.showinfo("ThermoBot", f"Saved {n:,} readings to\n{path}")

    def report(self):
        path = os.path.join(core.APP_DIR, "thermobot_report.html")
        try:
            make_report(path)
            import webbrowser
            webbrowser.open("file:///" + path.replace("\\", "/"))
        except Exception as e:
            messagebox.showerror("ThermoBot", f"Could not create the report:\n{e}")

    def open_folder(self):
        folder = core.APP_DIR
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)                      # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception as e:
            messagebox.showinfo("ThermoBot", f"The data is saved in:\n{folder}\n\n({e})")

    def clear(self):
        if not messagebox.askyesno("Delete all data", "This permanently deletes ALL saved readings and alarms.\n\nContinue?",
                                   icon="warning"):
            return
        if not messagebox.askyesno("Are you sure?", "Really delete everything? This cannot be undone.", icon="warning"):
            return
        core.STORE.clear_all()
        core.history.clear()
        core.alarms.clear()
        core.load_today()
        self.refresh()


def make_report(path):
    """Writes a self-contained HTML report (open it in the browser, print it to PDF)."""
    S = core.STORE
    now = time.time()
    t1 = state["day_start"]
    n, lo, hi, av = S.stats(t1)
    pts = [(r[0], r[1]) for r in S.readings(t1, now)]
    base = state["baseline"] if state["baseline"] is not None else (daa.merge_sort([p[1] for p in pts])[len(pts) // 2] + 1.0 if pts else 25.0)
    hp = daa.hottest_period(pts, base) if pts else None
    series = S.series(now - 86400, now, 600)
    W, H = 900, 260
    svg = ""
    if len(series) > 1:
        a, b = series[0][0], series[-1][0]
        vals = [r[1] for r in series] + [state["limit"]]
        v0, v1 = min(vals) - 1, max(vals) + 1
        X = lambda t: 40 + (t - a) / max(1, b - a) * (W - 50)
        Y = lambda v: 10 + (v1 - v) / (v1 - v0) * (H - 40)
        poly = " ".join(f"{X(r[0]):.1f},{Y(r[1]):.1f}" for r in series)
        ly = Y(state["limit"])
        svg = (f'<svg viewBox="0 0 {W} {H}" width="100%"><rect width="{W}" height="{H}" fill="#fff"/>'
               f'<line x1="40" y1="{ly:.1f}" x2="{W - 10}" y2="{ly:.1f}" stroke="#dc2626" stroke-dasharray="6 4"/>'
               f'<text x="{W - 12}" y="{ly - 4:.1f}" text-anchor="end" font-size="11" fill="#dc2626">limit {state["limit"]:g} °C</text>'
               f'<polyline points="{poly}" fill="none" stroke="#2563eb" stroke-width="2"/>'
               f'<text x="40" y="{H - 8}" font-size="11" fill="#666">{time.strftime("%d %b %H:%M", time.localtime(a))}</text>'
               f'<text x="{W - 10}" y="{H - 8}" text-anchor="end" font-size="11" fill="#666">{time.strftime("%d %b %H:%M", time.localtime(b))}</text>'
               f'<text x="4" y="{Y(v1 - 1) + 4:.1f}" font-size="11" fill="#666">{v1 - 1:.0f}</text>'
               f'<text x="4" y="{Y(v0 + 1) + 4:.1f}" font-size="11" fill="#666">{v0 + 1:.0f}</text></svg>')
    rows = "".join(f"<tr><td>{fdt(a['start'])}</td><td>{fmt_dur((a['end'] or now) - a['start'])}</td><td>{a['peak']:.1f} °C</td></tr>"
                   for a in S.alarms(since=t1))
    hot = (f"{time.strftime('%H:%M', time.localtime(hp['start']))} to {time.strftime('%H:%M', time.localtime(hp['end']))}, "
           f"average {hp['avg']:.1f} °C, peak {hp['peak']:.1f} °C") if hp else "the temperature never went above the baseline"
    html = f"""<!doctype html><meta charset="utf-8"><title>ThermoBot report</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;max-width:940px;margin:30px auto;color:#0f1b33}}h1{{margin-bottom:0}}
.k{{display:flex;gap:12px;margin:18px 0}}.k div{{flex:1;background:#f3f6fc;border-radius:10px;padding:12px}}
.k b{{display:block;font-size:22px}}table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #dbe3f0;padding:6px;text-align:left}}</style>
<h1>ThermoBot daily report</h1><p>{time.strftime('%A, %d %B %Y  %H:%M')}</p>
<div class="k"><div><b>{n:,}</b>readings today</div><div><b>{(lo or 0):.1f} °C</b>lowest</div>
<div><b>{(av or 0):.1f} °C</b>average</div><div><b>{(hi or 0):.1f} °C</b>highest</div><div><b>{state['alarm_count']}</b>alarms</div></div>
<h3>Last 24 hours</h3>{svg or '<p>Not enough data yet.</p>'}
<h3>Hottest period today</h3><p>{hot}</p>
<h3>Alarms today</h3>{'<table><tr><th>Started</th><th>Duration</th><th>Peak</th></tr>' + rows + '</table>' if rows else '<p>No alarms today.</p>'}
<p style="color:#888;font-size:12px">Alarm limit {state['limit']:g} °C. Hottest period: divide-and-conquer maximum subarray on readings above {base:.1f} °C.</p>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


# ============================================================================ Settings
class SettingsPage(Page):
    def build(self):
        th = self.th
        sf = ScrollFrame(th, self.f)
        sf.pack(fill="both", expand=True)
        body = sf.inner
        body.grid_columnconfigure(0, weight=1, uniform="s")
        body.grid_columnconfigure(1, weight=1, uniform="s")
        left = frame(th, body)
        left.grid(row=0, column=0, sticky="new", padx=(0, 14))
        right = frame(th, body)
        right.grid(row=0, column=1, sticky="new")
        S = core.STORE
        self.vars = {}

        def field(parent, text, key, init, secret=False, hint="", width=30):
            label(th, parent, text, fg="sub", size=8, bold=True, anchor="w").pack(fill="x", pady=(8, 0))
            var = tk.StringVar(value=str(init))
            self.vars[key] = var
            entry(th, parent, var, width=width, show="*" if secret else None).pack(fill="x", ipady=5)
            if hint:
                label(th, parent, hint, fg="mute", size=8, anchor="w", wraplength=420, justify="left").pack(fill="x")
            return var

        def switch(parent, text, init, cmd):
            row = frame(th, parent, bg="card")
            row.pack(fill="x", pady=5)
            label(th, row, text, size=10).pack(side="left")
            t = Toggle(th, row, init, cmd)
            t.pack(side="right")
            return t

        # ---- monitoring
        mc = Card(th, left, "Monitoring")
        mc.pack(fill="x")
        field(mc.body, "WARNING ZONE (°C below the alarm limit)", "margin", f"{state['warn_margin']:g}",
              hint="The gauge turns amber when the temperature is this close to the limit.")
        rooms = list(core.MAP["rooms"])
        label(th, mc.body, "ROOM WHERE THE SENSOR IS (escape-route map)", fg="sub", size=8, bold=True, anchor="w").pack(fill="x", pady=(10, 0))
        self.var_room = tk.StringVar(value=state["sensor_room"])
        cb = ttk.Combobox(mc.body, textvariable=self.var_room, values=[r for r in rooms if r not in core.MAP["exits"]], state="readonly")
        cb.pack(fill="x", ipady=3)
        field(mc.body, "BASELINE FOR THE HOTTEST PERIOD (°C, or auto)", "base", "auto" if state["baseline"] is None else f"{state['baseline']:g}",
              hint="auto = the typical (median) temperature of the period + 1 °C, so the hottest period is the stretch hotter than usual.")
        FlatButton(th, mc.body, "Save", self.save_monitoring, kind="primary").pack(anchor="w", pady=(12, 0))
        # ---- voice
        vc = Card(th, left, "Voice")
        vc.pack(fill="x", pady=(14, 0))
        self.t_voice = switch(vc.body, "Speak answers and spoken alerts", state["voice_on"], lambda v: self.app.set_flag("voice_on", v))
        self.t_auto = switch(vc.body, "Always listening for \"Hey ThermoBot\"", state["auto"], lambda v: self.app.set_flag("auto", v))
        label(th, vc.body, "Speech recognition needs the internet. Answers are spoken with the Windows voice.",
              fg="mute", size=8, anchor="w", wraplength=420, justify="left").pack(fill="x", pady=(4, 0))
        # ---- data
        dc = Card(th, left, "Data")
        dc.pack(fill="x", pady=(14, 0))
        label(th, dc.body, "Everything is saved automatically to:", fg="sub", size=9, anchor="w").pack(fill="x")
        label(th, dc.body, core.STORE.path, size=9, bold=True, anchor="w", wraplength=420, justify="left").pack(fill="x", pady=(2, 6))
        field(dc.body, "KEEP READINGS FOR (days, 0 = forever)", "keep", state["keep_days"])
        FlatButton(th, dc.body, "Save", self.save_data, kind="primary").pack(anchor="w", pady=(12, 0))
        # ---- appearance
        ac = Card(th, left, "Appearance")
        ac.pack(fill="x", pady=(14, 0))
        Segmented(th, ac.body, [("Dark", "dark"), ("Light", "light")], self.th.name, self.app.set_theme).pack(anchor="w")
        # ---- notifications
        nc = Card(th, right, "Email alerts", "free, through Gmail")
        nc.pack(fill="x")
        cfg = core.cfg
        self.t_email = switch(nc.body, "Send alerts by email", cfg["email_on"], lambda v: None)
        field(nc.body, "YOUR GMAIL ADDRESS", "email_from", cfg["email_from"])
        field(nc.body, "GMAIL APP PASSWORD", "email_pass", cfg["email_pass"], secret=True,
              hint="Not your normal password: Google Account > Security > 2-Step Verification > App passwords.")
        field(nc.body, "SEND ALERTS TO (separate several emails with commas)", "email_to", cfg["email_to"])
        wc = Card(th, right, "WhatsApp alerts", "free, through CallMeBot")
        wc.pack(fill="x", pady=(14, 0))
        self.t_wa = switch(wc.body, "Send alerts by WhatsApp", cfg["wa_on"], lambda v: None)
        field(wc.body, "WHATSAPP NUMBER (with country code)", "wa_phone", cfg["wa_phone"], hint="Example: +923001234567")
        field(wc.body, "CALLMEBOT KEY", "wa_key", cfg["wa_key"],
              hint="Save +34 644 51 95 23 as a contact, send it the message  I allow callmebot to send me messages  "
                   "and it replies with your key.")
        field(wc.body, "REPEAT THE MESSAGE EVERY (minutes) WHILE THE ALARM LASTS (0 = once)", "repeat_min", cfg["repeat_min"])
        row = frame(th, wc.body, bg="card")
        row.pack(fill="x", pady=(14, 0))
        FlatButton(th, row, "Save", self.save_notify, kind="primary").pack(side="left")
        FlatButton(th, row, "Test email", self.test_email).pack(side="left", padx=8)
        FlatButton(th, row, "Test WhatsApp", self.test_wa).pack(side="left")
        self.lbl_saved = label(th, row, "", fg="good", size=9, bold=True)
        self.lbl_saved.pack(side="right")
        ab = Card(th, right, "About")
        ab.pack(fill="x", pady=(14, 0))
        label(th, ab.body, "ThermoBot 3.0 - AI voice-assisted temperature monitoring", size=10, bold=True, anchor="w").pack(fill="x")
        label(th, ab.body, "Arduino Uno + NTC thermistor, Python laptop application, English/Urdu voice assistant, "
                           "permanent data log and DAA algorithms (merge sort, quick sort, binary search, divide and conquer, "
                           "edit distance, Dijkstra, greedy scheduling).", fg="sub", size=9, anchor="w", wraplength=440,
              justify="left").pack(fill="x", pady=(4, 0))

    def on_theme(self):
        pass

    def flash(self, text="Saved ✓"):
        self.lbl_saved.configure(text=text)
        self.th.root.after(2500, lambda: self.lbl_saved.configure(text=""))

    def save_monitoring(self):
        S = core.STORE
        try:
            m = max(0.0, float(self.vars["margin"].get()))
            bt = self.vars["base"].get().strip().lower()
            b = None if bt in ("", "auto") else float(bt)
        except ValueError:
            messagebox.showerror("ThermoBot", "Please type numbers in the fields.")
            return
        state["warn_margin"], state["baseline"], state["sensor_room"] = m, b, self.var_room.get()
        S.set_pref("warn_margin", m)
        S.set_pref("baseline", "auto" if b is None else b)
        S.set_pref("sensor_room", state["sensor_room"])
        ui_q.put(("log", "Monitoring settings saved."))

    def save_data(self):
        try:
            d = max(0, int(float(self.vars["keep"].get())))
        except ValueError:
            messagebox.showerror("ThermoBot", "Please type a number of days.")
            return
        state["keep_days"] = d
        core.STORE.set_pref("keep_days", d)
        ui_q.put(("log", f"Readings are kept for {d} days." if d else "Readings are kept forever."))

    def collect(self):
        cfg = core.cfg
        cfg["email_on"], cfg["wa_on"] = bool(self.t_email.value), bool(self.t_wa.value)
        for k in ("email_from", "email_pass", "email_to", "wa_phone", "wa_key"):
            cfg[k] = self.vars[k].get().strip()
        try:
            cfg["repeat_min"] = max(0.0, float(self.vars["repeat_min"].get()))
        except ValueError:
            cfg["repeat_min"] = 0
        core.save_cfg()

    def save_notify(self):
        self.collect()
        ui_q.put(("log", "Notification settings saved."))
        self.flash()

    def test_email(self):
        self.collect()
        threading.Thread(target=core._run, args=("Test email", core.send_email, "ThermoBot test",
                                                 "This is a test message from ThermoBot. Email alerts are working."), daemon=True).start()
        ui_q.put(("log", "Sending a test email ..."))

    def test_wa(self):
        self.collect()
        threading.Thread(target=core._run, args=("Test WhatsApp", core.send_whatsapp,
                                                 "ThermoBot test: WhatsApp alerts are working."), daemon=True).start()
        ui_q.put(("log", "Sending a test WhatsApp message ..."))
