"""Day 19: turn trace.jsonl into a picture (trace.html) and open it.

Each call is a bar. Where a bar starts shows when the call started, and how
long it is shows how long the call took. Bars side by side ran in parallel.
"""

import html
import json
import sys
import webbrowser
from pathlib import Path

HERE = Path(__file__).parent
lines = [json.loads(line) for line in (HERE / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
runs = list(dict.fromkeys(line["run"] for line in lines))  # every run, oldest first
how_many = int(sys.argv[1]) if len(sys.argv) > 1 else 3      # show the last 3 runs

page = ["<html><head><meta charset='utf-8'><title>Trace viewer</title><style>",
        "body{font-family:sans-serif;margin:24px;color:#222}",
        "table{border-collapse:collapse;margin-bottom:32px;width:100%}",
        "td,th{white-space:nowrap;padding:4px 8px;border-bottom:1px solid #ddd;text-align:left;font-size:14px}",
        ".track{position:relative;height:18px;background:#f3f3f3;width:400px}",
        ".bar{position:absolute;height:18px;border-radius:4px}",
        ".ok{background:#4a8fe7}.error{background:#e05252}.skipped{background:#aaa}",
        "</style></head><body><h1>Trace viewer</h1>"]

for run in runs[-how_many:]:
    calls = [line for line in lines if line["run"] == run]
    end = max(c["start"] + c["seconds"] for c in calls) or 1
    cost = sum(c["cost"] for c in calls)
    busy = sum(c["seconds"] for c in calls)
    page.append(f"<h2>Run {html.escape(run)}</h2><p>Total cost <b>${cost:.4f}</b>. "
                f"Wall time <b>{end:.1f}s</b>, but calls added up to {busy:.1f}s "
                f"(the difference is time saved by running calls in parallel).</p>")
    page.append("<table><tr><th>Call</th><th>Model</th><th>Timeline</th><th>Time</th>"
                "<th>Tokens in / out</th><th>Cost</th><th>Status</th></tr>")
    for c in calls:
        kind = "ok" if c["status"] == "ok" else c["status"].split(":")[0]
        left = c["start"] / end * 400
        width = max(c["seconds"] / end * 400, 2)
        page.append(
            f"<tr><td>{html.escape(c['label'])}</td><td>{c['model']}</td>"
            f"<td><div class='track'><div class='bar {kind}' style='left:{left:.0f}px;"
            f"width:{width:.0f}px'></div></div></td><td>{c['seconds']:.1f}s</td>"
            f"<td>{c['tokens_in']} / {c['tokens_out']}</td><td>${c['cost']:.4f}</td>"
            f"<td>{html.escape(c['status'])}</td></tr>")
    page.append("</table>")

page.append("</body></html>")
out = HERE / "trace.html"
out.write_text("\n".join(page), encoding="utf-8")
print(f"Wrote {out.name} with the last {min(how_many, len(runs))} run(s). Opening it now.")
webbrowser.open(out.resolve().as_uri())