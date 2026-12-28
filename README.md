# ThermoBot

[![CI](https://github.com/amanahmadchughtai/ThermoBot/actions/workflows/ci.yml/badge.svg)](https://github.com/amanahmadchughtai/ThermoBot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Arduino](https://img.shields.io/badge/Arduino-Uno-00979D)
![License](https://img.shields.io/badge/license-MIT-green)

**ThermoBot is an AI-assisted temperature monitor.** An Arduino reads a thermistor and sends the temperature to a Python desktop app over USB. The app draws a live dashboard, stores every reading, raises an alarm at a configurable limit, predicts when the limit will be reached, and answers questions by voice (English and Urdu) or by text.

Built as a 5th-semester university project (Design and Analysis of Algorithms, Artificial Intelligence).

![ThermoBot dashboard](docs/images/dashboard.png)

## Features

- **Live dashboard**: temperature gauge, trend, today's low/high/average, history graph (1 min to 24 h) and alarm log.
- **Alarm**: buzzer and red LED on the Arduino. Turns on at the limit and off 1 °C below it, so it does not flicker. The limit (30-60 °C) is saved in the Arduino's EEPROM.
- **Prediction (LSTM)**: forecasts the temperature 15, 30 and 60 seconds ahead and estimates when the limit will be crossed.
- **Voice and text assistant**: wake word, English and Urdu speech recognition, spoken answers, and a typed question box.
- **Offline LLM**: a fine-tuned small language model (Qwen2.5-0.5B, LoRA) answers open questions through [Ollama](https://ollama.com). It is optional; without it the rule-based assistant still works.
- **Data**: every reading is stored in SQLite, with CSV export.
- **Algorithms**: Merge Sort, Edit Distance, Dijkstra with a min-heap and Activity Selection are implemented from scratch and used inside the app (see below).

## How it works

```
 10k NTC thermistor ──► Arduino Uno ──USB serial (9600 baud)──► Python app (tkinter)
                         │  LCD, LEDs, buzzer                      │  dashboard, SQLite
                         │  limit saved in EEPROM                  │  LSTM forecast
                         ◄──── "L:45.0" (set limit) ───────────────┤  voice + text assistant
                                                                   └─ optional LLM via Ollama
```

The Arduino sends one line per second:

```
T:24.3,A:0,L:40.0     T = temperature (°C), A = alarm (0/1), L = alarm limit (°C)
```

### Hardware

| Part | Pin |
|---|---|
| 10k NTC thermistor (with 10k resistor to GND) | A0 |
| Green LED (temperature safe) | 8 |
| Red LED (temperature too high) | 9 |
| Buzzer | 12 |
| 16x2 LCD (RS, E, D4-D7) | 2, 3, 4, 5, 6, 7 |

Use USB power only. Sketch: [`arduino/temp_monitor/temp_monitor.ino`](arduino/temp_monitor/temp_monitor.ino).

## Quick start

Requires Windows, Python 3.12 and (for the real device) the Arduino.

```bash
git clone https://github.com/amanahmadchughtai/ThermoBot.git
cd ThermoBot
py -3.12 -m pip install -r requirements.txt
```

**Demo mode (no Arduino needed):**

```bash
py -3.12 temp_monitor.py --demo
```

**With the Arduino:** upload the sketch with the Arduino IDE, plug in the USB cable, then run

```bash
py -3.12 temp_monitor.py
```

The app connects to the serial port automatically. Voice features need a microphone and an internet connection (speech recognition uses Google's service). Typing questions works offline.

### Optional: local LLM

The 530 MB model file is not stored in this repository. To create it:

1. Open [`ai/ThermoBot_LLM_Finetune_Colab.ipynb`](ai/ThermoBot_LLM_Finetune_Colab.ipynb) in Google Colab (T4 GPU).
2. Upload `ai/thermobot_llm_train.jsonl` and `ai/thermobot_llm_val.jsonl` and run all cells. It downloads `thermobot.gguf`.
3. Put `thermobot.gguf` in the project folder, install Ollama and run `ollama create thermobot -f Modelfile`.

Details: [`ai/README.md`](ai/README.md).

## AI models

| Model | Task | Details |
|---|---|---|
| LSTM (24 hidden units) | Forecast temperature 15/30/60 s ahead | Input: last 60 s. Trained in PyTorch with `train_lstm.py` (real readings when available, otherwise simulated heating/cooling data). Runs in the app with NumPy only (`lstm_predict.py`). |
| Qwen2.5-0.5B-Instruct + LoRA | Answer open questions about the live readings | 810 training and 90 validation examples (synthetic, generated with templates). Converted to GGUF, served by Ollama on CPU. |

Both datasets are synthetic, so the validation results describe the simulated data, not every real room. The language model is small and can still give odd answers; the app tries its rule-based answers first and passes the live readings and limit to the model with every question.

## Algorithms (DAA)

All algorithms are written from scratch in [`daa_algorithms.py`](daa_algorithms.py), without `sorted()`, `list.sort()` or `heapq`, so their running time can be measured fairly.

| Algorithm | Technique | Used for | Time | Space |
|---|---|---|---|---|
| Merge Sort | Divide and conquer | Ordering the temperature log | O(n log n) | O(n) |
| Edit Distance | Dynamic programming | Fixing mis-heard voice commands | O(m·p) | O(min(m, p)) |
| Dijkstra + binary min-heap | Greedy on a graph | Shortest escape route avoiding hot rooms | O((V+E) log V) | O(V+E) |
| Activity Selection | Greedy | Choosing spoken alerts that do not overlap | O(n log n) | O(n) |

Insertion sort and an array-based Dijkstra are included as baselines. Run the checks and benchmarks:

```bash
py -3.12 test_daa.py
py -3.12 daa_benchmark.py
```

## Project structure

```
ThermoBot/
├── temp_monitor.py          entry point
├── thermobot_core.py        serial link, alarm logic, assistant, LSTM + LLM calls
├── thermobot_store.py       SQLite storage
├── ui_app.py, ui_pages.py,  tkinter interface
│   ui_kit.py, ui_lab.py
├── daa_algorithms.py        the four algorithms (+ baselines)
├── daa_benchmark.py         timing benchmarks
├── test_daa.py              algorithm tests
├── lstm_predict.py          LSTM inference (NumPy)
├── train_lstm.py            LSTM training (PyTorch)
├── lstm_weights.npz         trained LSTM weights
├── Modelfile                Ollama model definition
├── arduino/                 Arduino sketch
├── ai/                      LLM fine-tuning notebook and dataset
└── docs/                    guides (PDF) and screenshots
```

## Limitations

- One sensor only. The building map used for the escape route is a simulation; the algorithm itself is real.
- E-mail and WhatsApp alerts are implemented but have not been tested live.
- The thermistor is not calibrated against a reference thermometer.
- Speech recognition needs internet access.

## Team

- [Aman Ahmad Chughtai](https://www.linkedin.com/in/aman-ahmad-chughtai-103a68417/)
- [Alishba Abrar](https://www.linkedin.com/in/alishba-abrar-83879b32a/)

## License

[MIT](LICENSE)
