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

- **Aesthetic Tone**: unchanged XP Luna studio. One existing-style select row is added; no new chrome.
- **Target Surfaces**: the sidebar "Stock & CAD Rig" field group (`static/index.html` around L118–130) and the wax mesh in the viewport.
- **Visual References**: the existing `#preset-select` `.xp-select` with its `.field-label`, and the `R_stock`/`H_stock` `.xp-input` rows.

---

## 2. Color System & Contrast Rationale

No new colors. Box wax uses the existing red default wax material (`volumetric-wax-viewer`: "Red default wax color").

| Token Name | Hex Value | Semantic Role | Background Pair | Contrast Ratio | WCAG Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `on-surface` | `#222222` | Field labels | `surface #ece9d8` | 13.3:1 | **PASS (AAA)** |
| `on-surface-disabled` | `#888888` | Not used: hidden rows are removed with `hidden`, not greyed | n/a | n/a | n/a |

---

## 3. Typography Hierarchy

| Level | Font Family | Size | Weight | Line Height | Intended Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `Label` | Tahoma | `11px` | `400` | `1.2` | `Stock shape`, `Stock X/Y/H (mm)` labels (existing `.field-label`) |
| `Input` | Tahoma | `11px` | `400` | `1.2` | Existing `.xp-input` / `.xp-select` |

---

## 4. Component Anatomy & States

### Component: Stock shape selector

- **Placement**: first row of the stock field group, above the dimension inputs.
- **Markup**: `<label class="field-label" for="stock-shape">Stock shape</label><select class="xp-select" id="stock-shape">` with options `Cylinder` (`cylinder`) and `Box` (`box`).
- **States**: the existing `.xp-select` default, hover, focus (XP focus ring), and disabled (while generating, as the other inputs are).
- **Per-shape rows**: the `R_stock` row has `hidden` when the shape is `box`; the `X_stock` and `Y_stock` rows (`id="X_stock"`, `id="Y_stock"`, `.xp-input`, `type="number" min="1" step="1"`) have `hidden` when the shape is `cylinder`. `H_stock` is always shown. Toggling it involves no layout animation.

---

## 5. Responsive Layout & Breakpoints

| Viewport | Breakpoint | Layout Pattern | Navigation / Sizing Rules |
| :--- | :--- | :--- | :--- |
| **Mobile** | `< 900px` | Existing stacked sidebar | Select and inputs keep the existing ≥ 44px touch height |
| **Desktop** | `≥ 900px` | Existing sidebar | Unchanged |

---

## 6. Interaction, Motion & Sound

- **Transitions**: none.
- **Feedback & Alerts**: a shape/field mismatch can't originate from the UI, because the client sends only the selected shape's fields. A server 422 is shown through the existing `API_ERROR` row.
- **Audio Affordance**: none.

---

## 7. Do's and Don'ts

- **DO** reuse `.xp-select`, `.xp-input` and `.field-label`.
- **DO** hide inactive rows with the `hidden` attribute (the shell convention; there is no `.hidden` class).
- **DON'T** add emoji or new colors.
- **DON'T** send fields for the inactive shape.
