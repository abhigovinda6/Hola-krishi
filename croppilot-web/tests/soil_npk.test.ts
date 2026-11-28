import { describe, it, expect } from "vitest";
import { evaluate } from "@/lib/engine";
import { onnxPredict } from "@/lib/onnx";
import { validateField } from "@/lib/schema";
import { soilNudge } from "@/lib/soil_npk";
import { farmToPayload, EMPTY, type Farm } from "@/lib/farm";
import { buildTiles } from "@/lib/tiles";
import { DATA } from "@/lib/data";

const V1 = { taluk: "Indi", season: "Rabi" as const, area_acres: 2, soil_ph: 7.5, soil_type: "deep_black" as const, irrigation: "none" as const };
const F: Farm = { ...EMPTY, d: "BIJAPUR", t: "Indi", a: "2", s: "Rabi", ph: "7.5", soil: "deep_black", irr: "none", prev: "fallow" };

describe("optional NPK score nudge", () => {
  it("matches the published class cuts", () => {
    expect(soilNudge(false, 200, 15, 200).rupees).toBe(-400); // low N only
    expect(soilNudge(true, 200, 15, 200).rupees).toBe(0); // legume ignores low N; P and K medium
    expect(soilNudge(false, 700, 40, 400).rupees).toBe(1200);
    expect(soilNudge(false, null, 5, null).rupees).toBe(-400); // only phosphorus, and it is low
    expect(soilNudge(false, null, null, null).rupees).toBe(0);
  });
  it("blank NPK leaves scores and the not-provided path unchanged", async () => {
    const { results, ctx } = await evaluate(V1, onnxPredict);
    expect(ctx.soil_npk).toBe("not_provided");
    for (const r of results) if (r.feasible) {
      const pulse = DATA.crops[r.crop].legume ? 1500 : 0;
      expect(r.soil_nudge).toBe(0);
      expect(r.score).toBeCloseTo(0.6 * r.net_typical! + 0.4 * r.net_worst! + pulse, 6);
    }
  });
  it("a low nitrogen reading lowers a non-legume and not a legume, by Rs 400/acre", async () => {
    const plain = await evaluate(V1, onnxPredict);
    const fed = await evaluate({ ...V1, n_kg_ha: 200, p_kg_ha: 15, k_kg_ha: 200 }, onnxPredict);
    expect(fed.ctx.soil_npk).toBe("used");
    const base = new Map(plain.results.filter((r) => r.feasible).map((r) => [r.crop, r.score!]));
    for (const r of fed.results) if (r.feasible) {
      const expectNudge = DATA.crops[r.crop].legume ? 0 : -400;
      expect(r.soil_nudge).toBe(expectNudge);
      expect(r.score).toBeCloseTo(base.get(r.crop)! + expectNudge, 6);
    }
    const { tiles } = buildTiles(fed.results, [], "en");
    const moved = tiles.find((t) => t.why.soil === -400);
    expect(moved).toBeTruthy();
    expect(moved!.chips.some((c) => c.text.startsWith("NPK test"))).toBe(true);
    expect(JSON.stringify(buildTiles(plain.results, [], "en").tiles)).not.toMatch(/NPK test/);
  });
  it("rejects an impossible phosphorus reading and omits blank boxes from the payload", () => {
    expect(() => validateField({ ...V1, p_kg_ha: 900 })).toThrow(/Invalid field profile/);
    expect(farmToPayload(F)).not.toHaveProperty("n_kg_ha");
    expect(farmToPayload({ ...F, n: "250", p: "", k: "180" })).toMatchObject({ n_kg_ha: 250, k_kg_ha: 180 });
    expect(farmToPayload({ ...F, n: "250", p: "", k: "180" })).not.toHaveProperty("p_kg_ha");
  });
});
