## Overview
**Status: Non-visual / Backend change.**
No user-facing components, layout, or styling affected.

The only user-visible difference is copy. A failure while loading a finished toolpath now
reads `The viewer could not load the toolpath: <message>` in the existing `#status-text`
cell, with the existing `ERROR` state styling, and appears as `CLIENT_ERROR` in the
diagnostics list. The `#sliderNote` field note, already designed and styled, now actually
appears for targets without landmarks.
