"use client";
import { useFrame } from "@react-three/fiber";
import { createContext, useContext, useMemo, useRef } from "react";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import * as THREE from "three";
import type { FloorPlan, Plan, RoomGeom } from "@/lib/types";
import { FLOOR_H, SLAB, WALL_H, openingInfo, wallPieces, wx, wz } from "@/lib/house3d/geometry";
import { asphaltTex, grassTex, marbleTex, paverTex, rugTex, tileTex, woodTex, worldUV } from "@/lib/house3d/textures";
import { FurnitureItem, Plant, mats } from "./Furniture";

export type ViewMode = "dollhouse" | "exterior" | "interior";

/** Build-up animation clock (0 -> 1), shared by every level. */
export const BuildClock = createContext<{ t: number }>({ t: 1 });
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const easeOut = (t: number) => 1 - Math.pow(1 - t, 3);
const easeBack = (t: number) => 1 + 2.2 * Math.pow(t - 1, 3) + 1.2 * Math.pow(t - 1, 2);

interface Props {
  plan: Plan;
  level: number;
  mode: ViewMode;
  cut: boolean; // dollhouse: cut walls at 1.2 m
  night: boolean;
  /** click on a room's floor (dollhouse only) */
  onRoomClick?: (roomId: string) => void;
  activeRoom?: string | null;
}

/* ------------------------------------------------------------------ materials */

let S: ReturnType<typeof makeSurf> | null = null;
function makeSurf() {
  const std = (p: THREE.MeshStandardMaterialParameters) => new THREE.MeshStandardMaterial({ roughness: 0.85, ...p });
  return {
    wood: std({ map: woodTex("oak"), roughness: 0.55 }),
    woodDark: std({ map: woodTex("walnut"), roughness: 0.5 }),
    tile: std({ map: tileTex("#E6E1D8"), roughness: 0.35 }),
    tileBath: std({ map: tileTex("#CFDCDD", "#b9c4c3", "bath"), roughness: 0.3 }),
    marble: std({ map: marbleTex(), roughness: 0.2 }),
    paver: std({ map: paverTex() }),
    grass: std({ map: grassTex(), roughness: 1 }),
    asphalt: std({ map: asphaltTex(), roughness: 0.95 }),
    concrete: std({ color: "#BDB7AE" }),
    stairStep: std({ map: woodTex("walnut"), roughness: 0.5 }),
    plaster: std({ color: "#F6F3EE", roughness: 0.92 }),
    plasterExt: std({ color: "#EDE3D3", roughness: 0.95 }),
    wallCap: std({ color: "#34302B", roughness: 0.9 }),
    ceiling: std({ color: "#FBFAF7", roughness: 0.95, side: THREE.DoubleSide }),
    frame: std({ color: "#2C2E31", roughness: 0.4, metalness: 0.6 }),
    glass: new THREE.MeshPhysicalMaterial({ color: "#bcd9e6", roughness: 0.04, metalness: 0, transmission: 0.9, transparent: true, opacity: 0.18, ior: 1.45, thickness: 0.01 }),
    glassNight: new THREE.MeshStandardMaterial({ color: "#FFD9A0", emissive: "#FFB866", emissiveIntensity: 0.9, transparent: true, opacity: 0.85 }),
    door: std({ map: woodTex("walnut"), roughness: 0.45 }),
    sill: std({ color: "#D9D2C6", roughness: 0.4 }),
    compound: std({ color: "#D8D0C3" }),
    roof: std({ color: "#CBC4B8" }),
    line: std({ color: "#F1EFE8", roughness: 0.7 }),
    curb: std({ color: "#A7A39C" }),
    trunk: std({ color: "#6B4F3A" }),
    canopy: std({ color: "#5E8546", roughness: 0.9 }),
    canopy2: std({ color: "#7A9A4E", roughness: 0.9 }),
    lampDisc: std({ color: "#FFFFFF", emissive: "#FFE2B0", emissiveIntensity: 0 }),
    rugLiving: std({ map: rugTex("#D9CBB3", "#9C6B4E"), roughness: 1 }),
    rugBed: std({ map: rugTex("#C7D1CF", "#6C8583"), roughness: 1 }),
  };
}
const surf = () => (S ??= makeSurf());

