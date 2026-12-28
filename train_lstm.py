"""
ThermoBot LSTM: looks at the last 60 seconds of temperature and predicts the temperature
15, 30 and 60 seconds ahead.  Trains on your real readings (thermobot.db) if there are enough,
otherwise on simulated heating/cooling data.   Run:  py -3.12 train_lstm.py
Output: lstm_weights.npz  (ThermoBot runs it with numpy only, torch is needed just for training)
"""
import os, sqlite3, sys, random
import numpy as np, torch, torch.nn as nn
WIN, HOR = 60, (15, 30, 60)
DB = os.path.join(os.path.expanduser("~"), ".thermobot_lite", "thermobot.db")
random.seed(1); np.random.seed(1); torch.manual_seed(1)

def simulate(n=40000):
    t, out, mode, left = 30.0, [], 1, 0
    for _ in range(n):
        if left <= 0: mode = random.choice([1, 1, 0, -1]); left = random.randint(40, 200); rate = random.uniform(0.02, 0.3)
        t += mode * rate + random.uniform(-0.12, 0.12); left -= 1
        t = min(52, max(22, t)); out.append(t)
    return np.array(out, dtype=np.float32)

def load_real():
    if not os.path.exists(DB): return None
    rows = sqlite3.connect(DB).execute("SELECT temp FROM readings ORDER BY ts").fetchall()
    return np.array([r[0] for r in rows], dtype=np.float32) if len(rows) > 5000 else None

def windows(x):
    X, Y = [], []
    for i in range(0, len(x) - WIN - max(HOR), 2):
        w = x[i:i+WIN]; last = w[-1]
        X.append(w - last)                          # shape of the last minute (change from now)
        Y.append([x[i+WIN-1+h] - last for h in HOR]) # how much it changes later
    return np.array(X)[..., None], np.array(Y)

class Net(nn.Module):
    def __init__(s, H=24):
        super().__init__(); s.lstm = nn.LSTM(1, H, batch_first=True); s.fc = nn.Linear(H, len(HOR))
    def forward(s, x):
        o, _ = s.lstm(x); return s.fc(o[:, -1])

if __name__ == "__main__":
    real = load_real(); src = "real readings" if real is not None else "simulated data"
    x = real if real is not None else simulate()
    X, Y = windows(x); n = int(len(X) * 0.85)
    Xt, Yt, Xv, Yv = map(torch.tensor, (X[:n], Y[:n], X[n:], Y[n:]))
    net = Net(); opt = torch.optim.Adam(net.parameters(), 3e-3); lossf = nn.MSELoss()
    for ep in range(40):
        perm = torch.randperm(len(Xt))
        for i in range(0, len(Xt), 256):
            b = perm[i:i+256]; opt.zero_grad(); l = lossf(net(Xt[b]), Yt[b]); l.backward(); opt.step()
        if ep % 10 == 9:
            with torch.no_grad(): print(f"epoch {ep+1}  val MSE {lossf(net(Xv), Yv).item():.4f}")
    with torch.no_grad(): pred = net(Xv).numpy()
    # baseline: straight-line (least squares) used by the old ThermoBot
    tt = np.arange(WIN, dtype=np.float32); tt -= tt.mean()
    slope = (Xv[:, :, 0] * tt).sum(1) / (tt ** 2).sum()
    base = np.stack([slope * h for h in HOR], 1)
    for k, h in enumerate(HOR):
        print(f"{h:>3}s ahead   LSTM error {np.abs(pred[:,k]-Yv[:,k].numpy()).mean():.3f} C   linear regression error {np.abs(base[:,k]-Yv[:,k].numpy()).mean():.3f} C")
    sd = {k: v.detach().numpy() for k, v in net.state_dict().items()}
    np.savez("lstm_weights.npz", wih=sd["lstm.weight_ih_l0"], whh=sd["lstm.weight_hh_l0"],
             b=sd["lstm.bias_ih_l0"] + sd["lstm.bias_hh_l0"], fw=sd["fc.weight"], fb=sd["fc.bias"])
    print("saved lstm_weights.npz   trained on:", src)
