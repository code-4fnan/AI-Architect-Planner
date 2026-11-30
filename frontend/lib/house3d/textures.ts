"use client";
import * as THREE from "three";

/**
 * Procedural textures drawn on a canvas, so the 3D house needs no image downloads.
 * Each texture covers 1 "tile" of real-world size; meshes set their UVs in metres / tile size.
 */

const cache = new Map<string, THREE.Texture>();

function make(key: string, size: number, draw: (g: CanvasRenderingContext2D, s: number) => void): THREE.Texture {
  const hit = cache.get(key);
  if (hit) return hit;
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const g = c.getContext("2d")!;
  draw(g, size);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  cache.set(key, t);
  return t;
}

// deterministic noise so textures look the same on every load
function rng(seed: number) {
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

function grain(g: CanvasRenderingContext2D, s: number, amount: number, seed = 7) {
  const r = rng(seed);
  const img = g.getImageData(0, 0, s, s);
  for (let i = 0; i < img.data.length; i += 4) {
    const n = (r() - 0.5) * amount;
    img.data[i] += n;
    img.data[i + 1] += n;
    img.data[i + 2] += n;
  }
  g.putImageData(img, 0, 0);
}

/** Oak planks, 1 tile = 1.2 m. */
export const woodTex = (tone: "oak" | "walnut" = "oak") =>
  make(`wood-${tone}`, 512, (g, s) => {
    const base = tone === "oak" ? [196, 154, 108] : [122, 84, 56];
    const r = rng(tone === "oak" ? 3 : 11);
    const rows = 8;
    const ph = s / rows;
    for (let row = 0; row < rows; row++) {
      let x = -r() * s * 0.6;
      while (x < s) {
        const len = s * (0.45 + r() * 0.5);
        const v = (r() - 0.5) * 34;
        g.fillStyle = `rgb(${base[0] + v},${base[1] + v * 0.8},${base[2] + v * 0.6})`;
        g.fillRect(x, row * ph, len, ph);
        // grain lines
        g.strokeStyle = `rgba(80,50,25,${0.06 + r() * 0.08})`;
        g.lineWidth = 1;
        for (let k = 0; k < 6; k++) {
          const y = row * ph + r() * ph;
          g.beginPath();
          g.moveTo(x, y);
          g.bezierCurveTo(x + len * 0.3, y + (r() - 0.5) * 6, x + len * 0.6, y + (r() - 0.5) * 6, x + len, y);
          g.stroke();
        }
        g.fillStyle = "rgba(60,35,15,0.35)";
        g.fillRect(x, row * ph, 1.5, ph);
        x += len;
      }
      g.fillStyle = "rgba(60,35,15,0.3)";
      g.fillRect(0, row * ph, s, 1.5);
    }
    grain(g, s, 10, 5);
  });

/** Square ceramic tiles with grout, 1 tile = 0.6 m (2 x 2 tiles per texture). */
export const tileTex = (color: string, grout = "#cfc8bc", key = color) =>
  make(`tile-${key}`, 256, (g, s) => {
    g.fillStyle = grout;
    g.fillRect(0, 0, s, s);
    const n = 2;
    const t = s / n;
    const r = rng(9);
    for (let i = 0; i < n; i++)
      for (let j = 0; j < n; j++) {
        g.fillStyle = color;
        g.globalAlpha = 0.92 + r() * 0.08;
        g.fillRect(i * t + 2, j * t + 2, t - 4, t - 4);
      }
    g.globalAlpha = 1;
    grain(g, s, 8, 2);
  });

/** White marble with soft veins, 1 tile = 1.2 m. */
export const marbleTex = () =>
  make("marble", 512, (g, s) => {
    g.fillStyle = "#efebe4";
    g.fillRect(0, 0, s, s);
    const r = rng(21);
    for (let k = 0; k < 14; k++) {
      g.strokeStyle = `rgba(150,140,130,${0.08 + r() * 0.15})`;
      g.lineWidth = 0.6 + r() * 2;
      g.beginPath();
      let x = r() * s, y = r() * s;
      g.moveTo(x, y);
      for (let i = 0; i < 8; i++) {
        x += (r() - 0.3) * 90;
        y += (r() - 0.5) * 90;
        g.lineTo(x, y);
      }
      g.stroke();
    }
    g.strokeStyle = "rgba(170,160,150,0.5)";
    g.lineWidth = 1.5;
    g.strokeRect(0, 0, s, s);
    grain(g, s, 6, 4);
  });

/** Grass, 1 tile = 2 m. */
export const grassTex = () =>
  make("grass", 512, (g, s) => {
    g.fillStyle = "#6f8f4e";
    g.fillRect(0, 0, s, s);
    const r = rng(33);
    for (let i = 0; i < 9000; i++) {
      const v = r();
      g.fillStyle = v > 0.5 ? `rgba(130,165,85,${0.25 + r() * 0.3})` : `rgba(70,100,45,${0.2 + r() * 0.3})`;
      g.fillRect(r() * s, r() * s, 1.5, 3 + r() * 4);
    }
  });

/** Interlocking pavers for driveway / parking, 1 tile = 1.2 m. */
export const paverTex = () =>
  make("paver", 256, (g, s) => {
    g.fillStyle = "#8d8479";
    g.fillRect(0, 0, s, s);
    const r = rng(41);
    const n = 6;
    const t = s / n;
    for (let j = 0; j < n; j++)
      for (let i = -1; i < n; i++) {
        const off = j % 2 ? t / 2 : 0;
        const v = (r() - 0.5) * 22;
        g.fillStyle = `rgb(${176 + v},${164 + v},${148 + v})`;
        g.fillRect(i * t + off + 1.5, j * t + 1.5, t - 3, t - 3);
      }
    grain(g, s, 14, 8);
  });

/** Asphalt road, 1 tile = 4 m. */
export const asphaltTex = () =>
  make("asphalt", 256, (g, s) => {
    g.fillStyle = "#4a4b4d";
    g.fillRect(0, 0, s, s);
    grain(g, s, 34, 12);
  });

/** Soft rug pattern. */
export const rugTex = (a: string, b: string) =>
  make(`rug-${a}-${b}`, 256, (g, s) => {
    g.fillStyle = a;
    g.fillRect(0, 0, s, s);
    g.strokeStyle = b;
    g.lineWidth = 10;
    g.strokeRect(14, 14, s - 28, s - 28);
    g.lineWidth = 3;
    g.strokeRect(34, 34, s - 68, s - 68);
    g.fillStyle = b;
    for (let i = 0; i < 5; i++) {
      g.beginPath();
      g.arc(s / 2, s / 2, 12 + i * 16, 0, Math.PI * 2);
      g.globalAlpha = 0.18;
      g.fill();
    }
    g.globalAlpha = 1;
    grain(g, s, 16, 3);
  });

/** Sets UVs on a geometry so the texture repeats every `tile` metres (plane in XY before rotation). */
export function worldUV(geo: THREE.BufferGeometry, w: number, d: number, tile: number) {
  const uv = geo.attributes.uv as THREE.BufferAttribute;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, (uv.getX(i) * w) / tile, (uv.getY(i) * d) / tile);
  uv.needsUpdate = true;
  return geo;
}
