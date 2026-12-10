---
name: Windows XP Luna Retro Minimalist (viewer variant)
colors:
  primary: "#0058ee"      # Luna titlebar blue, focus ring, links
  secondary: "#3e8e18"    # Luna action green (primary buttons)
  background: "#3a6ea5"   # XP desktop blue, behind the window and inside the 3D stage
  surface: "#ece9d8"      # Window face, toolbar, status bar
  text:
    primary: "#222222"
    muted: "#555555"
  border: "#918e82"       # --border-shadow
  status:
    success: "#3e8e18"
    warning: "#7a5a00"
    error: "#b00020"
typography:
  fontFamily:
    sans: "Tahoma, \"Segoe UI\", sans-serif"
    mono: "\"Courier New\", monospace"
  scale:
    h1: "11px bold, titlebar"
    h2: "12px bold"
    body: "12px, weight 400"
    caption: "11px, weight 400"
spacing:
  xs: "2px"
  sm: "4px"
  md: "8px"
  lg: "12px"
  xl: "16px"
rounded:
  sm: "3px"
  md: "6px"
  lg: "6px"
  full: "9999px"
---

## 1. Visual Overview & Philosophy

The viewer is a second, smaller window in the same Windows XP Luna world as the studio, not a new look. It loads `static/xp.css` and reuses its tokens, `.desktop`, `.window`, `.titlebar`, `.status-bar` and button classes, so nothing is redefined.

- **Aesthetic Tone**: Retro desktop utility. A single window with a Luna titlebar, a toolbar row, a large 3D stage and a status bar.
- **Target Surfaces**: Desktop browser (primary), phone Safari over the LAN (secondary, touch).
- **Visual References**: `static/index.html` window chrome and `.status-bar`; the studio viewport well.
- **One deliberate departure**: the 3D stage is the XP desktop blue (`#3a6ea5`), not the studio's light viewport `#f0ede0`. The wax-coloured model (`#e8d595`) on `#f0ede0` is only 1.24:1, which would lose the silhouette of a shallow relief. On `#3a6ea5` it is 3.64:1.

---

## 2. Color System & Contrast Rationale

Ratios computed with the WCAG relative-luminance formula in the sandbox (2026-12-09).

| Token Name | Hex Value | Semantic Role | Background Pair | Contrast Ratio | WCAG Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `text.primary` | `#222222` | Status line, labels, buttons | `surface` `#ece9d8` | `13.04:1` | **PASS (AAA)** |
| `text.muted` | `#555555` | Hint line, the raw-solid note | `surface` `#ece9d8` | `6.11:1` | **PASS (AA)** |
| `on-titlebar` | `#ffffff` | Title text | `primary` `#0058ee` | `5.78:1` | **PASS (AA)** |
| model `wax-stock` | `#e8d595` | The rendered model (graphic) | stage `#3a6ea5` | `3.64:1` | **PASS (AA, 3:1 graphic)** |
| model on studio viewport | `#e8d595` | (rejected) | `#f0ede0` | `1.24:1` | **FAIL** |
| `on-action` | `#ffffff` | Text on green primary button | `#3e8e18` | `4.13:1` | **FAIL for normal text (needs 4.5:1)** |

The last row is why the viewer does not use the green action button style for prev/next: it uses the plain Luna grey button (`#222222` on `#ece9d8`, 13.04:1). The green fails AA for 12 px text and is not used for any text in this change. No status colour carries meaning alone; errors are always words in `#viewer-status`.

---

## 3. Typography Hierarchy

Inherited from `xp.css`; no new fonts.

| Level | Font Family | Size | Weight | Line Height | Intended Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `Titlebar` | Sans (Tahoma) | `11px` | `700` | `1.2` | `3D Model Viewer` |
| `Body` | Sans | `12px` | `400` | `1.4` | Buttons, dropdown, hint |
| `Status` | Mono (Courier New) | `12px` | `400` | `1.4` | `3 / 4  Head 2  258 faces  63.9 x 55.3 x 77.6 mm` |
| `Note` | Sans | `11px` | `400` | `1.4` | The raw-solid note |

---

## 4. Component Anatomy & States

### Component: `File menu item "3D Model Viewer..."` (`#menu-viewer`)

