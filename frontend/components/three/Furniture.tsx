"use client";
import { useMemo } from "react";
import * as THREE from "three";
import type { Furniture as FurnitureT, RoomGeom } from "@/lib/types";
import { furnitureFacing, wx, wz } from "@/lib/house3d/geometry";

/* ------------------------------------------------------------------ materials (shared) */

let M: ReturnType<typeof makeMats> | null = null;
function makeMats() {
  const std = (color: string, roughness = 0.75, metalness = 0, extra: Partial<THREE.MeshStandardMaterialParameters> = {}) =>
    new THREE.MeshStandardMaterial({ color, roughness, metalness, ...extra });
  return {
    oak: std("#B98E62", 0.6),
    walnut: std("#6E4A33", 0.55),
    white: std("#F4F2EE", 0.5),
    porcelain: std("#FBFBFA", 0.18),
    linen: std("#EEE9DF", 0.95),
    duvet: std("#C9B79C", 0.95),
    pillow: std("#F7F4EE", 0.95),
    sofa: std("#7C8F7A", 0.95),
    cushion: std("#D8A867", 0.95),
    charcoal: std("#2A2B2D", 0.5),
    screen: std("#101214", 0.15, 0.2),
    granite: std("#3B3835", 0.3, 0.05),
    cabinet: std("#E9E4DA", 0.55),
    steel: std("#C5C9CC", 0.25, 0.85),
    gold: std("#C9A44C", 0.3, 0.8),
    glass: new THREE.MeshPhysicalMaterial({ color: "#cfe6f0", roughness: 0.05, transmission: 0.6, transparent: true, opacity: 0.35 }),
    carPaint: new THREE.MeshPhysicalMaterial({ color: "#A3322A", roughness: 0.3, metalness: 0.5, clearcoat: 1, clearcoatRoughness: 0.1 }),
    tyre: std("#1A1A1A", 0.9),
    leaf: std("#4F7A3A", 0.85),
    pot: std("#C46F4E", 0.8),
    lampShade: std("#F3E6C8", 0.9, 0, { emissive: "#FFD59A", emissiveIntensity: 0 }),
    diya: std("#FFB347", 0.6, 0, { emissive: "#FF9A2E", emissiveIntensity: 1.2 }),
    books: ["#9C4A3C", "#2F5D73", "#C49A45", "#58704A", "#E2D8C3", "#40424A"].map((c) => std(c, 0.8)),
    mirror: std("#DCE6EA", 0.05, 0.95),
  };
}
export const mats = () => (M ??= makeMats());

/** Glow lamps at night. */
export function setNight(on: boolean) {
  const m = mats();
  m.lampShade.emissiveIntensity = on ? 1.6 : 0;
}

/* ------------------------------------------------------------------ primitives */

type Vec = [number, number, number];

function B({ p, s, m, r = 0 }: { p: Vec; s: Vec; m: THREE.Material; r?: number }) {
  const cast = Math.max(s[0], s[1], s[2]) > 0.35; // tiny parts don't need to cast shadows
  if (r > 0) {
    return (
      <mesh position={p} material={m} castShadow={cast} receiveShadow>
        <RoundedBoxGeo s={s} r={r} />
      </mesh>
    );
  }
  return (
    <mesh position={p} material={m} castShadow={cast} receiveShadow>
      <boxGeometry args={s} />
    </mesh>
  );
}

