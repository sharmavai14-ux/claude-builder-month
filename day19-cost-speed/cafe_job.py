"""Day 19: a small job to measure and to break on purpose.

Three Claude calls write menu descriptions at the same time (in parallel),
then one call checks all three. Everything is recorded in trace.jsonl.

Try:  uv run python cafe_job.py
      uv run python cafe_job.py --writer haiku
      uv run python cafe_job.py --effort low
      uv run python cafe_job.py --break budget   (or timeout, or model)
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor

import anthropic

from traced import BudgetExceeded, Tracer

DISHES = ["masala omelette", "banana pancakes", "avocado toast"]

parser = argparse.ArgumentParser()
parser.add_argument("--writer", default="opus", choices=["opus", "haiku"])
parser.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
parser.add_argument("--budget", type=float, default=0.10)
parser.add_argument("--break", dest="break_it", choices=["budget", "timeout", "model"])
args = parser.parse_args()

budget, timeout, writer = args.budget, 120, args.writer
if args.break_it == "budget":
    budget = 0.0001     # far too small: the check step should be stopped
if args.break_it == "timeout":
    timeout = 1         # far too short: calls should give up
if args.break_it == "model":
    writer = "claude-opus-9"   # a model that doesn't exist

tracer = Tracer(budget, timeout_seconds=timeout, retries=0 if args.break_it == "timeout" else 2)
print(f"Run {tracer.run_id}: writer={writer}, effort={args.effort}, budget=${budget}\n")


def write(dish):
    return tracer.ask(f"write: {dish}",
                      f"Write a warm 2-line menu description of {dish} for Sunrise Cafe. "
                      "No prices. Reply with the 2 lines only.",
                      model=writer, effort=args.effort, backup="haiku")


try:
    with ThreadPoolExecutor() as pool:
        drafts = list(pool.map(write, DISHES))
    joined = "\n\n".join(f"{d}:\n{text}" for d, text in zip(DISHES, drafts))
    verdict = tracer.ask("check all three",
                         "Check these menu descriptions. For each, say OK or what to fix, "
                         f"in one line each.\n\n{joined}",
                         model="opus", effort=args.effort)
    print(f"\n{joined}\n\nChecker says:\n{verdict}")
except BudgetExceeded as error:
    print(f"\nStopped: {error}")
except anthropic.APITimeoutError:
    print("\nStopped: a call took longer than the time limit.")
except anthropic.APIError as error:
    print(f"\nStopped: {type(error).__name__}: {error}")

total_time = time.time() - tracer.started
print(f"\nTotal: ${tracer.spent:.4f} in {total_time:.1f} seconds. "
      "Run view_trace.py to see the picture.")