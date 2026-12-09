---
name: Carver Scan, system-native
colors:
  primary: "#0040DD"            # Buttons, links, active state (light). Dark mode: #6AA2FF
  secondary: "#5C5C61"          # Supporting controls and captions (light). Dark mode: #A1A1A6
  background: "#FFFFFF"         # Screen foundation (light). Dark mode: #000000
  surface: "#F2F2F7"            # Grouped lists, cards, sheets (light). Dark mode: #1C1C1E
  text:
    primary: "#000000"          # Body text (light). Dark mode: #FFFFFF
    muted: "#5C5C61"            # Captions, metadata (light). Dark mode: #A1A1A6
  border: "#C6C6C8"             # Decorative dividers only (light). Dark mode: #48484A
  status:
    success: "#1E7A34"          # Dark mode: #5FD07A
    warning: "#9A4A00"          # Dark mode: #FFB340
    error: "#C4001A"            # Dark mode: #FF6B6B
typography:
  fontFamily:
    sans: "SF Pro (system), via SwiftUI semantic text styles"
    mono: "SF Mono (system monospaced), for ids, token field, metrics"
  scale:
    h1: ".largeTitle / .title, weight bold"
    h2: ".headline, weight semibold"
    body: ".body, weight regular (17 pt at the default Dynamic Type size)"
    caption: ".footnote / .caption, weight regular"
spacing:
  xs: "4pt"
  sm: "8pt"
  md: "16pt"
  lg: "24pt"
  xl: "32pt"
rounded:
  sm: "6pt"
  md: "12pt"
  lg: "20pt"
  full: "9999pt"
---

## 1. Visual Overview & Philosophy

A small, plain, native tool. It looks like a stock iOS utility so the owner can concentrate on the capture, not on the app. Nothing decorative: the camera preview is the largest element, with one status line and one big button. State is communicated by text first and colour second, so nothing depends on colour alone.

- **Aesthetic Tone**: Quiet, system-native, high contrast, light and dark mode from the system setting. No custom fonts, no brand artwork, no animation beyond system transitions.
- **Target Surfaces**: iPhone, portrait only (Face ID models). Not iPad, not landscape.
- **Visual References**: Apple's stock Camera, Measure and Settings apps; SwiftUI `List`, `Form`, `ProgressView`, `ShareLink`, `.sheet`.

---

## 2. Color System & Contrast Rationale

The app uses SwiftUI semantic colours and an asset-catalog colour set whose values are the tokens above, so light and dark mode switch with the system. Ratios were computed with the WCAG relative-luminance formula (script in the session scratchpad, `contrast.py`) against the screen and grouped-surface colours of each mode. Minimum is 4.5:1 for text and 3:1 for UI shapes.

| Token Name | Hex (light / dark) | Semantic Role | Background Pair | Contrast Ratio (light / dark) | WCAG Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `primary` | `#0040DD` / `#6AA2FF` | Buttons, links, active state | `background` | 7.56:1 / 8.22:1 | **PASS (AAA)** |
| `primary` on `surface` | same | Links inside lists | `surface` | 6.78:1 / 6.66:1 | **PASS (AA)** |
| text on `primary` fill | `#FFFFFF` / `#000000` | Label of a filled button | `primary` | 7.56:1 / 8.22:1 | **PASS (AAA)** |
| `text.primary` | `#000000` / `#FFFFFF` | Body text | `surface` | 18.82:1 / 17.01:1 | **PASS (AAA)** |
| `text.muted` | `#5C5C61` / `#A1A1A6` | Captions, metadata | `surface` | 5.96:1 / 6.61:1 | **PASS (AA)** |
| `status.success` | `#1E7A34` / `#5FD07A` | Admitted, sent | `surface` | 4.84:1 / 8.74:1 | **PASS (AA)** |
| `status.warning` | `#9A4A00` / `#FFB340` | Inconclusive, probably mirrored | `surface` | 5.61:1 / 9.54:1 | **PASS (AA)** |
| `status.error` | `#C4001A` / `#FF6B6B` | Rejected, failed send | `surface` | 5.60:1 / 6.13:1 | **PASS (AA)** |
| `border` | `#C6C6C8` / `#48484A` | Dividers | `background` | 1.71:1 / 2.30:1 | Decorative only. No control relies on a border to be identifiable: buttons are filled or labelled, and toggles use the system switch. |

Status colours always travel with a word or a symbol ("Admitted", "Too far", "Probably mirrored"), never alone.

---

## 3. Typography Hierarchy

All sizes come from Dynamic Type text styles and scale with the user's setting up to the accessibility sizes. Layouts must reflow, not truncate, at the largest size.

| Level | Font Family | Size | Weight | Line Height | Intended Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `H1` | Sans | `.largeTitle` (34 pt default) | Bold | system | Screen titles in navigation bars |
| `H2` | Sans | `.headline` (17 pt) | Semibold | system | Section headers, the status line on the capture screen |
| `Body` | Sans | `.body` (17 pt) | Regular | system | Form labels, messages, list titles |
| `Caption` | Sans | `.footnote` (13 pt) | Regular | system | Metadata, hints, privacy text |
| `Mono / Data` | Mono | `.callout` monospaced | Regular | system | Preset id, frame counter, agreement values, token field |

---

## 4. Component Anatomy & States

### Component: `CaptureScreen`