function RoundedBoxGeo({ s, r }: { s: Vec; r: number }) {
  const geo = useMemo(() => {
    // lightweight rounded box: extrude a rounded rectangle
    const [w, h, d] = s;
    const rr = Math.min(r, w / 2 - 0.001, h / 2 - 0.001);
    const shape = new THREE.Shape();
    const x = -w / 2, y = -h / 2;
    shape.moveTo(x + rr, y);
    shape.lineTo(x + w - rr, y);
    shape.quadraticCurveTo(x + w, y, x + w, y + rr);
    shape.lineTo(x + w, y + h - rr);
    shape.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
    shape.lineTo(x + rr, y + h);
    shape.quadraticCurveTo(x, y + h, x, y + h - rr);
    shape.lineTo(x, y + rr);
    shape.quadraticCurveTo(x, y, x + rr, y);
    const bev = Math.min(rr, d / 2 - 0.001);
    const g = new THREE.ExtrudeGeometry(shape, { depth: Math.max(0.001, d - 2 * bev), bevelEnabled: true, bevelThickness: bev, bevelSize: bev * 0.6, bevelSegments: 3, curveSegments: 4 });
    g.translate(0, 0, -(d - 2 * bev) / 2);
    g.computeVertexNormals();
    return g;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s[0], s[1], s[2], r]);
  return <primitive object={geo} attach="geometry" />;
}

function Cyl({ p, r, h, m, rt, seg = 20, rot }: { p: Vec; r: number; h: number; m: THREE.Material; rt?: number; seg?: number; rot?: Vec }) {
  return (
    <mesh position={p} rotation={rot} material={m} castShadow={r > 0.12 || h > 0.5} receiveShadow>
      <cylinderGeometry args={[rt ?? r, r, h, seg]} />
    </mesh>
  );
}

function Legs({ L, D, h, m, inset = 0.05, r = 0.022 }: { L: number; D: number; h: number; m: THREE.Material; inset?: number; r?: number }) {
  const xs = [-L / 2 + inset, L / 2 - inset], zs = [-D / 2 + inset, D / 2 - inset];
  return <>{xs.flatMap((x) => zs.map((z) => <Cyl key={`${x}${z}`} p={[x, h / 2, z]} r={r} h={h} m={m} seg={8} />))}</>;
}

/* ------------------------------------------------------------------ models (local frame: X along the wall, +Z = front) */

function Bed({ L, D }: { L: number; D: number }) {
  const m = mats();
  const back = -D / 2;
  return (
    <group>
      <B p={[0, 0.17, 0]} s={[L, 0.26, D]} m={m.walnut} />
      <B p={[0, 0.39, 0.03]} s={[L - 0.06, 0.2, D - 0.1]} m={m.linen} r={0.05} />
      <B p={[0, 0.5, back + 0.05]} s={[L + 0.04, 1.0, 0.08]} m={m.oak} />
      <B p={[0, 0.95, back + 0.1]} s={[L - 0.1, 0.42, 0.06]} m={m.duvet} r={0.03} />
      {[-1, 1].map((k) => <B key={k} p={[k * L * 0.24, 0.55, back + 0.32]} s={[L * 0.38, 0.13, 0.36]} m={m.pillow} r={0.06} />)}
      <B p={[0, 0.5, D * 0.16]} s={[L - 0.02, 0.06, D * 0.62]} m={m.duvet} r={0.03} />
    </group>
  );
}

function SideTable({ L, D, h }: { L: number; D: number; h: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, h / 2, 0]} s={[L, h, D]} m={m.oak} r={0.02} />
      <Cyl p={[0, h + 0.12, 0]} r={0.05} rt={0.03} h={0.24} m={m.charcoal} />
      <Cyl p={[0, h + 0.33, 0]} r={0.14} rt={0.1} h={0.2} m={m.lampShade} seg={24} />
    </group>
  );
}

function Wardrobe({ L, D, h }: { L: number; D: number; h: number }) {
  const m = mats();
  const doors = Math.max(2, Math.round(L / 0.5));
  return (
    <group>
      <B p={[0, h / 2, 0]} s={[L, h, D]} m={m.oak} />
      {Array.from({ length: doors - 1 }, (_, i) => (
        <B key={i} p={[-L / 2 + (L / doors) * (i + 1), h / 2, D / 2 + 0.002]} s={[0.008, h - 0.06, 0.004]} m={m.walnut} />
      ))}
      {Array.from({ length: doors }, (_, i) => (
        <B key={`h${i}`} p={[-L / 2 + (L / doors) * (i + 0.5) + (i % 2 ? -1 : 1) * (L / doors) * 0.38, h * 0.52, D / 2 + 0.015]} s={[0.015, 0.3, 0.02]} m={m.steel} />
      ))}
    </group>
  );
}

