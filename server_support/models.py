"""Pydantic request models for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

class StockCfg(BaseModel):
    """Optional stock overrides; every length must be positive.

    ``shape`` selects the stock; R_stock_mm is cylinder-only and X/Y are
    box-only. Shape consistency is checked in ``server.py`` after the override
    is merged with the configured stock (this model cannot see the default).
    """

    model_config = ConfigDict(extra="forbid")

    shape: Literal["cylinder", "box"] | None = None
    R_stock_mm: float | None = Field(default=None, gt=0.0)
    X_stock_mm: float | None = Field(default=None, gt=0.0)
    Y_stock_mm: float | None = Field(default=None, gt=0.0)
    H_stock_mm: float | None = Field(default=None, gt=0.0)
    z_plinth_mm: float | None = Field(default=None, ge=0.0)
    finish_allowance_mm: float | None = Field(default=None, ge=0.0)
    retract_clearance_mm: float | None = Field(default=None, ge=0.0)


class ToolCfg(BaseModel):
    """Optional tool overrides. Blade dimensions are CAD-derived, not client
    overridable; removed cone keys are rejected with 422 naming the key."""

    model_config = ConfigDict(extra="forbid")

    melt_kerf_mm: float | None = Field(default=None, ge=0.0)
    heated_length_mm: float | None = Field(default=None, gt=0.0)


class SimulationRequest(BaseModel):
    sliders: dict[str, float] = Field(default_factory=dict)
    stock_cfg: StockCfg | None = None
    tool_cfg: ToolCfg | None = None
    preset: Literal["demo", "standard"] = "demo"
    #: Optional target mesh, resolved inside ``presets/`` (HTTP 422 on traversal).
    mesh_path: str | None = None


class AutoCarveStateRequest(BaseModel):
    """Browser studio heartbeat for Autonomous Scan-to-Carve mode."""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1, max_length=64)
    state: Literal["off", "listening", "generating", "carving"]
    scan_id: str | None = Field(default=None, max_length=128)


class ModelRenameRequest(BaseModel):
    """Rename display label for a user-owned face scan or imported model."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=80)
