# ThermoBot

**An Arduino and Python temperature monitor that talks, thinks and remembers.**

ThermoBot reads a thermistor with an Arduino Uno, raises a local alarm (LCD, LEDs, buzzer) and streams every reading to a laptop application. The laptop stores everything in a local SQLite database, shows a live dashboard, answers questions by voice in **English and Urdu**, and uses classic **Design and Analysis of Algorithms (DAA)** techniques, all written from scratch, to analyse the data.

> **Course project for two subjects:** *Artificial Intelligence* (voice assistant, natural-language understanding of spoken questions in English and Urdu) and *Design and Analysis of Algorithms* (all analysis done with algorithms written from scratch).

![Dashboard](docs/screenshots/dashboard.png)

## Features

**AI side:** wake-word voice assistant, paraphrase-tolerant question understanding (rules + spell repair + edit-distance matching), spoken alerts, early-warning prediction.
**DAA side:** see the Algorithms section below.

- Live temperature in °C and °F with a gauge, history chart and alarm list
- Alarm limit that can be changed from the laptop (stored in the Arduino EEPROM, 1 °C hysteresis)
- Spoken warnings and a voice assistant (wake word "Hey ThermoBot"), tolerant to different wording and speech errors
- Early warning: rise rate, predicted time to reach the limit, sensor-error detection
- **Permanent storage** (SQLite): readings and alarms survive restarts of the laptop and the hardware
- Analytics for 1 hour, today, 24 hours, 7 days or all data: statistics, percentiles, time above limit, hottest period
- CSV and HTML report export, optional email and WhatsApp alerts (keys stay on your computer)
- Dark and light theme
- An **Algorithms** page where every algorithm can be run, visualised and benchmarked live

## Algorithms

All algorithms are in [`app/daa_algorithms.py`](app/daa_algorithms.py) and use no built-in sort, `bisect`, `heapq` or graph library. Built-ins are used only as a reference in the tests.

| Task in ThermoBot | Algorithm | Time | Used in |
|---|---|---|---|
| Order the temperature log | Merge sort, Quick sort (3-way, random pivot) | O(n log n) | Analytics, statistics, voice answers |
| Range queries ("how many readings between 33 and 36 °C?") | Binary search (lower/upper bound) | O(log n) | Analytics, chart hover |
| Hottest continuous period of the day | Divide and conquer maximum subarray | O(n log n) | Analytics, voice |
| Understand mis-heard voice commands | Edit distance (dynamic programming) | O(m·p) | Voice assistant |
| Shortest escape route on a room map | Dijkstra with a binary min-heap | O((V+E) log V) | Escape route page |
| Schedule overlapping spoken alerts | Greedy activity selection | O(n log n) | Alert speaker |

More detail with simple explanations: [docs/ALGORITHMS.md](docs/ALGORITHMS.md).

### Measured results

Run `python app/daa_benchmark.py` to reproduce (1,000 to 100,000 readings; random, sorted and reverse data).

| Sorting random data | Range query | Voice commands |
|---|---|---|
| ![Sorting](docs/charts/c_sort_random.png) | ![Search](docs/charts/c_search.png) | ![Accuracy](docs/charts/c_accuracy.png) |

Voice accuracy was measured on 46 phrases that are all deliberately mis-spelled or mis-heard: exact keyword matching understood 4 (9 %), edit distance understood 44 (96 %). On clean speech both work; the gain is tolerance to errors.

## Screenshots

| Analytics | Escape route (Dijkstra) |
|---|---|
| ![Analytics](docs/screenshots/analytics.png) | ![Route](docs/screenshots/lab_route.png) |
| **Sorting lab** | **Assistant** |
| ![Sorting](docs/screenshots/lab_sort.png) | ![Assistant](docs/screenshots/assistant.png) |

## Hardware

| Part | Connection |
|---|---|
| Arduino Uno | USB to the laptop (power and serial, 9600 baud) |
| 10k NTC thermistor + 10k resistor | Voltage divider to `A0` |
| 16x2 LCD | `D2` RS, `D3` E, `D4` to `D7` data |
| Green LED / Red LED / Buzzer | `D8` / `D9` / `D12` |

Upload [`arduino/temp_monitor/temp_monitor.ino`](arduino/temp_monitor/temp_monitor.ino) with the Arduino IDE. Power the board from USB only.

The Arduino sends one line per second, e.g. `T:24.3,A:0,L:40.0` (temperature, alarm flag, limit) or `E:1` for a sensor error, and accepts `L:45.0` to change the alarm limit (30 to 60 °C).

## Quick start (Windows)

1. Install **Python 3.12** and the Arduino IDE.
2. Install the optional packages: `py -3.12 -m pip install -r requirements.txt`
3. Run without hardware (simulated data): `py -3.12 app/temp_monitor.py --demo`
4. Run with the Arduino connected: `py -3.12 app/temp_monitor.py`

If Windows blocks the `.bat` files from the internet, start the app from a terminal as shown above.

Data is stored in `%USERPROFILE%\.thermobot\thermobot.db`. Email and WhatsApp settings are stored in `%USERPROFILE%\.thermobot\settings.json` on your machine only and are never part of the code.

## Project layout

```
app/        Python application (UI, core logic, database, algorithms, tests, benchmark)
arduino/    Arduino firmware
docs/       Screenshots, charts and algorithm notes
```

## Tests

```
python app/test_daa.py
```

checks every algorithm against a trusted reference (sorts against `sorted()`, bounds against `bisect`, edit distance against a reference implementation, activity selection against a brute-force optimum, and more).

## Limitations

- One sensor in one place: the room map used for the escape route and alert scheduling is a **simulation** that demonstrates the algorithms.
- Speech recognition uses an online service, so the voice assistant needs internet. Monitoring, alarms, storage and analysis work offline.
- The voice output uses the Windows speech engine.
- A 10k NTC with the Beta model is accurate to about one degree unless calibrated.

## License

[MIT](LICENSE)
