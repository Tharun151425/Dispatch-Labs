from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class HubSource(BaseModel):
    mode: Literal["random", "curated", "upload", "empty"] = "random"
    seed: int | None = Field(default=None, ge=1, le=999_999)
    count: int | None = Field(default=None, ge=1, le=10)
    source_name: str | None = Field(default=None, max_length=80)
    rows: list[Any] | None = None

    @model_validator(mode="after")
    def check(self):
        if self.mode == "random" and (self.seed is None or self.count is None):
            raise ValueError("random mode needs seed and count")
        if self.mode == "curated" and not self.source_name:
            raise ValueError("curated mode needs source_name")
        if self.mode == "upload" and self.rows is None:
            raise ValueError("upload mode needs rows")
        return self


class CreateScenario(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    hubs: HubSource


class ReplaceHubs(HubSource):
    expected_revision: int = Field(ge=1)


class Workload(BaseModel):
    capacity_units: int = Field(default=40, ge=1, le=500)
    booked_units: int = Field(default=8, ge=0, le=500)

    @model_validator(mode="after")
    def check(self):
        if self.booked_units > self.capacity_units:
            raise ValueError("booked_units cannot exceed capacity_units")
        return self


class EditHub(Workload):
    expected_revision: int = Field(ge=1)
    name: str | None = Field(default=None, max_length=80)


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class SnapRequest(Point):
    scenario_id: str | None = Field(default=None, max_length=40)
    revision: int | None = Field(default=None, ge=1)
    kind: Literal["hub", "order"] = "hub"


class OrderOp(BaseModel):
    """POST /scenarios/{id}/orders: generate a wave, append one random order, or add a confirmed pin."""
    expected_revision: int = Field(ge=1)
    operation: Literal["generate", "append", "manual"]
    seed: int | None = Field(default=None, ge=1, le=999_999)
    count: int | None = Field(default=None, ge=0, le=200)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    units: int = Field(default=1, ge=1, le=3)
    handover_s: int = Field(default=180, ge=60, le=600)

    @model_validator(mode="after")
    def check(self):
        if self.operation == "generate" and (self.seed is None or self.count is None):
            raise ValueError("generate needs seed and count")
        if self.operation == "manual" and (self.lat is None or self.lon is None):
            raise ValueError("manual needs lat and lon")
        return self


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class Restore(BaseModel):
    expected_revision: int = Field(ge=1)
    revision: int = Field(ge=1)


class AddHub(Point, Workload):
    expected_revision: int = Field(ge=1)
    name: str | None = Field(default=None, max_length=80)
