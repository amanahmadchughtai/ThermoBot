# Algorithms in ThermoBot (simple explanations)

All code: [`app/daa_algorithms.py`](../app/daa_algorithms.py). Every algorithm can be run live on the **Algorithms** page of the app.

## 1. Sorting: Merge sort and Quick sort
- **Idea:** put the readings in order from low to high.
- **Where:** Analytics page and voice answers such as "what is the median?".
- **Why:** after sorting, the lowest, median, highest and any percentile are found immediately.
- **How:** merge sort splits the list in halves, sorts each half and merges them (always O(n log n), stable). Quick sort picks a pivot, moves smaller values left and larger values right and repeats (3-way partition, random pivot to avoid the O(n²) worst case).

## 2. Binary search
- **Idea:** find a value in a sorted list by repeatedly halving the search range, like looking up a word in a dictionary.
- **Where:** range search in Analytics ("how many readings between 33 and 36 °C?") and nearest-point lookup when hovering the chart.
- **Why:** 100,000 readings need only about 17 steps instead of 100,000.

## 3. Divide and conquer: hottest period
- **Idea:** split the problem in two halves, solve each, then combine.
- **Where:** Analytics "Hottest period" and the voice question "when was it hottest?".
- **Why:** finds the continuous stretch of the day with the highest total heat above a baseline (maximum subarray).
- **How:** the best stretch is in the left half, in the right half, or crosses the middle. Recursion gives T(n) = 2T(n/2) + O(n) = O(n log n). Kadane (O(n)) and brute force (O(n²)) are included for comparison.

## 4. Edit distance (dynamic programming)
- **Idea:** count the fewest letter insertions, deletions and replacements that turn one word into another ("temprature" to "temperature" is 1).
- **Where:** voice assistant.
- **Why:** speech recognition often returns slightly wrong words; the closest known command is chosen anyway.
- **How:** a table D[i][j] built from its three neighbours; only two rows are kept (O(min(m, p)) space).

## 5. Dijkstra with a min-heap
- **Idea:** shortest path in a weighted graph.
- **Where:** Escape route page and the voice question "escape route".
- **Why:** from the sensor room to the nearest exit, avoiding rooms marked as blocked.
- **How:** repeatedly take the closest unvisited room from a binary min-heap (written from scratch) and relax its corridors, O((V+E) log V). The array version, O(V²), is included to compare.

## 6. Greedy activity selection
- **Idea:** always take the option that finishes first.
- **Where:** spoken alerts.
- **Why:** when several alerts overlap in time, speak the largest possible set one after another; critical alerts are always spoken.
- **How:** sort by finish time, take an alert if it starts after the previous chosen one finished. This is provably optimal.
