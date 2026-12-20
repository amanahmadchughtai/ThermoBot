"""
ThermoBot - DAA algorithm library
=================================
Every algorithm below is written from scratch: no sorted(), list.sort(), heapq or bisect is used
for the algorithms themselves, so that their running time can be measured fairly.
(n = number of readings, m and p = lengths of two phrases, V = rooms, E = corridors)

  Algorithm                    Role in ThermoBot            Time                     Space
  ---------------------------  ---------------------------  -----------------------  ------------
  Merge sort                   order the log by temperature O(n log n) always        O(n)
  Quick sort (3-way)           order the log by temperature O(n log n) avg, O(n^2)   O(log n)
  Insertion / selection sort   baselines                    O(n^2)                   O(1)
  Binary search                range query in sorted log    O(log n + answer)        O(1)
  Linear search                baseline                     O(n)                     O(1)
  Max-subarray (divide&conq.)  hottest continuous period    O(n log n)               O(log n)
  Kadane / brute force         baselines                    O(n) / O(n^2)            O(1)
  Edit distance (DP)           tolerant voice commands      O(m*p)                   O(min(m,p))
  Dijkstra + binary min-heap   shortest escape route        O((V+E) log V)           O(V+E)
  Dijkstra with array          baseline                     O(V^2)                   O(V)
  Activity selection (greedy)  overlapping spoken alerts    O(n log n)               O(n)
  Monotonic deque window       highest/lowest in last N min O(1) amortised/reading   O(window)
"""
import random
import time
from collections import deque

INF = float("inf")


# ====================================================================== 1. sorting
def _ks(a, key):
    return list(a) if key is None else [key(x) for x in a]


def insertion_sort(a, key=None):
    """O(n^2) baseline. Returns a new sorted list."""
    out = list(a)
    ks = _ks(out, key)
    for i in range(1, len(out)):
        x, k = out[i], ks[i]
        j = i - 1
        while j >= 0 and ks[j] > k:
            out[j + 1], ks[j + 1] = out[j], ks[j]
            j -= 1
        out[j + 1], ks[j + 1] = x, k
    return out


def selection_sort(a, key=None):
    """O(n^2) baseline (always). Returns a new sorted list."""
    out = list(a)
    ks = _ks(out, key)
    n = len(out)
    for i in range(n - 1):
        m = i
        for j in range(i + 1, n):
            if ks[j] < ks[m]:
                m = j
        if m != i:
            out[i], out[m] = out[m], out[i]
            ks[i], ks[m] = ks[m], ks[i]
    return out


def merge_sort(a, key=None):
    """Divide and conquer, stable, O(n log n) in every case, O(n) extra space."""
    n = len(a)
    if n < 2:
        return list(a)
    ks = _ks(a, key)

    def rec(idx):
        if len(idx) <= 1:
            return idx
        mid = len(idx) // 2
        left, right = rec(idx[:mid]), rec(idx[mid:])
        out, i, j, nl, nr = [], 0, 0, len(left), len(right)
        while i < nl and j < nr:
            if ks[left[i]] <= ks[right[j]]:
                out.append(left[i])
                i += 1
            else:
                out.append(right[j])
                j += 1
        if i < nl:
            out.extend(left[i:])
        if j < nr:
            out.extend(right[j:])
        return out

    return [a[i] for i in rec(list(range(n)))]