function floorMat(type: string) {
  const s = surf();
  switch (type) {
    case "kitchen": case "utility": return s.tile;
    case "bath": case "toilet": return s.tileBath;
    case "pooja": case "foyer": case "lobby": return s.marble;
    case "parking": return s.paver;
    case "stair": return s.marble;
    case "bedroom": case "study": return s.woodDark;
    default: return s.wood;
  }
}

const TILE: Record<string, number> = { kitchen: 1.2, utility: 1.2, bath: 0.9, toilet: 0.9, parking: 1.2 };

/* ------------------------------------------------------------------ pieces */

function Box({ x0, y0, x1, y1, z0, z1, m, cast = true }: { x0: number; y0: number; x1: number; y1: number; z0: number; z1: number; m: THREE.Material | THREE.Material[]; cast?: boolean }) {
  const w = Math.abs(wx(x1) - wx(x0)), d = Math.abs(y1 - y0) / 1000, h = z1 - z0;
  if (w < 1e-3 || d < 1e-3 || h < 1e-3) return null;
  return (
    <mesh position={[wx((x0 + x1) / 2), (z0 + z1) / 2, wz((y0 + y1) / 2)]} material={m} castShadow={cast} receiveShadow>
      <boxGeometry args={[w, h, d]} />
    </mesh>
  );
}

function FloorSurface({ r, z, onClick, active }: { r: RoomGeom; z: number; onClick?: (id: string) => void; active?: boolean }) {
  const w = r.w / 1000, d = r.h / 1000;
  const geo = useMemo(() => worldUV(new THREE.PlaneGeometry(w, d), w, d, TILE[r.type] ?? 1.2), [w, d, r.type]);
  return (
    <>
      <mesh geometry={geo} material={floorMat(r.type)} rotation={[-Math.PI / 2, 0, 0]} position={[wx(r.x + r.w / 2), z + 0.004, wz(r.y + r.h / 2)]} receiveShadow
        onClick={onClick ? (e) => { if (e.delta > 6) return; e.stopPropagation(); onClick(r.id); } : undefined}
        onPointerOver={onClick ? (e) => { e.stopPropagation(); document.body.style.cursor = "pointer"; } : undefined}
        onPointerOut={onClick ? () => { document.body.style.cursor = ""; } : undefined} />
      {active && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[wx(r.x + r.w / 2), z + 0.02, wz(r.y + r.h / 2)]}>
          <planeGeometry args={[r.w / 1000 - 0.1, r.h / 1000 - 0.1]} />
          <meshBasicMaterial color="#F5B544" transparent opacity={0.28} depthWrite={false} />
        </mesh>
      )}
    </>
  );
}

function Rug({ r, z, m, scale = 0.55 }: { r: RoomGeom; z: number; m: THREE.Material; scale?: number }) {
  const w = (r.w / 1000) * scale, d = (r.h / 1000) * scale;
  return (
    <mesh material={m} rotation={[-Math.PI / 2, 0, 0]} position={[wx(r.x + r.w / 2), z + 0.012, wz(r.y + r.h / 2)]} receiveShadow>
      <planeGeometry args={[w, d]} />
    </mesh>
  );
}

function Stairs({ r, z }: { r: RoomGeom; z: number }) {
  const s = surf();
  const steps = 16;
  const horiz = r.w >= r.h;
  const out = [];
  for (let i = 0; i < steps; i++) {
    const t0 = i / steps, t1 = (i + 1) / steps;
    const top = z + (FLOOR_H * (i + 1)) / steps;
    if (horiz) out.push(<Box key={i} x0={r.x + r.w * t0} x1={r.x + r.w * t1} y0={r.y + 60} y1={r.y + r.h - 60} z0={top - 0.06} z1={top} m={s.stairStep} />);
    else out.push(<Box key={i} x0={r.x + 60} x1={r.x + r.w - 60} y0={r.y + r.h * t0} y1={r.y + r.h * t1} z0={top - 0.06} z1={top} m={s.stairStep} />);
  }
  // stringer / underside
  out.push(
    horiz ? <Box key="str" x0={r.x} x1={r.x + r.w} y0={r.y + r.h / 2 - 40} y1={r.y + r.h / 2 + 40} z0={z} z1={z + 0.25} m={s.concrete} />
      : <Box key="str" x0={r.x + r.w / 2 - 40} x1={r.x + r.w / 2 + 40} y0={r.y} y1={r.y + r.h} z0={z} z1={z + 0.25} m={s.concrete} />,
  );
  return <>{out}</>;
}