function Sofa({ L, D }: { L: number; D: number }) {
  const m = mats();
  const arm = 0.16;
  return (
    <group>
      <B p={[0, 0.2, 0]} s={[L, 0.24, D]} m={m.sofa} r={0.04} />
      {[-1, 1].map((k) => <B key={k} p={[k * (L / 4 - arm / 4), 0.4, 0.06]} s={[L / 2 - arm - 0.02, 0.14, D - 0.26]} m={m.sofa} r={0.05} />)}
      <B p={[0, 0.58, -D / 2 + 0.12]} s={[L - 0.04, 0.5, 0.22]} m={m.sofa} r={0.08} />
      {[-1, 1].map((k) => <B key={`a${k}`} p={[k * (L / 2 - arm / 2), 0.4, 0]} s={[arm, 0.42, D]} m={m.sofa} r={0.06} />)}
      <B p={[-L * 0.28, 0.62, -D / 2 + 0.3]} s={[0.4, 0.36, 0.12]} m={m.cushion} r={0.05} />
      <B p={[L * 0.3, 0.62, -D / 2 + 0.3]} s={[0.38, 0.34, 0.12]} m={m.pillow} r={0.05} />
    </group>
  );
}

function TvUnit({ L, D }: { L: number; D: number }) {
  const m = mats();
  const tvW = Math.min(L * 0.9, 1.45);
  return (
    <group>
      <B p={[0, 0.22, 0]} s={[L, 0.4, D]} m={m.walnut} />
      <B p={[0, 0.22, D / 2 + 0.002]} s={[L - 0.04, 0.005, 0.004]} m={m.charcoal} />
      <B p={[0, 1.25, -D / 2 + 0.04]} s={[tvW, tvW * 0.56, 0.04]} m={m.screen} />
      <Plant p={[L / 2 - 0.15, 0.42, 0]} s={0.6} />
    </group>
  );
}

function Table({ L, D, h, round = false }: { L: number; D: number; h: number; round?: boolean }) {
  const m = mats();
  return (
    <group>
      {round ? <Cyl p={[0, h - 0.02, 0]} r={Math.min(L, D) / 2} h={0.04} m={m.oak} seg={32} /> : <B p={[0, h - 0.02, 0]} s={[L, 0.04, D]} m={m.oak} r={0.015} />}
      <Legs L={L} D={D} h={h - 0.04} m={m.walnut} inset={0.08} />
    </group>
  );
}

function DiningTable({ L, D, h }: { L: number; D: number; h: number }) {
  const m = mats();
  return (
    <group>
      <Table L={L} D={D} h={h} />
      <Cyl p={[0, h + 0.1, 0]} r={0.06} rt={0.04} h={0.2} m={m.porcelain} />
      <Plant p={[0, h + 0.2, 0]} s={0.35} />
    </group>
  );
}

function Chair({ L, D }: { L: number; D: number }) {
  const m = mats();
  const w = Math.min(L, 0.45), d = Math.min(D, 0.45);
  return (
    <group>
      <B p={[0, 0.45, 0]} s={[w, 0.04, d]} m={m.oak} r={0.01} />
      <B p={[0, 0.47, 0]} s={[w - 0.04, 0.03, d - 0.04]} m={m.linen} r={0.01} />
      <Legs L={w} D={d} h={0.43} m={m.walnut} inset={0.03} r={0.015} />
      <B p={[0, 0.72, -d / 2 + 0.02]} s={[w, 0.45, 0.03]} m={m.oak} r={0.01} />
    </group>
  );
}

