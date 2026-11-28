"""Day 19: a helper that calls Claude and keeps a record of every call.

Every call is written as one line in trace.jsonl: what it was for, which
model, how long it took, how many tokens, what it cost, and whether it worked.
It also keeps a running total, and refuses to start a call once the budget
is used up.
"""

import json
import threading
import time
from pathlib import Path

import anthropic

TRACE_FILE = Path(__file__).parent / "trace.jsonl"
MODELS = {"opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5"}
PRICES = {  # dollars per million tokens: (input, output)
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


class BudgetExceeded(Exception):
    """Raised when a new call would start after the budget is used up."""


class Tracer:
    def __init__(self, budget_dollars, timeout_seconds=120, retries=2):
        self.client = anthropic.Anthropic(timeout=timeout_seconds, max_retries=retries)
        self.budget = budget_dollars
        self.spent = 0.0
        self.run_id = time.strftime("%Y-%m-%d %H:%M:%S")
        self.started = time.time()
        self.lock = threading.RLock()  # parallel calls take turns updating the totals

    def ask(self, label, prompt, model="opus", effort="medium", backup=None, max_tokens=2000):
        """Ask Claude one question and record it. If it fails and a backup
        model is given, try once more with the backup."""
        with self.lock:
            if self.spent >= self.budget:
                self._record(label, MODELS.get(model, model), time.time(), "skipped: budget used up", None)
                raise BudgetExceeded(f"Budget of ${self.budget} used up before '{label}'")
        model_id = MODELS.get(model, model)
        start = time.time()
        try:
            extra = {}
            if model_id == "claude-opus-5-5":  # a safety net only Opus offers
                extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
            response = self.client.beta.messages.create(
                model=model_id,
                max_tokens=max_tokens,
                output_config={"effort": effort},
                messages=[{"role": "user", "content": prompt}],
                **extra,
            )
        except anthropic.APIError as error:
            self._record(label, model_id, start, f"error: {type(error).__name__}", None)
            if backup:
                print(f"    '{label}' failed ({type(error).__name__}). Trying {backup} instead.")
                return self.ask(label + " (backup)", prompt, backup, effort, None, max_tokens)
            raise
        self._record(label, model_id, start, "ok", response.usage)
        return "".join(block.text for block in response.content if block.type == "text")

    def _record(self, label, model_id, start, status, usage):
        seconds = time.time() - start
        tokens_in = usage.input_tokens if usage else 0
        tokens_out = usage.output_tokens if usage else 0
        price_in, price_out = PRICES.get(model_id, (0, 0))
        cost = (tokens_in * price_in + tokens_out * price_out) / 1_000_000
        with self.lock:
            self.spent += cost
            line = {"run": self.run_id, "label": label, "model": model_id,
                    "start": round(start - self.started, 2), "seconds": round(seconds, 2),
                    "tokens_in": tokens_in, "tokens_out": tokens_out,
                    "cost": round(cost, 6), "status": status}
            with open(TRACE_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        print(f"    {label:32} {model_id:17} {seconds:5.1f}s  ${cost:.4f}  {status}")