function Openings({ fp, z, night, maxH }: { fp: FloorPlan; z: number; night: boolean; maxH: number }) {
  const s = surf();
  const roomsById = useMemo(() => new Map(fp.rooms.map((r) => [r.id, r])), [fp]);
  return (
    <>
      {fp.openings.map((o, i) => {
        const oi = openingInfo(o);
        const len = (oi.hi - oi.lo) / 1000;
        const cx = wx(oi.horiz ? (oi.lo + oi.hi) / 2 : oi.at), cz = wz(oi.horiz ? oi.at : (oi.lo + oi.hi) / 2);
        const rotY = oi.horiz ? 0 : Math.PI / 2;
        if (o.type === "window" || o.type === "ventilator") {
          if (oi.z0 >= maxH) return null;
          const top = Math.min(oi.z1, maxH);
          const h = top - oi.z0, my = z + oi.z0 + h / 2;
          const f = 0.05;
          return (
            <group key={i} position={[cx, 0, cz]} rotation={[0, rotY, 0]}>
              <mesh position={[0, my, 0]} material={night ? s.glassNight : s.glass}>
                <boxGeometry args={[len, h, 0.012]} />
              </mesh>
              <mesh position={[0, z + oi.z0 + f / 2, 0]} material={s.frame} castShadow><boxGeometry args={[len, f, 0.08]} /></mesh>
              {top === oi.z1 && <mesh position={[0, z + top - f / 2, 0]} material={s.frame} castShadow><boxGeometry args={[len, f, 0.08]} /></mesh>}
              {[-1, 0, 1].map((k) => (
                <mesh key={k} position={[(k * (len - f)) / 2, my, 0]} material={s.frame} castShadow><boxGeometry args={[k === 0 ? f * 0.6 : f, h, 0.08]} /></mesh>
              ))}
              {o.type === "window" && <mesh position={[0, z + oi.z0 - 0.025, 0]} material={s.sill} castShadow receiveShadow><boxGeometry args={[len + 0.1, 0.04, 0.3]} /></mesh>}
            </group>
          );
        }
        if (o.type === "door" || o.type === "entrance") {
          // leaf hinged at the start of the opening, swung ~70° into the first room
          const room = roomsById.get(o.rooms[0]);
          let into = 1;
          if (room) {
            const c = oi.horiz ? room.y + room.h / 2 : room.x + room.w / 2;
            into = c > oi.at ? 1 : -1;
          }
          // a positive yaw swings the leaf towards plan +y (horizontal wall) or plan -x (vertical wall)
          const hingeX = -len / 2;
          const swing = (o.type === "entrance" ? 1.15 : 1.25) * (oi.horiz ? into : -into);
          const H = 2.08;
          return (
            <group key={i} position={[cx, 0, cz]} rotation={[0, rotY, 0]}>
              <group position={[hingeX, z, 0]} rotation={[0, swing, 0]}>
                <mesh position={[len / 2, H / 2, 0]} material={s.door} castShadow receiveShadow>
                  <boxGeometry args={[len - 0.02, H, 0.045]} />
                </mesh>
                <mesh position={[len - 0.1, 1.0, 0.04]} material={mats().steel}><boxGeometry args={[0.12, 0.02, 0.02]} /></mesh>
              </group>
              <mesh position={[0, z + 2.1 + 0.03, 0]} material={s.frame}><boxGeometry args={[len, 0.06, 0.12]} /></mesh>
            </group>
          );
        }
        return null;
      })}
    </>
  );
}

