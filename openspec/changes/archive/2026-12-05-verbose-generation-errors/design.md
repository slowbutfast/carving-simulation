---
name: "Windows XP Luna Studio (4-DOF Wax Carver), unchanged tokens"
colors:
  primary: "#0058ee"
  secondary: "#3e8e18"
  background: "#3a6ea5"
  surface: "#ece9d8"
  text:
    primary: "#222222"
    muted: "#555555"
  border: "#918e82"
  status:
    success: "#3e8e18"
    warning: "#f59e0b"
    error: "#e81123"
typography:
  fontFamily:
    sans: "Tahoma, Segoe UI, sans-serif"
    mono: "var(--font-code)"
  scale:
    h1: "12px, weight 700 (title bar)"
    h2: "11px, weight 700"
    body: "11px, weight 400"
    caption: "10px, weight 400 (.diag rows)"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
rounded:
  sm: "4px"
  md: "8px"
  lg: "16px"
  full: "9999px"
---

## 1. Visual Overview & Philosophy

- **Aesthetic Tone**: unchanged. The dense Windows XP Luna studio from `xp-ui-overhaul`. More text appears in the existing diagnostics list; no new chrome is added.
- **Target Surfaces**: the sidebar `.diagnostics` list and the `#status-state`/`#status-text` cells.
- **Visual References**: the existing `.diag`, `.diag.error`, `.diag.warning` and `.diag code` rules in `static/xp.css`.

---

## 2. Color System & Contrast Rationale

No new colors. Context lines use the existing muted text on `surface-inset`.

| Token Name | Hex Value | Semantic Role | Background Pair | Contrast Ratio | WCAG Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `on-surface` | `#222222` | Diagnostic message | `surface-inset #f0ede0` | 14.0:1 | **PASS (AAA)** |
| `on-surface-muted` | `#555555` | Context line, traceback | `surface-inset #f0ede0` | 6.5:1 | **PASS (AA)** |
| `close-hover` | `#e81123` | Error left border (non-text) | `surface-inset` | 4.2:1 | **PASS (3:1 UI)** |

---

## 3. Typography Hierarchy

| Level | Font Family | Size | Weight | Line Height | Intended Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `Code` | Mono (`--font-code`) | `10px` | `400` | `1.25` | Diagnostic code (existing) |
| `Body` | Tahoma | `10px` | `400` | `1.25` | Message (existing) |
| `Context` | Mono | `10px` | `400` | `1.25` | New context line: `stage · joints i–j · r … θ … h … φ …` |
| `Trace` | Mono | `9px` | `400` | `1.2` | Traceback block, `white-space: pre-wrap` |

---

## 4. Component Anatomy & States

### Component: Diagnostic row (`.diag`), extended

- **Placement**: unchanged, inside `.diagnostics`.
- **Structure**: `<code>` (code plus `xN`), a line break, the message text, then an optional `.diag-context` line (muted mono). The traceback row is a `.diag.error` row whose body is a `<pre class="diag-trace">`.
- **States**:
  - **Default**: as today.
  - **Hover / Active / Focus**: none. The rows are not interactive, and the text stays selectable for copying.
  - **Disabled**: n/a.
- `.diag-trace` has `max-height: 120px; overflow: auto`, so a traceback can't push the panel's other rows out of view.

### Component: Collision row

The same `.diag.error` row. The message reads `Worker SDF collision at frame N (body) · <stage> · r … θ … h … φ … · sdf -0.80`.

---

## 5. Responsive Layout & Breakpoints

| Viewport | Breakpoint | Layout Pattern | Navigation / Sizing Rules |
| :--- | :--- | :--- | :--- |
| **Mobile** | `< 900px` | Existing stacked sidebar | Context lines wrap (`overflow-wrap: anywhere`) and don't widen the panel |
| **Desktop** | `≥ 900px` | Existing sidebar | Unchanged |

---

## 6. Interaction, Motion & Sound

- **Transitions**: none added.
- **Feedback & Alerts**: the existing `ERROR` badge in `#status-state`.
- **Audio Affordance**: none.

---

## 7. Do's and Don'ts

- **DO** build rows with `textContent` and `createElement`. Never put backend strings into `innerHTML`.
- **DO** reuse `--on-surface-muted` and `--font-code`.
- **DON'T** add emoji or new colors (`xp-studio-ui` forbids emoji).
- **DON'T** let the traceback block grow without bound. Cap its height and scroll it.
