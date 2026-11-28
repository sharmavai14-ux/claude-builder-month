"""Project 3: a content agency in a box.

  1. A strategist (Opus) reads the client's brief and plans the content.
  2. Specialist writers make each piece, all at the same time:
     Instagram and email on Haiku, the blog post on Opus.
  3. An editor (Opus) checks every piece against a checklist. If a piece
     fails, it goes back to its writer with the editor's notes, up to 2 times.
  4. The content pack and a cost report are saved in output/<client>/.

Run:  uv run python agency.py briefs/sunrise-cafe.txt
"""

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from traced import BudgetExceeded, Tracer

HERE = Path(__file__).parent
BRIEF_FILE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "briefs" / "sunrise-cafe.txt"
BRIEF = BRIEF_FILE.read_text(encoding="utf-8")
OUT_DIR = HERE / "output" / BRIEF_FILE.stem
BUDGET = 1.00        # never spend more than $1 on one content pack
MAX_REWRITES = 2     # a piece can be sent back at most 2 times
PRICE_TO_CLIENT = 40.00  # an example price, only used in the cost report

# --- The strategist's plan comes back in this exact shape --------------------
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "pieces": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["instagram", "blog", "email"]},
                    "title": {"type": "string"},
                    "angle": {"type": "string"},
                    "key_points": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["kind", "title", "angle", "key_points"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["pieces"],
    "additionalProperties": False,
}

# --- The editor's verdict comes back in this exact shape ---------------------
VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "only_facts_from_brief": {"type": "boolean"},
        "right_format": {"type": "boolean"},
        "sounds_like_the_brand": {"type": "boolean"},
        "clear_call_to_action": {"type": "boolean"},
        "fixes": {"type": "string"},
    },
    "required": ["only_facts_from_brief", "right_format", "sounds_like_the_brand",
                 "clear_call_to_action", "fixes"],
    "additionalProperties": False,
}

# --- The team: each specialist has a model and a job card --------------------
SPECIALISTS = {
    "instagram": ("haiku", "You write Instagram captions for small local businesses. "
                  "40 to 80 words, 1 or 2 emojis at most, 3 to 5 hashtags on the last line."),
    "email": ("haiku", "You write short emails to a business's mailing list. "
              "Start with 'Subject: ...' on the first line, then 80 to 150 words."),
    "blog": ("opus", "You write short, friendly blog posts for small local businesses. "
             "A title line starting with '# ', then 250 to 400 words in short paragraphs."),
}
RULES = "Use only facts from the client brief. Never invent prices, dates or promises."

tracer = Tracer(BUDGET)


def plan():
    print("Strategist is planning...")
    result = tracer.ask(
        "strategist: plan", f"Client brief:\n{BRIEF}\n\nPlan this week's content. Give 3 "
        "Instagram posts, 1 blog post and 1 email, each with its own angle.",
        model="opus", system="You are a content strategist at a small marketing agency.",
        schema=PLAN_SCHEMA)
    return result["pieces"]


def make_piece(number, piece):
    """Write one piece, then let the editor check it. Rewrite if needed."""
    model, job_card = SPECIALISTS[piece["kind"]]
    backup = "opus" if model == "haiku" else "haiku"  # if one model fails, try the other
    task = (f"Client brief:\n{BRIEF}\n\nWrite this {piece['kind']} piece.\n"
            f"Title: {piece['title']}\nAngle: {piece['angle']}\n"
            f"Key points: {'; '.join(piece['key_points'])}\nReply with the piece only.")
    draft = tracer.ask(f"{piece['kind']} writer: #{number}", task,
                       model=model, system=f"{job_card} {RULES}", backup=backup)
    for rewrite in range(MAX_REWRITES + 1):
        verdict = tracer.ask(
            f"editor: #{number} round {rewrite + 1}",
            f"Client brief:\n{BRIEF}\n\nThis is a {piece['kind']} piece. The writer was told: "
            f"{job_card}\n\nCheck it:\n\n{draft}",
            model="opus", schema=VERDICT_SCHEMA,
            system="You are a strict but fair editor. Mark each check true or false. "
                   "In fixes, say exactly what to change, or 'none'.")
        passed = all(verdict[check] for check in ("only_facts_from_brief", "right_format",
                                                  "sounds_like_the_brand", "clear_call_to_action"))
        if passed or rewrite == MAX_REWRITES:
            return {"piece": piece, "text": draft, "passed": passed,
                    "rewrites": rewrite, "fixes": verdict["fixes"]}
        draft = tracer.ask(f"{piece['kind']} writer: #{number} rewrite {rewrite + 1}",
                           f"{task}\n\nYour last version:\n{draft}\n\n"
                           f"The editor asks for these fixes:\n{verdict['fixes']}",
                           model=model, system=f"{job_card} {RULES}", backup=backup)


def save_pack(results):
    lines = [f"# Content pack: {BRIEF_FILE.stem}\n"]
    for number, r in enumerate(results, 1):
        status = "Approved" if r["passed"] else f"NOT approved. Editor's notes: {r['fixes']}"
        lines.append(f"## {number}. {r['piece']['kind'].title()}: {r['piece']['title']}\n")
        lines.append(f"_{status} (rewrites: {r['rewrites']})_\n\n{r['text']}\n")
    (OUT_DIR / "content-pack.md").write_text("\n".join(lines), encoding="utf-8")


def save_cost_report(results, wall_seconds):
    roles = {}
    for call in tracer.calls:
        role = call["label"].split(":")[0]
        row = roles.setdefault(role, {"calls": 0, "in": 0, "out": 0, "seconds": 0.0, "cost": 0.0})
        row["calls"] += 1
        row["in"] += call["tokens_in"]
        row["out"] += call["tokens_out"]
        row["seconds"] += call["seconds"]
        row["cost"] += call["cost"]
    lines = [f"# Cost report: {BRIEF_FILE.stem}\n", f"Run {tracer.run_id}\n",
             "| Team member | Calls | Tokens in | Tokens out | Time (s) | Cost |",
             "| --- | --- | --- | --- | --- | --- |"]
    for role, r in roles.items():
        lines.append(f"| {role} | {r['calls']} | {r['in']} | {r['out']} | "
                     f"{r['seconds']:.1f} | ${r['cost']:.4f} |")
    approved = sum(r["passed"] for r in results)
    lines += ["", f"**Total AI cost: ${tracer.spent:.4f}** for {len(results)} pieces "
              f"({approved} approved), in {wall_seconds:.0f} seconds.",
              f"Sent back by the editor: {sum(r['rewrites'] for r in results)} time(s).",
              f"If you charged ${PRICE_TO_CLIENT:.0f} for this pack, the AI cost would be "
              f"{tracer.spent / PRICE_TO_CLIENT:.2%} of the price."]
    (OUT_DIR / "cost-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


try:
    pieces = plan()
    print(f"Plan: {len(pieces)} pieces. Writers and editor are working...\n")
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(make_piece, range(1, len(pieces) + 1), pieces))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    save_pack(results)
    save_cost_report(results, time.time() - tracer.started)
    print(f"\nDone. {sum(r['passed'] for r in results)} of {len(results)} pieces approved.")
    print(f"Saved {OUT_DIR / 'content-pack.md'} and cost-report.md")
except BudgetExceeded as error:
    print(f"\nStopped: {error}")
print(f"Total AI cost: ${tracer.spent:.4f}")