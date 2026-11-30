"use client";
import { OrbitControls, PointerLockControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitImpl } from "three-stdlib";
import type { TourStop } from "@/lib/house3d/geometry";

export interface CamShot { pos: THREE.Vector3; target: THREE.Vector3; key: string }

/** Live camera pose for overlays (mini-map), written every frame. */
export interface PoseRef { x: number; z: number; yaw: number }

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/** Orbit camera that glides to a new shot whenever `shot.key` changes. */
export function OrbitRig({ shot, autoRotate, minDistance = 3, maxDistance = 80, interactive = true }: { shot: CamShot; autoRotate?: boolean; minDistance?: number; maxDistance?: number; interactive?: boolean }) {
  const controls = useRef<OrbitImpl>(null);
  const { camera, invalidate } = useThree();
  const anim = useRef<{ t: number; fromP: THREE.Vector3; fromT: THREE.Vector3; dur: number } | null>(null);
  const first = useRef(true);

  useEffect(() => {
    const c = controls.current;
    // the first shot is a slow fly-in that plays along with the build-up animation
    anim.current = { t: 0, fromP: camera.position.clone(), fromT: c ? c.target.clone() : shot.target.clone(), dur: first.current ? 2.8 : 1.4 };
    first.current = false;
    invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shot.key]);

  useFrame((_, dt) => {
    const a = anim.current, c = controls.current;
    if (!a || !c) return;
    invalidate();
    a.t = Math.min(1, a.t + Math.min(dt, 0.05) / a.dur);
    const k = ease(a.t);
    camera.position.lerpVectors(a.fromP, shot.pos, k);
    c.target.lerpVectors(a.fromT, shot.target, k);
    c.update();
    if (a.t >= 1) anim.current = null;
  });

  return (
    <OrbitControls ref={controls} makeDefault enableDamping dampingFactor={0.08} maxPolarAngle={Math.PI / 2.08}
      minDistance={minDistance} maxDistance={maxDistance} autoRotate={autoRotate} autoRotateSpeed={0.5} enableZoom={interactive} enablePan={interactive} />
  );
}

/**
 * Cinematic walk through the house: follows each stop's path through the doorways at walking pace,
 * then holds and slowly pans across the room before moving on.
 */
export function TourRig({ stops, index, playing, jumpKey, onArrive, onAdvance, onDone, pose, holdSeconds = 4 }: {
  stops: TourStop[]; index: number; playing: boolean; jumpKey: number;
  onArrive: (i: number) => void; onAdvance: (i: number) => void; onDone: () => void;
  pose: React.MutableRefObject<PoseRef>; holdSeconds?: number;
}) {
  const { camera } = useThree();
  const st = useRef({ phase: "travel" as "travel" | "hold", t: 0, hold: 0, arrived: -1 });
  const stop = stops[index];
  const curve = useMemo(() => {
    if (!stop) return null;
    const pts = stop.path.map((p) => new THREE.Vector3(...p));
    if (pts.length === 1) pts.push(pts[0].clone().add(new THREE.Vector3(0.01, 0, 0)));
    return new THREE.CatmullRomCurve3(pts, false, "centripetal", 0.5);
  }, [stop]);
  const look = useMemo(() => (stop ? new THREE.Vector3(...stop.look) : new THREE.Vector3()), [stop]);
  const tmpM = useMemo(() => new THREE.Matrix4(), []);
  const tmpQ = useMemo(() => new THREE.Quaternion(), []);
  const ahead = useMemo(() => new THREE.Vector3(), []);
  const up = useMemo(() => new THREE.Vector3(0, 1, 0), []);

  // a jump (prev / next / pick a room) restarts the leg from its first point
  useEffect(() => {
    if (!curve) return;
    st.current = { phase: "travel", t: 0, hold: 0, arrived: -1 };
    camera.position.copy(curve.getPoint(0));
    const l = curve.getPoint(Math.min(1, 0.08));
    l.y = camera.position.y;
    if (l.distanceTo(camera.position) > 0.01) camera.lookAt(l);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jumpKey]);

  useEffect(() => {
    st.current = { phase: "travel", t: 0, hold: 0, arrived: -1 };
  }, [index]);

  useFrame((_, rawDt) => {
    const dt = Math.min(rawDt, 0.05);
    if (!curve || !stop) return;
    const s = st.current;
    const len = Math.max(0.5, curve.getLength());
    if (s.phase === "travel") {
      if (playing) s.t = Math.min(1, s.t + (dt * 1.6) / len);
      const k = ease(s.t);
      camera.position.copy(curve.getPointAt(k));
      // look ahead along the path, turning towards the room view as we arrive
      curve.getPointAt(Math.min(1, k + 0.12), ahead);
      ahead.y = camera.position.y - 0.08;
      if (ahead.distanceTo(camera.position) < 0.2) ahead.copy(look);
      const blend = THREE.MathUtils.smoothstep(k, 0.55, 1);
      ahead.lerp(look, blend);
      tmpM.lookAt(camera.position, ahead, up);
      tmpQ.setFromRotationMatrix(tmpM);
      camera.quaternion.slerp(tmpQ, 1 - Math.exp(-dt * 3.5));
      if (s.t >= 1) {
        s.phase = "hold";
        s.hold = 0;
        if (s.arrived !== index) {
          s.arrived = index;
          onArrive(index);
        }
      }
    } else {
      if (playing) s.hold += dt;
      const sway = Math.sin(Math.min(s.hold / holdSeconds, 1) * Math.PI * 2) * 0.32;
      const dir = look.clone().sub(camera.position);
      dir.applyAxisAngle(up, sway);
      ahead.copy(camera.position).add(dir);
      tmpM.lookAt(camera.position, ahead, up);
      tmpQ.setFromRotationMatrix(tmpM);
      camera.quaternion.slerp(tmpQ, 1 - Math.exp(-dt * 2));
      if (playing && s.hold >= holdSeconds) {
        if (index < stops.length - 1) onAdvance(index + 1);
        else onDone();
        s.hold = -1e9; // wait for the parent to move us on
      }
    }
    writePose(camera, pose);
  });
  return null;
}

