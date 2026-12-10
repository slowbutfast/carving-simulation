# model-viewer-navigation Specification

## Purpose
Define the studio File-menu entry that opens the viewer in a new tab, the viewer's link back to the studio, and the cycling order and no-polling rules the viewer follows.

## Requirements

Tags are as in `specs/model-viewer-page/spec.md`: **[Unit]**, **[Browser]**, **[Manual]**.

### Requirement: The studio File menu links to the viewer
`static/index.html` SHALL contain, inside the static `#menu-file` dropdown, a menu item with id `menu-viewer` labelled `3D Model Viewer...`, written as an anchor with `role="menuitem"`, `class="menu-option"`, `href="/viewer.html"`, `target="_blank"` and `rel="noopener"`, following a separator after `Sculpt & Simulate`. It SHALL NOT be placed in the Presets menu, because `populatePresetMenu()` rebuilds that menu's contents on load. It SHALL need no JavaScript handler.

#### Scenario: The item exists and opens a new tab **[Unit]**
- **WHEN** `static/index.html` is read
- **THEN** `#menu-viewer` is inside `#menu-file`, is an `<a>` with `href="/viewer.html"`, `target="_blank"` and `rel="noopener"`, and is not inside `#menu-presets`

#### Scenario: Opening it keeps a running job alive **[Browser]**
- **WHEN** a generation job is running in the studio and `3D Model Viewer...` is chosen
- **THEN** a second page opens at `/viewer.html` and the studio page's job, status text and scene are unchanged

#### Scenario: The item survives a preset reload **[Browser]**
- **WHEN** the studio loads and `populatePresetMenu()` runs
- **THEN** `#menu-viewer` is still present in the File menu

#### Scenario: Menu dismissal still works **[Browser]**
- **WHEN** the File menu is open and `Escape` is pressed, or the user clicks outside it
- **THEN** the menu closes, as it did before this change

### Requirement: The viewer links back to the studio
The viewer SHALL contain a link labelled `Open Studio` to `/` and SHALL show a one-line hint reading the keys it supports: Left and Right for previous and next, drag to orbit, wheel to zoom, `R` to reset, `L` to change the light.

#### Scenario: Back link **[Browser]**
- **WHEN** the page has loaded
- **THEN** an anchor `Open Studio` with `href="/"` is present and the hint text names `Left`, `Right`, `R` and `L`

### Requirement: Cycling order follows the presets API
The order of models in the viewer SHALL be the order of `GET /api/presets` unchanged, so bundled presets (sorted by file name) precede scan presets named `scan_<UTC>_<sha6>`, and scans appear in capture order. A scan uploaded after the page has loaded SHALL appear after a reload of the viewer, and the viewer SHALL NOT poll.

#### Scenario: Scans follow bundled presets **[Browser]**
- **WHEN** the listed presets are `demo_head`, `head_2` and a scan preset (`base_head` is hidden; see `xp-studio-ui`)
- **THEN** cycling from the first model with `ArrowRight` visits them in that order and the scan is last

#### Scenario: A new scan appears after reload **[Browser]**
- **WHEN** a scan preset is added to the presets directory while the viewer is open and the page is reloaded
- **THEN** the scan is in the list

#### Scenario: No polling **[Browser]**
- **WHEN** the viewer sits idle for 5 seconds
- **THEN** no further request to `/api/presets` is made after the first