function Counter({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, 0.06, 0.02]} s={[L - 0.04, 0.1, D - 0.06]} m={m.charcoal} />
      <B p={[0, 0.48, 0]} s={[L, 0.76, D]} m={m.cabinet} />
      {Array.from({ length: Math.max(1, Math.round(L / 0.5)) - 1 }, (_, i) => (
        <B key={i} p={[-L / 2 + (L / Math.round(L / 0.5)) * (i + 1), 0.48, D / 2 + 0.002]} s={[0.006, 0.7, 0.004]} m={m.charcoal} />
      ))}
      <B p={[0, 0.88, 0]} s={[L + 0.02, 0.04, D + 0.02]} m={m.granite} />
      {/* upper cabinets */}
      <B p={[0, 1.85, -D / 2 + 0.18]} s={[L, 0.7, 0.34]} m={m.cabinet} />
      <B p={[0, 1.49, -D / 2 + 0.18]} s={[L, 0.02, 0.34]} m={m.charcoal} />
    </group>
  );
}

function Sink({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, 0.89, 0.02]} s={[L * 0.8, 0.03, D * 0.7]} m={m.steel} />
      <Cyl p={[0, 1.0, -D / 2 + 0.06]} r={0.015} h={0.22} m={m.steel} />
      <B p={[0, 1.1, -D / 2 + 0.13]} s={[0.02, 0.02, 0.15]} m={m.steel} />
    </group>
  );
}

function Hob({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, 0.905, 0]} s={[L * 0.85, 0.012, D * 0.8]} m={m.screen} />
      {[-1, 1].flatMap((i) => [-1, 1].map((j) => (
        <mesh key={`${i}${j}`} position={[i * L * 0.2, 0.913, j * D * 0.18]} rotation={[-Math.PI / 2, 0, 0]} material={m.steel}>
          <torusGeometry args={[0.06, 0.008, 6, 20]} />
        </mesh>
      )))}
      <B p={[0, 1.9, -D / 2 + 0.2]} s={[L * 0.9, 0.3, 0.4]} m={m.steel} />
    </group>
  );
}

function WC({ L, D }: { L: number; D: number }) {
  const m = mats();
  const w = Math.min(L, 0.4);
  return (
    <group>
      <B p={[0, 0.2, 0.05]} s={[w * 0.8, 0.4, Math.min(D, 0.7) * 0.6]} m={m.porcelain} r={0.08} />
      <B p={[0, 0.42, 0.05]} s={[w * 0.9, 0.04, Math.min(D, 0.7) * 0.62]} m={m.porcelain} r={0.02} />
      <B p={[0, 0.6, -D / 2 + 0.1]} s={[w, 0.4, 0.18]} m={m.porcelain} r={0.04} />
    </group>
  );
}

function Basin({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, 0.4, 0]} s={[L, 0.7, D]} m={m.oak} />
      <B p={[0, 0.8, 0]} s={[L * 0.85, 0.1, D * 0.8]} m={m.porcelain} r={0.04} />
      <Cyl p={[0, 0.92, -D / 2 + 0.06]} r={0.012} h={0.16} m={m.steel} />
      <B p={[0, 1.5, -D / 2 + 0.015]} s={[L * 0.8, 0.7, 0.015]} m={m.mirror} />
    </group>
  );
}

function Shower({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, 0.02, 0]} s={[L, 0.04, D]} m={m.porcelain} />
      <Cyl p={[0, 1.1, -D / 2 + 0.03]} r={0.012} h={1.0} m={m.steel} />
      <Cyl p={[0, 2.1, -D / 2 + 0.14]} r={0.1} h={0.02} m={m.steel} />
      <B p={[0, 1.0, D / 2 - 0.01]} s={[L * 0.6, 2.0, 0.01]} m={m.glass} />
    </group>
  );
}

function Altar({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <B p={[0, 0.35, 0]} s={[L, 0.7, D]} m={m.oak} />
      <B p={[0, 0.85, -D * 0.1]} s={[L * 0.8, 0.3, D * 0.7]} m={m.oak} />
      <B p={[0, 1.35, -D / 2 + 0.1]} s={[L * 0.7, 0.7, 0.12]} m={m.gold} />
      <Cyl p={[0, 1.76, -D / 2 + 0.1]} r={L * 0.22} rt={0.01} h={0.2} m={m.gold} seg={4} />
      <Cyl p={[-L * 0.25, 0.75, D * 0.3]} r={0.04} h={0.03} m={m.diya} />
      <Cyl p={[L * 0.25, 0.75, D * 0.3]} r={0.04} h={0.03} m={m.diya} />
    </group>
  );
}

