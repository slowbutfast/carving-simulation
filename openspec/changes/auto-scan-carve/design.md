---
name: Windows XP Luna Studio & Native iOS SwiftUI
colors:
  primary: "#245edc"
  secondary: "#3a6ea5"
  background: "#ece9d8"
  surface: "#ffffff"
  text:
    primary: "#1a1a1a"
    muted: "#5a5a5a"
  border: "#8c8a7e"
  status:
    success: "#2f8f46"
    warning: "#f97316"
    error: "#e81123"
typography:
  fontFamily:
    sans: "Tahoma, 'Segoe UI', system-ui, sans-serif"
    mono: "'Courier New', ui-monospace, monospace"
  scale:
    h1: "0.75rem (12px), weight 700"
    h2: "0.6875rem (11px), weight 700"
    body: "0.6875rem (11px), weight 400"
    caption: "0.625rem (10px), weight 400"
spacing:
  xs: "4px"
  sm: "6px"
  md: "10px"
  lg: "16px"
  xl: "24px"
rounded:
  sm: "0px"
  md: "4px"
  lg: "12px"
  full: "9999px"
---

## 1. Visual Overview & Philosophy

- **Aesthetic Tone**: Dense, crisp Windows XP Luna utility chrome on the Web Studio (zero emojis, pure CSS status indicators, strictly 5 footer status cells) paired with clean native iOS SwiftUI system materials and semantic Asset Catalog colors on CarverScan.
- **Target Surfaces**: Desktop & narrow-screen responsive Web Studio (`static/index.html`, `static/xp.css`) and portrait iPhone 17+ SwiftUI screens (`CaptureScreen.swift`, `SettingsView.swift`, `ResultSheet.swift`).
- **Visual References**: Existing XP Luna Simulation panel checkboxes (`#auditAll`), `.menu-option[aria-checked="true"]` CSS checkmarks, `.viewport-toolbar` header, and CarverScan's `AlignmentChip` / `StatusSuccess` / `StatusWarning` / `StatusError` Asset Catalog tokens.

---

## 2. Color System & Contrast Rationale

| Token Name | Hex Value | Semantic Role | Background Pair | Contrast Ratio | WCAG Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `text.primary` | `#1a1a1a` | Badge label & checkbox text | `#ffffff` (`surface`) | `17.4:1` | **PASS (AAA)** |
| `text.muted` | `#5a5a5a` | Helper note (`#auto-carve-note`) | `#ece9d8` (`background`) | `5.8:1` | **PASS (AA)** |
| `status.success` | `#2f8f46` | Listening indicator dot | `#ffffff` (`surface`) | `4.1:1` (non-text graphic ≥3:1) | **PASS (AA)** |
| `status.warning` | `#f97316` | Active generating/carving dot (`--cutter-hot`) | `#ffffff` (`surface`) | `3.0:1` (non-text graphic ≥3:1) | **PASS (AA)** |
| `status.error` | `#e81123` | Fatal fault / rejection icon | `#ffffff` (`surface`) | `4.7:1` | **PASS (AA)** |

---

## 3. Typography Hierarchy

| Level | Font Family | Size | Weight | Line Height | Intended Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `H2` | Sans (`Tahoma`) | `11px` | `700` | `1.2` | `.viewport-title`, `.panel-title` |
| `Body` | Sans (`Tahoma`) | `11px` | `400` | `1.4` | `#autoCarve` checkbox label, menu options |
| `Badge` | Sans (`Tahoma`) | `10px` | `700` | `1.2` | `#auto-carve-badge` uppercase tracking (`0.03em`) |
| `Caption` | Sans (`Tahoma`) | `10px` | `400` | `1.35` | `#auto-carve-note`, `.viewport-hint` |

---

## 4. Component Anatomy & States

### Component: Web Studio Auto-Carve Controls & `#auto-carve-badge`
- **Visual Hierarchy & Placement**:
  - Toggle checkbox `#autoCarve` + `#auto-carve-note` sit inside the `Simulation` panel below `#collisionCount`, mirrored by `#menu-auto-carve` (`role="menuitemcheckbox"`) inside the `Simulation` dropdown menu.
  - Status pill `#auto-carve-badge` sits inside `.viewport-toolbar` (never adding a 6th footer `.status-cell`).
- **Component States**:
  - **Off**: `#auto-carve-badge` has `[hidden]` (`display: none`); note explains scans wait for manual Sculpt & Simulate.
  - **Listening** (`data-phase="listening"`): Visible pill with `#2f8f46` CSS circle `.auto-carve-dot` and `AUTO-CARVE: LISTENING`.
  - **Generating / Precheck / Carving** (`data-phase="generating" | "carving"`): `.auto-carve-dot` switches to `var(--cutter-hot)` (`#f97316`), text updates to `AUTO-CARVE: GENERATING <label>` / `AUTO-CARVE: CARVING <label>`, and `#processing-overlay` shows `"Checking collisions"` during worker precheck.