function writePose(camera: THREE.Camera, pose: React.MutableRefObject<PoseRef>) {
  const d = new THREE.Vector3();
  camera.getWorldDirection(d);
  pose.current = { x: camera.position.x, z: camera.position.z, yaw: Math.atan2(d.x, -d.z) };
}

/** First-person walking with W A S D, mouse look, and walls that stop you. */
export function WalkRig({ start, lookAt, boxes, eyeY, pose, onLock }: {
  start: THREE.Vector3; lookAt: THREE.Vector3; boxes: (readonly [number, number, number, number])[]; eyeY: number;
  pose: React.MutableRefObject<PoseRef>; onLock: (locked: boolean) => void;
}) {
  const { camera } = useThree();
  const keys = useRef<Record<string, boolean>>({});
  useEffect(() => {
    camera.position.copy(start);
    camera.lookAt(lookAt);
    const down = (e: KeyboardEvent) => (keys.current[e.key.toLowerCase()] = true);
    const up = (e: KeyboardEvent) => (keys.current[e.key.toLowerCase()] = false);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [camera, start, lookAt]);

  const R = 280; // body radius, mm
  const blocked = (x: number, z: number) => {
    const px = x * 1000, py = -z * 1000;
    return boxes.some(([x0, y0, x1, y1]) => px > x0 - R && px < x1 + R && py > y0 - R && py < y1 + R);
  };

  useFrame((_, rawDt) => {
    const dt = Math.min(rawDt, 0.05);
    const k = keys.current;
    const speed = (k["shift"] ? 3.2 : 1.7) * dt;
    const fwd = new THREE.Vector3();
    camera.getWorldDirection(fwd);
    fwd.y = 0;
    fwd.normalize();
    const right = new THREE.Vector3().crossVectors(fwd, new THREE.Vector3(0, 1, 0));
    const move = new THREE.Vector3();
    if (k["w"] || k["arrowup"]) move.add(fwd);
    if (k["s"] || k["arrowdown"]) move.sub(fwd);
    if (k["d"] || k["arrowright"]) move.add(right);
    if (k["a"] || k["arrowleft"]) move.sub(right);
    if (move.lengthSq() > 0) {
      move.normalize().multiplyScalar(speed);
      const p = camera.position;
      // slide along walls: try each axis separately
      if (!blocked(p.x + move.x, p.z)) p.x += move.x;
      if (!blocked(p.x, p.z + move.z)) p.z += move.z;
    }
    camera.position.y = THREE.MathUtils.lerp(camera.position.y, eyeY, 1 - Math.exp(-dt * 6));
    writePose(camera, pose);
  });
  return <PointerLockControls onLock={() => onLock(true)} onUnlock={() => onLock(false)} selector="#walk-start" />;
}
