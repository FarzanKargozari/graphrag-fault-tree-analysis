#!/usr/bin/env python3
"""Build a standalone, presentation-ready HTML deck from ARCHITECTURE.md.

- Prose/tables are rendered with python-markdown (tables, fenced_code, toc).
- ```mermaid``` fences are extracted and emitted as <pre class="mermaid"> with the
  diagram source HTML-escaped, so the browser's parser can't mangle '<br/>', '>=',
  '<=', or '&' before mermaid reads it from textContent.
- mermaid.js is loaded from the jsDelivr CDN (needs internet when viewing). To go
  fully offline, download mermaid.esm.min.mjs next to this file and point the
  import at it.

Usage:  python docs/build_html.py
"""
from __future__ import annotations

import html
import re
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
SRC = HERE / "ARCHITECTURE.md"
OUT = HERE / "ARCHITECTURE.html"

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Noto+Color+Emoji&display=swap');
:root{--fg:#1f2937;--muted:#6b7280;--bg:#ffffff;--side:#0f172a;--accent:#2563eb;--line:#e5e7eb;--code:#f3f4f6;
--emoji:"Apple Color Emoji","Segoe UI Emoji","Segoe UI Symbol","Noto Color Emoji";}
*{box-sizing:border-box;}
html{scroll-behavior:smooth;}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif,var(--emoji);color:var(--fg);background:var(--bg);line-height:1.6;}
#layout{display:flex;align-items:flex-start;}
#toc{position:sticky;top:0;align-self:flex-start;width:288px;min-width:288px;height:100vh;overflow-y:auto;background:var(--side);color:#cbd5e1;padding:22px 18px;font-size:13.5px;}
#toc h2{color:#fff;font-size:14px;letter-spacing:.04em;text-transform:uppercase;margin:0 0 12px;}
#toc a{display:block;color:#cbd5e1;text-decoration:none;padding:5px 8px;border-radius:6px;margin:1px 0;}
#toc a:hover{background:#1e293b;color:#fff;}
#toc a.lvl3{padding-left:22px;font-size:12.5px;color:#94a3b8;}
main{flex:1;max-width:1000px;margin:0 auto;padding:44px 56px 120px;min-width:0;}
h1{font-size:34px;line-height:1.2;margin:0 0 6px;}
h2{font-size:25px;margin:52px 0 14px;padding-bottom:8px;border-bottom:2px solid var(--line);}
h3{font-size:19px;margin:30px 0 10px;}
blockquote{margin:14px 0;padding:12px 18px;background:#eff6ff;border-left:4px solid var(--accent);border-radius:6px;color:#1e3a5f;}
blockquote p{margin:6px 0;}
table{border-collapse:collapse;width:100%;margin:16px 0;font-size:14.5px;}
th,td{border:1px solid var(--line);padding:8px 11px;text-align:left;vertical-align:top;}
th{background:#f8fafc;font-weight:600;}
tr:nth-child(even) td{background:#fcfcfd;}
code{background:var(--code);padding:1.5px 6px;border-radius:5px;font-size:90%;font-family:"SFMono-Regular",Consolas,"Liberation Mono",Menlo,monospace;}
pre.mermaid{background:#fbfdff;border:1px solid var(--line);border-radius:12px;padding:20px;margin:20px 0;text-align:center;overflow-x:auto;}
pre.mermaid svg{max-width:100%;height:auto;}
ul,ol{padding-left:26px;}
li{margin:4px 0;}
hr{border:none;border-top:1px solid var(--line);margin:34px 0;}
a{color:var(--accent);}
.tag{display:inline-block;background:#eef2ff;color:#3730a3;border-radius:999px;padding:2px 10px;font-size:12px;font-weight:600;}
@media print{
  #toc{display:none;}
  main{max-width:none;padding:0 6px;}
  h2{page-break-before:always;border-bottom:2px solid #999;}
  h2:first-of-type{page-break-before:avoid;}
  pre.mermaid{page-break-inside:avoid;border-color:#ccc;}
  blockquote{background:#f2f2f2;}
  a{color:inherit;text-decoration:none;}
}
"""

MERMAID_INIT = """
<script type="module">
  import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
  mermaid.initialize({
    startOnLoad: true,
    theme: 'default',
    securityLevel: 'loose',
    flowchart: { htmlLabels: true, curve: 'basis', nodeSpacing: 45, rankSpacing: 55 },
    themeVariables: { fontFamily: '-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif,"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji"' }
  });
</script>
"""


def main() -> None:
    text = SRC.read_text(encoding="utf-8")

    # 1) pull mermaid fences out before markdown sees them
    blocks: list[str] = []

    def stash(m: re.Match) -> str:
        blocks.append(m.group(1))
        return f"\n\n@@MERMAID_{len(blocks) - 1}@@\n\n"

    text = re.sub(r"```mermaid\n(.*?)```", stash, text, flags=re.S)

    # 2) markdown -> html
    md = markdown.Markdown(
        extensions=["tables", "fenced_code", "sane_lists", "attr_list", "toc"],
        output_format="html5",
    )
    body = md.convert(text)

    # 3) swap placeholders for escaped mermaid blocks
    def unstash(m: re.Match) -> str:
        src = blocks[int(m.group(1))]
        return f'<pre class="mermaid">{html.escape(src, quote=False)}</pre>'

    body = re.sub(r"<p>@@MERMAID_(\d+)@@</p>", unstash, body)

    # 4) build sidebar nav from h2/h3 ids that the toc extension created
    nav = ['<h2>Contents</h2>']
    for tag, _id, label in re.findall(r'<h([23]) id="([^"]+)">(.*?)</h[23]>', body):
        clean = re.sub(r"<[^>]+>", "", label).strip()
        cls = "lvl3" if tag == "3" else "lvl2"
        nav.append(f'<a class="{cls}" href="#{_id}">{clean}</a>')
    nav_html = "\n".join(nav)

    out = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GraphRAG Fault Tree Analysis Backend Architecture</title>
<style>{CSS}</style>
</head>
<body>
<div id="layout">
<nav id="toc">{nav_html}</nav>
<main>{body}</main>
</div>
{MERMAID_INIT}
</body>
</html>
"""
    OUT.write_text(out, encoding="utf-8")
    print(f"wrote {OUT}  ({len(blocks)} diagrams, {len(out)} bytes)")


if __name__ == "__main__":
    main()