### Component: Model Manager Page (`/viewer.html`, `#manager-pane`, `#manager-rename-row`)
- **Visual Hierarchy & Placement**: `/viewer.html` is titled **Model Manager** (opened from Studio via `File -> Model Manager...` or the compact `Manage Models...` link in `Model Source`). On desktop (`>= 720px`) it splits horizontally with a `280px` XP inset **Model Library** pane (`#manager-pane`) beside the 3D `#viewer-stage`; on narrow mobile viewports (`<= 719px`) it stacks vertically below `#viewer-stage` with zero horizontal overflow (`375px` phone test).
- **Component States**:
  - **Categories**: Displays separate **Bundled Presets** (`Built-in` read-only badge + `Carve` link), **Face Scans** (`Carve`, `Rename`, `Delete`), and **Imported Models** (`Carve`, `Rename`, `Delete`) sections; active selection highlights with `#dbe8fa` and syncs bidirectionally with `#viewer-select` and the 3D stage.
  - **Import & Refresh**: Top pane header holds `Import...` (`POST /api/models`) and `Refresh` (`GET /api/presets` on demand, zero background polling).
  - **Inline Rename (`#manager-rename-row`)**: Toggled with `[hidden]`; displays `.xp-input` + `Save` + `Cancel` (`Enter` commits `PATCH /api/models/{id}`, `Escape` cancels; viewer keyboard shortcuts ignore form controls).
  - **Read-only (`models_writable: false`)**: Disables `Import...`, `Rename`, and `Delete` and displays a read-only notice in `#manager-message`.

### Component: iOS `CaptureScreen`, Floating `AutoSendBannerView`, Tab Polish & AppIcon
- **Visual Hierarchy & Placement**:
  - `CaptureScreen` uses an `.inline` navigation title and bounds its camera preview with `Color.clear.overlay { ... }.clipped()` inside `VStack(spacing: 0)` (`panel.layoutPriority(1)`) so portrait `.scaledToFill()` camera frames never push `AlignmentChip` above the nav title or push `Auto-send` / `Start` behind the bottom tab bar.
  - `AutoSendBannerView` floats at `.overlay(alignment: .bottom)` of the camera preview (`.regularMaterial` rounded card with `0.5 pt` `Border` stroke, soft shadow, and `44×44 pt` manual `xmark` dismiss target) directly above the bottom control panel with zero layout shift.
  - Bottom `panel` has a top `Divider()`, `.background(.regularMaterial, ignoresSafeAreaEdges: .bottom)`, a single `ViewThatFits(in: .horizontal)` row pairing `statusText` and `frameCount`, `ProgressView`, compact `Toggle("Auto-send to studio", isOn: $model.autoSend)`, full-width `50 pt` `Start` / `Cancel` buttons (`.frame(maxWidth: .infinity)` inside `Button` `label:`), and a `ViewThatFits(in: .vertical)` `ScrollView` fallback for extreme Dynamic Type sizes.
  - `SettingsView` includes a 5-second **Test connection** check (`GET /api/health`) showing ready / upload-disabled / unreachable feedback directly beneath the Mac address, auto-saves the scan token to Keychain with an inline `Saved in the Keychain.` / error status label (no manual save button; `Retry saving token` appears only on error). `ResultSheet` stretches `Done` and `metricsGrid` full width. `CapturesList` hoists `sendDisabledReason` to a single top `Section` (with a **Cancel** action while sending), shows an inline **Cancel** button on the active sending row, and scopes row accessibility combining to the metadata header so `Send` and `ShareLink` remain separate VoiceOver buttons.
  - `AppIcon.appiconset` ships a full-bleed `1024×1024` opaque RGB `AppIcon.png` (isometric wax-carver artwork on `#FFF9EA` cream with zero pre-rounded corner artifacts).
- **Component States**:
  - **Sending**: `Start` button is replaced by a `50 pt` rounded `"Sending..."` indicator paired with a bordered **Cancel** button that aborts the active `URLSessionUploadTask` immediately.
  - **Success (`201`)**: Non-blocking floating banner with green `checkmark.circle.fill` (`Color("StatusSuccess")`), `"Sent to studio"`, scan summary, and manual `44×44 pt` dismiss `xmark` (no auto-dismiss timer, no blocking modal `ResultSheet`).
  - **Rejected (`429 carve_in_progress`)**: Warning amber `exclamationmark.triangle.fill` (`Color("StatusWarning")`), `"Carve already in progress"`, server message, **Retry Send** button, and manual dismiss button.
  - **Failure**: Red `xmark.octagon.fill` (`Color("StatusError")`), `"Auto-send failed"`, error text, **Retry Send** button, and manual dismiss button.

---

## 5. Do's and Don'ts

- **DO** use pure CSS shapes (`.auto-carve-dot`) and `[hidden]` attributes in Web Studio HTML/CSS/JS so `tests/test_xp_ui_lint.mjs` stays green.
- **DO** keep footer `.status-bar` at strictly five `.status-cell` elements.
- **DO** keep iOS capture touch targets ≥ 44 pt and tint only SF Symbol icons with semantic status colors.
- **DON'T** introduce Unicode emojis into HTML, CSS, or JS studio files.
- **DON'T** show a blocking modal `ResultSheet` on automatic send success.
