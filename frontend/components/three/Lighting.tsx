"use client";
import { Environment, Lightformer, Sky, Stars } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { Facing } from "@/lib/types";

export type TimeOfDay = "morning" | "noon" | "golden" | "night";

const ORDER: Facing[] = ["N", "E", "S", "W"];

/** World-space horizontal unit vector for a compass direction. The road side (plan y = 0) is world +Z. */
export function compass(dir: Facing, facing: Facing): [number, number] {
  const deg = -90 - 90 * (ORDER.indexOf(dir) - ORDER.indexOf(facing));
  const a = (deg * Math.PI) / 180;
  return [Math.cos(a), -Math.sin(a)]; // plan (x, y) -> world (X, Z = -y)
}

interface SunSpec { from: [Facing, Facing?]; elev: number; color: string; intensity: number; hemi: number; amb: number }
const SPECS: Record<TimeOfDay, SunSpec> = {
  morning: { from: ["E", "S"], elev: 32, color: "#FFE6C4", intensity: 3.4, hemi: 1.0, amb: 0.3 },
  noon: { from: ["S"], elev: 68, color: "#FFF8EE", intensity: 3.6, hemi: 1.1, amb: 0.35 },
  golden: { from: ["W", "S"], elev: 14, color: "#FFB36E", intensity: 3.2, hemi: 0.8, amb: 0.22 },
  night: { from: ["N", "W"], elev: 38, color: "#9DB3E6", intensity: 0.35, hemi: 0.12, amb: 0.06 },
};

export function sunDirection(time: TimeOfDay, facing: Facing): THREE.Vector3 {
  const s = SPECS[time];
  const a = compass(s.from[0], facing);
  const b = s.from[1] ? compass(s.from[1], facing) : a;
  const h = new THREE.Vector2(a[0] + b[0] * 0.5, a[1] + b[1] * 0.5).normalize();
  const e = (s.elev * Math.PI) / 180;
  return new THREE.Vector3(h.x * Math.cos(e), Math.sin(e), h.y * Math.cos(e)).normalize();
}

export default function Lighting({ time, facing, center, size, shadowSize = 2048 }: { time: TimeOfDay; facing: Facing; center: THREE.Vector3; size: number; shadowSize?: number }) {
  const s = SPECS[time];
  const dir = useMemo(() => sunDirection(time, facing), [time, facing]);
  const sun = useRef<THREE.DirectionalLight>(null);
  const { scene } = useThree();
  const pos = useMemo(() => center.clone().addScaledVector(dir, 45), [center, dir]);

  useEffect(() => {
    if (!sun.current) return;
    sun.current.target.position.copy(center);
    sun.current.target.updateMatrixWorld();
    scene.add(sun.current.target);
  }, [center, scene, shadowSize]);

  useEffect(() => {
    scene.fog = time === "night" ? new THREE.Fog("#0B1020", 40, 140) : new THREE.Fog(time === "golden" ? "#F2C9A0" : "#DCE8F2", 60, 180);
    return () => {
      scene.fog = null;
    };
  }, [time, scene]);

  const half = size * 0.85 + 6;
  return (
    <>
      {time === "night" ? (
        <>
          <color attach="background" args={["#0B1020"]} />
          <Stars radius={120} depth={40} count={2500} factor={3} fade speed={0.4} />
        </>
      ) : (
        <Sky distance={450} sunPosition={[dir.x * 100, Math.max(dir.y, 0.25) * 100, dir.z * 100]} turbidity={time === "golden" ? 6 : 2.5}
          rayleigh={time === "golden" ? 1.6 : time === "morning" ? 1.1 : 0.6} mieCoefficient={0.004} mieDirectionalG={0.8} />
      )}
      <ambientLight intensity={s.amb} />
      <hemisphereLight args={[time === "night" ? "#2A3A66" : "#D6E7FF", time === "night" ? "#0E0F12" : "#8C7A5E", s.hemi]} />
      <directionalLight
        ref={sun}
        position={pos.toArray()}
        color={s.color}
        intensity={s.intensity}
        castShadow
        key={shadowSize}
        shadow-mapSize={[shadowSize, shadowSize]}
        shadow-bias={-0.0004}
        shadow-normalBias={0.03}
        shadow-camera-left={-half}
        shadow-camera-right={half}
        shadow-camera-top={half}
        shadow-camera-bottom={-half}
        shadow-camera-near={1}
        shadow-camera-far={120}
      />
      {/* soft studio reflections without downloading an HDR */}
      <Environment resolution={128} frames={1}>
        <Lightformer intensity={time === "night" ? 0.15 : 1.2} position={[0, 8, 0]} rotation-x={Math.PI / 2} scale={[20, 20, 1]} color={time === "golden" ? "#FFD2A6" : "#FFFFFF"} />
        <Lightformer intensity={time === "night" ? 0.05 : 0.6} position={[-10, 3, 6]} rotation-y={Math.PI / 3} scale={[10, 4, 1]} color="#DCE8FF" />
        <Lightformer intensity={time === "night" ? 0.05 : 0.5} position={[10, 3, -6]} rotation-y={-Math.PI / 3} scale={[10, 4, 1]} color="#FFF1DE" />
      </Environment>
    </>
  );
}
