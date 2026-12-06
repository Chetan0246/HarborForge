#!/usr/bin/env python3
"""Build the 10-slide HarborForge submission deck."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "HarborForge_10_Slides.pptx"

BG = RGBColor(7, 14, 27)
PANEL = RGBColor(15, 27, 46)
PANEL_2 = RGBColor(20, 37, 61)
WHITE = RGBColor(244, 248, 255)
MUTED = RGBColor(164, 181, 204)
CYAN = RGBColor(39, 211, 255)
GREEN = RGBColor(60, 230, 139)
AMBER = RGBColor(255, 180, 84)
RED = RGBColor(255, 107, 129)
LINE = RGBColor(49, 71, 99)
FONT = "DejaVu Sans"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def rgb(hex_value: str) -> RGBColor:
    value = hex_value.lstrip("#")
    return RGBColor(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def text(slide, value, x, y, w, h, size=20, color=WHITE, bold=False, align=PP_ALIGN.LEFT, font=FONT):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = value
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def bullets(slide, items, x, y, w, h, size=16, color=WHITE, gap=8):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    for index, item in enumerate(items):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = f"•  {item}"
        paragraph.space_after = Pt(gap)
        paragraph.font.name = FONT
        paragraph.font.size = Pt(size)
        paragraph.font.color.rgb = color
    return box


def rect(slide, x, y, w, h, fill=PANEL, line=LINE, radius=True):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.color.rgb = line
    shape.line.width = Pt(1)
    if radius:
        try:
            shape.adjustments[0] = 0.08
        except Exception:
            pass
    return shape


def circle(slide, label, x, y, size, fill=CYAN, text_color=BG):
    shape = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(size), Inches(size))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    frame = shape.text_frame
    frame.clear()
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    run = paragraph.add_run()
    run.text = label
    run.font.name = FONT
    run.font.size = Pt(16)
    run.font.bold = True
    run.font.color.rgb = text_color
    return shape


def line(slide, x1, y1, x2, y2, color=LINE, width=1.5):
    shape = slide.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    shape.line.color.rgb = color
    shape.line.width = Pt(width)
    return shape


def background(slide, number):
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = BG
    text(slide, "HARBORFORGE", 0.7, 7.05, 3.5, 0.25, size=9, color=MUTED, bold=True)
    text(slide, f"{number:02d} / 10", 11.85, 7.05, 0.8, 0.25, size=9, color=MUTED, align=PP_ALIGN.RIGHT)
    line(slide, 0.7, 6.93, 12.63, 6.93, LINE, 0.8)


def header(slide, kicker, title, subtitle=None):
    text(slide, kicker.upper(), 0.75, 0.55, 6, 0.3, size=10, color=CYAN, bold=True)
    text(slide, title, 0.75, 0.93, 11.8, 0.75, size=31, bold=True)
    if subtitle:
        text(slide, subtitle, 0.78, 1.63, 11.4, 0.5, size=14, color=MUTED)


def pill(slide, value, x, y, w, color=CYAN, fill=PANEL_2):
    shape = rect(slide, x, y, w, 0.36, fill=fill, line=color)
    text(slide, value, x + 0.12, y + 0.08, w - 0.24, 0.2, size=10, color=color, bold=True)


def metric(slide, value, label, x, y, w, color=CYAN, size=32):
    rect(slide, x, y, w, 1.45, fill=PANEL, line=color)
    text(slide, value, x + 0.2, y + 0.18, w - 0.4, 0.65, size=size, color=color, bold=True)
    text(slide, label, x + 0.2, y + 0.95, w - 0.4, 0.3, size=11, color=MUTED)


# Data
metrics = json.loads((ROOT / "docs" / "metrics.json").read_text())
conn = sqlite3.connect(ROOT / "factory_ledger.db")
conn.row_factory = sqlite3.Row
by_model = [dict(row) for row in conn.execute(
    "SELECT model, COUNT(*) calls, COALESCE(SUM(prompt_tokens),0) prompt_tokens, "
    "COALESCE(SUM(completion_tokens),0) completion_tokens, "
    "COALESCE(SUM(total_tokens),0) total_tokens, COALESCE(SUM(cost_usd),0) cost_usd, "
    "COALESCE(SUM(latency_ms),0) latency_ms FROM llm_calls GROUP BY model ORDER BY calls DESC"
)]
conn.close()

task_specs = [
    ("param_types", "duration-param-type", "Duration parameter type"),
    ("command_routing", "group-subcommand-aliases", "Command aliases"),
    ("option_parsing", "key-value-option", "Repeatable KEY=VALUE options"),
    ("help_formatting", "helpformatter-bullet-list", "Bullet-list rendering"),
    ("shell_completion", "completion-class-registry-snapshot", "Completion registry snapshot"),
]

# 1 Title
slide = prs.slides.add_slide(BLANK)
background(slide, 1)
text(slide, "INNODATA AI HACKATHON  •  TRACK 1", 0.8, 0.75, 8, 0.35, size=11, color=CYAN, bold=True)
text(slide, "HarborForge", 0.75, 1.25, 9.5, 1.25, size=58, bold=True)
text(slide, "A live, verifiable task factory for pallets/click", 0.8, 2.6, 10.5, 0.55, size=22, color=MUTED)
line(slide, 0.8, 3.4, 6.4, 3.4, CYAN, 2.5)
text(slide, "One prompt → one isolated worktree → one Harbored, tested, mutation-proof task.", 0.8, 3.72, 10.9, 0.55, size=16, color=WHITE)
pills = [("5/5 LIVE TASKS", 0.8, GREEN), ("nop 0.0", 2.85, CYAN), ("oracle 1.0", 4.55, CYAN), ("15/15 MUTANTS", 6.5, AMBER), ("2,434 BASELINE", 8.85, GREEN)]
for label, x, color in pills:
    pill(slide, label, x, 4.65, 1.8, color=color)
text(slide, "github.com/Chetan0246/HarborForge", 0.8, 6.25, 6, 0.35, size=12, color=MUTED)
text(slide, "Harbor 0.25.x  •  Click 8.5.1  •  DeepSeek V4.1 Flash + GLM-5.3", 7.1, 6.25, 5.4, 0.35, size=10, color=MUTED, align=PP_ALIGN.RIGHT)

# 2 Problem
slide = prs.slides.add_slide(BLANK)
background(slide, 2)
header(slide, "The problem", "Harbor tasks are expensive to invent and easy to fake", "Teams can produce files. Producing evidence that the task is real, discriminating, and regression-safe is the hard part.")
cards = [
    ("Authoring", "Hand-written tasks drift from the upstream API and silently become bug-fix prompts.", RED),
    ("Validation", "Oracle-only checks reward tests that never fail on the base commit.", AMBER),
    ("Regression", "A task can pass its own tests while breaking unrelated Click behavior.", CYAN),
]
for index, (title_, body, color) in enumerate(cards):
    x = 0.75 + index * 4.05
    rect(slide, x, 2.5, 3.65, 2.35, fill=PANEL, line=color)
    circle(slide, str(index + 1), x + 0.25, 2.78, 0.42, fill=color)
    text(slide, title_, x + 0.25, 3.36, 3.1, 0.35, size=18, bold=True)
    text(slide, body, x + 0.25, 3.85, 3.1, 0.8, size=12, color=MUTED)
rect(slide, 0.75, 5.25, 11.9, 1.1, fill=rgb("0D2A34"), line=GREEN)
text(slide, "HarborForge turns task creation into a reproducible pipeline with four independent proof gates.", 1.05, 5.55, 11.2, 0.43, size=17, color=WHITE, bold=True)

# 3 Solution
slide = prs.slides.add_slide(BLANK)
background(slide, 3)
header(slide, "The solution", "Design → Build → Package → Prove", "A live LLM produces the feature and tests. Harbor and AST mutation testing decide whether the task survives.")
steps = [
    ("1", "Design", "Feature Architect returns one scoped feature spec and acceptance criteria.", CYAN),
    ("2", "Build", "Reference Builder writes patch + pytest suite in an isolated git worktree.", GREEN),
    ("3", "Package", "Standalone Harbor task with pinned Click source, wheelhouse, shims, and full P2P manifest.", AMBER),
    ("4", "Prove", "nop, oracle, 3 AST mutants, and full upstream regression must all pass.", RED),
]
for index, (num, title_, body, color) in enumerate(steps):
    x = 0.75 + index * 3.05
    rect(slide, x, 2.45, 2.72, 3.15, fill=PANEL, line=color)
    circle(slide, num, x + 0.2, 2.68, 0.45, fill=color)
    text(slide, title_, x + 0.2, 3.3, 2.25, 0.38, size=18, bold=True)
    text(slide, body, x + 0.2, 3.78, 2.25, 1.45, size=11, color=MUTED)
text(slide, "No task enters output_tasks/ until all four phases succeed.", 0.8, 5.95, 11.5, 0.45, size=17, color=GREEN, bold=True)

# 4 Architecture
slide = prs.slides.add_slide(BLANK)
background(slide, 4)
header(slide, "Architecture", "Live generation behind a hard security boundary", "The model is untrusted. Generated code runs in bwrap. Packaging and grading use only pinned, offline inputs.")
boxes = [
    ("OpenCode API", "DeepSeek V4.1 Flash\nGLM-5.3 fallback"),
    ("Architect", "Feature spec\nacceptance criteria"),
    ("Builder", "Patch + tests\ngit worktree"),
    ("Packager", "Docker + wheelhouse\noffline shims"),
    ("Validator", "Harbor + mutants\nfull baseline"),
]
for index, (title_, body) in enumerate(boxes):
    x = 0.65 + index * 2.52
    rect(slide, x, 2.55, 2.15, 1.4, fill=PANEL_2, line=CYAN if index < 3 else GREEN)
    text(slide, title_, x + 0.15, 2.76, 1.85, 0.3, size=15, bold=True)
    text(slide, body, x + 0.15, 3.18, 1.85, 0.55, size=10, color=MUTED)
    if index < len(boxes) - 1:
        line(slide, x + 2.15, 3.25, x + 2.5, 3.25, CYAN, 1.1)
rect(slide, 0.75, 4.55, 6.2, 1.45, fill=rgb("10243A"), line=AMBER)
text(slide, "bwrap execution boundary", 1.0, 4.78, 4.5, 0.3, size=16, bold=True, color=AMBER)
text(slide, "no network  •  temporary HOME  •  read-only host  •  writable worktree only", 1.0, 5.25, 5.7, 0.45, size=11, color=MUTED)
rect(slide, 7.15, 4.55, 5.35, 1.45, fill=rgb("10243A"), line=GREEN)
text(slide, "Offline task environment", 7.4, 4.78, 4.7, 0.3, size=16, bold=True, color=GREEN)
text(slide, "Python 3.12 + Click 8.5.1 + exact wheelhouse + git/less shims", 7.4, 5.25, 4.85, 0.45, size=11, color=MUTED)

# 5 Tasks
slide = prs.slides.add_slide(BLANK)
background(slide, 5)
header(slide, "Live task portfolio", "Five orthogonal Click subsystems", "Every task was generated through the OpenCode API and validated from the same pinned base commit.")
headers = ["Subsystem", "Task slug", "Feature"]
col_x = [0.75, 3.0, 7.1]
for x, value in zip(col_x, headers):
    text(slide, value.upper(), x, 2.35, 3.8, 0.25, size=9, color=MUTED, bold=True)
for index, (subsystem, slug, feature) in enumerate(task_specs):
    y = 2.75 + index * 0.7
    rect(slide, 0.75, y - 0.08, 11.85, 0.55, fill=PANEL if index % 2 == 0 else PANEL_2, line=LINE)
    text(slide, subsystem, 0.95, y + 0.04, 1.9, 0.28, size=11, color=CYAN, bold=True)
    text(slide, slug, 3.0, y + 0.04, 3.9, 0.28, size=10, color=WHITE)
    text(slide, feature, 7.1, y + 0.04, 4.9, 0.28, size=10, color=MUTED)
text(slide, "Each package carries all 2,459 regression nodes and one isolated 8–15-test feature suite.", 0.8, 6.15, 11.5, 0.35, size=13, color=GREEN, bold=True)

# 6 Gates
slide = prs.slides.add_slide(BLANK)
background(slide, 6)
header(slide, "Validation matrix", "The task is not accepted because it looks right. It is accepted because every gate passes.", None)
metric(slide, "5/5", "nop = 0.0", 0.75, 2.15, 2.75, CYAN)
metric(slide, "5/5", "oracle = 1.0", 3.75, 2.15, 2.75, GREEN)
metric(slide, "15/15", "AST mutants killed", 6.75, 2.15, 2.75, AMBER)
metric(slide, "2,434", "full baseline passes", 9.75, 2.15, 2.75, GREEN)
rect(slide, 0.75, 4.0, 11.85, 1.95, fill=PANEL, line=LINE)
text(slide, "PER-TASK EVIDENCE", 0.98, 4.22, 3, 0.25, size=9, color=MUTED, bold=True)
items = [
    "nop 0.0  •  oracle 1.0  •  3/3 mutants",
    "2,459 P2P nodes in every task",
    "2,434 passed / 0 failed / 24 skipped / 1 xfailed",
]
for index, value in enumerate(items):
    text(slide, value, 0.98, 4.62 + index * 0.38, 10.8, 0.28, size=12, color=WHITE if index < 2 else GREEN)
text(slide, "The full baseline is executed on the oracle patch, not inferred from the oracle reward.", 0.8, 6.2, 11.4, 0.3, size=11, color=MUTED)

# 7 Telemetry
slide = prs.slides.add_slide(BLANK)
background(slide, 7)
header(slide, "Telemetry", "39 live model calls, fully accounted", "Exact values exported from factory_ledger.db. Cost is provider-reported; no estimated pricing is invented.")
metric(slide, f"{metrics['llm_calls']}", "LLM calls", 0.75, 2.05, 1.85, CYAN, size=26)
metric(slide, f"{metrics['tokens']['prompt']:,}", "prompt tokens", 2.8, 2.05, 2.2, WHITE, size=20)
metric(slide, f"{metrics['tokens']['completion']:,}", "completion tokens", 5.25, 2.05, 2.2, WHITE, size=20)
metric(slide, f"{metrics['tokens']['total']:,}", "total tokens", 7.7, 2.05, 2.35, CYAN, size=20)
metric(slide, f"{metrics['latency_ms']:,} ms", "latency", 10.3, 2.05, 2.15, AMBER, size=16)
text(slide, "CALLS BY PROVIDER", 0.9, 3.9, 4, 0.25, size=9, color=MUTED, bold=True)
max_calls = max(row["calls"] for row in by_model)
for index, row in enumerate(by_model):
    y = 4.35 + index * 0.9
    color = CYAN if "deepseek" in row["model"] else AMBER
    text(slide, row["model"], 0.9, y, 3.8, 0.3, size=10, color=WHITE, bold=True)
    width = 4.6 * row["calls"] / max_calls
    rect(slide, 4.8, y + 0.03, 4.6, 0.22, fill=rgb("0A1728"), line=LINE, radius=False)
    rect(slide, 4.8, y + 0.03, width, 0.22, fill=color, line=color, radius=False)
    text(slide, f"{row['calls']} calls  •  {row['total_tokens']:,} tokens", 9.7, y, 3.0, 0.3, size=10, color=MUTED)
text(slide, f"Recorded provider cost: ${metrics['cost_usd']:.2f}", 0.9, 6.2, 6, 0.3, size=11, color=GREEN, bold=True)

# 8 Security
slide = prs.slides.add_slide(BLANK)
background(slide, 8)
header(slide, "Safety & reproducibility", "Two boundaries make the result trustworthy", "The generator never runs untrusted code directly on the host, and grading never depends on network access.")
panels = [
    ("bwrap", "Generated tests execute with network disabled, temporary HOME, and read-only host paths.", CYAN),
    ("Offline wheelhouse", "Exact pytest, setuptools, flit_core, and dependency wheels install with --no-index.", GREEN),
    ("Pinned source", "Click 8.5.1 at cf19179e…6fb1. Same base for every task and baseline check.", AMBER),
    ("No-network verifier", "Harbor verifier runs with network_mode = \"no-network\". Task tests need no credentials.", RED),
]
for index, (title_, body, color) in enumerate(panels):
    x = 0.75 + (index % 2) * 6.05
    y = 2.4 + (index // 2) * 1.9
    rect(slide, x, y, 5.65, 1.55, fill=PANEL, line=color)
    circle(slide, "✓", x + 0.25, y + 0.3, 0.38, fill=color, text_color=BG)
    text(slide, title_, x + 0.85, y + 0.28, 4.3, 0.3, size=16, bold=True, color=color)
    text(slide, body, x + 0.85, y + 0.72, 4.35, 0.62, size=11, color=MUTED)
text(slide, "A judge can rebuild the exact task environment without factory state or network access.", 0.8, 6.15, 11.3, 0.35, size=13, color=WHITE, bold=True)

# 9 Evidence
slide = prs.slides.add_slide(BLANK)
background(slide, 9)
header(slide, "Evidence", "Everything needed to reproduce and inspect", "The deck is a summary. The repository contains the raw proof.")
rect(slide, 0.75, 2.35, 6.05, 3.6, fill=rgb("07111F"), line=CYAN)
terminal = [
    "$ harborforge generate --count 5",
    "  live OpenCode → 5 task packages",
    "$ harborforge validate output_tasks/<task>",
    "  nop 0.0  •  oracle 1.0  •  3/3 mutants",
    "  baseline 2,434 passed / 0 failed",
    "$ python scripts/audit_tasks.py",
    "  PASS  •  5 tasks  •  5 subsystems",
]
for index, value in enumerate(terminal):
    color = GREEN if value.startswith("  ") and ("PASS" in value or "passed" in value or "0.0" in value or "1.0" in value) else MUTED if value.startswith("  ") else CYAN
    text(slide, value, 1.0, 2.62 + index * 0.42, 5.55, 0.3, size=10 if index else 11, color=color, font="DejaVu Sans Mono")
rect(slide, 7.1, 2.35, 5.45, 3.6, fill=PANEL, line=GREEN)
artifacts = [
    ("output_tasks/", "5 complete Harbor packages"),
    ("factory_ledger.db", "runs, attempts, LLM and mutation telemetry"),
    ("docs/VALIDATION.md", "latest matrix + full failure history"),
    ("docs/AUDIT.md", "structural, leakage, security audit"),
    ("TECHNICAL_EXPLANATION.md", "architecture and failure modes"),
]
for index, (path, body) in enumerate(artifacts):
    y = 2.62 + index * 0.58
    text(slide, path, 7.4, y, 2.5, 0.25, size=10, color=GREEN, bold=True)
    text(slide, body, 9.9, y, 2.35, 0.25, size=9, color=MUTED)
text(slide, "Repository: github.com/Chetan0246/HarborForge", 0.8, 6.2, 9, 0.3, size=12, color=CYAN, bold=True)

# 10 Outcome
slide = prs.slides.add_slide(BLANK)
background(slide, 10)
header(slide, "What this unlocks", "A benchmark flywheel, not a one-off demo", "The same pipeline can add new subsystems, stronger mutants, and harder behavioral tasks without losing the proof chain.")
left = [
    "Task quality becomes measurable: nop, oracle, mutants, baseline.",
    "Live generation is traceable: model, tokens, latency, repair history.",
    "Judges can rebuild offline: wheelhouse + pinned source + no-network verifier.",
]
bullets(slide, left, 0.8, 2.35, 6.3, 2.3, size=14, color=WHITE, gap=14)
rect(slide, 7.35, 2.35, 5.2, 2.55, fill=rgb("0C2635"), line=GREEN)
text(slide, "THE ONE-LINE PROOF", 7.65, 2.58, 4.6, 0.25, size=9, color=GREEN, bold=True)
text(slide, "5 live tasks.\n0.0 nop / 1.0 oracle.\n15/15 mutants.\n2,434/2,434 baseline.", 7.65, 2.95, 4.45, 1.55, size=18, bold=True)
text(slide, "Next: expand to more Click subsystems and adversarial repair tasks.", 0.8, 5.25, 11.5, 0.4, size=15, color=MUTED)
pill(slide, "THANK YOU", 0.8, 6.0, 2.2, color=CYAN)
text(slide, "HarborForge  •  Innodata AI Hackathon  •  Track 1", 3.3, 6.08, 7, 0.3, size=11, color=MUTED)

prs.save(OUT)
print(OUT)