- **Visual Hierarchy & Placement**: Full-width camera preview (selfie-style) filling the safe area above a bottom panel. The panel holds, top to bottom: a status line (`H2`, one gate reason or "Hold steady"), the frame counter ("12 / 30", mono), a thin determinate progress bar, and the Start/Cancel button. The alignment-check chip sits over the top-left of the preview.
- **Component States**:
  - **Default / Idle**: Start button is a full-width filled `primary` button, 50 pt tall. Status line says "Ready" or the reason capture cannot start ("Turn on consent in Settings").
  - **Pressed**: system pressed opacity on the button; light haptic on the start press.
  - **Active (capturing)**: the button becomes a bordered "Cancel"; the counter and bar advance; the status line shows the current gate reason ("Too far", "Turn toward the camera") or "Hold steady".
  - **Focus**: VoiceOver focus uses the system ring; the status line and counter are announced as updates (`accessibilityAddTraits(.updatesFrequently)`, throttled to once per second).
  - **Disabled**: Start at 40 % opacity with a visible reason beneath it (consent off, permission denied, unsupported device). Never disabled without a reason.

### Component: `AlignmentChip`

- **Visual Hierarchy & Placement**: A capsule over the preview, top-left, with a symbol and a word: "Depth matches" (success), "Probably mirrored" (warning), "Move off centre" (warning, inconclusive), "No depth" (error).
- **Component States**:
  - **Default**: system material background behind the label so it stays readable over any image.
  - **Pressed**: opens a short sheet explaining the state and, for "Probably mirrored", a button that opens Settings.
  - **Focus**: VoiceOver reads the full sentence, not the symbol name.
  - **Disabled**: hidden until the first admitted frame.

### Component: `CapturesList`

- **Visual Hierarchy & Placement**: A `List` (inset grouped), newest first. Each row: date and expression (`Body`), size and send state (`Caption`, with a text label such as "Not sent", "Sent", "Failed"), and trailing actions.
- **Component States**:
  - **Default**: row with a "Send" button and a "Share" button, both at least 44 x 44 pt.
  - **Pressed**: system highlight.
  - **Active (sending)**: the row shows a spinner and "Processing on the Mac..." and its actions are disabled.
  - **Focus**: VoiceOver reads date, expression, size and state as one element with Send/Share/Delete as custom actions.
  - **Disabled**: Send is disabled with a reason when the host or token is missing.
  - **Swipe**: leading swipe to Delete, with a confirmation, since captures are irreplaceable biometric data once the face is gone.

### Component: `SettingsForm`

- **Visual Hierarchy & Placement**: A `Form` in a navigation stack. Sections: Mac (host, token), Subject (name, expression picker with a custom option), Consent (toggle plus the permission wording), Depth (the "Depth is mirrored" toggle with a footer explaining the sticker test), Diagnostics (a link to a screen showing measured values), About (privacy statement).
- **Component States**:
  - **Default**: system rows; host and token are monospaced text fields with no autocorrection or capitalisation; the token is a secure field with a "show" toggle.
  - **Pressed**: system highlight.
  - **Focus**: keyboard focus ring from the system; "Return" moves between fields; the form scrolls to keep the field visible.
  - **Error**: an invalid host shows an inline `Caption` message in `status.error` below the field, with an icon; the form's Done is disabled until fixed.
  - **Disabled**: none.

### Component: `ResultSheet`

- **Visual Hierarchy & Placement**: A `.medium` sheet after a send: a symbol and a one-line verdict (`H2`), the mapped message (`Body`), then the metrics in a mono grid for success (coverage, relief, faces, Hausdorff) with the preset id.
- **Component States**:
  - **Success**: success symbol, "Reload the studio to see it"; a "Done" button.
  - **Failure**: error symbol, the mapped reason and a "Try again" button (for 429 and network errors) or "Open Settings" (for 401/404/503).
  - **Focus**: the sheet takes VoiceOver focus on its title.
  - **Disabled**: none.

---

## 5. Responsive Layout & Breakpoints

iPhone portrait only. The layout adapts to screen height and Dynamic Type, not to width classes.

| Viewport | Breakpoint | Layout Pattern | Navigation / Sizing Rules |
| :--- | :--- | :--- | :--- |
| **iPhone (compact width)** | all supported models | Single column; tab bar with Capture, Captures, Settings | Touch targets at least 44 x 44 pt; the Start button is 50 pt; bottom panel respects the home-indicator safe area |
| **Large Dynamic Type** | accessibility sizes | Status line and form rows wrap onto several lines; the bottom panel scrolls if needed; the counter stays visible | No truncation of the status line or the error messages |
| **Short screens** (iPhone SE class) | height < 700 pt | The preview shrinks; the bottom panel keeps its full height | The Start button is never pushed off screen |

---

## 6. Interaction, Motion & Sound

- **Transitions**: system defaults (sheet presentation, tab switches). No custom animation. With Reduce Motion on, the progress bar updates without easing.
- **Feedback & Alerts**: haptics only. A light impact on Start; a success notification haptic when 30 frames are collected or a send returns 201; an error notification haptic on a failure. Status changes are also written as text.
- **Audio Affordance**: none. The app plays no sound.

---

## 7. Do's and Don'ts

- **DO** use SwiftUI semantic text styles and the asset-catalog colours above, so light mode, dark mode and Dynamic Type work without extra code.
- **DO** pair every status colour with a word or symbol, and keep touch targets at least 44 x 44 pt.
- **DO** show the reason whenever an action is disabled.
- **DO** confirm before deleting a saved capture.
- **DON'T** hardcode hex values or fixed font sizes inside views; use the tokens and text styles.
- **DON'T** show the token in clear text by default or in any log, message, or screenshot-friendly diagnostic.
- **DON'T** add decorative animation, sounds, onboarding carousels or branding.
- **DON'T** rely on a border to identify a control (borders fail 3:1 and are decorative here).
- **DON'T** use `ARSCNView` or SceneKit for the preview; render `capturedImage` directly.
