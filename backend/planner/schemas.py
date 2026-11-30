"""Core data models shared by every pipeline stage.

All lengths are millimetres internally. Plot coordinates: x runs across the
plot width (left to right when standing on the road looking at the plot),
y runs from the road (y=0, the front) to the back of the plot.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Facing = Literal["N", "E", "S", "W"]
Zone = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW", "C"]
Unit = Literal["owner", "rental"]
FinishLevel = Literal["basic", "standard", "premium"]

ROOM_TYPES = [
    "living", "dining", "kitchen", "bedroom", "bath", "toilet", "pooja",
    "parking", "stair", "lobby", "study", "utility", "foyer",
]
CIRCULATION_TYPES = {"living", "dining", "lobby", "foyer"}
HABITABLE_TYPES = {"living", "dining", "kitchen", "bedroom", "study"}
WET_TYPES = {"bath", "toilet", "kitchen", "utility"}


class Plot(BaseModel):
    width_mm: int = Field(gt=3000, le=40000)
    depth_mm: int = Field(gt=3000, le=60000)
    facing: Facing = "E"
    road_width_mm: int = 9000
    corner: bool = False
    city: str = "bengaluru"

    @property
    def area_m2(self) -> float:
        return self.width_mm * self.depth_mm / 1e6


class RoomReq(BaseModel):
    id: str
    type: str
    label: str = ""
    floor: int = 0
    min_area_m2: float
    max_area_m2: Optional[float] = None
    min_width_mm: int = 0
    zone: Optional[Zone] = None
    zone_hard: bool = False  # set when the user explicitly asks for a location
    unit: Unit = "owner"
    attached_to: Optional[str] = None
    fixed_rect: Optional[list[int]] = None  # [x, y, w, h] mm, plot coordinates (direct edits)


class Requirements(BaseModel):
    plot: Plot
    floors: int = Field(default=1, ge=1, le=3)
    bhk: int = Field(default=2, ge=1, le=5)
    budget_inr: Optional[int] = None
    vastu: Literal["none", "preferred", "strict"] = "preferred"
    rental_unit: bool = False
    finish_level: FinishLevel = "standard"
    rooms: list[RoomReq] = []
    adjacency: list[tuple[str, str]] = []
    avoid_adjacent: list[tuple[str, str]] = []
    priorities: dict[str, float] = {}
    notes: list[str] = []
    params: dict = {}  # high-level choices used to build the room program (for rebuilds)

    def room(self, rid: str) -> Optional[RoomReq]:
        return next((r for r in self.rooms if r.id == rid), None)


class Setbacks(BaseModel):
    front: int
    rear: int
    left: int
    right: int


class Envelope(BaseModel):
    plot: Plot
    setbacks: Setbacks
    x0: int
    y0: int
    width: int
    depth: int
    max_footprint_m2: float
    max_builtup_m2: float
    max_floors: int
    far: float
    coverage: float
    room_minimums: dict[str, dict[str, float]]
    violations: list[str] = []
    sources: list[str] = []

    @property
    def rect_area_m2(self) -> float:
        return self.width * self.depth / 1e6


class RoomGeom(BaseModel):
    id: str
    type: str
    label: str
    floor: int
    unit: Unit = "owner"
    x: int
    y: int
    w: int
    h: int
    zone: Optional[str] = None

    @property
    def area_m2(self) -> float:
        return self.w * self.h / 1e6

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h


class Wall(BaseModel):
    floor: int
    x1: int
    y1: int
    x2: int
    y2: int
    thickness: int
    exterior: bool

    @property
    def length(self) -> int:
        return abs(self.x2 - self.x1) + abs(self.y2 - self.y1)


class Opening(BaseModel):
    type: Literal["door", "window", "entrance", "opening", "ventilator"]
    floor: int
    x1: int
    y1: int
    x2: int
    y2: int
    rooms: list[str] = []

    @property
    def width(self) -> int:
        return abs(self.x2 - self.x1) + abs(self.y2 - self.y1)


class FloorPlan(BaseModel):
    level: int
    rooms: list[RoomGeom]
    walls: list[Wall] = []
    openings: list[Opening] = []
    voids: list[dict] = []  # leftover space: shaft / open / terrace
    furniture: list[dict] = []  # auto-placed furniture: {room, type, label, x, y, w, h, height}


class Plan(BaseModel):
    plan_id: str
    floors: list[FloorPlan]
    envelope: Envelope
    scores: dict = {}
    checks: dict = {}
    cost: dict = {}
    meta: dict = {}

    def all_rooms(self) -> list[RoomGeom]:
        return [r for f in self.floors for r in f.rooms]