function Walls({ fp, z, height, cutTop }: { fp: FloorPlan; z: number; height: number; cutTop: boolean }) {
  const s = surf();
  // all wall pieces of a floor merged into three meshes (inside, outside, dark top caps): ~3 draw calls instead of ~150
  const geos = useMemo(() => {
    const inner: THREE.BufferGeometry[] = [], outer: THREE.BufferGeometry[] = [], caps: THREE.BufferGeometry[] = [];
    for (const p of wallPieces(fp, WALL_H)) {
      if (p.z0 >= height) continue;
      const z1 = Math.min(p.z1, height);
      const w = (p.x1 - p.x0) / 1000, d = (p.y1 - p.y0) / 1000, h = z1 - p.z0;
      if (w < 1e-3 || d < 1e-3 || h < 1e-3) continue;
      const cx = wx((p.x0 + p.x1) / 2), cz = wz((p.y0 + p.y1) / 2);
      const g = new THREE.BoxGeometry(w, h, d);
      g.translate(cx, p.z0 + h / 2, cz);
      (p.exterior ? outer : inner).push(g);
      if (cutTop || z1 >= WALL_H - 1e-3) {
        const c = new THREE.BoxGeometry(w + 0.002, 0.012, d + 0.002);
        c.translate(cx, z1 + 0.003, cz);
        caps.push(c);
      }
    }
    const merge = (a: THREE.BufferGeometry[]) => (a.length ? mergeGeometries(a) : null);
    const out = { inner: merge(inner), outer: merge(outer), caps: merge(caps) };
    [...inner, ...outer, ...caps].forEach((g) => g.dispose());
    return out;
  }, [fp, height, cutTop]);
  return (
    <group position={[0, z, 0]}>
      {geos.inner && <mesh geometry={geos.inner} material={s.plaster} castShadow receiveShadow />}
      {geos.outer && <mesh geometry={geos.outer} material={s.plasterExt} castShadow receiveShadow />}
      {geos.caps && <mesh geometry={geos.caps} material={s.wallCap} receiveShadow />}
    </group>
  );
}

/** Corner of the room furthest from furniture and doors, for a plant. */
function plantSpot(r: RoomGeom, fp: FloorPlan): [number, number] | null {
  const inset = 380;
  const corners: [number, number][] = [
    [r.x + inset, r.y + inset], [r.x + r.w - inset, r.y + inset], [r.x + inset, r.y + r.h - inset], [r.x + r.w - inset, r.y + r.h - inset],
  ];
  const blockers: [number, number, number, number][] = [
    ...(fp.furniture || []).filter((f) => f.room === r.id).map((f) => [f.x, f.y, f.x + f.w, f.y + f.h] as [number, number, number, number]),
    ...fp.openings.filter((o) => o.rooms.includes(r.id) && o.type !== "window").map((o) => [Math.min(o.x1, o.x2) - 600, Math.min(o.y1, o.y2) - 600, Math.max(o.x1, o.x2) + 600, Math.max(o.y1, o.y2) + 600] as [number, number, number, number]),
  ];
  const clear = (p: [number, number]) => Math.min(1e9, ...blockers.map(([a, b, c, d]) => Math.hypot(Math.max(a - p[0], 0, p[0] - c), Math.max(b - p[1], 0, p[1] - d))));
  const best = corners.map((c) => [c, clear(c)] as const).sort((a, b) => b[1] - a[1])[0];
  return best && best[1] > 350 ? best[0] : null;
}

