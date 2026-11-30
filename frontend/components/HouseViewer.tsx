"use client";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { PerformanceMonitor } from "@react-three/drei";
import { Bloom, EffectComposer, N8AO, Vignette } from "@react-three/postprocessing";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { Plan, RoomGeom } from "@/lib/types";
import { FLOOR_H, EYE, buildTour, collisionBoxes, wx, wz } from "@/lib/house3d/geometry";
import { floorName, sqft } from "@/lib/units";
import HouseModel, { BuildClock, type ViewMode } from "./three/HouseModel";
import Lighting, { type TimeOfDay } from "./three/Lighting";
import { OrbitRig, TourRig, WalkRig, type CamShot, type PoseRef } from "./three/Rigs";
import { setNight } from "./three/Furniture";

type View = "dollhouse" | "exterior" | "tour" | "walk";

interface Props {
  plan: Plan;
  /** Hero mode: no controls, slow auto-rotation. */
  showcase?: boolean;
  className?: string;
  initialView?: View;
  initialTime?: TimeOfDay;
  /** Fraction of the width to shift the picture to the right. */
  shift?: number;
  /** One-click edits from the room card (omitted for read-only views). */
  onRoomAction?: (ops: object[], instruction: string) => void;
}

const TIMES: { k: TimeOfDay; label: string; icon: string }[] = [
  { k: "morning", label: "Morning", icon: "◐" },
  { k: "noon", label: "Noon", icon: "☀" },
  { k: "golden", label: "Golden hour", icon: "◒" },
  { k: "night", label: "Night", icon: "☾" },
];

const VIEWS: { k: View; label: string; hint: string }[] = [
  { k: "dollhouse", label: "Dollhouse", hint: "Look into every room from above" },
  { k: "exterior", label: "Exterior", hint: "The whole house with its roof" },
  { k: "tour", label: "Guided tour", hint: "Walk room to room, like a real visit" },
  { k: "walk", label: "Walk", hint: "Explore on your own with W A S D" },
];

const BLURB: Record<string, string> = {
  living: "Where the day gathers. Sofa, TV wall and the front windows.",
  dining: "Table for the family, right between the living room and the kitchen.",
  kitchen: "Counter with sink and hob, with upper cabinets.",
  bedroom: "Bed with side tables and a full-height wardrobe.",
  bath: "WC, basin and a shower area.",
  toilet: "Compact WC and basin.",
  pooja: "A quiet corner with the mandir, lit by a diya.",
  study: "Desk and shelves for focused work.",
  utility: "Washing machine and utility space.",
  foyer: "The first space you step into.",
  lobby: "Connects the rooms on this floor.",
};

function Snapshotter({ onReady }: { onReady: (f: () => string) => void }) {
  const { gl, scene, camera } = useThree();
  useEffect(() => {
    onReady(() => {
      gl.render(scene, camera);
      return gl.domElement.toDataURL("image/png");
    });
  }, [gl, scene, camera, onReady]);
  return null;
}

/** Shifts the rendered image sideways (used by the hero so the house sits to the right of the headline). */
function ViewShift({ shift }: { shift: number }) {
  const { camera, size } = useThree();
  useEffect(() => {
    const c = camera as THREE.PerspectiveCamera;
    if (shift) c.setViewOffset(size.width, size.height, -size.width * shift, 0, size.width, size.height);
    else c.clearViewOffset();
    c.updateProjectionMatrix();
  }, [camera, size.width, size.height, shift]);
  return null;
}

/** Moves DOM labels to follow 3D points every frame (lighter and steadier than one React root per label). */
function LabelProjector({ items, refs }: { items: { id: string; pos: THREE.Vector3 }[]; refs: React.MutableRefObject<Map<string, HTMLElement>> }) {
  const { camera, size } = useThree();
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    for (const it of items) {
      const el = refs.current.get(it.id);
      if (!el) continue;
      v.copy(it.pos).project(camera);
      if (v.z > 1 || Math.abs(v.x) > 1.2 || Math.abs(v.y) > 1.2) {
        el.style.opacity = "0";
        continue;
      }
      el.style.opacity = "1";
      el.style.transform = `translate(-50%, -50%) translate(${((v.x + 1) / 2) * size.width}px, ${((1 - v.y) / 2) * size.height}px)`;
    }
  });
  return null;
}

