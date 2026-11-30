"""SVG, PDF, DXF and glTF (GLB) exporters."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from planner.render.drawing import ROOM_COLORS, arc_points, floor_primitives

FURN_3D = {"bed": "#F2F2F2", "side_table": "#A8865F", "wardrobe": "#9C7A55", "sofa": "#6D8FA6", "tv_unit": "#4A4A4A",
           "coffee_table": "#A8865F", "dining_table": "#A8865F", "chair": "#8A6E52", "counter": "#C9C2B6",
           "sink": "#B9C4C9", "hob": "#2F2F2F", "wc": "#FFFFFF", "basin": "#FFFFFF", "shower": "#BFD9E2",
           "altar": "#C9A44C", "car": "#B03A2E", "bike": "#333333", "desk": "#A8865F", "shelf": "#9C7A55",
           "washer": "#E8E8E8", "shoe_rack": "#9C7A55"}
from planner.schemas import Plan

MARGIN = 2200


# ---------------------------------------------------------------- SVG
def floor_svg(plan: Plan, level: int, px_per_m: float = 60) -> str:
    env = plan.envelope
    W, D = env.plot.width_mm, env.plot.depth_mm
    x0, y0 = -MARGIN, -MARGIN
    vw, vh = W + 2 * MARGIN, D + 2 * MARGIN

    def Y(y):  # flip: road at the bottom of the drawing
        return D - y

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {-MARGIN} {vw} {vh}" '
             f'width="{vw / 1000 * px_per_m:.0f}" height="{vh / 1000 * px_per_m:.0f}" font-family="Helvetica, Arial, sans-serif">',
             f'<rect x="{x0}" y="{-MARGIN}" width="{vw}" height="{vh}" fill="white"/>',
             '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
             'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#000"/></marker></defs>']
    for p in floor_primitives(plan, level):
        d = p.data
        if p.kind == "rect":
            dash = ' stroke-dasharray="120 80"' if d.get("dash") else ""
            rid = f' data-room="{d["room"]}"' if d.get("room") else ""
            parts.append(f'<rect x="{d["x"]}" y="{Y(d["y"] + d["h"])}" width="{d["w"]}" height="{d["h"]}" '
                         f'fill="{d["fill"]}" stroke="{d["stroke"]}" stroke-width="{d["sw"]}"{dash}{rid}/>')
        elif p.kind == "line":
            mk = ' marker-end="url(#arr)"' if d.get("arrow") else ""
            parts.append(f'<line x1="{d["x1"]:.0f}" y1="{Y(d["y1"]):.0f}" x2="{d["x2"]:.0f}" y2="{Y(d["y2"]):.0f}" '
                         f'stroke="{d["stroke"]}" stroke-width="{d["sw"]}" stroke-linecap="square"{mk}/>')
        elif p.kind == "arc":
            pts = arc_points(d["cx"], d["cy"], d["r"], d["a0"], d["a1"])
            path = "M" + " L".join(f"{x:.0f} {Y(y):.0f}" for x, y in pts)
            dash = "" if d.get("solid") else ' stroke-dasharray="40 30"'
            parts.append(f'<path d="{path}" fill="none" stroke="{d["stroke"]}" stroke-width="{d["sw"]}"{dash}/>')
        elif p.kind == "text":
            rot = f' transform="rotate({d["rotate"]} {d["x"]:.0f} {Y(d["y"]):.0f})"' if d.get("rotate") else ""
            parts.append(f'<text x="{d["x"]:.0f}" y="{Y(d["y"]):.0f}" font-size="{d["size"]:.0f}" text-anchor="middle" '
                         f'font-weight="{d.get("weight", "normal")}" fill="{d.get("fill", "#111")}"{rot}>{escape(d["text"])}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------- PDF
def plan_pdf(plan: Plan, title: str = "AI House Planner — draft plan") -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pw, ph = landscape(A3)
    c = canvas.Canvas(buf, pagesize=(pw, ph))
    env = plan.envelope
    W, D = env.plot.width_mm, env.plot.depth_mm
    for level in range(len(plan.floors)):
        avail_w, avail_h = pw * 0.62, ph - 120
        s = min(avail_w / (W + 2 * MARGIN), avail_h / (D + 2 * MARGIN))
        ox, oy = 40 + MARGIN * s, 60 + MARGIN * s

        def T(x, y):
            return ox + x * s, oy + y * s

        for p in floor_primitives(plan, level):
            d = p.data
            if p.kind == "rect":
                x, y = T(d["x"], d["y"])
                c.setDash(6, 4) if d.get("dash") else c.setDash()
                if d["fill"] != "none":
                    c.setFillColor(HexColor(d["fill"]))
                if d["stroke"] != "none":
                    c.setStrokeColor(HexColor(d["stroke"]))
                    c.setLineWidth(max(0.3, d["sw"] * s))
                c.rect(x, y, d["w"] * s, d["h"] * s, stroke=d["stroke"] != "none", fill=d["fill"] != "none")
                c.setDash()
            elif p.kind == "line":
                c.setStrokeColor(HexColor(d["stroke"]))
                c.setLineWidth(max(0.3, d["sw"] * s))
                c.line(*T(d["x1"], d["y1"]), *T(d["x2"], d["y2"]))
            elif p.kind == "arc":
                c.setStrokeColor(HexColor(d["stroke"]))
                c.setLineWidth(0.4)
                c.setDash() if d.get("solid") else c.setDash(2, 2)
                pts = [T(x, y) for x, y in arc_points(d["cx"], d["cy"], d["r"], d["a0"], d["a1"])]
                for a, b in zip(pts, pts[1:]):
                    c.line(*a, *b)
                c.setDash()
            elif p.kind == "text":
                c.setFillColor(HexColor(d.get("fill", "#111111")))
                font = "Helvetica-Bold" if d.get("weight") == "bold" else "Helvetica"
                size = max(4, d["size"] * s * 1.0)
                c.setFont(font, size)
                x, y = T(d["x"], d["y"])
                if d.get("rotate"):
                    c.saveState()
                    c.translate(x, y)
                    c.rotate(90)
                    c.drawCentredString(0, 0, d["text"])
                    c.restoreState()
                else:
                    c.drawCentredString(x, y, d["text"])
        _pdf_sidebar(c, plan, pw, ph, level, title)
        c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_sidebar(c, plan: Plan, pw, ph, level, title):
    x = pw * 0.68
    y = ph - 50
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(x, y, title)
    y -= 22
    env = plan.envelope
    c.setFont("Helvetica", 10)
    lines = [
        f"Plot: {env.plot.width_mm / 304.8:.0f} x {env.plot.depth_mm / 304.8:.0f} ft, {env.plot.facing}-facing, {env.plot.city.title()}",
        f"Setbacks (m): front {env.setbacks.front / 1000}, rear {env.setbacks.rear / 1000}, "
        f"left {env.setbacks.left / 1000}, right {env.setbacks.right / 1000}",
        f"Max footprint {env.max_footprint_m2} m2/floor, FAR {env.far}, floors {len(plan.floors)}",
        "",
        "Scores: " + ", ".join(f"{k} {plan.scores.get(k)}" for k in ("overall", "vastu", "light", "efficiency", "privacy")),
    ]
    if plan.cost:
        lines += ["", f"Estimated cost ({plan.cost['finish_level']}): Rs {plan.cost['total_inr']:,}",
                  f"About Rs {plan.cost['per_sqft_inr']:,} per sq ft, built-up {plan.cost['builtup_m2']} m2"]
    lines += ["", "Rooms on this floor:"]
    for r in plan.floors[level].rooms:
        lines.append(f"  {r.label}: {r.w / 1000:.2f} x {r.h / 1000:.2f} m ({r.area_m2 * 10.764:.0f} sq ft)")
    lines += ["", "DRAFT FOR DISCUSSION ONLY. Not a structural design or an",
              "approval drawing. A licensed architect/engineer must review,",
              "design the structure and sign any plan submitted for approval."]
    for ln in lines:
        c.drawString(x, y, ln)
        y -= 14


# ---------------------------------------------------------------- DXF
def plan_dxf(plan: Plan) -> bytes:
    import ezdxf

    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    for name, color in (("PLOT", 8), ("SETBACK", 9), ("WALLS", 7), ("DOORS", 1), ("WINDOWS", 5), ("TEXT", 3), ("ROOMS", 253), ("FURNITURE", 8)):
        doc.layers.add(name, color=color)
    msp = doc.modelspace()
    env = plan.envelope
    W = env.plot.width_mm
    for level in range(len(plan.floors)):
        dx = level * (W + 2 * MARGIN)
        for p in floor_primitives(plan, level):
            d = p.data
            if p.kind == "rect":
                layer = "FURNITURE" if d.get("furniture") else "ROOMS" if d.get("room") else ("PLOT" if d["x"] == 0 else "SETBACK")
                x, y = d["x"] + dx, d["y"]
                msp.add_lwpolyline([(x, y), (x + d["w"], y), (x + d["w"], y + d["h"]), (x, y + d["h"])],
                                   close=True, dxfattribs={"layer": layer})
            elif p.kind == "line":
                layer = ("WALLS" if d["stroke"] == "#2B2B2B" else "WINDOWS" if d["stroke"] == "#3A78B5"
                         else "FURNITURE" if d["stroke"] in ("#B5B5B5", "#B8CDD4", "#A8A8A8") else "DOORS")
                if layer == "WALLS":
                    # draw walls as closed outlines with true thickness
                    t = d["sw"] / 2
                    x1, y1, x2, y2 = d["x1"] + dx, d["y1"], d["x2"] + dx, d["y2"]
                    if y1 == y2:
                        pts = [(x1 - t, y1 - t), (x2 + t, y1 - t), (x2 + t, y1 + t), (x1 - t, y1 + t)]
                    else:
                        pts = [(x1 - t, y1 - t), (x1 + t, y1 - t), (x1 + t, y2 + t), (x1 - t, y2 + t)]
                    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "WALLS"})
                else:
                    msp.add_line((d["x1"] + dx, d["y1"]), (d["x2"] + dx, d["y2"]), dxfattribs={"layer": layer})
            elif p.kind == "arc":
                msp.add_arc((d["cx"] + dx, d["cy"]), d["r"], d["a0"], d["a1"],
                            dxfattribs={"layer": "FURNITURE" if d.get("solid") else "DOORS"})
            elif p.kind == "text":
                t = msp.add_text(d["text"], height=d["size"] * 0.8, dxfattribs={"layer": "TEXT", "rotation": -d.get("rotate", 0)})
                t.set_placement((d["x"] + dx, d["y"]), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
    out = io.StringIO()
    doc.write(out)
    return out.getvalue().encode()


# ---------------------------------------------------------------- 3D (GLB)
def plan_glb(plan: Plan) -> bytes:
    import numpy as np
    import trimesh

    H, SLAB = 3.0, 0.125
    meshes = []

    def box(x0, y0, z0, x1, y1, z1, color):
        # plot x -> X, height -> Y (glTF up), plot y -> -Z so the road faces the viewer
        ex = (abs(x1 - x0), abs(z1 - z0), abs(y1 - y0))
        if min(ex) <= 1e-4:
            return
        m = trimesh.creation.box(extents=ex)
        m.apply_translation(((x0 + x1) / 2, (z0 + z1) / 2, -(y0 + y1) / 2))
        rgba = [int(color[i:i + 2], 16) for i in (1, 3, 5)] + [255]
        m.visual.face_colors = np.tile(rgba, (len(m.faces), 1))
        meshes.append(m)

    for fp in plan.floors:
        z = fp.level * H
        # floor slabs coloured by room type
        for r in fp.rooms:
            box(r.x / 1000, r.y / 1000, z, r.x2 / 1000, r.y2 / 1000, z + 0.02, ROOM_COLORS.get(r.type, "#DDDDDD"))
            if r.type == "stair":
                steps = 10
                horiz = r.w >= r.h
                for i in range(steps):
                    t0, t1 = i / steps, (i + 1) / steps
                    h = z + H * (i + 1) / steps
                    if horiz:
                        box((r.x + r.w * t0) / 1000, r.y / 1000, h - 0.18, (r.x + r.w * t1) / 1000, r.y2 / 1000, h, "#B9B2D6")
                    else:
                        box(r.x / 1000, (r.y + r.h * t0) / 1000, h - 0.18, r.x2 / 1000, (r.y + r.h * t1) / 1000, h, "#B9B2D6")
        # walls with door/window openings
        for w in fp.walls:
            horiz = w.y1 == w.y2
            t = w.thickness / 1000
            lo, hi = (min(w.x1, w.x2), max(w.x1, w.x2)) if horiz else (min(w.y1, w.y2), max(w.y1, w.y2))
            cuts = []
            for o in fp.openings:
                on = (horiz and o.y1 == o.y2 == w.y1) or (not horiz and o.x1 == o.x2 == w.x1)
                if not on:
                    continue
                a, b = (min(o.x1, o.x2), max(o.x1, o.x2)) if horiz else (min(o.y1, o.y2), max(o.y1, o.y2))
                a, b = max(a, lo), min(b, hi)
                if b <= a:
                    continue
                if o.type in ("door", "entrance"):
                    cuts.append((a, b, 0.0, 2.1))
                elif o.type == "opening":
                    cuts.append((a, b, 0.0, 2.4))
                elif o.type == "window":
                    cuts.append((a, b, 0.9, 2.1))
                else:
                    cuts.append((a, b, 2.0, 2.6))
            pts = sorted({lo, hi, *[c[0] for c in cuts], *[c[1] for c in cuts]})
            for a, b in zip(pts, pts[1:]):
                mid = (a + b) / 2
                cut = next((c for c in cuts if c[0] <= mid <= c[1]), None)
                spans = [(0.0, H)] if not cut else [(0.0, cut[2]), (cut[3], H)]
                for s0, s1 in spans:
                    if s1 - s0 < 0.01:
                        continue
                    color = "#F4F1EA" if w.exterior else "#FAFAF7"
                    if horiz:
                        box(a / 1000, w.y1 / 1000 - t / 2, z + s0, b / 1000, w.y1 / 1000 + t / 2, z + s1, color)
                    else:
                        box(w.x1 / 1000 - t / 2, a / 1000, z + s0, w.x1 / 1000 + t / 2, b / 1000, z + s1, color)
        # furniture as simple blocks
        for it in fp.furniture:
            col = FURN_3D.get(it["type"], "#D9D2C5")
            h = float(it.get("height", 0.5))
            x0, y0 = it["x"] / 1000, it["y"] / 1000
            x1, y1 = x0 + it["w"] / 1000, y0 + it["h"] / 1000
            if it["type"] == "car":  # body + cabin
                box(x0, y0, z + 0.15, x1, y1, z + 0.85, col)
                inset = 0.18
                if (x1 - x0) < (y1 - y0):
                    box(x0 + inset, y0 + (y1 - y0) * 0.28, z + 0.85, x1 - inset, y0 + (y1 - y0) * 0.68, z + 1.4, "#3D4A57")
                else:
                    box(x0 + (x1 - x0) * 0.28, y0 + inset, z + 0.85, x0 + (x1 - x0) * 0.68, y1 - inset, z + 1.4, "#3D4A57")
                continue
            if it["type"] == "bed":
                box(x0, y0, z, x1, y1, z + 0.3, "#8A6E52")
                box(x0 + 0.03, y0 + 0.03, z + 0.3, x1 - 0.03, y1 - 0.03, z + 0.5, col)
                continue
            box(x0, y0, z, x1, y1, z + h, col)
        # glass panes in windows
        for o in fp.openings:
            if o.type == "window":
                if o.y1 == o.y2:
                    box(min(o.x1, o.x2) / 1000, o.y1 / 1000 - 0.01, z + 0.9, max(o.x1, o.x2) / 1000, o.y1 / 1000 + 0.01, z + 2.1, "#9CC7E8")
                else:
                    box(o.x1 / 1000 - 0.01, min(o.y1, o.y2) / 1000, z + 0.9, o.x1 / 1000 + 0.01, max(o.y1, o.y2) / 1000, z + 2.1, "#9CC7E8")
    # roof slab
    top = plan.floors[-1]
    for r in top.rooms:
        box(r.x / 1000, r.y / 1000, len(plan.floors) * H, r.x2 / 1000, r.y2 / 1000, len(plan.floors) * H + SLAB, "#CFCAC0")
    # ground / plot
    env = plan.envelope
    box(0, 0, -0.06, env.plot.width_mm / 1000, env.plot.depth_mm / 1000, -0.01, "#B7D3A1")
    scene = trimesh.Scene(meshes)
    return scene.export(file_type="glb")