function Level({ fp, viewLevel, mode, cut, night, isTopShown, onRoomClick, activeRoom }: {
  fp: FloorPlan; viewLevel: number; mode: ViewMode; cut: boolean; night: boolean; isTopShown: boolean;
  onRoomClick?: (id: string) => void; activeRoom?: string | null;
}) {
  const s = surf();
  const z = fp.level * FLOOR_H;
  const current = fp.level === viewLevel;
  const wallH = mode === "dollhouse" && cut && isTopShown ? 1.25 : WALL_H;
  const items = fp.furniture || [];
  const roomById = useMemo(() => new Map(fp.rooms.map((r) => [r.id, r])), [fp]);
  // only the 4 biggest rooms get a real light at night (every light costs on every pixel); the rest just glow
  const lampRooms = night && (mode !== "exterior" || isTopShown) && current
    ? fp.rooms.filter((r) => r.type !== "parking" && r.type !== "stair").sort((a, b) => b.w * b.h - a.w * a.h)
    : [];
  const clock = useContext(BuildClock);
  const floorG = useRef<THREE.Group>(null), wallG = useRef<THREE.Group>(null), furnG = useRef<THREE.Group>(null);
  const lo = fp.level * 0.16;
  const done = useRef(false);
  const cx = wx((Math.min(...fp.rooms.map((r) => r.x)) + Math.max(...fp.rooms.map((r) => r.x + r.w))) / 2);
  const cz = wz((Math.min(...fp.rooms.map((r) => r.y)) + Math.max(...fp.rooms.map((r) => r.y + r.h))) / 2);
  useFrame(() => {
    const t = clock.t;
    if (done.current && t >= 1) return;
    const kF = easeOut(clamp01((t - lo) / 0.22));
    const kW = easeOut(clamp01((t - 0.16 - lo) / 0.34));
    const kU = clamp01((t - 0.5 - lo) / 0.32);
    if (floorG.current) {
      floorG.current.scale.set(Math.max(kF, 1e-3), 1, Math.max(kF, 1e-3));
      floorG.current.position.set(cx * (1 - kF), 0, cz * (1 - kF));
    }
    if (wallG.current) {
      wallG.current.scale.y = Math.max(kW, 1e-3);
      wallG.current.position.y = z * (1 - kW);
      wallG.current.visible = kW > 0;
    }
    if (furnG.current) {
      furnG.current.position.y = (1 - easeBack(kU)) * 2.2;
      furnG.current.visible = kU > 0;
    }
    done.current = t >= 1;
  });

  return (
    <group>
      <group ref={floorG}>
      {fp.rooms.map((r) => (
        <group key={r.id}>
          <FloorSurface r={r} z={z} active={activeRoom === r.id && fp.level === viewLevel}
            onClick={onRoomClick && fp.level === viewLevel && r.type !== "stair" ? onRoomClick : undefined} />
          {fp.level > 0 && <Box x0={r.x} x1={r.x + r.w} y0={r.y} y1={r.y + r.h} z0={z - SLAB} z1={z} m={s.concrete} />}
        </group>
      ))}
      </group>
      <group ref={wallG}>
        <Walls fp={fp} z={z} height={wallH} cutTop={wallH < WALL_H} />
        <Openings fp={fp} z={z} night={night} maxH={wallH} />
        {fp.rooms.filter((r) => r.type === "stair").map((r) => <Stairs key={r.id} r={r} z={z} />)}
      </group>
      <group ref={furnG}>
      {fp.rooms.map((r) => r.type === "living" ? <Rug key={`rg-${r.id}`} r={r} z={z} m={s.rugLiving} scale={0.5} />
        : r.type === "bedroom" ? <Rug key={`rg-${r.id}`} r={r} z={z} m={s.rugBed} scale={0.42} /> : null)}
      {fp.rooms.filter((r) => ["living", "dining", "foyer", "study", "bedroom"].includes(r.type)).map((r) => {
        const p = plantSpot(r, fp);
        return p ? <Plant key={`pl-${r.id}`} p={[wx(p[0]), z, wz(p[1])]} s={r.type === "bedroom" ? 0.8 : 1.1} /> : null;
      })}
      {items.map((it, i) => <FurnitureItem key={i} it={it} room={roomById.get(it.room)} items={items} z={z} />)}
      </group>

      {/* ceilings: only when walking inside, so sunlight comes in through the windows */}
      {mode === "interior" && current && fp.rooms.filter((r) => r.type !== "parking" && r.type !== "stair").map((r) => (
        <mesh key={`c-${r.id}`} material={s.ceiling} rotation={[Math.PI / 2, 0, 0]} position={[wx(r.x + r.w / 2), z + WALL_H, wz(r.y + r.h / 2)]} castShadow receiveShadow>
          <planeGeometry args={[r.w / 1000 + 0.24, r.h / 1000 + 0.24]} />
        </mesh>
      ))}
      {mode === "interior" && current && fp.rooms.filter((r) => r.type !== "parking" && r.type !== "stair").map((r) => (
        <mesh key={`cs-${r.id}`} material={s.concrete} position={[wx(r.x + r.w / 2), z + WALL_H + 0.08, wz(r.y + r.h / 2)]} castShadow>
          <boxGeometry args={[r.w / 1000 + 0.24, 0.15, r.h / 1000 + 0.24]} />
        </mesh>
      ))}

      {/* warm ceiling lights at night */}
      {lampRooms.map((r, i) => (
        <group key={`l-${r.id}`} position={[wx(r.x + r.w / 2), z + WALL_H - 0.05, wz(r.y + r.h / 2)]}>
          {i < 4 && <pointLight color="#FFD7A0" intensity={r.w * r.h > 9e6 ? 9 : 6} distance={Math.max(r.w, r.h) / 1000 * 2 + 2} decay={1.6} />}
          {mode === "interior" && (
            <mesh material={s.lampDisc} rotation={[Math.PI / 2, 0, 0]}>
              <circleGeometry args={[0.16, 24]} />
            </mesh>
          )}
        </group>
      ))}

    </group>
  );
}

