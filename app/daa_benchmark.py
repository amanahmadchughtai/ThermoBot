"""
ThermoBot DAA benchmark - runs every algorithm on 1,000 ... 100,000 readings and saves
a CSV file and (if matplotlib is installed) charts.

    py -3.12 daa_benchmark.py            full run (a few minutes)
    py -3.12 daa_benchmark.py --quick    sizes up to 20,000

Quick sort with a bad pivot (first element) on sorted data is O(n^2), so it is only run up to n = 5,000.
Edit-distance accuracy is measured on a set of mis-recognised phrases (see daa_algorithms.MISHEARD).
"""
import csv
import os
import sys
import time

import daa_algorithms as daa

QUICK = "--quick" in sys.argv
SIZES = [1000, 2000, 5000, 10000, 20000] if QUICK else [1000, 2000, 5000, 10000, 20000, 50000, 100000]
OUT = os.path.dirname(os.path.abspath(__file__))
rows = []


def rec(group, algo, kind, n, t):
    rows.append((group, algo, kind, n, t))
    print(f"{group:10s} {algo:30s} {kind:8s} n={n:<7d} {t * 1000:10.2f} ms", flush=True)


def main():
    t_start = time.time()
    for kind in ("random", "sorted", "reverse"):
        for n in SIZES:
            d = daa.make_log(n, kind)
            rec("sorting", "Merge sort", kind, n, daa.timeit(daa.merge_sort, d, repeats=1))
            rec("sorting", "Quick sort (random pivot)", kind, n, daa.timeit(daa.quick_sort, d, repeats=1))
            rec("sorting", "Quick sort (median of 3)", kind, n, daa.timeit(daa.quick_sort, d, pivot="median3", repeats=1))
            rec("sorting", "Python sorted()", kind, n, daa.timeit(sorted, d, repeats=1))
            if n <= 10000:
                rec("sorting", "Insertion sort", kind, n, daa.timeit(daa.insertion_sort, d, repeats=1))
            if n <= 5000:
                rec("sorting", "Selection sort", kind, n, daa.timeit(daa.selection_sort, d, repeats=1))
                rec("sorting", "Quick sort (first pivot)", kind, n, daa.timeit(daa.quick_sort, d, pivot="first", repeats=1))
    import random
    rnd = random.Random(1)
    for n in SIZES:
        d = daa.make_log(n, "random")
        log = daa.SortedLog([(i, t, 0) for i, t in enumerate(d)])
        qs = [(a, a + 3) for a in (rnd.uniform(20, 50) for _ in range(200))]
        rec("search", "Linear search", "random", n, daa.timeit(lambda: [daa.linear_search_range(d, a, b) for a, b in qs], repeats=1) / 200)
        rec("search", "Binary search", "random", n, max(1e-8, daa.timeit(lambda: [log.count_between(a, b) for a, b in qs], repeats=3) / 200))
        pts = [(i, v) for i, v in enumerate(daa.make_log(n, "walk"))]
        rec("subarray", "Divide and conquer", "walk", n, daa.timeit(daa.hottest_period, pts, 25.0, repeats=1))
        rec("subarray", "Kadane", "walk", n, daa.timeit(daa.hottest_period, pts, 25.0, method=daa.max_subarray_kadane, repeats=1))
        if n <= 5000:
            rec("subarray", "Brute force", "walk", n, daa.timeit(daa.hottest_period, pts, 25.0, method=daa.max_subarray_brute, repeats=1))
    for v in (100, 200, 500, 1000, 2000, 5000):
        g = daa.random_graph(v)
        rec("graph", "Dijkstra, min-heap", "random", v, daa.timeit(daa.dijkstra, g, 0, repeats=1))
        rec("graph", "Dijkstra, array", "random", v, daa.timeit(daa.dijkstra_array, g, 0, repeats=1))
    for n in (10, 100, 1000, 5000, 20000):
        acts = [(i, s, s + rnd.uniform(0.5, 4)) for i, s in enumerate(rnd.uniform(0, n / 5) for _ in range(n))]
        rec("greedy", "Activity selection", "random", n, daa.timeit(daa.activity_selection, acts, repeats=1))
        rec("greedy", "First come first served", "random", n, daa.timeit(daa.fcfs_selection, acts, repeats=1))
    ex, ed, total, _ = daa.accuracy_test()
    print(f"\nVoice matching accuracy on {total} mis-recognised phrases: exact keywords {ex}/{total} ({ex * 100 / total:.0f}%), "
          f"edit distance {ed}/{total} ({ed * 100 / total:.0f}%)")
    path = os.path.join(OUT, "daa_results.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["group", "algorithm", "data", "n", "seconds"])
        w.writerows(rows)
    print(f"\nSaved {path}  ({time.time() - t_start:.0f} s)")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is not installed, so no charts were drawn (py -3.12 -m pip install matplotlib).")
        return
    for group, kinds, title in (("sorting", ("random", "sorted", "reverse"), "Sorting"), ("search", ("random",), "Range search (per query)"),
                                ("subarray", ("walk",), "Hottest period"), ("graph", ("random",), "Dijkstra (n = rooms)"),
                                ("greedy", ("random",), "Alert scheduling")):
        fig, axs = plt.subplots(1, len(kinds), figsize=(6 * len(kinds), 4.5), squeeze=False)
        for ax, kind in zip(axs[0], kinds):
            names = []
            for r in rows:
                if r[0] == group and r[2] == kind and r[1] not in names:
                    names.append(r[1])
            for nm in names:
                pts = [(r[3], r[4]) for r in rows if r[0] == group and r[1] == nm and r[2] == kind]
                ax.plot(*zip(*pts), marker="o", label=nm)
            ax.set_xscale("log")
            ax.set_yscale("log")
            ax.set_xlabel("n")
            ax.set_ylabel("seconds")
            ax.set_title(f"{title} - {kind}" if len(kinds) > 1 else title)
            ax.grid(True, which="both", alpha=0.3)
            ax.legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, f"daa_{group}.png"), dpi=110)
        plt.close(fig)
    print("Charts saved: daa_sorting.png, daa_search.png, daa_subarray.png, daa_graph.png, daa_greedy.png")


if __name__ == "__main__":
    main()
