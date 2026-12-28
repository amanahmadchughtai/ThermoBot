# AI models

## LSTM forecast

- `train_lstm.py` (project root) trains the LSTM: input is the last 60 seconds of temperature, output is the change 15, 30 and 60 seconds ahead. It uses your own readings from the SQLite database when there are more than 5000, otherwise 40,000 simulated heating and cooling readings.
- `lstm_weights.npz` holds the trained weights. `lstm_predict.py` runs them with NumPy only.

```bash
py -3.12 -m pip install -r requirements-train.txt
py -3.12 train_lstm.py        # writes lstm_weights.npz and prints the error against a straight-line baseline
```

## Fine-tuned language model

- Base model: `Qwen/Qwen2.5-0.5B-Instruct`, fine-tuned with LoRA (rank 16, 3 epochs).
- Data: `thermobot_llm_train.jsonl` (810 examples) and `thermobot_llm_val.jsonl` (90 examples). Each example holds the system prompt with the live readings, a user question (English or Roman Urdu) and a short answer. The data is synthetic.
- `ThermoBot_LLM_Finetune_Colab.ipynb` trains it on a free Colab T4 GPU, merges the LoRA weights and converts the model to GGUF.

After the notebook downloads `thermobot.gguf`, put it next to `Modelfile` and run:

```bash
ollama create thermobot -f Modelfile
```

ThermoBot finds Ollama on `http://localhost:11434`. If it is not running, the app works exactly as before without the language model.