function Car({ L, D }: { L: number; D: number }) {
  const m = mats();
  const w = Math.min(L, 1.75), d = Math.min(D, 4.3);
  return (
    <group>
      <B p={[0, 0.5, 0]} s={[w, 0.55, d]} m={m.carPaint} r={0.18} />
      <B p={[0, 0.98, -d * 0.06]} s={[w * 0.86, 0.48, d * 0.48]} m={m.carPaint} r={0.16} />
      <B p={[0, 0.99, -d * 0.06]} s={[w * 0.88, 0.36, d * 0.42]} m={m.screen} r={0.1} />
      {[-1, 1].flatMap((i) => [-1, 1].map((j) => (
        <Cyl key={`${i}${j}`} p={[i * (w / 2 - 0.08), 0.32, j * d * 0.32]} r={0.32} h={0.22} m={m.tyre} rot={[0, 0, Math.PI / 2]} />
      )))}
      {[-1, 1].map((i) => <B key={`l${i}`} p={[i * w * 0.32, 0.6, d / 2 - 0.01]} s={[0.28, 0.08, 0.03]} m={m.lampShade} />)}
    </group>
  );
}

function Bike({ D }: { D: number }) {
  const m = mats();
  const d = Math.min(D, 1.9);
  return (
    <group>
      {[-1, 1].map((j) => (
        <mesh key={j} position={[0, 0.3, j * d * 0.32]} rotation={[0, Math.PI / 2, 0]} material={m.tyre} castShadow>
          <torusGeometry args={[0.28, 0.05, 10, 24]} />
        </mesh>
      ))}
      <B p={[0, 0.6, 0]} s={[0.18, 0.28, d * 0.5]} m={m.charcoal} r={0.06} />
      <B p={[0, 0.82, -d * 0.05]} s={[0.22, 0.08, d * 0.3]} m={m.walnut} r={0.03} />
      <B p={[0, 0.95, d * 0.3]} s={[0.6, 0.03, 0.03]} m={m.steel} />
    </group>
  );
}

function Desk({ L, D }: { L: number; D: number }) {
  const m = mats();
  return (
    <group>
      <Table L={L} D={D} h={0.75} />
      <B p={[0, 0.98, -D / 2 + 0.12]} s={[0.55, 0.34, 0.03]} m={m.screen} />
      <Cyl p={[0, 0.8, -D / 2 + 0.12]} r={0.08} h={0.02} m={m.charcoal} />
      <Chair L={0.48} D={0.48} />
    </group>
  );
}

function Shelf({ L, D, h }: { L: number; D: number; h: number }) {
  const m = mats();
  const H = Math.max(h, 1.6);
  const rows = Math.max(3, Math.round(H / 0.38));
  return (
    <group>
      <B p={[-L / 2 + 0.015, H / 2, 0]} s={[0.03, H, D]} m={m.oak} />
      <B p={[L / 2 - 0.015, H / 2, 0]} s={[0.03, H, D]} m={m.oak} />
      <B p={[0, H / 2, -D / 2 + 0.01]} s={[L, H, 0.02]} m={m.oak} />
      {Array.from({ length: rows + 1 }, (_, i) => <B key={i} p={[0, (H / rows) * i + 0.015, 0]} s={[L, 0.03, D]} m={m.oak} />)}
      {Array.from({ length: rows }, (_, i) => {
        let x = -L / 2 + 0.06;
        const out = [];
        let k = 0;
        while (x < L / 2 - 0.12) {
          const bw = 0.03 + ((i * 7 + k * 3) % 5) * 0.008;
          const bh = 0.2 + ((i + k * 5) % 4) * 0.03;
          out.push(<B key={`${i}-${k}`} p={[x + bw / 2, (H / rows) * i + 0.03 + bh / 2, 0.02]} s={[bw, bh, D * 0.7]} m={m.books[(i * 3 + k) % m.books.length]} />);
          x += bw + 0.005;
          k++;
          if (k % 9 === 8) x += 0.12;
        }
        return out;
      })}
    </group>
  );
}

