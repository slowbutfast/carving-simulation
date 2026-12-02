"""Synthetic 4-DOF roughing and undercut-capable finishing trajectory generator.

Stage 1 - shadow-aware cylindrical roughing (phi = 0):
    Z-level terracing from H_stock down to z_plinth. At every level each
    azimuth's material is removed from the stock radius inward to the top-down
    shadow ``max_{z' >= z} r_target(theta, z') + finish_allowance`` so the
    unheated shaft can never collide with an overhang above the cut. Passes run
    along theta at constant r; the blade's radial support extent is added to
    the shadow so the heated region cannot enter it.

Stage 2 - r-Z slice undercut finishing:
    The target mesh is cut with true planar sections
    (``plane_normal = e_theta``), so every contour point lies exactly on the
    slice azimuth with its own radius (multi-valued overhangs included). The
    contact point is placed with ``tool_model.place_on_contact`` (support
    function, including the melt kerf); the wrist pitch comes from the IK
    policy and is searched outward from phi_ideal until the unheated bodies
    clear the target. Points with no clear pitch are reported as
    ``UNREACHABLE_UNDERCUT_AREA``; heated-region burial is a ``GOUGE``.

Every segment is resampled so the maximum displacement of any heated-region
corner is <= 0.5 * (blade_thickness + 2 * kerf). Approaches and retracts are
split into safe moves and all rapids retract outside the stock by the
retract clearance plus the tool's radial support extent.
"""

from toolpath.errors import FrameCapExceededError, JobCancelled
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
from toolpath.sections import radial_profiles, section_contour, section_polylines
from toolpath.placement import (
    _pose_for_axis,
    cutter_location,
    finishing_phi,
    tool_body_penetrates,
)
from toolpath.gouges import (
    GOUGE_CHUNK_POSES,
    GOUGE_STRIDE_BY_STAGE,
    _gouge_at_pose,
    _gouge_diagnostic,
    _gouge_local_table,
    _gouge_pose_samples,
    _heated_gouge_samples,
    _shrink_samples,
    detect_gouges,
    detect_gouges_detailed,
    gouge_sample_poses,
)
from toolpath.roughing import build_roughing
from toolpath.finishing import build_finishing, exit_moves
from toolpath.pipeline import generate_synthetic_carve_path

__all__ = [
    "CollisionEventLog",
    "FrameCapExceededError",
    "GOUGE_CHUNK_POSES",
    "GOUGE_STRIDE_BY_STAGE",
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
    "cutter_location",
    "detect_gouges",
    "detect_gouges_detailed",
    "exit_moves",
    "finishing_phi",
    "generate_synthetic_carve_path",
    "gouge_sample_poses",
    "max_engaged_displacement",
    "radial_profiles",
    "resample_path",
    "section_contour",
    "section_polylines",
    "soft_limit_runs",
    "tool_body_penetrates",
]
