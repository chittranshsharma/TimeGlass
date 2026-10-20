# Investigation dashboard

Mode: operate. Target: `apps/web/src/App.tsx`. User-confirmed dark interface, clear timelines and evidence panels. React/TypeScript stack is fixed by the implementation plan.

## Direction contract

THESIS: A developer follows recorded evidence from incident to reduced test in one investigation workspace. The timeline and selected request remain the primary content; no marketing hero or decorative metric grid.

OWN-WORLD: Dark blue-charcoal shell, slate work surfaces, readable cool-white text, restrained teal selection, amber for incomplete state, rose for an observed invariant violation. Public Sans for controls and text; monospace only for payloads, paths, IDs and measurements. Contact-sheet discipline lends consistent event cells and a clear retained/removed comparison.

STORY: Select a real captured example, inspect its requests, reproduce the defect, reduce it, verify the fixed revision and download a regression bundle. AI is explicitly optional.

FIRST VIEWPORT: A compact product rail, searchable capture list, investigation title and action bar. Main work area splits a chronological event table from a selected-event JSON inspector. A reduction view shows retained actions against the original sequence. At narrow widths, list and evidence stack without horizontal page overflow.

FORM: User-pinned dark investigation workspace; grounded source family 6, contact-sheet comparison, restricted to density, palette, type and retained-event signature. seed: 5ffc5e92. Signature interaction: selecting an event synchronizes its payload and reference links; reduction visually removes irrelevant cells using actual results. Respect reduced motion.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
