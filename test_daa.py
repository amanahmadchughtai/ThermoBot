import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import daa_algorithms as d
R = random.Random(5)
# sorting
for n in (0, 1, 2, 5, 50, 500):
    for kind in ("random", "sorted", "reverse"):
        a = d.make_log(n, kind) if n else []
        ref = sorted(a)
        assert d.merge_sort(a) == ref, ("merge", n, kind)
        if n <= 500:
            assert d.insertion_sort(a) == ref and d.selection_sort(a) == ref
a = [(i, R.choice([24.1, 24.1, 30, 40.5, 25])) for i in range(300)]
assert d.merge_sort(a, key=lambda r: r[1]) == sorted(a, key=lambda r: r[1])  # stable
# sorted log (merge sort + simple range counting)
log = d.SortedLog([(i, t, 0) for i, t in enumerate(d.make_log(2000, "walk"))])
assert log.minimum()[1] == min(log.temps) and log.maximum()[1] == max(log.temps)
assert sum(c for _, _, c in log.histogram(10)) == len(log)
for _ in range(100):
    lo, hi = sorted((R.uniform(20, 40), R.uniform(20, 40)))
    assert log.count_between(lo, hi) == sum(1 for x in log.temps if lo <= x <= hi)
    assert len(log.between(lo, hi)) == log.count_between(lo, hi)
# hottest period (10-minute buckets)
pts = [(i, 20.0) for i in range(100)] + [(100 + i, 30.0) for i in range(50)] + [(150 + i, 20.0) for i in range(100)]
hp = d.hottest_period(pts, 25.0, bucket=50); assert hp is not None and hp["peak"] == 30.0 and hp["start"] == 100, hp
assert d.hottest_period([(i, 20.0) for i in range(10)], 25) is None
# edit distance
def ref_ed(a, b):
    m = [[0]*(len(b)+1) for _ in range(len(a)+1)]
    for i in range(len(a)+1): m[i][0] = i
    for j in range(len(b)+1): m[0][j] = j
    for i in range(1, len(a)+1):
        for j in range(1, len(b)+1):
            m[i][j] = min(m[i-1][j]+1, m[i][j-1]+1, m[i-1][j-1]+(a[i-1]!=b[j-1]))
    return m[-1][-1]
for _ in range(300):
    a = "".join(R.choice("abc") for _ in range(R.randint(0, 8))); b = "".join(R.choice("abc") for _ in range(R.randint(0, 8)))
    assert d.edit_distance(a, b) == ref_ed(a, b) == d.edit_distance_table(a, b)[-1][-1]
assert d.edit_distance("kitten", "sitting") == 3
m = d.match_command("what is the temprature right now", d.COMMANDS); assert m and m[0] == "temperature", m
m = d.match_command("tel me the hotest period", d.COMMANDS); assert m and m[0] == "hottest", m
assert d.match_command("what is the weather in paris", d.COMMANDS) is None
# heap + dijkstra
h = d.MinHeap(); xs = [R.random() for _ in range(500)]
for x in xs: h.push(x, x)
assert [h.pop()[0] for _ in range(500)] == sorted(xs)
for _ in range(50):
    g = d.random_graph(R.randint(2, 60), seed=R.randint(0, 999))
    assert d.dijkstra(g, 0)[0] == d.dijkstra_array(g, 0)[0]
g = {"A": [("B", 1), ("C", 5)], "B": [("A", 1), ("C", 1), ("X", 9)], "C": [("A", 5), ("B", 1), ("Y", 2)], "X": [("B", 9)], "Y": [("C", 2)]}
e = d.nearest_exit(g, "A", ["X", "Y"]); assert e == ("Y", 4, ["A", "B", "C", "Y"]), e
e = d.nearest_exit(g, "A", ["X", "Y"], blocked={"C"}); assert e[0] == "X" and e[2] == ["A", "B", "X"], e
assert d.nearest_exit(g, "A", ["Y"], blocked={"C"}) is None
# greedy
for _ in range(300):
    acts = []
    for i in range(R.randint(0, 9)):
        s = R.uniform(0, 20); acts.append((f"a{i}", s, s + R.uniform(0.5, 6)))
    ch, sk = d.activity_selection(acts)
    assert len(ch) == d.activity_selection_optimal(acts) and len(ch) + len(sk) == len(acts)
    assert all(ch[i][2] <= ch[i+1][1] for i in range(len(ch)-1))
    assert len(d.fcfs_selection(acts)[0]) <= len(ch)
ex, ed, total, _ = d.accuracy_test(); assert ed > ex and ed >= total * 0.85, (ex, ed, total)
print("ALL DAA TESTS PASSED")
