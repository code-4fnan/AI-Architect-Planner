import type { Facing } from "./types";

const ORDER: Facing[] = ["N", "E", "S", "W"];

/** Unit positions (SVG, y down) of the four compass letters when the road side (`facing`) is drawn at the bottom. */
export function compassLabelPositions(facing: Facing) {
  return ORDER.map((d) => {
    const deg = -90 - 90 * (ORDER.indexOf(d) - ORDER.indexOf(facing));
    const a = (deg * Math.PI) / 180;
    return { d, x: Math.cos(a), y: -Math.sin(a) };
  });
}