function Washer({ L, D }: { L: number; D: number }) {
  const m = mats();
  const s = Math.min(L, D, 0.6);
  return (
    <group>
      <B p={[0, 0.43, 0]} s={[s, 0.85, s]} m={m.porcelain} r={0.03} />
      <mesh position={[0, 0.42, s / 2 + 0.005]} material={m.steel}>
        <torusGeometry args={[s * 0.28, 0.025, 8, 28]} />
      </mesh>
      <mesh position={[0, 0.42, s / 2 + 0.002]} material={m.glass}>
        <circleGeometry args={[s * 0.27, 28]} />
      </mesh>
    </group>
  );
}

export function Plant({ p, s = 1 }: { p: Vec; s?: number }) {
  const m = mats();
  return (
    <group position={p} scale={s}>
      <Cyl p={[0, 0.17, 0]} r={0.13} rt={0.17} h={0.34} m={m.pot} />
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <mesh key={i} position={[Math.cos(i * 1.05) * 0.1, 0.55 + (i % 3) * 0.12, Math.sin(i * 1.05) * 0.1]} material={m.leaf} castShadow={i < 2}>
          <icosahedronGeometry args={[0.16 + (i % 2) * 0.05, 0]} />
        </mesh>
      ))}
    </group>
  );
}

/* ------------------------------------------------------------------ placement */

export function FurnitureItem({ it, room, items, z }: { it: FurnitureT; room?: RoomGeom; items: FurnitureT[]; z: number }) {
  const { fx, fz, len, dep } = furnitureFacing(it, room, items);
  const L = len / 1000, D = dep / 1000, h = it.height || 0.5;
  const pos: Vec = [wx(it.x + it.w / 2), z, wz(it.y + it.h / 2)];
  const rotY = Math.atan2(fx, fz);
  let model: React.ReactNode;
  switch (it.type) {
    case "bed": model = <Bed L={L} D={D} />; break;
    case "side_table": model = <SideTable L={L} D={D} h={Math.max(0.45, h)} />; break;
    case "wardrobe": model = <Wardrobe L={L} D={D} h={h} />; break;
    case "sofa": model = <Sofa L={L} D={D} />; break;
    case "tv_unit": model = <TvUnit L={L} D={D} />; break;
    case "coffee_table": model = <Table L={L} D={D} h={0.42} />; break;
    case "dining_table": model = <DiningTable L={L} D={D} h={0.76} />; break;
    case "chair": model = <Chair L={L} D={D} />; break;
    case "counter": model = <Counter L={L} D={D} />; break;
    case "sink": model = <Sink L={L} D={D} />; break;
    case "hob": model = <Hob L={L} D={D} />; break;
    case "wc": model = <WC L={L} D={D} />; break;
    case "basin": model = <Basin L={L} D={D} />; break;
    case "shower": model = <Shower L={L} D={D} />; break;
    case "altar": model = <Altar L={L} D={D} />; break;
    case "car": model = <Car L={L} D={D} />; break;
    case "bike": model = <Bike D={D} />; break;
    case "desk": model = <Desk L={L} D={D} />; break;
    case "shelf": model = <Shelf L={L} D={D} h={h} />; break;
    case "washer": model = <Washer L={L} D={D} />; break;
    case "shoe_rack": model = <B p={[0, 0.25, 0]} s={[L, 0.5, D]} m={mats().oak} />; break;
    default: model = <B p={[0, h / 2, 0]} s={[L, h, D]} m={mats().cabinet} />;
  }
  return (
    <group position={pos} rotation={[0, rotY, 0]}>
      {model}
    </group>
  );
}
