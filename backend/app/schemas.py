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


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class Restore(BaseModel):
    expected_revision: int = Field(ge=1)
    revision: int = Field(ge=1)


class AddHub(Point, Workload):
    expected_revision: int = Field(ge=1)
    name: str | None = Field(default=None, max_length=80)
