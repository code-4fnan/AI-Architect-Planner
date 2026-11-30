export type Facing = "N" | "E" | "S" | "W";

export interface PlotT {
  width_mm: number;
  depth_mm: number;
  facing: Facing;
  road_width_mm: number;
  corner: boolean;
  city: string;
}

export interface RoomReq {
  id: string;
  type: string;
  label: string;
  floor: number;
  min_area_m2: number;
  max_area_m2?: number | null;
  min_width_mm: number;
  zone?: string | null;
  unit: "owner" | "rental";
  attached_to?: string | null;
  fixed_rect?: number[] | null;
}

export interface Requirements {
  plot: PlotT;
  floors: number;
  bhk: number;
  budget_inr?: number | null;
  vastu: "none" | "preferred" | "strict";
  rental_unit: boolean;
  finish_level: "basic" | "standard" | "premium";
  rooms: RoomReq[];
  adjacency: [string, string][];
  avoid_adjacent: [string, string][];
  notes: string[];
  params: Record<string, unknown>;
}

export interface Envelope {
  plot: PlotT;
  setbacks: { front: number; rear: number; left: number; right: number };
  x0: number;
  y0: number;
  width: number;
  depth: number;
  max_footprint_m2: number;
  max_builtup_m2: number;
  max_floors: number;
  far: number;
  coverage: number;
  violations: string[];
  sources: string[];
}

export interface RoomGeom {
  id: string;
  type: string;
  label: string;
  floor: number;
  unit: string;
  x: number;
  y: number;
  w: number;
  h: number;
  zone?: string;
}

export interface Wall { floor: number; x1: number; y1: number; x2: number; y2: number; thickness: number; exterior: boolean }
export interface Opening { type: string; floor: number; x1: number; y1: number; x2: number; y2: number; rooms: string[] }
export interface Void { x: number; y: number; w: number; h: number; kind: string; label: string }

export interface Furniture { room: string; type: string; label: string; x: number; y: number; w: number; h: number; height: number; against?: string }

export interface FloorPlan { level: number; rooms: RoomGeom[]; walls: Wall[]; openings: Opening[]; voids: Void[]; furniture?: Furniture[] }

export interface CostItem { item: string; label: string; qty: number; unit: string; rate_inr: number; amount_inr: number }
export interface Cost {
  finish_level: string;
  items: CostItem[];
  subtotal_inr: number;
  contingency_inr: number;
  total_inr: number;
  per_sqft_inr: number;
  builtup_m2: number;
  materials: Record<string, number>;
  rates_as_of: string;
  disclaimer: string;
  budget: {
    status: "no_budget" | "within" | "over";
    message?: string;
    headroom_inr?: number;
    over_by_inr?: number;
    suggestions?: { action: string; value: unknown; message: string; total_inr?: number; fits?: boolean }[];
  };
}

export interface Scores {
  quality?: number;
  design_issues?: string[];
  design_notes?: string[];
  vastu: number;
  light: number;
  efficiency: number;
  privacy: number;
  stacking: number;
  overall: number;
  compliance: boolean;
  efficiency_detail?: Record<string, number>;
  notes?: string[];
}

export interface Plan {
  plan_id: string;
  floors: FloorPlan[];
  envelope: Envelope;
  scores: Scores;
  checks: { compliant: boolean; issues: string[]; requirement_coverage: number; total_builtup_m2: number };
  cost: Cost;
  meta: Record<string, unknown>;
}

export interface PlanSummary {
  id: string;
  project_id: number;
  rank: number;
  version: number;
  kind: string;
  parent_plan_id: string | null;
  overall: number;
  scores: Scores;
  cost_total_inr: number;
  floors: number;
  created_at: string;
  instruction?: string | null;
  log?: string[];
}

export interface Project {
  id: number;
  title: string;
  city: string;
  plot: Partial<PlotT>;
  brief_text: string;
  brief_fields: Record<string, unknown>;
  plans: number;
  has_requirements: boolean;
  created_at: string;
  updated_at: string;
}

export interface Question { field: string; question: string; options: string[] }

export interface Job {
  id: string;
  kind: string;
  status: "queued" | "running" | "done" | "error";
  progress: number;
  message: string;
  result: any;
  error: string | null;
}