const BUILD_STAGES = ["Laying the floors", "Raising the walls", "Fitting doors and windows", "Moving the furniture in", "Done"];

/** Advances the build-up clock and keeps frames coming while it runs (the canvas otherwise renders on demand). */
function BuildDriver({ clock, seconds, onStage }: { clock: { t: number }; seconds: number; onStage: (i: number) => void }) {
  const { invalidate } = useThree();
  const stage = useRef(-1);
  useEffect(() => { invalidate(); }, [invalidate]);
  useFrame((_, dt) => {
    if (clock.t >= 1) return;
    clock.t = Math.min(1, clock.t + Math.min(dt, 0.05) / seconds);
    const i = clock.t >= 1 ? 4 : clock.t < 0.18 ? 0 : clock.t < 0.42 ? 1 : clock.t < 0.6 ? 2 : 3;
    if (i !== stage.current) {
      stage.current = i;
      onStage(i);
    }
    invalidate();
  });
  return null;
}

function FovSetter({ fov }: { fov: number }) {
  const { camera } = useThree();
  useEffect(() => {
    const c = camera as THREE.PerspectiveCamera;
    c.fov = fov;
    c.updateProjectionMatrix();
  }, [fov, camera]);
  return null;
}

export default function HouseViewer({ plan, showcase = false, className = "", initialView = "dollhouse", initialTime = "golden", shift = 0, onRoomAction }: Props) {
  const [view, setView] = useState<View>(showcase ? "dollhouse" : initialView);
  const [time, setTime] = useState<TimeOfDay>(initialTime);
  const [level, setLevel] = useState(0);
  const [cut, setCut] = useState(false);
  const [labels, setLabels] = useState(!showcase);
  const [activeRoom, setActiveRoom] = useState<string | null>(null);
  const [tourIdx, setTourIdx] = useState(0);
  const [arrived, setArrived] = useState(-1);
  const [playing, setPlaying] = useState(true);
  const [jumpKey, setJumpKey] = useState(0);
  const [fade, setFade] = useState(false);
  const [locked, setLocked] = useState(false);
  // "fast" drops the post-processing and uses smaller shadows; chosen automatically when frames drop
  const [quality, setQuality] = useState<"hd" | "fast">(() => {
    if (showcase) return "fast";
    try { return (localStorage.getItem("ahp_quality") as "hd" | "fast") || "fast"; } catch { return "fast"; }
  });
  const setQ = (q: "hd" | "fast") => {
    setQuality(q);
    try { localStorage.setItem("ahp_quality", q); } catch { /* storage unavailable */ }
  };
  const hd = quality === "hd";
  const pose = useRef<PoseRef>({ x: 0, z: 0, yaw: 0 });
  // build-up animation: the house assembles itself the first time it is shown
  const clock = useMemo(() => ({ t: 0 }), []);
  const [stage, setStage] = useState(0);
  // the hero pauses rendering while scrolled out of view
  const [onScreen, setOnScreen] = useState(true);
  const labelRefs = useRef(new Map<string, HTMLElement>());
  const snap = useRef<(() => string) | null>(null);
  const wrap = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = wrap.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(([e]) => setOnScreen(e.isIntersecting), { threshold: 0.02 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const W = wx(plan.envelope.plot.width_mm), D = plan.envelope.plot.depth_mm / 1000;
  const facing = plan.envelope.plot.facing;
  const fp = plan.floors[Math.min(level, plan.floors.length - 1)];
  const z = fp.level * FLOOR_H;
  const size = Math.max(W, D);
  const center = useMemo(() => new THREE.Vector3(W / 2, 0, -D / 2), [W, D]);
  const night = time === "night";
  useEffect(() => { setNight(night); }, [night]);

  const stops = useMemo(() => buildTour(fp), [fp]);
  const showTags = labels && view === "dollhouse" && !showcase;
  const tagItems = useMemo(
    () => fp.rooms.filter((r) => r.type !== "stair").map((r) => ({
      id: r.id, room: r, pos: new THREE.Vector3(wx(r.x + r.w / 2), z + (cut ? 1.25 : 2.85) + 0.35, wz(r.y + r.h / 2)),
    })),
    [fp, z, cut],
  );
  const boxes = useMemo(() => collisionBoxes(fp), [fp]);

  const shot: CamShot = useMemo(() => {
    const R = size * 0.88 + 2.5; // framed tight so the building fills the view
    if (activeRoom && view === "dollhouse") {
      const r = fp.rooms.find((x) => x.id === activeRoom);
      if (r) {
        const t = new THREE.Vector3(wx(r.x + r.w / 2), z + 0.6, wz(r.y + r.h / 2));
        const rr = Math.max(r.w, r.h) / 1000 + 3;
        return { pos: t.clone().add(new THREE.Vector3(rr * 0.35, rr * 1.15, rr * 0.85)), target: t, key: `room-${r.id}` };
      }
    }
    if (view === "exterior") {
      const t = center.clone().add(new THREE.Vector3(0, plan.floors.length * 1.4, 0));
      return { pos: center.clone().add(new THREE.Vector3(R * 0.8, R * 0.36 + plan.floors.length, R * 1.2)), target: t, key: `ext` };
    }
    const t = center.clone().add(new THREE.Vector3(0, z, 0));
    return { pos: t.clone().add(new THREE.Vector3(R * 0.42, R * 0.92, R * 0.72)), target: t, key: `doll-${level}` };
  }, [activeRoom, view, fp, z, center, size, plan.floors.length, level]);

  const changeView = (v: View) => {
    if (document.pointerLockElement) document.exitPointerLock();
    setLocked(false);
    setView(v);
    setActiveRoom(null);
    if (v === "tour") {
      setTourIdx(0);
      setArrived(-1);
      setPlaying(true);
      setJumpKey((k) => k + 1);
    }
  };

  const jumpTo = useCallback((i: number) => {
    setFade(true);
    setTimeout(() => {
      setTourIdx(i);
      setArrived(-1);
      setJumpKey((k) => k + 1);
      setFade(false);
    }, 280);
  }, []);

  const stepInside = (roomId: string) => {
    const i = stops.findIndex((s) => s.roomId === roomId);
    setView("tour");
    setActiveRoom(null);
    setPlaying(true);
    if (i >= 0) jumpTo(i);
    else jumpTo(0);
  };

  const snapshot = () => {
    const f = snap.current;
    if (!f) return;
    const a = document.createElement("a");
    a.href = f();
    a.download = `house-${view}-${time}.png`;
    a.click();
  };
  const fullscreen = () => {
    const el = wrap.current;
    if (!el) return;
    if (document.fullscreenElement) document.exitFullscreen();
    else el.requestFullscreen?.();
  };

  const mode: ViewMode = view === "exterior" ? "exterior" : view === "dollhouse" ? "dollhouse" : "interior";
  const interior = mode === "interior";
  const room = activeRoom ? fp.rooms.find((r) => r.id === activeRoom) : null;
  const cur = stops[tourIdx];
  const walkStart = useMemo(() => {
    const p = stops[0]?.path;
    const end = p ? p[p.length - 1] : [W / 2, z + EYE, -D / 2];
    const look = stops[0]?.look || [W / 2, z + 1, -D / 2];
    return { pos: new THREE.Vector3(...end), look: new THREE.Vector3(...look) };
  }, [stops, W, D, z]);

  return (
    <div ref={wrap} className={`viewer relative overflow-hidden bg-[#0d0f12] ${className}`}>
      <Canvas
        // render only when something changes, except while a camera is moving on its own
        frameloop={!onScreen ? "never" : view === "tour" || view === "walk" || showcase ? "always" : "demand"}
        shadows="soft"
        dpr={hd ? [1, 1.5] : 1}
        gl={{ antialias: true, preserveDrawingBuffer: true, powerPreference: "high-performance" }}
        camera={{ position: [W / 2 + size * 1.6, size * 2.4, size * 1.9], fov: 45, near: 0.05, far: 600 }}
        onCreated={({ gl }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping;
          gl.toneMappingExposure = 1.15;
        }}
      >
        <BuildDriver clock={clock} seconds={showcase ? 3.2 : 2.6} onStage={setStage} />
        <BuildClock.Provider value={clock}>
        <Suspense fallback={null}>
          <Lighting time={time} facing={facing} center={center} size={size} shadowSize={hd ? 2048 : 1024} />
          <HouseModel plan={plan} level={level} mode={mode} cut={cut} night={night}
            onRoomClick={showcase ? undefined : (rid) => setActiveRoom((cur) => (cur === rid ? null : rid))} activeRoom={activeRoom} />
          {hd && (
            <EffectComposer multisampling={0} enableNormalPass={false}>
              <N8AO halfRes quality="performance" aoRadius={interior ? 0.5 : 1.2} intensity={interior ? 2 : 2.6} distanceFalloff={0.6} />
              <Bloom mipmapBlur luminanceThreshold={0.95} intensity={night ? 0.9 : 0.25} />
              <Vignette offset={0.25} darkness={0.45} />
            </EffectComposer>
          )}
        </Suspense>
        </BuildClock.Provider>
        <FovSetter fov={interior ? 68 : 45} />
        {!showcase && hd && (view === "tour" || view === "walk") && <PerformanceMonitor onDecline={() => setQ("fast")} flipflops={1} />}
        <ViewShift shift={shift} />
        {showTags && <LabelProjector items={tagItems} refs={labelRefs} />}
        <Snapshotter onReady={(f) => { snap.current = f; }} />
        {(view === "dollhouse" || view === "exterior") && (
          <OrbitRig shot={shot} autoRotate={showcase} minDistance={showcase ? 10 : 2.5} maxDistance={showcase ? 40 : 90} interactive={!showcase} />
        )}
        {view === "tour" && stops.length > 0 && (
          <TourRig stops={stops} index={tourIdx} playing={playing} jumpKey={jumpKey} pose={pose}
            onArrive={(i) => setArrived(i)} onAdvance={(i) => setTourIdx(i)} onDone={() => setPlaying(false)} />
        )}
        {view === "walk" && (
          <WalkRig start={walkStart.pos} lookAt={walkStart.look} boxes={boxes} eyeY={z + EYE} pose={pose} onLock={setLocked} />
        )}
      </Canvas>

      {showTags && (
        <div className="pointer-events-none absolute inset-0 overflow-hidden">
          {tagItems.map((t) => (
            <button key={t.id} ref={(el) => { if (el) labelRefs.current.set(t.id, el); else labelRefs.current.delete(t.id); }}
              onClick={() => setActiveRoom(t.id)} style={{ opacity: 0 }}
              className={`room-tag pointer-events-auto absolute left-0 top-0 ${activeRoom === t.id ? "room-tag-on" : ""}`}>
              {t.room.label}
              <span>{sqft((t.room.w * t.room.h) / 1e6)} ft²</span>
            </button>
          ))}
        </div>
      )}

      {/* build-up overlay */}
      {stage < 4 && (
        <div className="pointer-events-none absolute inset-0 z-30 flex items-end justify-center p-6">
          <div className={`glass flex items-center gap-4 px-5 py-3.5 transition-opacity duration-500 ${showcase ? "opacity-0" : "opacity-100"}`}>
            <div className="relative h-9 w-9">
              <svg viewBox="0 0 36 36" className="absolute inset-0 animate-spin [animation-duration:1.6s]">
                <circle cx="18" cy="18" r="15" fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth="3" />
                <circle cx="18" cy="18" r="15" fill="none" stroke="#F5B544" strokeWidth="3" strokeLinecap="round" strokeDasharray="30 100" />
              </svg>
              <span className="absolute inset-0 flex items-center justify-center text-sm text-ember-300">⌂</span>
            </div>
            <div>
              <div className="font-display text-lg leading-tight text-white">Building your home</div>
              <div className="text-xs text-white/55">{BUILD_STAGES[stage]}…</div>
            </div>
            <div className="ml-2 flex gap-1">
              {[0, 1, 2, 3].map((i) => (
                <span key={i} className={`h-1.5 w-6 rounded-full transition-colors duration-300 ${i <= stage ? "bg-ember-300" : "bg-white/15"}`} />
              ))}
            </div>
          </div>
        </div>
      )}

      {/* fade for tour jumps */}
      <div className={`pointer-events-none absolute inset-0 bg-black transition-opacity duration-300 ${fade ? "opacity-100" : "opacity-0"}`} />

      {showcase ? null : (
        <>
          {/* top bar */}
          <div className="pointer-events-none absolute inset-x-0 top-0 z-20 flex flex-wrap items-start justify-between gap-2 p-3">
            <div className="seg pointer-events-auto">
              {VIEWS.map((v) => (
                <button key={v.k} title={v.hint} className={view === v.k ? "seg-on" : ""} onClick={() => changeView(v.k)}>{v.label}</button>
              ))}
            </div>
            <div className="pointer-events-auto flex gap-2">
              <div className="seg">
                {TIMES.map((t) => (
                  <button key={t.k} title={t.label} aria-label={t.label} className={time === t.k ? "seg-on" : ""} onClick={() => setTime(t.k)}>
                    <span className="text-base leading-none">{t.icon}</span>
                    <span className="hidden xl:inline">{t.label}</span>
                  </button>
                ))}
              </div>
              <button className={`icon-btn w-auto px-3 text-xs ${hd ? "" : "border-ember-400/50 text-ember-300"}`}
                title={hd ? "Best quality. Switch to Fast if it feels slow" : "Fast mode: lighter effects. Switch to HD for best quality"}
                onClick={() => setQ(hd ? "fast" : "hd")}>{hd ? "HD" : "Fast"}</button>
              <button className="icon-btn" title="Save a picture" aria-label="Save a picture" onClick={snapshot}>⤓</button>
              <button className="icon-btn" title="Full screen" aria-label="Full screen" onClick={fullscreen}>⛶</button>
            </div>
          </div>

          {/* bottom-left: floors + toggles */}
          <div className="pointer-events-none absolute bottom-0 left-0 z-20 flex flex-wrap items-end gap-2 p-3">
            {plan.floors.length > 1 && view !== "exterior" && (
              <div className="seg pointer-events-auto">
                {plan.floors.map((f) => (
                  <button key={f.level} className={level === f.level ? "seg-on" : ""}
                    onClick={() => { setLevel(f.level); setActiveRoom(null); setTourIdx(0); setArrived(-1); setJumpKey((k) => k + 1); }}>
                    {f.level === 0 ? "Ground" : `Floor ${f.level}`}
                  </button>
                ))}
              </div>
            )}
            {view === "dollhouse" && (
              <div className="seg pointer-events-auto">
                <button className={labels ? "seg-on" : ""} onClick={() => setLabels((l) => !l)}>Labels</button>
                <button className={cut ? "seg-on" : ""} onClick={() => setCut((c) => !c)}>Low walls</button>
              </div>
            )}
          </div>

          {/* dollhouse: selected room card */}
          {view === "dollhouse" && room && (
            <RoomCard room={room} fp={fp} onClose={() => setActiveRoom(null)} onEnter={() => stepInside(room.id)}
              onAction={onRoomAction ? (ops, text) => { setActiveRoom(null); onRoomAction(ops, text); } : undefined} />
          )}

          {/* tour HUD */}
          {view === "tour" && cur && (
            <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 flex justify-center p-4">
              <div className="glass pointer-events-auto w-full max-w-xl p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-[11px] uppercase tracking-[0.18em] text-amber-200/80">
                      {floorName(fp.level)} · room {tourIdx + 1} of {stops.length}
                    </div>
                    <div className="font-display text-2xl text-white">{arrived === tourIdx ? cur.label : `Walking to the ${cur.label.toLowerCase()}…`}</div>
                    <div className="mt-1 text-sm text-white/60">{sqft(cur.area_m2)} ft² · {BLURB[cur.type] || ""}</div>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <button className="icon-btn" aria-label="Previous room" disabled={tourIdx === 0} onClick={() => jumpTo(tourIdx - 1)}>‹</button>
                    <button className="icon-btn icon-btn-hi" aria-label={playing ? "Pause" : "Play"} onClick={() => {
                      if (!playing && arrived === stops.length - 1 && tourIdx === stops.length - 1) jumpTo(0);
                      setPlaying((p) => !p);
                    }}>{playing ? "❚❚" : "▶"}</button>
                    <button className="icon-btn" aria-label="Next room" disabled={tourIdx >= stops.length - 1} onClick={() => jumpTo(tourIdx + 1)}>›</button>
                  </div>
                </div>
                <div className="mt-3 flex gap-1">
                  {stops.map((s, i) => (
                    <button key={s.roomId} title={s.label} onClick={() => jumpTo(i)}
                      className={`h-1.5 flex-1 rounded-full transition ${i < tourIdx || (i === tourIdx && arrived === i) ? "bg-amber-300" : i === tourIdx ? "bg-amber-300/50" : "bg-white/15 hover:bg-white/30"}`} />
                  ))}
                </div>
              </div>
            </div>
          )}
          {view === "tour" && stops.length === 0 && (
            <div className="glass absolute bottom-4 left-1/2 -translate-x-1/2 p-3 text-sm text-white/80">No connected rooms to tour on this floor.</div>
          )}

          {/* walk HUD */}
          {view === "walk" && !locked && (
            <div className="absolute inset-0 z-10 flex items-center justify-center bg-black/30">
              <button id="walk-start" className="glass px-6 py-4 text-center text-white">
                <div className="font-display text-2xl">Click to start walking</div>
                <div className="mt-1 text-sm text-white/60">Mouse to look · W A S D to move · Shift to hurry · Esc to stop</div>
              </button>
            </div>
          )}
          {view === "walk" && locked && (
            <div className="pointer-events-none absolute left-1/2 top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white/80" />
          )}

          {(view === "tour" || view === "walk") && <MiniMap plan={plan} fp={fp} pose={pose} activeId={view === "tour" ? cur?.roomId : undefined} />}
        </>
      )}
    </div>
  );
}

const ZONE_GRID = ["NW", "N", "NE", "W", "", "E", "SW", "S", "SE"];
const ESSENTIAL = new Set(["living", "kitchen", "stair", "parking"]);
const TURN_INTO: [string, string][] = [["bedroom", "Bedroom"], ["study", "Study"], ["pooja", "Pooja"], ["utility", "Utility"], ["dining", "Dining"]];

function RoomCard({ room, fp, onClose, onEnter, onAction }: {
  room: RoomGeom; fp: Plan["floors"][number]; onClose: () => void; onEnter: () => void;
  onAction?: (ops: object[], instruction: string) => void;
}) {
  const [tab, setTab] = useState<"info" | "move" | "swap" | "turn">("info");
  const [confirmRemove, setConfirmRemove] = useState(false);
  useEffect(() => { setTab("info"); setConfirmRemove(false); }, [room.id]);
  const windows = fp.openings.filter((o) => o.type === "window" && o.rooms.includes(room.id)).length;
  const items = (fp.furniture || []).filter((f) => f.room === room.id && f.label).map((f) => f.label);
  const others = fp.rooms.filter((r) => r.id !== room.id && r.type !== "stair");
  const act = (ops: object[], text: string) => onAction?.(ops, `${room.label}: ${text}`);
  const canChange = !ESSENTIAL.has(room.type);
  return (
    <div className="glass absolute bottom-4 right-4 z-20 max-h-[calc(100%-6rem)] w-80 overflow-y-auto p-4 text-white">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-[11px] uppercase tracking-[0.18em] text-amber-200/80">{room.zone ? `${room.zone} zone` : room.type}</div>
          <div className="font-display text-2xl">{room.label}</div>
        </div>
        <button className="text-white/50 hover:text-white" onClick={onClose} aria-label="Close">✕</button>
      </div>
      <div className="mt-2 grid grid-cols-3 gap-2 text-center">
        <Stat k="Area" v={`${sqft((room.w * room.h) / 1e6)} ft²`} />
        <Stat k="Size" v={`${(room.w / 304.8).toFixed(0)}×${(room.h / 304.8).toFixed(0)}′`} />
        <Stat k="Windows" v={String(windows)} />
      </div>
      {items.length > 0 && <div className="mt-2 text-xs text-white/60">{Array.from(new Set(items)).join(" · ")}</div>}

      {onAction && (
        <div className="mt-3 border-t border-white/10 pt-3">
          {tab === "info" && (
            <div className="grid grid-cols-2 gap-1.5">
              <button className="chip text-xs" onClick={() => act([{ op: "scale_area", room: room.id, factor: 1.2 }], "bigger")}>＋ Bigger</button>
              <button className="chip text-xs" onClick={() => act([{ op: "scale_area", room: room.id, factor: 0.82 }], "smaller")}>－ Smaller</button>
              <button className="chip text-xs" onClick={() => setTab("move")}>⇱ Move to…</button>
              <button className="chip text-xs" onClick={() => setTab("swap")}>⇄ Swap with…</button>
              {canChange && <button className="chip text-xs" onClick={() => setTab("turn")}>↻ Turn into…</button>}
              {canChange && (
                <button className={`chip text-xs ${confirmRemove ? "border-red-400/70 text-red-200" : ""}`}
                  onClick={() => (confirmRemove ? act([{ op: "remove_room", room: room.id }], "removed") : setConfirmRemove(true))}>
                  {confirmRemove ? "Tap again to remove" : "✕ Remove"}
                </button>
              )}
            </div>
          )}
          {tab === "move" && (
            <div>
              <div className="mb-2 flex items-center justify-between text-xs text-white/55">
                <span>Which part of the plot?</span><button className="hover:text-white" onClick={() => setTab("info")}>‹ Back</button>
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                {ZONE_GRID.map((z, i) => z ? (
                  <button key={z} className={`chip py-2 text-xs ${room.zone === z ? "chip-on" : ""}`}
                    onClick={() => act([{ op: "set_zone", room: room.id, zone: z }], `move to the ${z}`)}>{z}</button>
                ) : <span key={i} className="flex items-center justify-center text-lg text-white/25">⌂</span>)}
              </div>
            </div>
          )}
          {tab === "swap" && (
            <div>
              <div className="mb-2 flex items-center justify-between text-xs text-white/55">
                <span>Swap places with</span><button className="hover:text-white" onClick={() => setTab("info")}>‹ Back</button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {others.map((o) => (
                  <button key={o.id} className="chip text-xs" onClick={() => act([{ op: "swap", room: room.id, other: o.id }], `swap with ${o.label}`)}>{o.label}</button>
                ))}
              </div>
            </div>
          )}
          {tab === "turn" && (
            <div>
              <div className="mb-2 flex items-center justify-between text-xs text-white/55">
                <span>Turn this room into</span><button className="hover:text-white" onClick={() => setTab("info")}>‹ Back</button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {TURN_INTO.filter(([t]) => t !== room.type).map(([t, l]) => (
                  <button key={t} className="chip text-xs" onClick={() => act([{ op: "convert", room: room.id, type: t }], `turn into a ${l.toLowerCase()}`)}>{l}</button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
      <button className="btn-primary mt-3 w-full" onClick={onEnter}>Step inside →</button>
    </div>
  );
}

function Stat({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-lg bg-white/5 px-2 py-1.5">
      <div className="text-[10px] uppercase tracking-wider text-white/40">{k}</div>
      <div className="text-sm font-medium tabular-nums">{v}</div>
    </div>
  );
}

/** Small top-down map with your position while touring or walking. */
function MiniMap({ plan, fp, pose, activeId }: { plan: Plan; fp: Plan["floors"][number]; pose: React.MutableRefObject<PoseRef>; activeId?: string }) {
  const [p, setP] = useState<PoseRef>(pose.current);
  useEffect(() => {
    const id = setInterval(() => setP({ ...pose.current }), 80);
    return () => clearInterval(id);
  }, [pose]);
  const e = plan.envelope;
  const x0 = e.x0 - 600, y0 = e.y0 - 600, w = e.width + 1200, h = e.depth + 1200;
  const Y = (y: number) => y0 + h - (y - y0); // flip so the road is at the bottom
  const px = p.x * 1000, py = -p.z * 1000;
  return (
    <div className="glass absolute right-4 top-16 z-20 hidden w-44 p-2 sm:block">
      <svg viewBox={`${x0} ${y0} ${w} ${h}`} className="w-full">
        {fp.rooms.map((r) => (
          <rect key={r.id} x={r.x} y={Y(r.y + r.h)} width={r.w} height={r.h} rx={60}
            fill={r.id === activeId ? "rgba(252,211,77,0.35)" : "rgba(255,255,255,0.08)"} stroke="rgba(255,255,255,0.35)" strokeWidth={50} />
        ))}
        <g transform={`translate(${px} ${Y(py)}) rotate(${(p.yaw * 180) / Math.PI})`}>
          <path d="M0 -900 L520 0 L-520 0 Z" fill="rgba(252,211,77,0.45)" />
          <circle r={260} fill="#FCD34D" stroke="#0d0f12" strokeWidth={70} />
        </g>
      </svg>
    </div>
  );
}
