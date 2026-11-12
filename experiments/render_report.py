"""Render the Markdown report to a print-ready HTML file."""

from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "report" / "final_report.md"
TARGET = ROOT / "report" / "final_report.html"


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(
        r"`([^`]+)`",
        lambda match: f"<code>{match.group(1)}</code>",
        text,
    )
    text = re.sub(
        r"\*\*([^*]+)\*\*",
        lambda match: f"<strong>{match.group(1)}</strong>",
        text,
    )
    text = re.sub(
        r"\*([^*]+)\*",
        lambda match: f"<em>{match.group(1)}</em>",
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        lambda match: (
            f'<a href="{match.group(2)}">{match.group(1)}</a>'
        ),
        text,
    )
    return text


def table_html(lines: list[str]) -> str:
    rows = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(cells)
    header = rows[0]
    body = rows[2:]
    output = ["<table>", "<thead><tr>"]
    for index, cell in enumerate(header):
        align = ""
        if index < len(rows[1]):
            marker = rows[1][index]
            if marker.endswith(":") and marker.startswith(":"):
                align = ' style="text-align:center"'
            elif marker.endswith(":"):
                align = ' style="text-align:right"'
        output.append(f"<th{align}>{inline(cell)}</th>")
    output.append("</tr></thead><tbody>")
    for row in body:
        output.append("<tr>")
        for index, cell in enumerate(row):
            align = ""
            if index < len(rows[1]):
                marker = rows[1][index]
                if marker.endswith(":") and marker.startswith(":"):
                    align = ' style="text-align:center"'
                elif marker.endswith(":"):
                    align = ' style="text-align:right"'
            output.append(f"<td{align}>{inline(cell)}</td>")
        output.append("</tr>")
    output.append("</tbody></table>")
    return "\n".join(output)


def convert(markdown: str) -> str:
    lines = markdown.splitlines()
    out: list[str] = []
    paragraph: list[str] = []
    index = 0

    def flush_paragraph() -> None:
        if paragraph:
            out.append(f"<p>{inline(' '.join(paragraph))}</p>")
            paragraph.clear()

    while index < len(lines):
        line = lines[index].rstrip()
        if not line:
            flush_paragraph()
            index += 1
            continue
        if line.startswith("# "):
            flush_paragraph()
            out.append(f"<h1>{inline(line[2:])}</h1>")
            index += 1
            continue
        if line.startswith("## "):
            flush_paragraph()
            out.append(f"<h2>{inline(line[3:])}</h2>")
            index += 1
            continue
        if line.startswith("|"):
            flush_paragraph()
            table_lines = []
            while index < len(lines) and lines[index].startswith("|"):
                table_lines.append(lines[index])
                index += 1
            out.append(table_html(table_lines))
            continue
        if re.match(r"^\d+\. ", line):
            flush_paragraph()
            items = []
            while index < len(lines) and re.match(r"^\d+\. ", lines[index]):
                items.append(
                    "<li>"
                    + inline(re.sub(r"^\d+\. ", "", lines[index]))
                    + "</li>"
                )
                index += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        if line.startswith("- "):
            flush_paragraph()
            items = []
            while index < len(lines) and lines[index].startswith("- "):
                items.append("<li>" + inline(lines[index][2:]) + "</li>")
                index += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        paragraph.append(line.strip())
        index += 1

    flush_paragraph()
    return "\n".join(out)


def main() -> None:
    body = convert(SOURCE.read_text(encoding="utf-8"))
    body = body.replace(
        "<p><strong>Table ", '<p class="table-caption"><strong>Table '
    )
    TARGET.write_text(
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>The Relay report</title>
<style>
@page { size: A4; margin: 9mm 11mm 8mm 11mm; }
* { box-sizing: border-box; }
body { margin: 0; color: #111; font-family: "Segoe UI", Arial, sans-serif;
       font-size: 8.1pt; line-height: 1.16; }
h1 { margin: 0 0 3pt 0; font-size: 14pt; line-height: 1.08; }
h2 { margin: 5pt 0 1.5pt 0; font-size: 9.6pt; line-height: 1.1;
     break-after: avoid; }
p { margin: 0 0 2.4pt 0; text-align: justify; }
p.table-caption { break-after: avoid; }
ul, ol { margin: 1pt 0 4pt 15pt; padding: 0; }
li { margin: 0 0 1.5pt 0; }
table { width: 100%; border-collapse: collapse; margin: 2pt 0 5pt 0;
        font-size: 7.2pt; line-height: 1.12; break-inside: avoid; }
th, td { border: 0.5pt solid #777; padding: 1.5pt 2.2pt; vertical-align: top; }
th { background: #e8e8e8; font-weight: 600; }
code { font-family: Consolas, monospace; font-size: 8pt; }
a { color: #0b5394; text-decoration: none; }
</style>
</head>
<body>
"""
        + body
        + "\n</body>\n</html>\n",
        encoding="utf-8",
    )
    print(TARGET)


if __name__ == "__main__":
    main()
