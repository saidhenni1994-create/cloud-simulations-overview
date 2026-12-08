"""Render a portable HTML incident report from a local probe run."""
import argparse
import html
import json
from pathlib import Path


def render(rows):
    cards = []
    for row in rows:
        status = html.escape(row["status"])
        scenario = html.escape(row["scenario"].replace("-", " ").title())
        evidence = html.escape(row["evidence"])
        action = html.escape(row["action"])
        cache = html.escape(row.get("segment_cache", "—"))
        latency = html.escape(str(row.get("playlist_ms", "—")))
        mark = "healthy" if row["status"] == "healthy" else "fault"
        cards.append(f"""<article><div class="top"><h2>{scenario}</h2><span class="{mark}">{status}</span></div>
<p>{evidence}</p><p class="action">{action}</p><small>Manifest {latency} ms · Segment cache {cache}</small></article>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Media Streaming &amp; CDN Lab</title>
<style>
:root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{margin:0;background:#101a27;color:#eff6ff;font:16px/1.55 system-ui}}
main{{max-width:1150px;margin:auto;padding:40px 22px}}header p{{color:#b4c6da}}h1{{font-size:clamp(28px,5vw,54px);line-height:1.1;letter-spacing:-.045em;margin:.3em 0}}
h2{{margin:0;font-size:1.19rem}}.label,small{{color:#82e8d2}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr));gap:14px;margin-top:24px}}
article{{padding:16px;border-radius:12px;border:1px solid #364962;background:#1a2a3f}}
.top{{display:flex;flex-wrap:wrap;gap:7px;justify-content:space-between;align-items:center}}.healthy,.fault{{font:13px monospace;padding:4px 7px;border-radius:5px}}
.healthy{{color:#91f4d8;background:#143c36}}.fault{{color:#ffdcaa;background:#4c3426}}
.action{{color:#b4c6da}}footer{{margin-top:20px;color:#b4c6da}}
</style></head><body><main><header><small class="label">LOCAL LAB · SYNTHETIC HLS</small>
<h1>Media Streaming &amp; CDN Lab</h1><p>FFmpeg and NGINX checks captured from the local test run.</p></header>
<div class="grid">{''.join(cards)}</div><footer>Timings reflect local probes only. AWS Elemental and CloudFront remain reference designs.</footer>
</main></body></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(render(json.loads(args.results.read_text())))
