"""Optional Soil Health Card nitrogen, phosphorus and potassium adjustment.

The three-level classes are the ratings used on Soil Health Cards and in ICAR
soil-testing labs (available nutrient, kg/ha):

  N  low <280, medium 280–560, high >560
  P  low <10,  medium 10–25,   high >25
  K  low <120, medium 120–280, high >280

Sources: ICAR-IISS, "Soil Health Card: a step towards sustainable agriculture"
(the parameter table); IIHR soil and plant analysis manual (the same cuts);
Rajendiran, Dotaniya and Coumar, Indian Farming, March 2020, citing Dhyan Singh
et al. 2005.

This is a small ranking nudge, not a yield model. A blank value is skipped.
If nitrogen, phosphorus and potassium are all blank, the score does not change.
Crops with legume=1 already fix nitrogen, so the N reading does not move them.
"""
N_LOW, N_HIGH = 280.0, 560.0
P_LOW, P_HIGH = 10.0, 25.0
K_LOW, K_HIGH = 120.0, 280.0
STEP = 400  # Rs/acre; medium is 0, low is -STEP, high is +STEP

def klass(value: float, low: float, high: float) -> str:
    if value < low:
        return "low"
    if value <= high:
        return "medium"
    return "high"

def _points(kind: str) -> int:
    return {"low": -STEP, "medium": 0, "high": STEP}[kind]

def soil_nudge(legume: bool, n, p, k):
    """Return (rupees, short notes). None means that nutrient was not provided."""
    if n is None and p is None and k is None:
        return 0, []
    total, notes = 0, []
    if n is not None:
        kind = klass(float(n), N_LOW, N_HIGH)
        if legume:
            notes.append(f"N {kind} ({float(n):.0f} kg/ha) not applied (this crop fixes nitrogen)")
        else:
            pts = _points(kind)
            total += pts
            notes.append(f"N {kind} ({float(n):.0f} kg/ha) {pts:+d}")
    if p is not None:
        kind = klass(float(p), P_LOW, P_HIGH)
        pts = _points(kind)
        total += pts
        notes.append(f"P {kind} ({float(p):.0f} kg/ha) {pts:+d}")
    if k is not None:
        kind = klass(float(k), K_LOW, K_HIGH)
        pts = _points(kind)
        total += pts
        notes.append(f"K {kind} ({float(k):.0f} kg/ha) {pts:+d}")
    return total, notes