def quick_sort(a, key=None, pivot="random"):
    """In-place 3-way quick sort on an index list (handles many equal temperatures well).
    pivot: 'random' (O(n log n) expected), 'median3', or 'first' (worst case O(n^2) on sorted data).
    An explicit stack is used and the smaller part is processed first, so the stack stays O(log n)."""
    n = len(a)
    if n < 2:
        return list(a)
    ks = _ks(a, key)
    idx = list(range(n))
    rnd = random.Random(7)
    stack = [(0, n - 1)]
    while stack:
        lo, hi = stack.pop()
        while lo < hi:
            if pivot == "first":
                p = lo
            elif pivot == "median3":
                mid = (lo + hi) // 2
                trio = [(ks[idx[lo]], lo), (ks[idx[mid]], mid), (ks[idx[hi]], hi)]
                if trio[0][0] > trio[1][0]:
                    trio[0], trio[1] = trio[1], trio[0]
                if trio[1][0] > trio[2][0]:
                    trio[1], trio[2] = trio[2], trio[1]
                if trio[0][0] > trio[1][0]:
                    trio[0], trio[1] = trio[1], trio[0]
                p = trio[1][1]
            else:
                p = rnd.randint(lo, hi)
            pv = ks[idx[p]]
            lt, i, gt = lo, lo, hi
            while i <= gt:
                v = ks[idx[i]]
                if v < pv:
                    idx[lt], idx[i] = idx[i], idx[lt]
                    lt += 1
                    i += 1
                elif v > pv:
                    idx[i], idx[gt] = idx[gt], idx[i]
                    gt -= 1
                else:
                    i += 1
            if lt - lo < hi - gt:
                stack.append((gt + 1, hi))
                hi = lt - 1
            else:
                stack.append((lo, lt - 1))
                lo = gt + 1
    return [a[i] for i in idx]


def is_sorted(a, key=None):
    ks = _ks(a, key)
    return all(ks[i] <= ks[i + 1] for i in range(len(ks) - 1))


class Counted:
    """Wrapper that counts comparisons (used to compare algorithms by operations, not by time)."""
    count = 0

    def __init__(self, v):
        self.v = v

    def __lt__(self, o):
        Counted.count += 1
        return self.v < o.v

    def __gt__(self, o):
        Counted.count += 1
        return self.v > o.v

    def __le__(self, o):
        Counted.count += 1
        return self.v <= o.v

    def __ge__(self, o):
        Counted.count += 1
        return self.v >= o.v


def count_comparisons(sort_fn, data, **kw):
    Counted.count = 0
    sort_fn([Counted(x) for x in data], **kw)
    return Counted.count


# ====================================================================== 2. searching
def linear_search_range(a, lo, hi):
    """O(n): values in [lo, hi] from an UNSORTED list."""
    return [x for x in a if lo <= x <= hi]


def lower_bound(a, x):
    """First index i with a[i] >= x in a sorted list. O(log n)."""
    lo, hi = 0, len(a)
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def upper_bound(a, x):
    """First index i with a[i] > x in a sorted list. O(log n)."""
    lo, hi = 0, len(a)
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def binary_search(a, x):
    """Index of x in sorted list a, or -1. O(log n)."""
    i = lower_bound(a, x)
    return i if i < len(a) and a[i] == x else -1


def range_count(sorted_vals, lo, hi):
    """How many values are in [lo, hi]. Two binary searches: O(log n)."""
    return upper_bound(sorted_vals, hi) - lower_bound(sorted_vals, lo)


