"""Automatic furniture layout.

For every room, a short list of standard-size items is placed against walls
(or free-standing in the middle), never inside a door's swing or an open
passage, never overlapping each other. Items that don't fit are skipped, so a
small room simply gets less furniture. The result shows that each room is
usable, and it is drawn in 2D, the exports and the 3D model.

Sizes are common Indian residential sizes in mm.
"""
from __future__ import annotations

from planner.schemas import FloorPlan, Opening, RoomGeom

INSET = 120  # half an interior wall plus a little clearance
STEP = 150


class _Room:
    def __init__(self, r: RoomGeom, fp: FloorPlan):
        self.r = r
        self.x0, self.y0 = r.x + INSET, r.y + INSET
        self.x1, self.y1 = r.x2 - INSET, r.y2 - INSET
        self.blocked: list[tuple[float, float, float, float]] = []  # keep-out rects
        self.items: list[dict] = []
        self.door_sides: set[str] = set()
        self.window_spans: dict[str, list[tuple[int, int]]] = {s: [] for s in ("front", "back", "left", "right")}
        for o in fp.openings:
            if r.id not in o.rooms:
                continue
            side = self._side_of(o)
            if not side:
                continue
            if o.type in ("window", "ventilator"):
                lo, hi = (min(o.x1, o.x2), max(o.x1, o.x2)) if side in ("front", "back") else (min(o.y1, o.y2), max(o.y1, o.y2))
                self.window_spans[side].append((lo, hi))
                continue
            self.door_sides.add(side)
            depth = 1000 if o.type == "opening" else o.width + 100
            self.blocked.append(self._band(o, side, depth))

    def _side_of(self, o: Opening):
        r = self.r
        if o.y1 == o.y2:
            if o.y1 == r.y:
                return "front"
            if o.y1 == r.y2:
                return "back"
        elif o.x1 == o.x2:
            if o.x1 == r.x:
                return "left"
            if o.x1 == r.x2:
                return "right"
        return None

    def _band(self, o: Opening, side: str, depth: float):
        """Keep-out rectangle in front of an opening, inside the room."""
        if side in ("front", "back"):
            a, b = min(o.x1, o.x2) - 100, max(o.x1, o.x2) + 100
            return (a, self.r.y, b, self.r.y + depth) if side == "front" else (a, self.r.y2 - depth, b, self.r.y2)
        a, b = min(o.y1, o.y2) - 100, max(o.y1, o.y2) + 100
        return (self.r.x, a, self.r.x + depth, b) if side == "left" else (self.r.x2 - depth, a, self.r.x2, b)

    # ------------------------------------------------------------------ geometry
    def wall_len(self, side: str) -> float:
        return (self.x1 - self.x0) if side in ("front", "back") else (self.y1 - self.y0)

    def free(self, rect, gap: float = 0) -> bool:
        x0, y0, x1, y1 = rect
        if x0 < self.x0 - 1 or y0 < self.y0 - 1 or x1 > self.x1 + 1 or y1 > self.y1 + 1:
            return False
        for bx0, by0, bx1, by1 in self.blocked + [(i["x"], i["y"], i["x"] + i["w"], i["y"] + i["h"]) for i in self.items]:
            if x0 < bx1 + gap and bx0 < x1 + gap and y0 < by1 + gap and by0 < y1 + gap:
                return False
        return True

    def under_window(self, side: str, a: float, b: float) -> bool:
        return any(lo < b and a < hi for lo, hi in self.window_spans[side])

    def against(self, side: str, length: float, depth: float, *, prefer: str = "center", avoid_windows=False,
                gap: float = 0):
        """Rect for an item with its back to ``side``; ``length`` runs along the wall."""
        L = self.wall_len(side)
        if length > L:
            return None
        if side in ("front", "back"):
            lo, hi = self.x0, self.x1
        else:
            lo, hi = self.y0, self.y1
        n = int((L - length) // STEP)
        centre = (n // 2)
        order = {"center": sorted(range(n + 1), key=lambda k: abs(k - centre)),
                 "start": list(range(n + 1)), "end": list(range(n, -1, -1))}[prefer]
        for k in order:
            a = lo + k * STEP if k < n else hi - length
            if prefer == "center" and k == centre:
                a = lo + (L - length) / 2
            b = a + length
            if avoid_windows and self.under_window(side, a, b):
                continue
            if side == "front":
                rect = (a, self.y0, b, self.y0 + depth)
            elif side == "back":
                rect = (a, self.y1 - depth, b, self.y1)
            elif side == "left":
                rect = (self.x0, a, self.x0 + depth, b)
            else:
                rect = (self.x1 - depth, a, self.x1, b)
            if self.free(rect, gap):
                return rect
        return None

    def centered(self, w: float, h: float, clearance: float = 600):
        cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        for dx in (0, -STEP, STEP, -2 * STEP, 2 * STEP):
            for dy in (0, -STEP, STEP, -2 * STEP, 2 * STEP):
                rect = (cx - w / 2 + dx, cy - h / 2 + dy, cx + w / 2 + dx, cy + h / 2 + dy)
                grown = (rect[0] - clearance, rect[1] - clearance, rect[2] + clearance, rect[3] + clearance)
                if (grown[0] >= self.x0 - 1 and grown[1] >= self.y0 - 1 and grown[2] <= self.x1 + 1 and grown[3] <= self.y1 + 1
                        and self.free(rect, 100)):
                    return rect
        return None

    def anywhere(self, w: float, h: float, clearance: float = 450):
        """Free spot for a free-standing item, scanning the room, closest to the centre first."""
        cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        spots = []
        x = self.x0 + clearance
        while x + w <= self.x1 - clearance + 1:
            y = self.y0 + clearance
            while y + h <= self.y1 - clearance + 1:
                spots.append((abs(x + w / 2 - cx) + abs(y + h / 2 - cy), (x, y, x + w, y + h)))
                y += STEP
            x += STEP
        for _, rect in sorted(spots):
            if self.free(rect, 100):
                return rect
        return None

    def add(self, rect, kind: str, label: str, height: float):
        if not rect:
            return None
        x0, y0, x1, y1 = rect
        item = {"room": self.r.id, "type": kind, "label": label, "x": round(x0), "y": round(y0),
                "w": round(x1 - x0), "h": round(y1 - y0), "height": height}
        self.items.append(item)
        return item

    def sides_by_preference(self, avoid_doors=True):
        sides = ["back", "left", "right", "front"]
        sides.sort(key=lambda s: ((s in self.door_sides) if avoid_doors else 0, -self.wall_len(s)))
        return sides


def _opposite(side: str) -> str:
    return {"front": "back", "back": "front", "left": "right", "right": "left"}[side]


def _first(room: _Room, sides, length, depth, **kw):
    for s in sides:
        rect = room.against(s, length, depth, **kw)
        if rect:
            return s, rect
    return None, None


# ---------------------------------------------------------------------- room types
def _bedroom(rm: _Room):
    small = min(rm.x1 - rm.x0, rm.y1 - rm.y0) < 2900
    bw, bl = (1500, 1950) if small else (1800, 2000)
    side, rect = _first(rm, rm.sides_by_preference(), bw, bl)
    if not rect and not small:
        side, rect = _first(rm, rm.sides_by_preference(), 1500, 1950)
    bed = rm.add(rect, "bed", "Bed", 0.5)
    if bed:
        bed["against"] = side  # headboard wall (pillows are drawn on this end)
        # bedside tables on both sides of the bed, against the same wall
        for off in (-1, 1):
            if side in ("front", "back"):
                x = bed["x"] - 450 if off < 0 else bed["x"] + bed["w"]
                y = rm.y0 if side == "front" else rm.y1 - 400
                r = (x, y, x + 450, y + 400)
            else:
                y = bed["y"] - 450 if off < 0 else bed["y"] + bed["h"]
                x = rm.x0 if side == "left" else rm.x1 - 400
                r = (x, y, x + 400, y + 450)
            if rm.free(r):
                rm.add(r, "side_table", "", 0.5)
    sides = [s for s in rm.sides_by_preference() if s != side]
    for length in (1800, 1500, 1200, 900):
        _, rect = _first(rm, sides, length, 600, prefer="end", avoid_windows=True, gap=50)
        if rect:
            rm.add(rect, "wardrobe", "Wardrobe", 2.1)
            break


def _living(rm: _Room):
    s, sofa = None, None
    for length in (2100, 1800, 1500):
        s, sofa = _first(rm, rm.sides_by_preference(), length, 850)
        if sofa:
            break
    if not sofa:
        return
    rm.add(sofa, "sofa", "Sofa", 0.8)
    opp = _opposite(s)
    tv = rm.against(opp, 1500, 400) or rm.against(opp, 1200, 400)
    rm.add(tv, "tv_unit", "TV", 0.6)
    # coffee table in front of the sofa
    x0, y0, x1, y1 = sofa
    if s == "back":
        r = ((x0 + x1) / 2 - 500, y0 - 400 - 500, (x0 + x1) / 2 + 500, y0 - 400)
    elif s == "front":
        r = ((x0 + x1) / 2 - 500, y1 + 400, (x0 + x1) / 2 + 500, y1 + 900)
    elif s == "left":
        r = (x1 + 400, (y0 + y1) / 2 - 500, x1 + 900, (y0 + y1) / 2 + 500)
    else:
        r = (x0 - 900, (y0 + y1) / 2 - 500, x0 - 400, (y0 + y1) / 2 + 500)
    if rm.free(r, 100):
        rm.add(r, "coffee_table", "", 0.45)


def _dining(rm: _Room, label_combined=False):
    W, H = rm.x1 - rm.x0, rm.y1 - rm.y0
    long_x = W >= H
    # dining rooms are often also the passage between rooms, so try smaller tables and tighter
    # clearances before giving up, and search the whole room rather than only near the centre
    options = [(1600, 900, 6, 550), (1200, 800, 4, 550), (1200, 800, 4, 450), (900, 900, 4, 450), (900, 800, 4, 400), (800, 800, 2, 350)]
    for tw, th, seats, clear in options:
        w, h = (tw, th) if long_x else (th, tw)
        rect = rm.centered(w, h, clearance=clear) or rm.anywhere(w, h, clearance=clear)
        if rect:
            rm.add(rect, "dining_table", f"Table ({seats})", 0.75)
            x0, y0, x1, y1 = rect
            per_side = seats // 2 if seats > 4 else 2
            for k in range(per_side):  # chairs along the long sides, only where they fit
                if long_x:
                    cx = x0 + (k + 0.5) * (x1 - x0) / per_side
                    spots = [(cx - 225, y0 - 500), (cx - 225, y1 + 50)]
                else:
                    cy = y0 + (k + 0.5) * (y1 - y0) / per_side
                    spots = [(x0 - 500, cy - 225), (x1 + 50, cy - 225)]
                for sx, sy in spots:
                    r = (sx, sy, sx + 450, sy + 450)
                    if rm.free(r):
                        rm.items.append({"room": rm.r.id, "type": "chair", "label": "", "x": round(sx), "y": round(sy),
                                         "w": 450, "h": 450, "height": 0.45})
            return


def _kitchen(rm: _Room):
    sides = rm.sides_by_preference()
    first = None
    for s in sides:
        L = rm.wall_len(s)
        for length in (L, L - 300, L - 600, L - 900, 1800, 1500, 1200):
            if length < 900:
                continue
            rect = rm.against(s, length, 600, prefer="center")
            if rect:
                first = (s, rect)
                break
        if first:
            break
    if not first:
        return
    s, rect = first
    rm.add(rect, "counter", "Counter", 0.9)
    # sink on the counter (under a window if there is one), hob next to it
    x0, y0, x1, y1 = rect
    along_x = s in ("front", "back")
    length = (x1 - x0) if along_x else (y1 - y0)
    win = next(iter(rm.window_spans[s]), None)
    centre = ((win[0] + win[1]) / 2) if win else ((x0 + x1) / 2 if along_x else (y0 + y1) / 2)
    lo = x0 if along_x else y0
    sink_c = min(max(centre, lo + 350), lo + length - 350)
    hob_c = sink_c + 900 if sink_c + 900 + 350 <= lo + length else sink_c - 900
    for c, kind, lbl in ((sink_c, "sink", "Sink"), (hob_c, "hob", "Hob")):
        if abs(c - sink_c) > 1 and not (lo + 300 <= c <= lo + length - 300):
            continue
        if along_x:
            rm.items.append({"room": rm.r.id, "type": kind, "label": lbl, "x": round(c - 300), "y": round(y0 + 75),
                             "w": 600, "h": 450, "height": 0.92})
        else:
            rm.items.append({"room": rm.r.id, "type": kind, "label": lbl, "x": round(x0 + 75), "y": round(c - 300),
                             "w": 450, "h": 600, "height": 0.92})
    # second leg of an L if there is room on an adjacent wall
    adj = [t for t in sides if t not in (s, _opposite(s))]
    for t in adj:
        L = rm.wall_len(t) - 600
        if L >= 900:
            r2 = rm.against(t, min(L, 1800), 600, prefer="end" if t in ("right", "back") else "start", avoid_windows=False)
            if r2:
                rm.add(r2, "counter", "", 0.9)
                break


def _bath(rm: _Room):
    sides = rm.sides_by_preference()
    s, wc = _first(rm, sides, 450, 700, prefer="end")
    rm.add(wc, "wc", "WC", 0.4)
    _, basin = _first(rm, [t for t in sides if t != s] + [s], 550, 450, prefer="start")
    rm.add(basin, "basin", "", 0.85)
    if (rm.x1 - rm.x0) * (rm.y1 - rm.y0) >= 2.4e6:
        for t in sides:
            r = rm.against(t, 900, 900, prefer="start")
            if r:
                rm.add(r, "shower", "Shower", 0.05)
                break


def _pooja(rm: _Room):
    _, r = _first(rm, rm.sides_by_preference(), min(1200, max(600, rm.wall_len("back") - 100)), 450)
    rm.add(r, "altar", "Mandir", 1.2)


def _parking(rm: _Room):
    """Car (or a bike) parked clear of any door, centred if possible, otherwise slid sideways."""
    W, H = rm.x1 - rm.x0, rm.y1 - rm.y0
    cx, cy = (rm.x0 + rm.x1) / 2, (rm.y0 + rm.y1) / 2
    for kind, label, (w, h), height in (("car", "Car", (1750, 4300), 1.5), ("bike", "Bike", (700, 1900), 1.1)):
        for ww, hh in ((w, h), (h, w)):
            if ww > W or hh > H:
                continue
            spots = []
            x = rm.x0
            while x + ww <= rm.x1 + 1:
                y = rm.y0
                while y + hh <= rm.y1 + 1:
                    spots.append((abs(x + ww / 2 - cx) + abs(y + hh / 2 - cy), (x, y, x + ww, y + hh)))
                    y += STEP
                x += STEP
            for _, rect in sorted(spots):
                if rm.free(rect):
                    rm.add(rect, kind, label, height)
                    return


def _study(rm: _Room):
    s, desk = _first(rm, rm.sides_by_preference(), 1200, 600)
    rm.add(desk, "desk", "Desk", 0.75)
    _, shelf = _first(rm, [t for t in rm.sides_by_preference() if t != s], 900, 350, avoid_windows=True)
    rm.add(shelf, "shelf", "Shelf", 2.0)


def _utility(rm: _Room):
    s, wm = _first(rm, rm.sides_by_preference(), 600, 600, prefer="start")
    rm.add(wm, "washer", "WM", 0.85)
    _, sink = _first(rm, rm.sides_by_preference(), 500, 450, prefer="end")
    rm.add(sink, "sink", "", 0.85)


def _foyer(rm: _Room):
    _, r = _first(rm, rm.sides_by_preference(), 900, 350)
    rm.add(r, "shoe_rack", "Shoes", 1.0)


PLACERS = {"bedroom": _bedroom, "living": _living, "dining": _dining, "kitchen": _kitchen, "bath": _bath,
           "toilet": _bath, "pooja": _pooja, "parking": _parking, "study": _study, "utility": _utility,
           "foyer": _foyer}


def furnish(fp: FloorPlan) -> list[dict]:
    out: list[dict] = []
    for r in fp.rooms:
        fn = PLACERS.get(r.type)
        if not fn:
            continue
        rm = _Room(r, fp)
        try:
            fn(rm)
            # combined living/dining in compact homes also gets a small dining table
            if r.type == "living" and "dining" in r.label.lower():
                _dining(rm)
        except Exception:  # furniture is decoration: never break a plan over it
            continue
        out += rm.items
    return out


def furnish_floors(floors: list[FloorPlan]) -> list[FloorPlan]:
    for fp in floors:
        fp.furniture = furnish(fp)
    return floors
