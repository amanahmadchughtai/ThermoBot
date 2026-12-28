"""Runs the trained ThermoBot LSTM with numpy only (no torch needed on the laptop)."""
import os
import numpy as np
HOR = (15, 30, 60)
_W = None
def _load():
    global _W
    if _W is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lstm_weights.npz")
        _W = np.load(p) if os.path.exists(p) else False
    return _W
def _sig(z): return 1 / (1 + np.exp(-z))
def available(): return bool(_load())
def forecast(temps):
    """temps: last 60 readings (1 per second). Returns {seconds_ahead: predicted temperature} or None."""
    w = _load()
    if not w or len(temps) < 60: return None
    x = np.array(temps[-60:], dtype=np.float32); last = x[-1]; x = x - last
    H = w["whh"].shape[1]; h = np.zeros(H, np.float32); c = np.zeros(H, np.float32)
    for v in x:
        g = w["wih"][:, 0] * v + w["whh"] @ h + w["b"]
        i, f, gg, o = _sig(g[:H]), _sig(g[H:2*H]), np.tanh(g[2*H:3*H]), _sig(g[3*H:])
        c = f * c + i * gg; h = o * np.tanh(c)
    d = w["fw"] @ h + w["fb"]
    return {s: float(last + d[k]) for k, s in enumerate(HOR)}
def seconds_to_limit(temps, limit):
    """Interpolates the forecast to estimate when the limit is crossed. None = not within 60 s."""
    f = forecast(temps)
    if not f or temps[-1] >= limit: return None
    pts = [(0, temps[-1])] + sorted(f.items())
    for (s0, t0), (s1, t1) in zip(pts, pts[1:]):
        if t1 >= limit > t0: return s0 + (limit - t0) / (t1 - t0) * (s1 - s0)
    return None