class SortedLog:
    """The temperature log sorted by temperature (merge sort) with binary-search range queries.
    items are (timestamp, temperature, alarm) tuples."""

    def __init__(self, items, sorter=merge_sort):
        self.items = sorter(items, key=lambda r: r[1])
        self.temps = [r[1] for r in self.items]

    def __len__(self):
        return len(self.items)

    def minimum(self):
        return self.items[0] if self.items else None

    def maximum(self):
        return self.items[-1] if self.items else None

    def median(self):
        n = len(self.temps)
        if n == 0:
            return None
        if n % 2:
            return self.temps[n // 2]
        return (self.temps[n // 2 - 1] + self.temps[n // 2]) / 2

    def percentile(self, p):
        if not self.temps:
            return None
        return self.temps[min(len(self.temps) - 1, int(p / 100.0 * len(self.temps)))]

    def count_between(self, lo, hi):
        return range_count(self.temps, lo, hi)

    def between(self, lo, hi, limit=None):
        i, j = lower_bound(self.temps, lo), upper_bound(self.temps, hi)
        if limit is not None:
            j = min(j, i + limit)
        return self.items[i:j]

    def histogram(self, bins=12):
        if not self.temps:
            return []
        lo, hi = self.temps[0], self.temps[-1]
        if hi - lo < 0.1:
            return [(lo, hi, len(self.temps))]
        step = (hi - lo) / bins
        out = []
        for b in range(bins):
            a = lo + b * step
            z = lo + (b + 1) * step if b < bins - 1 else hi + 1e-9
            out.append((a, z, lower_bound(self.temps, z) - lower_bound(self.temps, a)))
        return out


# ====================================================================== 3. divide and conquer: hottest period
def max_subarray_dc(v):
    """Maximum-sum contiguous part of v, divide and conquer, O(n log n).
    Returns (best_sum, left, right) with inclusive indexes; (0, -1, -1) for an empty list."""
    if not v:
        return 0.0, -1, -1

    def rec(lo, hi):
        if lo == hi:
            return v[lo], lo, lo
        mid = (lo + hi) // 2
        a = rec(lo, mid)
        b = rec(mid + 1, hi)
        s, best_l, bl = 0.0, -INF, mid
        for i in range(mid, lo - 1, -1):
            s += v[i]
            if s > best_l:
                best_l, bl = s, i
        s, best_r, br = 0.0, -INF, mid + 1
        for j in range(mid + 1, hi + 1):
            s += v[j]
            if s > best_r:
                best_r, br = s, j
        c = (best_l + best_r, bl, br)
        best = a
        if b[0] > best[0]:
            best = b
        if c[0] > best[0]:
            best = c
        return best

    return rec(0, len(v) - 1)


def max_subarray_kadane(v):
    """O(n) baseline."""
    if not v:
        return 0.0, -1, -1
    best, bl, br = v[0], 0, 0
    cur, cl = v[0], 0
    for i in range(1, len(v)):
        if cur < 0:
            cur, cl = v[i], i
        else:
            cur += v[i]
        if cur > best:
            best, bl, br = cur, cl, i
    return best, bl, br


def max_subarray_brute(v):
    """O(n^2) baseline."""
    if not v:
        return 0.0, -1, -1
    best, bl, br = v[0], 0, 0
    for i in range(len(v)):
        s = 0.0
        for j in range(i, len(v)):
            s += v[j]
            if s > best:
                best, bl, br = s, i, j
    return best, bl, br


def hottest_period(points, baseline=25.0, max_gap=5.0, method=max_subarray_dc):
    """points = [(timestamp, temperature), ...] in time order.
    Each reading becomes (temperature - baseline) * seconds, so the best contiguous stretch is the period
    with the largest total heat above the baseline (in degree-seconds). A pause of more than max_gap
    seconds (laptop switched off) counts as max_gap only.
    Returns dict(start, end, heat, peak, avg, seconds) or None if the log never goes above the baseline."""
    n = len(points)
    if n == 0:
        return None
    vals = []
    for i in range(n):
        dt = (points[i + 1][0] - points[i][0]) if i + 1 < n else 1.0
        dt = max(0.0, min(dt, max_gap))
        vals.append((points[i][1] - baseline) * dt)
    best, l, r = method(vals)
    if best <= 0:
        return None
    seg = points[l:r + 1]
    temps = [p[1] for p in seg]
    return {"start": points[l][0], "end": points[r][0], "heat": best, "left": l, "right": r,
            "peak": max(temps), "avg": sum(temps) / len(temps), "seconds": points[r][0] - points[l][0] + 1}


def time_above(points, thr, max_gap=5.0):
    """Total seconds with temperature >= thr. O(n)."""
    total = 0.0
    for i in range(len(points) - 1):
        if points[i][1] >= thr:
            total += min(points[i + 1][0] - points[i][0], max_gap)
    return total


# ====================================================================== 4. dynamic programming: edit distance
def edit_distance(a, b):
    """Levenshtein distance with two rows: O(m*p) time, O(min(m,p)) space."""
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        ca = a[i - 1]
        for j in range(1, len(b) + 1):
            cost = 0 if ca == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[-1]


def edit_distance_table(a, b):
    """Full DP table (for showing how the algorithm works). Size (len(a)+1) x (len(b)+1)."""
    t = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        t[i][0] = i
    for j in range(len(b) + 1):
        t[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            t[i][j] = min(t[i - 1][j] + 1, t[i][j - 1] + 1, t[i - 1][j - 1] + cost)
    return t


def closest_word(word, vocab, max_dist=2):
    """Nearest word of vocab within max_dist, or None."""
    best, bd = None, max_dist + 1
    for w in vocab:
        if abs(len(w) - len(word)) >= bd:
            continue
        d = edit_distance(word, w)
        if d < bd:
            best, bd = w, d
    return (best, bd) if best is not None else (None, None)


def phrase_distance(sentence, phrase):
    """Smallest edit distance between phrase and any run of words of the sentence (window of the same
    number of words, +-1). Lets a short command be found inside a longer spoken sentence."""
    sw, pw = sentence.split(), phrase.split()
    if not sw or not pw:
        return len(phrase)
    best = INF
    for size in range(max(1, min(len(pw) - 1, len(sw))), min(len(sw), len(pw) + 1) + 1):
        for s in range(0, len(sw) - size + 1):
            d = edit_distance(" ".join(sw[s:s + size]), phrase)
            if d < best:
                best = d
    return int(best)


def match_command(sentence, commands, max_ratio=0.34):
    """commands = {name: [phrase, ...]}. Returns (name, phrase, distance) of the closest command if
    distance <= max_ratio * len(phrase), otherwise None."""
    sentence = " ".join(sentence.lower().split())
    best = None
    for name, phrases in commands.items():
        for ph in phrases:
            d = phrase_distance(sentence, ph)
            ratio = d / max(1, len(ph))
            if ratio <= max_ratio and (best is None or ratio < best[3] or (ratio == best[3] and len(ph) > len(best[1]))):
                best = (name, ph, d, ratio)
    return None if best is None else best[:3]


def exact_match(sentence, commands):
    """Baseline: exact keyword matching (what ThermoBot did before edit distance)."""
    s = " " + " ".join(sentence.lower().split()) + " "
    for name, phrases in commands.items():
        for ph in phrases:
            if " " + ph + " " in s:
                return name
    return None


# ====================================================================== 5. graph: Dijkstra with a binary min-heap
class MinHeap:
    """Binary min-heap of (priority, item), written from scratch. push/pop in O(log n)."""

    def __init__(self):
        self.a = []

    def __len__(self):
        return len(self.a)

    def push(self, pr, item):
        a = self.a
        a.append((pr, item))
        i = len(a) - 1
        while i > 0:
            p = (i - 1) // 2
            if a[p][0] <= a[i][0]:
                break
            a[p], a[i] = a[i], a[p]
            i = p

    def pop(self):
        a = self.a
        top = a[0]
        last = a.pop()
        if a:
            a[0] = last
            i, n = 0, len(a)
            while True:
                l, r, m = 2 * i + 1, 2 * i + 2, i
                if l < n and a[l][0] < a[m][0]:
                    m = l
                if r < n and a[r][0] < a[m][0]:
                    m = r
                if m == i:
                    break
                a[i], a[m] = a[m], a[i]
                i = m
        return top


def dijkstra(graph, src, blocked=()):
    """graph = {node: [(neighbour, weight), ...]}. Shortest distances from src, O((V+E) log V).
    Nodes in 'blocked' (rooms on fire / too hot) are not entered. Returns (dist, prev)."""
    dist = {v: INF for v in graph}
    prev = {}
    dist[src] = 0.0
    h = MinHeap()
    h.push(0.0, src)
    while len(h):
        d, u = h.pop()
        if d > dist[u]:
            continue
        for v, w in graph[u]:
            if v in blocked:
                continue
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                h.push(nd, v)
    return dist, prev


def dijkstra_array(graph, src, blocked=()):
    """Baseline: plain array scan for the minimum, O(V^2)."""
    dist = {v: INF for v in graph}
    prev = {}
    dist[src] = 0.0
    done = set()
    for _ in range(len(graph)):
        u, best = None, INF
        for v in graph:
            if v not in done and dist[v] < best:
                u, best = v, dist[v]
        if u is None:
            break
        done.add(u)
        for v, w in graph[u]:
            if v in blocked:
                continue
            if dist[u] + w < dist[v]:
                dist[v] = dist[u] + w
                prev[v] = u
    return dist, prev


def path_to(prev, src, dst):
    path = [dst]
    while path[-1] != src:
        if path[-1] not in prev:
            return []
        path.append(prev[path[-1]])
    path.reverse()
    return path


def nearest_exit(graph, src, exits, blocked=()):
    """(exit, distance, path) of the closest reachable exit, or None."""
    dist, prev = dijkstra(graph, src, blocked)
    best, bd = None, INF
    for e in exits:
        if e in dist and dist[e] < bd:
            best, bd = e, dist[e]
    if best is None:
        return None
    return best, bd, path_to(prev, src, best)


def random_graph(v, extra=2, seed=3):
    """Connected random weighted graph with v nodes (for benchmarks)."""
    rnd = random.Random(seed)
    g = {i: [] for i in range(v)}
    for i in range(1, v):
        j = rnd.randint(0, i - 1)
        w = rnd.randint(1, 20)
        g[i].append((j, w))
        g[j].append((i, w))
    for _ in range(extra * v):
        a, b = rnd.randrange(v), rnd.randrange(v)
        if a != b:
            w = rnd.randint(1, 20)
            g[a].append((b, w))
            g[b].append((a, w))
    return g


# ====================================================================== 6. greedy: activity selection
def activity_selection(acts):
    """acts = [(name, start, finish), ...]. Earliest-finish-first greedy rule: the largest set of
    non-overlapping activities. O(n log n) (the sort dominates).  Returns (chosen, skipped)."""
    order = merge_sort(acts, key=lambda a: (a[2], a[1]))
    chosen, skipped, last_end = [], [], -INF
    for a in order:
        if a[1] >= last_end:
            chosen.append(a)
            last_end = a[2]
        else:
            skipped.append(a)
    return chosen, skipped


def fcfs_selection(acts):
    """Baseline: first come, first served (by start time)."""
    order = merge_sort(acts, key=lambda a: (a[1], a[2]))
    chosen, skipped, last_end = [], [], -INF
    for a in order:
        if a[1] >= last_end:
            chosen.append(a)
            last_end = a[2]
        else:
            skipped.append(a)
    return chosen, skipped


def activity_selection_optimal(acts):
    """Exhaustive search (tiny inputs only) - used to prove that the greedy answer is optimal."""
    n, best = len(acts), 0
    for mask in range(1 << n):
        pick = [acts[i] for i in range(n) if mask >> i & 1]
        pick = merge_sort(pick, key=lambda a: a[1])
        if all(pick[i][2] <= pick[i + 1][1] for i in range(len(pick) - 1)):
            best = max(best, len(pick))
    return best


# ====================================================================== 7. sliding window (monotonic deque)
class WindowExtremes:
    """Highest and lowest reading of the last `span` seconds in O(1) amortised per reading."""

    def __init__(self, span):
        self.span = span
        self.mx = deque()
        self.mn = deque()

    def add(self, t, x):
        while self.mx and self.mx[-1][1] <= x:
            self.mx.pop()
        self.mx.append((t, x))
        while self.mn and self.mn[-1][1] >= x:
            self.mn.pop()
        self.mn.append((t, x))
        lim = t - self.span
        while self.mx and self.mx[0][0] < lim:
            self.mx.popleft()
        while self.mn and self.mn[0][0] < lim:
            self.mn.popleft()

    def high(self):
        return self.mx[0][1] if self.mx else None

    def low(self):
        return self.mn[0][1] if self.mn else None


def top_k(values, k):
    """The k largest values using a min-heap of size k: O(n log k)."""
    h = MinHeap()
    for x in values:
        if len(h) < k:
            h.push(x, x)
        elif x > h.a[0][0]:
            h.pop()
            h.push(x, x)
    out = []
    while len(h):
        out.append(h.pop()[0])
    out.reverse()
    return out


# ====================================================================== test data and timing
def make_log(n, kind="random", seed=1):
    """kind: random | sorted | reverse | walk (a realistic slowly changing temperature)."""
    rnd = random.Random(seed)
    if kind == "walk":
        t, out = 28.0, []
        for _ in range(n):
            t = max(20.0, min(55.0, t + rnd.uniform(-0.25, 0.3)))
            out.append(round(t, 1))
        return out
    out = [round(rnd.uniform(20, 55), 1) for _ in range(n)]
    if kind == "sorted":
        out = merge_sort(out)
    elif kind == "reverse":
        out = merge_sort(out)[::-1]
    return out


def timeit(fn, *args, repeats=3, **kw):
    """Best of `repeats` runs, in seconds."""
    best = INF
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn(*args, **kw)
        best = min(best, time.perf_counter() - t0)
    return best


# the commands that the voice assistant understands through edit distance
COMMANDS = {
    "temperature": ["temperature", "what is the temperature", "current temperature", "how hot is it",
                    "tell me the temperature", "ٹمپریچر"],
    "limit": ["alarm limit", "maximum temperature", "what is the limit", "maximum normal temperature",
              "threshold"],
    "status": ["is everything normal", "alarm status", "is the alarm on", "status", "is it safe"],
    "trend": ["trend", "is it rising", "is it falling", "is the temperature rising"],
    "stats": ["highest temperature", "lowest temperature", "average temperature", "minimum temperature",
              "maximum reading"],
    "alarms": ["how many alarms", "alarm history", "last alarm", "any alerts today"],
    "hottest": ["hottest period", "hottest time of the day", "when was it hottest", "peak period"],
    "route": ["escape route", "nearest exit", "how do i get out", "evacuation route", "shortest way out"],
    "predict": ["when will it reach the limit", "time to alarm", "prediction", "how long until the alarm"],
    "help": ["help", "what can i ask", "what can you do"],
    "about": ["tell me about yourself", "who are you", "introduce yourself"],
}


# ====================================================================== voice test set (for the accuracy test)
# (what speech recognition might return, the command that was meant)
MISHEARD = [
    ("what is the temprature", "temperature"), ("tell me the tempreture", "temperature"), ("whats the temperatur", "temperature"),
    ("what is the tempurature right now", "temperature"), ("curent temperature", "temperature"), ("how hot is it", "temperature"),
    ("what is tha temperature", "temperature"), ("tel me the temprature", "temperature"),
    ("alarm limmit", "limit"), ("what is the limmit", "limit"), ("maximum temprature", "limit"), ("alarm lemit", "limit"),
    ("is everything normel", "status"), ("alarm statas", "status"), ("is the alarm onn", "status"), ("is it saafe", "status"),
    ("is it rizing", "trend"), ("is the temprature rising", "trend"), ("is it faling", "trend"), ("whats the trand", "trend"),
    ("hightest temperature", "stats"), ("lowest temperture", "stats"), ("avrage temperature", "stats"), ("minimum temprature", "stats"),
    ("how many alarmz", "alarms"), ("alarm histry", "alarms"), ("lst alarm", "alarms"), ("any alerts todey", "alarms"),
    ("hotest period", "hottest"), ("when was it hotest", "hottest"), ("peek period", "hottest"), ("hottest time of the dey", "hottest"),
    ("escape rout", "route"), ("neerest exit", "route"), ("evacuation rout", "route"), ("shortest way ot", "route"),
    ("when will it reech the limit", "predict"), ("how long untill the alarm", "predict"), ("time to alrm", "predict"), ("predicton", "predict"),
    ("helpp", "help"), ("what can i ask", "help"), ("wat can you do", "help"),
    ("tell me abut yourself", "about"), ("who r you", "about"), ("introduce your self", "about"),
]


def accuracy_test(commands=None, tests=None):
    """Returns (exact_correct, edit_correct, total, misses) comparing exact keyword matching with edit distance."""
    commands = commands or COMMANDS
    tests = tests or MISHEARD
    ex = ed = 0
    misses = []
    for heard, want in tests:
        a = exact_match(heard, commands)
        m = match_command(heard, commands)
        b = m[0] if m else None
        ex += a == want
        ed += b == want
        if b != want:
            misses.append((heard, want, b))
    return ex, ed, len(tests), misses
