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

- **Aesthetic Tone**: unchanged XP Luna studio. This change only alters the copy and enabled/disabled states of existing elements on load.
- **Target Surfaces**: `#status-state`, `#status-text`, `#sculpt-hint`, the transport dock, and `#simulate-button`.
- **Visual References**: the existing `READY` status cell, and the disabled `.transport-btn` look from `index.html:206`.

---

## 2. Color System & Contrast Rationale

No new colors.

| Token Name | Hex Value | Semantic Role | Background Pair | Contrast Ratio | WCAG Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `on-surface` | `#222222` | Idle status copy | `surface #ece9d8` | 13.3:1 | **PASS (AAA)** |
| `on-surface-muted` | `#555555` | `no toolpath yet` hint | `surface #ece9d8` | 6.1:1 | **PASS (AA)** |

---

## 3. Typography Hierarchy

| Level | Font Family | Size | Weight | Line Height | Intended Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `Status` | Tahoma | `11px` | `400` | `1.2` | `Select a model and click SCULPT & SIMULATE` (existing `.status-cell`, must not wrap at ≥ 900px) |
| `Hint` | Tahoma | `10px` | `400` | `1.25` | `no toolpath yet` (existing `.field-note`) |

---

## 4. Component Anatomy & States

### Component: `#simulate-button` (existing green XP action button)

- **Idle (after presets load)**: enabled, the existing default style. It is the only enabled primary action.
- **Before presets settle**: disabled (existing disabled style), for at most the `/api/presets` round trip.
- **Generating**: disabled, unchanged.

### Component: Transport dock

- **Idle**: every button and `#sim-scrubber` disabled (existing disabled style), `#sim-time` shows `0.00 / 0.00 s`.
- **After a toolpath loads**: unchanged from today.

---

## 5. Responsive Layout & Breakpoints

| Viewport | Breakpoint | Layout Pattern | Navigation / Sizing Rules |
| :--- | :--- | :--- | :--- |
| **Mobile** | `< 900px` | Existing; the model tab is active on load | Idle copy may truncate with the existing ellipsis rule; the button keeps ≥ 44px |
| **Desktop** | `≥ 900px` | Existing | Idle copy fits the grow cell without wrapping |

---

## 6. Interaction, Motion & Sound

- **Transitions**: none added. The processing overlay appears only after the click, as it does today.
- **Feedback & Alerts**: none on load.
- **Audio Affordance**: none.

---

## 7. Do's and Don'ts

- **DO** reuse the existing status, hint and disabled styles.
- **DON'T** auto-trigger generation from any load, preset-change or Play path.
- **DON'T** add emoji or new colors.
