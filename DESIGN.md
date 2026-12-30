---
name: Timeglass
description: A dark workspace where a recording narrows to the steps that matter
colors:
  primary: "#99e1cf"
  primary-ground: "#19372f"
  ground: "#101820"
  surface: "#16212c"
  surface-raised: "#1c2935"
  border: "#2c3a48"
  border-strong: "#4b5b6b"
  text: "#e6edf4"
  muted: "#a1afbe"
  failure: "#f5a5b0"
  failure-ground: "#39232d"
  evidence: "#efc992"
  evidence-ground: "#342d22"
typography:
  headline:
    fontFamily: "Public Sans Variable, Segoe UI, sans-serif"
    fontSize: "28px"
    fontWeight: 650
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  body:
    fontFamily: "Public Sans Variable, Segoe UI, sans-serif"
    fontSize: "15px"
  data:
    fontFamily: "JetBrains Mono Variable, Consolas, monospace"
    fontSize: "13px"
rounded:
  control: "6px"
  menu: "8px"
  tag: "4px"
spacing:
  tight: "8px"
  group: "12px"
  panel: "16px"
  section: "28px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "#142b25"
    rounded: "{rounded.control}"
    padding: "8px 16px"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "8px 16px"
---

# Design System: Timeglass

## Overview

**The hourglass is the product.** A long recording enters at the top, checks remove what does not matter, the smallest confirmed set sits at the neck, and it widens again into proof: the broken version and the fixed one. It is the only large visual element. Everything else is quieter than it.

**The Evidence Rule.** Every block, strand, number and colour comes from a job that ran. An empty part of the glass says what will appear there; it never previews a result.

## Colours

Each colour keeps one meaning, and an icon or words always accompany it.

| Colour | Meaning |
|---|---|
| Sand `#efc992` | Steps that matter |
| Rose `#f5a5b0` | The failure |
| Teal `#99e1cf` | Passing, and the one main button |
| Slate | Everything not yet known, or removed (dashed) |

Caution is a neutral notice with an icon. It has no colour of its own.

## Typography

Public Sans for everything people read. JetBrains Mono only for code, routes and raw data. Sentence case everywhere. Text is never smaller than 12px, and controls are at least 44px high.

## Layout

A thin top bar, a 264px recording list and one investigation column. The list moves below the investigation at 1080px. Grids become one column at 720px. The page never scrolls sideways at 390px: the hourglass puts more steps in each block instead.

One main button per recording always offers the next useful step. Less common actions are in a menu beside it.

## The hourglass

- One row per time the example got shorter, at most six; the middle collapses into "2 more rounds".
- A strand joins each surviving step to itself in the next row. A thicker strand carries more steps.
- Neighbouring steps with the same route share a block. The failing step always has its own.
- Steps are real buttons, and groups open a native popover. The drawing behind them is hidden from screen readers, and a written list describes every check.
- A dashed block in the last row was left out in the check being shown.

## Motion

Motion only shows a real change: rows arrive, strands pour, removed steps fall. With reduced motion, the final state appears at once.

## Do and don't

- Do explain what a check showed: "Without steps 5 and 6, the bug disappears. They stay for now."
- Do keep payloads and model output as untrusted text.
- Don't rely on colour alone.
- Don't use all-caps labels, invented metrics, or decoration that carries no data.
- Don't send local work to a cloud service automatically.
