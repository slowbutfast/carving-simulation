## Overview

**Status: Non-visual / Backend change.**
No user-facing components, layout, or styling affected.

The only user-visible effect is a new entry in the existing preset dropdown, rendered by the existing studio code with its existing styling. The label is derived from the preset slug by the existing `/api/presets` handler, and no `static/` file is touched.