- **Visual Hierarchy & Placement**: Last item of `#menu-file`, after a `.menu-separator` that follows `Sculpt & Simulate`. An `<a>` carrying `.menu-option`, with the same two spans as its siblings (`.menu-check` empty, then the label).
- **Component States**:
  - **Default**: Identical to `.menu-option` buttons. A scoped rule `a.menu-option { text-decoration: none; color: inherit; display: flex; }` makes the anchor match.
  - **Hover / Focus**: The existing `.menu-option:hover, .menu-option:focus-visible` highlight (Luna blue background, white text), unchanged.
  - **Active**: Opens the new tab; the menu is closed by the existing outside-click or `Escape` handler (architecture D12).
  - **Disabled**: Not applicable; the link is always enabled.

### Component: `Viewer window` (`.window#viewer-window`)

- **Visual Hierarchy & Placement**: Fills the viewport: titlebar, toolbar, stage (flex 1), note, status bar.
- **Titlebar**: `3D Model Viewer`; no minimize/maximize/close buttons (the browser tab is the window).
- **Toolbar**: `Previous` button, model `select` (accessible name "Model"), `Next` button, spacer, `Reset view` button, `Light` button, `Open Studio` link. Plain XP grey buttons.
- **Stage**: `#viewer-stage`, background `#3a6ea5`, `tabindex="0"` so it can take focus, `role="img"` with an `aria-label` that tracks the displayed model, `touch-action: none` so one-finger drag orbits instead of scrolling.
- **Status bar**: `#viewer-status` (`aria-live="polite"`), mono text.
- **Note**: `#viewer-note`, muted text above the status bar.
- **Component States** (buttons):
  - **Default**: Luna grey face, 1 px raised border from the shared tokens.
  - **Hover**: shared button hover.
  - **Active / Pressed**: inset border (shared).
  - **Focus**: 2 px solid `#0058ee` outline, 2 px offset (shared `:focus-visible`), never removed.
  - **Disabled**: Previous and Next are disabled with `disabled` when the list has fewer than two models; muted `#888888` text as in `xp.css`.
- **Loading state**: status reads `Loading <label>...` and the previous model stays visible until the new geometry replaces it (no flash of an empty stage).
- **Error states**: the status line carries the message (`Could not load models: HTTP 500`, `No models found`, `Could not load <label>: <reason>`); a `Retry` button appears only for the list failure.

---

## 5. Responsive Layout & Breakpoints

| Viewport | Breakpoint | Layout Pattern | Navigation / Sizing Rules |
| :--- | :--- | :--- | :--- |
| **Phone** | `< 600px` | Window fills the screen with no outer margin; toolbar wraps to two rows (Previous, Next first, then the select full width, then Reset, Light, Studio) | Every control at least 44 x 44 px; no horizontal scroll at 375 px; stage keeps at least 55 percent of viewport height |
| **Desktop** | `>= 600px` | Window fills the viewport inside the `.desktop` margin; toolbar on one row | Compact 12 px controls; hover states on |

Touch sizing is applied with `@media (pointer: coarse)` as well as the width query, so a large touch tablet also gets 44 px targets.

---

## 6. Interaction, Motion & Sound

- **Transitions**: none beyond the shared button states. The model swap is instant; orbit damping (`dampingFactor 0.08`) is the only animation and stops when the camera settles.
- **`prefers-reduced-motion`**: damping is turned off (`enableDamping = false`), so the camera stops the instant input stops.
- **Keyboard hint line** under the toolbar: `Left / Right: previous / next   Drag: orbit   Wheel: zoom   R: reset   L: light`. ASCII only.
- **Feedback**: the status line updates immediately on every selection, before the geometry arrives (`Loading ...`).
- **Audio Affordance**: none.

---

## 7. Do's and Don'ts

- **DO** reuse `xp.css` tokens and classes; add only a small scoped block (`#viewer-window`, `a.menu-option`, the touch media query) to `xp.css` or an inline `<style>` in `viewer.html`, whichever keeps `xp.css` untouched for the studio (preferred: inline `<style>` in `viewer.html`, and only the one `a.menu-option` rule in `xp.css`).
- **DO** keep every label ASCII; the emoji guard covers the new files.
- **DO** keep touch targets at least 44 x 44 px on coarse pointers.
- **DON'T** use the green action button for text (4.13:1 fails AA).
- **DON'T** put the model on the light studio viewport colour (1.24:1).
- **DON'T** convey state by colour alone; every state is also words in the status line.
- **DON'T** hardcode hex values outside the token map; use the `xp.css` custom properties, with the stage colour as `--desktop`.
- **DON'T** add icons from an emoji or dingbat range; use plain text labels.
