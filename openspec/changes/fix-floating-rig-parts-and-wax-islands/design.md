---
name: Existing XP Studio theme (unchanged)
colors:
  ghost: "#a78bfa"   # unassigned ghost material, already in static/cad_rig.js SCENE_COLORS.unassignedGhost
  wax: "#e53935"     # unchanged
---

## Overview

**Status: Non-visual / Backend change, with one default-state change in the 3D viewport.**

No new components, tokens, layout or styling. The only user-visible differences are:

- The purple translucent unassigned ghosts (`Cold_Tool_6mm_Shank`, `Dowel_3x37`) are not drawn on load. The existing `#unassigned-note` ("N Unassigned parts not simulated: …") stays visible and keeps acting as the toggle; its `aria-pressed` is `true` while the ghosts are hidden, `false` while shown (existing semantics: `aria-pressed = !ghostsVisible`). Colour, opacity (0.35) and wording are unchanged.
- The two limit switches and the Z-bottom switch now move with the carriage and orbit instead of hanging at their CAD position.
- Tiny disconnected red wax specks no longer appear. The wax colour and the collision highlight are unchanged.

Keyboard and touch behaviour of the note is unchanged (it is the same element and handler in `static/studio/shell.js`).
