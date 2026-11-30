"""Room templates and the room graph.

``build_requirements`` turns high-level choices (BHK, floors, extras) into a
full ``Requirements`` object: rooms with minimum sizes, the floor each sits on,
Vastu zones, required adjacencies and adjacencies to avoid.
"""
from __future__ import annotations

from planner.bylaws.engine import load_pack
from planner.schemas import CIRCULATION_TYPES, Plot, Requirements, RoomReq

VASTU_ZONES = {
    "kitchen": "SE", "master_bed": "SW", "pooja": "NE", "living": "NE",
    "stair": "SW", "toilet": "NW", "parking": "SE",
}
# Comfortable (not minimum) sizes used as targets, m2.
COMFORT = {
    "living": 16.0, "dining": 9.0, "kitchen": 8.0, "bedroom": 11.0, "master": 13.5,
    "bath": 3.6, "toilet": 3.2, "pooja": 2.2, "parking": 14.0, "stair": 8.6,
    "lobby": 4.5, "study": 8.0, "utility": 3.0, "foyer": 3.5,
}


def _room(pack, rid, rtype, floor, label, *, size_key=None, unit="owner", attached_to=None,
          zone=None, scale=1.0):
    mins = pack["room_minimums"][rtype]
    target = COMFORT[size_key or rtype] * scale
    min_area = max(mins["area"], round(target * 0.8, 1))
    return RoomReq(
        id=rid, type=rtype, label=label, floor=floor, unit=unit, attached_to=attached_to,
        min_area_m2=round(min_area, 1), max_area_m2=round(max(target * 1.6, min_area * 1.4), 1),
        min_width_mm=int(mins["width"]), zone=zone,
    )


def build_requirements(
    plot: Plot, *, bhk: int = 2, floors: int = 1, pooja: bool = True, parking: bool = True,
    study: bool = False, rental_unit: bool = False, elderly: bool = False,
    vastu: str = "preferred", budget_inr: int | None = None, finish_level: str = "standard",
    size_scale: float | None = None,
) -> Requirements:
    """Build a complete room program for an independent house.

    Tries a normal program first; if a floor would be too full for the bylaw
    footprint, falls back to a compact program (combined living/dining, no
    separate lobby) and then to stilt parking (ground = parking + stairs).
    """
    from planner.bylaws.engine import compute_envelope

    kw = dict(bhk=bhk, floors=floors, pooja=pooja, parking=parking, study=study, rental_unit=rental_unit,
              elderly=elderly, vastu=vastu, budget_inr=budget_inr, finish_level=finish_level, size_scale=size_scale)
    modes = [(False, False), (False, True)]
    if parking and not rental_unit and floors >= 2:
        modes.append((True, True))
    env = compute_envelope(plot, max(floors, 2 if rental_unit else 1))
    req = None
    for stilt, compact in modes:
        req = _build(plot, stilt=stilt, compact=compact, **kw)
        stair = sum(r.min_area_m2 for r in req.rooms if r.type == "stair")
        fits = all(
            sum(r.min_area_m2 for r in req.rooms if r.floor == f and r.type != "stair") + (stair if req.floors > 1 else 0)
            <= 0.9 * env.max_footprint_m2
            for f in range(req.floors)
        )
        if fits:
            return req
    return req