function Roof({ plan }: { plan: Plan }) {
  const s = surf();
  const clock = useContext(BuildClock);
  const g = useRef<THREE.Group>(null);
  useFrame(() => {
    if (!g.current) return;
    const k = clamp01((clock.t - 0.85) / 0.15);
    g.current.visible = k > 0;
    g.current.position.y = (1 - easeOut(k)) * 3;
  });
  const top = plan.floors[plan.floors.length - 1];
  const z = plan.floors.length * FLOOR_H;
  const ext = top.walls.filter((w) => w.exterior);
  return (
    <group ref={g}>
      {top.rooms.map((r) => <Box key={r.id} x0={r.x - 115} x1={r.x + r.w + 115} y0={r.y - 115} y1={r.y + r.h + 115} z0={z - SLAB} z1={z + 0.02} m={s.roof} />)}
      {ext.map((w, i) => {
        const t = w.thickness;
        const horiz = w.y1 === w.y2;
        return horiz
          ? <Box key={i} x0={Math.min(w.x1, w.x2) - t / 2} x1={Math.max(w.x1, w.x2) + t / 2} y0={w.y1 - t / 2} y1={w.y1 + t / 2} z0={z} z1={z + 0.9} m={s.plasterExt} />
          : <Box key={i} x0={w.x1 - t / 2} x1={w.x1 + t / 2} y0={Math.min(w.y1, w.y2) - t / 2} y1={Math.max(w.y1, w.y2) + t / 2} z0={z} z1={z + 0.9} m={s.plasterExt} />;
      })}
    </group>
  );
}

function Tree({ p, s = 1, alt = false }: { p: [number, number]; s?: number; alt?: boolean }) {
  const m = surf();
  return (
    <group position={[p[0], 0, p[1]]} scale={s}>
      <mesh position={[0, 1.2, 0]} material={m.trunk} castShadow><cylinderGeometry args={[0.1, 0.16, 2.4, 8]} /></mesh>
      <mesh position={[0, 3.0, 0]} material={alt ? m.canopy2 : m.canopy} castShadow><icosahedronGeometry args={[1.3, 1]} /></mesh>
      <mesh position={[0.5, 2.5, 0.3]} material={alt ? m.canopy : m.canopy2} castShadow><icosahedronGeometry args={[0.9, 1]} /></mesh>
    </group>
  );
}

