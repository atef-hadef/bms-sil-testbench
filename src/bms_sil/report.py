"""Traceability report: which test verifies which requirement."""

import html
import tomllib
from pathlib import Path

STYLE = """
body{font:15px/1.5 system-ui,sans-serif;color:#1b1f24;
max-width:1000px;margin:2rem auto;padding:0 1rem}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:.5rem;vertical-align:top;
border-bottom:1px solid #d8dee4}code{font-size:.85em}.passed{color:#1a7f37}.failed{color:#cf222e}
.missing{color:#9a6700}li{list-style:none}ul{margin:0;padding:0}
"""


def load_requirements(path: Path) -> dict[str, dict[str, str]]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def verdict(outcomes: dict[str, str]) -> str:
    if not outcomes:
        return "missing"
    return "passed" if set(outcomes.values()) == {"passed"} else "failed"


def render(requirements: dict, results: dict[str, dict[str, str]]) -> str:
    """`results` maps a requirement to its tests and their outcome."""
    rows = []
    for req, spec in requirements.items():
        tests = results.get(req, {})
        status = verdict(tests)
        items = "".join(
            f'<li class="{outcome}"><code>{html.escape(name)}</code></li>'
            for name, outcome in sorted(tests.items())
        )
        rows.append(
            f"<tr><td><b>{req}</b><br>{html.escape(spec['title'])}</td>"
            f"<td>{html.escape(spec['text'])}</td>"
            f'<td class="{status}"><b>{status}</b></td><td><ul>{items}</ul></td></tr>'
        )
    passed = sum(verdict(results.get(req, {})) == "passed" for req in requirements)
    return (
        '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Traceability</title>'
        f"<style>{STYLE}</style><h1>Requirements traceability</h1>"
        f"<p>{passed} of {len(requirements)} requirements verified.</p>"
        "<table><tr><th>Requirement</th><th>Text</th><th>Verdict</th><th>Tests</th></tr>"
        + "".join(rows)
        + "</table></html>"
    )