def _build(
    plot: Plot, *, bhk: int, floors: int, pooja: bool, parking: bool, study: bool, rental_unit: bool,
    elderly: bool, vastu: str, budget_inr: int | None, finish_level: str, size_scale: float | None,
    stilt: bool = False, compact: bool = False,
) -> Requirements:
    params = {"bhk": bhk, "floors": floors, "pooja": pooja, "parking": parking, "study": study,
              "rental_unit": rental_unit, "elderly": elderly, "vastu": vastu, "budget_inr": budget_inr,
              "finish_level": finish_level, "size_scale": size_scale}
    pack = load_pack(plot.city)
    if rental_unit and floors < 2:
        floors = 2
    plot_m2 = plot.area_m2
    # Smaller plots get proportionally smaller comfortable sizes.
    scale = size_scale if size_scale is not None else min(1.0, max(0.62, plot_m2 / 160))
    rooms: list[RoomReq] = []
    adj: list[tuple[str, str]] = []
    avoid: list[tuple[str, str]] = []
    z = (lambda key: VASTU_ZONES.get(key)) if vastu != "none" else (lambda key: None)

    def add(*a, **k):
        r = _room(pack, *a, scale=scale, **k)
        rooms.append(r)
        return r

    notes: list[str] = []
    # Stilt parking (ground = parking + stairs, home above): the usual pattern on 20x30 / 25x40 plots.
    stilt = stilt and parking and not rental_unit and floors >= 2
    if stilt:
        notes.append("Stilt parking: ground floor has parking and stairs; the home starts on the first floor")
    owner_floor0 = 1 if (rental_unit or stilt) else 0
    if parking and floors == 1 and plot_m2 < 100:
        parking = False
        notes.append("Car parking dropped: plot too small for parking inside a single-floor house")
    if floors == 1 and plot_m2 < 200:
        study = False if study and bhk >= 3 else study
    tiny = plot_m2 < 75  # e.g. 20x30 / 20x40 ft
    if tiny and pooja and compact:
        pooja = False
        notes.append("Pooja as a niche in the living room (plot too small for a separate pooja room)")
    if parking:
        add("parking", "parking", 0, "Car parking", zone=z("parking"))
    if floors > 1:
        st = add("stair", "stair", 0, "Staircase", zone=z("stair"))
        if tiny:
            # straight single-flight stair instead of a dog-leg: about 0.9-1.0 m wide
            st.label, st.min_area_m2, st.max_area_m2, st.min_width_mm = "Staircase (straight)", 3.6, 5.5, 900

    if rental_unit:
        add("r_living", "living", 0, "Rental living", unit="rental")
        add("r_kitchen", "kitchen", 0, "Rental kitchen", unit="rental")
        add("r_bed", "bedroom", 0, "Rental bedroom", unit="rental")
        add("r_bath", "bath", 0, "Rental bath", unit="rental", attached_to="r_bed")
        adj += [("r_kitchen", "r_living"), ("r_bed", "r_living"), ("r_bath", "r_bed")]

    f0 = owner_floor0
    if compact:
        notes.append("Compact layout: combined living and dining to fit the plot")
    if f0 > 0 and not compact:
        add(f"lobby_{f0}", "lobby", f0, "Lobby")
    add("living", "living", f0, "Living / dining" if compact else "Living", zone=z("living"))
    if not compact:
        add("dining", "dining", f0, "Dining")
        adj += [("living", "dining"), ("kitchen", "dining")]
    else:
        adj += [("kitchen", "living")]
    add("kitchen", "kitchen", f0, "Kitchen", zone=z("kitchen"))
    if pooja:
        add("pooja", "pooja", f0, "Pooja", zone=z("pooja"))
    add("toilet", "toilet", f0, "Toilet", zone=z("toilet"))
    avoid += [("kitchen", "toilet")]
    if pooja:
        avoid += [("pooja", "toilet")]
    if f0 > 0 and not compact:
        adj += [(f"lobby_{f0}", "living"), ("stair", f"lobby_{f0}")]
    elif floors > 1:
        adj += [("stair", "living")]

    # Distribute bedrooms over the owner floors.
    owner_floors = list(range(f0, floors))
    bed_floor: list[int] = []
    if len(owner_floors) == 1:
        bed_floor = [f0] * bhk
    else:
        # Ground (or first owner) floor keeps one bedroom (guests / elderly), rest go up.
        first = 1 if (elderly or bhk >= 3 or len(owner_floors) == 2) else 0
        if compact and plot_m2 < 75 and not elderly:
            first = 0  # tiny plots: living floor stays open, bedrooms go up
        bed_floor = [f0] * first
        upper = owner_floors[1:]
        for i in range(bhk - first):
            bed_floor.append(upper[i % len(upper)])
        bed_floor.sort()
    master_floor = f0 if elderly else bed_floor[-1]

    master_done = False
    n_other = 1
    for i, fl in enumerate(bed_floor):
        is_master = not master_done and fl == master_floor
        if not is_master:
            n_other += 1
        rid = "master_bed" if is_master else f"bed_{n_other}"
        label = "Master bedroom" if is_master else f"Bedroom {n_other}"
        add(rid, "bedroom", fl, label, size_key="master" if is_master else "bedroom",
            zone=z("master_bed") if is_master else None)
        # Compact single-floor homes: only the master bedroom gets an attached bath;
        # other bedrooms share the common toilet.
        if compact and plot_m2 < 75:
            pass  # tiny plots: one shared bath per bedroom floor (added below)
        elif (not (compact and fl == f0)) and (is_master or floors > 1 or plot_m2 >= 200):
            bath_id = "master_bath" if is_master else f"bath_{n_other}"
            add(bath_id, "bath", fl, "Master bath" if is_master else f"Bath {n_other}", attached_to=rid)
            adj.append((bath_id, rid))
        master_done = master_done or is_master

    if compact and plot_m2 < 75:
        for fl in sorted({f for f in bed_floor if f != f0}):
            add(f"bath_f{fl}", "bath", fl, "Common bath")
    for fl in owner_floors[1:]:
        if not any(r.id == f"lobby_{fl}" for r in rooms):
            # a compact upper floor with a single bedroom can open straight off the stairs
            beds_here = [r for r in rooms if r.floor == fl and r.type == "bedroom"]
            if compact and len(beds_here) == 1 and not (study and fl == owner_floors[-1]):
                adj.append(("stair", beds_here[0].id))
                continue
            add(f"lobby_{fl}", "lobby", fl, "Lobby")
            adj.append(("stair", f"lobby_{fl}"))
    if study:
        add("study", "study", owner_floors[-1], "Study")
    if floors == 1 and plot_m2 >= 150:
        add("utility", "utility", 0, "Utility")
        adj.append(("utility", "kitchen"))

    if compact and tiny:
        # tiny plots: use the code minimum widths (habitable 2.4 m, kitchen 1.8 m)
        # instead of the more generous defaults, so rooms can pack on narrow sites
        narrow = {"living": 2700, "bedroom": 2400, "kitchen": 1800, "toilet": 1200, "bath": 1200}
        for r in rooms:
            if r.type in narrow:
                r.min_width_mm = min(r.min_width_mm, narrow[r.type])
    return Requirements(
        plot=plot, floors=floors, bhk=bhk, budget_inr=budget_inr, vastu=vastu,
        rental_unit=rental_unit, finish_level=finish_level, rooms=rooms,
        adjacency=adj, avoid_adjacent=avoid, notes=notes, params=params,
    )


def room_graph(req: Requirements) -> dict:
    """Nodes = rooms, edges = required adjacencies (+ circulation needs)."""
    nodes = [{"id": r.id, "type": r.type, "floor": r.floor, "unit": r.unit,
              "min_area_m2": r.min_area_m2, "zone": r.zone} for r in req.rooms]
    edges = [{"a": a, "b": b, "kind": "required"} for a, b in req.adjacency]
    edges += [{"a": a, "b": b, "kind": "avoid"} for a, b in req.avoid_adjacent]
    for r in req.rooms:
        if r.type not in CIRCULATION_TYPES and r.type not in ("parking", "stair") and not r.attached_to:
            edges.append({"a": r.id, "b": "*circulation*", "kind": "reachable"})
    return {"nodes": nodes, "edges": edges}
