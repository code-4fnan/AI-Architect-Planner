export const FT = 304.8;

export function ftIn(mm: number): string {
  const inches = Math.round(mm / 25.4);
  return `${Math.floor(inches / 12)}'${inches % 12}"`;
}

export const sqft = (m2: number) => Math.round(m2 * 10.764);

export function inr(n?: number | null): string {
  if (n == null) return "—";
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)} L`;
  return `₹${n.toLocaleString("en-IN")}`;
}

export const inrFull = (n?: number | null) => (n == null ? "—" : `₹${Math.round(n).toLocaleString("en-IN")}`);

export const FACING_NAME: Record<string, string> = { N: "North", E: "East", S: "South", W: "West" };

export const ROOM_COLORS: Record<string, string> = {
  living: "#F6E7C8", dining: "#F3DDB3", kitchen: "#F7D2C4", bedroom: "#D6E6F5", bath: "#CDEBE6", toilet: "#CDEBE6",
  pooja: "#F9E3A1", parking: "#E2E2E2", stair: "#DCD6EC", lobby: "#EFEAE0", study: "#DDEBD3", utility: "#E4EEDC",
  foyer: "#EFEAE0",
};

export const floorName = (l: number) => (l === 0 ? "Ground floor" : l === 1 ? "First floor" : l === 2 ? "Second floor" : `Floor ${l}`);
