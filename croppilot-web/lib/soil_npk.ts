// Optional Soil Health Card N, P, K adjustment. Kept in step with croppilot/croppilot/soil_npk.py.
// Classes (available nutrient, kg/ha), from the ICAR-IISS Soil Health Card parameter table,
// the IIHR soil-analysis manual, and Rajendiran, Dotaniya & Coumar, Indian Farming, March 2020:
//   N low <280, medium 280-560, high >560
//   P low <10,  medium 10-25,   high >25
//   K low <120, medium 120-280, high >280
// A blank value is skipped. All three blank -> 0, so the current ranking is unchanged.
// Legumes fix nitrogen, so the N reading does not move them.

export const N_LOW = 280, N_HIGH = 560, P_LOW = 10, P_HIGH = 25, K_LOW = 120, K_HIGH = 280, NPK_STEP = 400;

export function npkClass(value: number, low: number, high: number): "low" | "medium" | "high" {
  if (value < low) return "low";
  if (value <= high) return "medium";
  return "high";
}
const points = (kind: "low" | "medium" | "high") => (kind === "low" ? -NPK_STEP : kind === "high" ? NPK_STEP : 0);

export function soilNudge(legume: boolean, n?: number | null, p?: number | null, k?: number | null): { rupees: number; notes: string[] } {
  if (n == null && p == null && k == null) return { rupees: 0, notes: [] };
  let total = 0;
  const notes: string[] = [];
  if (n != null) {
    const kind = npkClass(n, N_LOW, N_HIGH);
    if (legume) notes.push(`N ${kind} (${Math.round(n)} kg/ha) not applied (this crop fixes nitrogen)`);
    else { const pts = points(kind); total += pts; notes.push(`N ${kind} (${Math.round(n)} kg/ha) ${pts >= 0 ? "+" : ""}${pts}`); }
  }
  if (p != null) {
    const kind = npkClass(p, P_LOW, P_HIGH);
    const pts = points(kind); total += pts;
    notes.push(`P ${kind} (${Math.round(p)} kg/ha) ${pts >= 0 ? "+" : ""}${pts}`);
  }
  if (k != null) {
    const kind = npkClass(k, K_LOW, K_HIGH);
    const pts = points(kind); total += pts;
    notes.push(`K ${kind} (${Math.round(k)} kg/ha) ${pts >= 0 ? "+" : ""}${pts}`);
  }
  return { rupees: total, notes };
}
