"""Day 21: the same content agency, built with OpenAI's Agents SDK.

Same team, same brief, same checks as agency.py. Claude still does all the
writing: the SDK talks to Claude through a helper library called LiteLLM.
So the only thing that changes is the toolkit around the team.

Run:  uv run python sdk_agency.py briefs/sunrise-cafe.txt
"""

import asyncio
import os
import sys
import time
from pathlib import Path
from typing import Literal

from agents import Agent, ModelSettings, Runner, set_tracing_disabled
from agents.extensions.models.litellm_model import LitellmModel
from openai.types.shared import Reasoning
from pydantic import BaseModel

set_tracing_disabled(True)  # its own tracing sends data to OpenAI, and we have no OpenAI key

HERE = Path(__file__).parent
BRIEF_FILE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "briefs" / "sunrise-cafe.txt"
BRIEF = BRIEF_FILE.read_text(encoding="utf-8")
OUT_DIR = HERE / "output" / BRIEF_FILE.stem
MAX_REWRITES = 2
PRICES = {"claude-opus-5-5": (4.00, 20.00), "claude-haiku-5-5": (0.10, 0.50)}
SETTINGS = ModelSettings(max_tokens=4000, reasoning=Reasoning(effort="medium"))


def claude(model_id):
    """Point the SDK at a Claude model instead of an OpenAI one."""
    return LitellmModel(model=f"anthropic/{model_id}", api_key=os.environ["ANTHROPIC_API_KEY"])


# --- The forms, written as Python classes instead of JSON schemas ------------
class Piece(BaseModel):
    kind: Literal["instagram", "blog", "email"]
    title: str
    angle: str
    key_points: list[str]


class Plan(BaseModel):
    pieces: list[Piece]


class Verdict(BaseModel):
    only_facts_from_brief: bool
    right_format: bool
    sounds_like_the_brand: bool
    clear_call_to_action: bool
    fixes: str


# --- The team: each one is an Agent with a name, a job card and a model ------
RULES = "Use only facts from the client brief. Never invent prices, dates or promises."
OPUS, HAIKU = claude("claude-opus-5-5"), claude("claude-haiku-5-5")

strategist = Agent(name="strategist", model=OPUS, model_settings=SETTINGS, output_type=Plan,
                   instructions="You are a content strategist at a small marketing agency.")
writers = {
    "instagram": Agent(name="instagram writer", model=HAIKU, model_settings=SETTINGS,
                       instructions="You write Instagram captions for small local businesses. "
                       "40 to 80 words, 1 or 2 emojis at most, 3 to 5 hashtags on the last line. " + RULES),
    "email": Agent(name="email writer", model=HAIKU, model_settings=SETTINGS,
                   instructions="You write short emails to a business's mailing list. "
                   "Start with 'Subject: ...' on the first line, then 80 to 150 words. " + RULES),
    "blog": Agent(name="blog writer", model=OPUS, model_settings=SETTINGS,
                  instructions="You write short, friendly blog posts for small local businesses. "
                  "A title line starting with '# ', then 250 to 400 words in short paragraphs. " + RULES),
}
editor = Agent(name="editor", model=OPUS, model_settings=SETTINGS, output_type=Verdict,
               instructions="You are a strict but fair editor. Mark each check true or false. "
                            "In fixes, say exactly what to change, or 'none'.")

calls = []  # one receipt per call, for the cost report


async def run(agent, label, prompt):
    """Run one agent once, keep a receipt, and give back its answer."""
    start = time.time()
    result = await Runner.run(agent, prompt)
    usage = result.context_wrapper.usage
    model_id = agent.model.model.split("/")[-1]
    price_in, price_out = PRICES[model_id]
    cost = (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000
    calls.append({"role": agent.name, "in": usage.input_tokens, "out": usage.output_tokens,
                  "seconds": time.time() - start, "cost": cost})
    print(f"    {label:40} {model_id:17} {time.time() - start:5.1f}s  ${cost:.4f}")
    return result.final_output


async def make_piece(number, piece):
    writer = writers[piece.kind]
    task = (f"Client brief:\n{BRIEF}\n\nWrite this {piece.kind} piece.\nTitle: {piece.title}\n"
            f"Angle: {piece.angle}\nKey points: {'; '.join(piece.key_points)}\nReply with the piece only.")
    draft = await run(writer, f"{writer.name}: #{number}", task)
    for rewrite in range(MAX_REWRITES + 1):
        verdict = await run(editor, f"editor: #{number} round {rewrite + 1}",
                            f"Client brief:\n{BRIEF}\n\nThis is a {piece.kind} piece. The writer was "
                            f"told: {writer.instructions}\n\nCheck it:\n\n{draft}")
        passed = (verdict.only_facts_from_brief and verdict.right_format
                  and verdict.sounds_like_the_brand and verdict.clear_call_to_action)
        if passed or rewrite == MAX_REWRITES:
            return {"piece": piece, "text": draft, "passed": passed,
                    "rewrites": rewrite, "fixes": verdict.fixes}
        draft = await run(writer, f"{writer.name}: #{number} rewrite {rewrite + 1}",
                          f"{task}\n\nYour last version:\n{draft}\n\n"
                          f"The editor asks for these fixes:\n{verdict.fixes}")


async def main():
    started = time.time()
    print("Strategist is planning...")
    plan = await run(strategist, "strategist: plan",
                     f"Client brief:\n{BRIEF}\n\nPlan this week's content. Give 3 Instagram posts, "
                     "1 blog post and 1 email, each with its own angle.")
    print(f"Plan: {len(plan.pieces)} pieces. Writers and editor are working...\n")
    results = await asyncio.gather(*(make_piece(n, p) for n, p in enumerate(plan.pieces, 1)))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pack = [f"# Content pack (Agents SDK version): {BRIEF_FILE.stem}\n"]
    for number, r in enumerate(results, 1):
        status = "Approved" if r["passed"] else f"NOT approved. Editor's notes: {r['fixes']}"
        pack.append(f"## {number}. {r['piece'].kind.title()}: {r['piece'].title}\n")
        pack.append(f"_{status} (rewrites: {r['rewrites']})_\n\n{r['text']}\n")
    (OUT_DIR / "content-pack-sdk.md").write_text("\n".join(pack), encoding="utf-8")

    roles = {}
    for c in calls:
        row = roles.setdefault(c["role"], {"calls": 0, "in": 0, "out": 0, "seconds": 0.0, "cost": 0.0})
        row["calls"] += 1
        for key in ("in", "out", "seconds", "cost"):
            row[key] += c[key]
    total = sum(c["cost"] for c in calls)
    report = [f"# Cost report (Agents SDK version): {BRIEF_FILE.stem}\n",
              "| Team member | Calls | Tokens in | Tokens out | Time (s) | Cost |",
              "| --- | --- | --- | --- | --- | --- |"]
    for role, r in roles.items():
        report.append(f"| {role} | {r['calls']} | {r['in']} | {r['out']} | {r['seconds']:.1f} | ${r['cost']:.4f} |")
    report += ["", f"**Total AI cost: ${total:.4f}** for {len(results)} pieces "
               f"({sum(r['passed'] for r in results)} approved), in {time.time() - started:.0f} seconds.",
               f"Sent back by the editor: {sum(r['rewrites'] for r in results)} time(s)."]
    (OUT_DIR / "cost-report-sdk.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\nDone. {sum(r['passed'] for r in results)} of {len(results)} pieces approved.")
    print(f"Saved {OUT_DIR / 'content-pack-sdk.md'} and cost-report-sdk.md")
    print(f"Total AI cost: ${total:.4f}")


asyncio.run(main())