function Site({ plan }: { plan: Plan }) {
  const s = surf();
  const W = plan.envelope.plot.width_mm, D = plan.envelope.plot.depth_mm;
  const road = Math.max(6000, plan.envelope.plot.road_width_mm || 9000);
  const ground = useMemo(() => worldUV(new THREE.PlaneGeometry(120, 120), 120, 120, 2), []);
  const roadGeo = useMemo(() => worldUV(new THREE.PlaneGeometry(120, road / 1000), 120, road / 1000, 4), [road]);
  // compound wall with a gate in front of the parking (or the middle)
  const parking = plan.floors[0].rooms.find((r) => r.type === "parking");
  const gate: [number, number] = parking ? [parking.x, parking.x + parking.w] : [W / 2 - 1500, W / 2 + 1500];
  const t = 150, h = 1.0;
  const trees: [number, number, number, boolean][] = [
    [-3.5, -2, 1.1, false], [wx(W) + 3.2, -4, 1.0, true], [-3, -wx(D) + 1, 1.2, true], [wx(W) + 3.5, -wx(D) + 2, 1.15, false],
    [-6, 1.5 + road / 1000 + 1.5, 0.9, false], [wx(W) + 6, road / 1000 + 3, 1.0, true],
  ];
  return (
    <group>
      <mesh geometry={ground} material={s.grass} rotation={[-Math.PI / 2, 0, 0]} position={[wx(W) / 2, -0.03, -wx(D) / 2]} receiveShadow />
      {/* plinth under the building area */}
      <Box x0={plan.envelope.x0} x1={plan.envelope.x0 + plan.envelope.width} y0={plan.envelope.y0} y1={plan.envelope.y0 + plan.envelope.depth} z0={-0.03} z1={-0.002} m={s.paver} cast={false} />
      {/* front strip between road and gate */}
      <Box x0={gate[0]} x1={gate[1]} y0={0} y1={plan.envelope.y0} z0={-0.03} z1={-0.001} m={s.paver} cast={false} />
      {/* road + footpath */}
      <mesh geometry={roadGeo} material={s.asphalt} rotation={[-Math.PI / 2, 0, 0]} position={[wx(W) / 2, -0.025, 1.6 + road / 2000]} receiveShadow />
      <mesh material={s.curb} position={[wx(W) / 2, -0.02, 0.8]} receiveShadow><boxGeometry args={[120, 0.1, 1.6]} /></mesh>
      {Array.from({ length: 30 }, (_, i) => (
        <mesh key={i} material={s.line} rotation={[-Math.PI / 2, 0, 0]} position={[wx(W) / 2 - 58 + i * 4, -0.02, 1.6 + road / 2000]}>
          <planeGeometry args={[2, 0.12]} />
        </mesh>
      ))}
      {/* compound wall */}
      <Box x0={0} x1={gate[0]} y0={0} y1={t} z0={0} z1={h} m={s.compound} />
      <Box x0={gate[1]} x1={W} y0={0} y1={t} z0={0} z1={h} m={s.compound} />
      <Box x0={0} x1={t} y0={0} y1={D} z0={0} z1={h * 1.5} m={s.compound} />
      <Box x0={W - t} x1={W} y0={0} y1={D} z0={0} z1={h * 1.5} m={s.compound} />
      <Box x0={0} x1={W} y0={D - t} y1={D} z0={0} z1={h * 1.5} m={s.compound} />
      {trees.map(([x, z, sc, alt], i) => <Tree key={i} p={[x, z]} s={sc} alt={alt} />)}
    </group>
  );
}

export default function HouseModel({ plan, level, mode, cut, night, onRoomClick, activeRoom }: Props) {
  const shown = plan.floors.filter((f) => (mode === "exterior" ? true : f.level <= level));
  const topShown = shown[shown.length - 1]?.level ?? 0;
  const s = surf();
  s.lampDisc.emissiveIntensity = night ? 2.5 : 0;
  return (
    <group>
      <Site plan={plan} />
      {shown.map((fp) => (
        <Level key={fp.level} fp={fp} viewLevel={mode === "exterior" ? topShown : level} mode={mode} cut={cut} night={night}
          isTopShown={fp.level === topShown} onRoomClick={mode === "dollhouse" ? onRoomClick : undefined} activeRoom={activeRoom} />
      ))}
      {mode === "exterior" && <Roof plan={plan} />}
    </group>
  );
}
