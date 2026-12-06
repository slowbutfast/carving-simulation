"""Synthetic fixed-wrist (3-DOF) relief toolpath generator.

Stage 1 - relief roughing:
    Z-levels terrace the stock down to the relief floor. A position is cuttable
    when the drop-cut height plus the finishing allowance clears the level and
    the stock has wax there. Serpentine rings run from the outside in, plus a
    pole pass; every transition is a vertical link.

Stage 2 - polar finishing:
    Serpentine rings follow ``max(drop_cut, z_floor)`` at ``finish_stepover_mm``.
    Short off-target gaps are bridged at the floor, long ones split the run; the
    back wedge is covered on the -r branch and a pole pass clears the axis.

The target is a Cartesian heightmap (``toolpath.heightmap``) sampled through the
phi = 0 tool silhouette. The wrist never tilts, so every frame carries
``phi = 0`` and every link is vertical.
"""

from toolpath.errors import FrameCapExceededError, JobCancelled
from toolpath.heightmap import HEIGHTMAP_CHUNK_POSITIONS
from toolpath.links import vertical_link
from toolpath.progress import _local_reporter
from toolpath.results import GougeReport, ToolpathResult
from toolpath.collision_log import CollisionEventLog, _pose_of, soft_limit_runs
from toolpath.joints import _frame_pose
from toolpath.resample import (
    RESAMPLE_CHUNK_SEGMENTS,
    RESAMPLE_MAX_FRONTIER,
    RESAMPLE_STATS,
    max_engaged_displacement,
    resample_path,
)
from toolpath.gouges import (
    GOUGE_CHUNK_POSES,
    GOUGE_STRIDE_BY_STAGE,
    _gouge_at_pose,
    _gouge_diagnostic,
    _gouge_local_table,
    _gouge_pose_samples,
    _heated_gouge_samples,
    _pose_for_axis,
    _shrink_samples,
    detect_gouges,
    detect_gouges_detailed,
    gouge_sample_poses,
)
from toolpath.roughing import build_roughing
from toolpath.finishing import build_finishing
from toolpath.pipeline import generate_synthetic_carve_path

__all__ = [
    "CollisionEventLog",
    "FrameCapExceededError",
    "GOUGE_CHUNK_POSES",
    "GOUGE_STRIDE_BY_STAGE",
    "HEIGHTMAP_CHUNK_POSITIONS",
    "GougeReport",
    "JobCancelled",
    "RESAMPLE_CHUNK_SEGMENTS",
    "RESAMPLE_MAX_FRONTIER",
    "RESAMPLE_STATS",
    "ToolpathResult",
    "_frame_pose",
    "_gouge_at_pose",
    "_gouge_diagnostic",
    "_gouge_local_table",
    "_gouge_pose_samples",
    "_heated_gouge_samples",
    "_local_reporter",
    "_pose_for_axis",
    "_pose_of",
    "_shrink_samples",
    "build_finishing",
    "build_roughing",
    "detect_gouges",
    "detect_gouges_detailed",
    "generate_synthetic_carve_path",
    "gouge_sample_poses",
    "max_engaged_displacement",
    "resample_path",
    "soft_limit_runs",
    "vertical_link",
]
