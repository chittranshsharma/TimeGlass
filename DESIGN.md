---
name: Timeglass
description: A dark, evidence-first backend investigation workspace
colors:
  primary: "#99e1cf"
  primary-ground: "#19372f"
  ground: "#101820"
  rail: "#121c26"
  surface: "#16212c"
  surface-raised: "#1c2935"
  border: "#2c3a48"
  border-strong: "#4b5b6b"
  text: "#e6edf4"
  muted: "#a1afbe"
  faint: "#8191a2"
  failure: "#f5a5b0"
  failure-ground: "#39232d"
  caution: "#efc992"
  caution-ground: "#342d22"
typography:
  headline:
    fontFamily: "Public Sans Variable, Segoe UI, sans-serif"
    fontSize: "29px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.035em"
  body:
    fontFamily: "Public Sans Variable, Segoe UI, sans-serif"
    fontSize: "14px"
  data:
    fontFamily: "JetBrains Mono Variable, Consolas, monospace"
    fontSize: "12px"
rounded:
  control: "6px"
  field: "7px"
  panel: "9px"
  tag: "5px"
spacing:
  tight: "8px"
  group: "12px"
  panel: "15px"
  section: "24px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "#142b25"
    rounded: "{rounded.control}"
    padding: "9px 11px"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "9px 11px"
---

# Design System: Timeglass

## Overview

**Creative North Star: "The Evidence Workbench"**

Dark, calm and precise: recorded evidence leads, controls stay compact, and meaningful states remain legible. The user's confirmed dark interface uses clear timelines and adjacent evidence panels rather than decorative dashboards.

The reusable signature is an ordered strip of real actions with selected or retained events made explicit. Public Sans carries human interpretation; JetBrains Mono carries structured payloads, identifiers and measurements. Fonts are self-hosted.

**Key Characteristics:** evidence-first, restrained color, compact controls, layered slate surfaces, responsive stacking.

## Colors

### Primary

Pale teal identifies the primary replay action, positive readiness and selection accents. Its darker ground holds readable status labels.

### Secondary

Rose identifies an observed failure; amber identifies incomplete or unavailable state. Text labels accompany both.

### Neutral

Blue-charcoal ground, slate surfaces and cool-white text form a tonal hierarchy. Muted text remains readable; subtle borders distinguish panels without shadows.

**The Evidence Rule.** Color indicates state, never a fabricated result.

## Typography

Public Sans is the interface face. Headings use the recorded headline scale; controls and metadata use smaller12px/11px roles. JetBrains Mono is reserved for code, paths, IDs, status codes and timing. Long narrative copy uses comfortable line spacing; JSON panes scroll rather than widening the page.

**The Two Voices Rule.** Human interpretation uses sans; executable or measured evidence uses mono.

## Layout

Desktop uses a204px navigation rail,224px capture list and flexible investigation area. The main work area splits timeline and inspector. At1250px the evidence stacks; at1000px navigation moves to the top; at720px the capture list stacks. At450px controls wrap for phone widths. Spacing groups use the frontmatter scale; actual rows remain66px for virtualization.

## Elevation & Depth

Depth is tonal, with one-pixel boundaries and no ornamental shadows. Selection uses a distinct slate-teal surface. Focus uses a visible2px ring, not a glow. Reduced-motion preferences disable nonessential animation.

## Shapes

Compact rounded controls, modest panel corners and small status labels. Rectangular action cells preserve chronological order. Lucide supplies a consistent line-icon system; icons do not replace control names.

## Components

### Buttons

Primary teal is reserved for the immediate workflow action. Secondary controls use the surface with a visible border. Hover changes surface/border; disabled states remain explicit. Focus is keyboard-visible. Mobile controls wrap, retaining full labels.

### Inputs

Dark ground, strong boundary, muted placeholder, teal caret and visible focus. Search and provider selectors have accessible labels. Provider key fields are never rendered in the browser.

### Navigation

Text-and-icon navigation uses a slate-teal selected surface. Radix tabs handle investigation views; the location hash preserves event/view selection.

### Timeline and evidence

Virtualized66px action rows pair method/path with actual timing and response status. Selected rows update the adjacent JSON inspector. Reduction compares actual retained/removed actions. The inspector uses text-only syntax coloring and separate request/response/replay controls.

### Status tags

Compact labels combine color with plain language. Unavailable Docker and disabled AI are conditions, not false errors. AI facts, hypotheses and missing evidence remain separate.

## Do's and Don'ts

- Do preserve visible focus, full action labels and responsive stacking.
- Do render recorded measurements and explicit unavailable states.
- Do keep payloads and model output as untrusted text.
- Don't communicate outcomes through color alone.
- Don't add fabricated metrics or decorative evidence.
- Don't route local inference to a cloud provider automatically.
