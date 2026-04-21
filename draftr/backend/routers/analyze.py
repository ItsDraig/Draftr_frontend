import json
from pathlib import Path
from fastapi import APIRouter, HTTPException
from models.schemas import AnalyzeRequest, AnalyzeResponse, TeamResult, Verdict, BreakdownRow, CounterpickNote
import db

router = APIRouter()

# ── Load champion DB ──────────────────────────────────────────────────────────

_data_dir  = Path(__file__).parent.parent / "data"

with (_data_dir / "champions.json").open() as f:
    CHAMP_DB: dict = json.load(f).get("champions", {})

def _load_json(filename: str) -> dict:
    path = _data_dir / filename
    if not path.exists():
        return {}
    with path.open() as f:
        return json.load(f)

# Loaded at startup; re-start server after running fetch_matrices.py.
# Format: { "Aatrox": { "strong": [...], "weak": [...] }, ... }
MATCHUP_DB: dict = _load_json("matchups.json")

# Loaded at startup; re-start server after running fetch_winrates.py.
# Format: { "Aatrox": { "top": 49.61 }, ... }
WINRATE_DB: dict = db.load_latest_winrates()

# Slot index → role key used in WINRATE_DB
_SLOT_TO_ROLE = ["top", "jungle", "mid", "adc", "support"]


# ── Static data ───────────────────────────────────────────────────────────────

ARCHETYPE_SW: dict[str, dict] = {
    "Teamfight": {
        "strengths":  ["Dominant in even 5v5 skirmishes", "Scales well into late-game fights"],
        "weaknesses": ["Vulnerable to split push pressure", "Struggles against sustained poke"],
    },
    "Dive": {
        "strengths":  ["High kill threat on priority targets", "Forces reactive, defensive play"],
        "weaknesses": ["Falls off significantly if behind", "Weak into disengage or peel comps"],
    },
    "Poke": {
        "strengths":  ["Controls lane and siege phases", "Low-risk, high-pressure trading pattern"],
        "weaknesses": ["Collapses if enemies close the gap", "Relies entirely on maintaining range"],
    },
    "Split": {
        "strengths":  ["Creates persistent side-lane pressure", "Forces enemies to fracture their response"],
        "weaknesses": ["Team can be 4v5'd at objectives", "Requires strong map awareness and timing"],
    },
    "Pick": {
        "strengths":  ["Can snowball off eliminating key targets", "Punishes isolated or overextended enemies"],
        "weaknesses": ["Ineffective if targets play safe", "Weak in open, sustained teamfights"],
    },
    "Peel": {
        "strengths":  ["Protects win conditions extremely well", "Hard to burst priority carries"],
        "weaknesses": ["Passive — depends entirely on carry performance", "Low kill pressure in proactive fights"],
    },
}

GRADE_THRESHOLDS: list[tuple[int, str]] = [
    (88, "S"),
    (74, "A"),
    (58, "B"),
    (42, "C"),
    (0,  "D"),
]


# ── Scoring logic ─────────────────────────────────────────────────────────────

def score_to_grade(score: float) -> str:
    for minimum, grade in GRADE_THRESHOLDS:
        if score >= minimum:
            return grade
    return "D"


def analyze_team(picks: list[str]) -> TeamResult:
    """
    picks: list of Data Dragon champion IDs (non-null only).
    Returns a fully scored TeamResult.
    """
    data = [CHAMP_DB.get(p) for p in picks]

    # --- Coherence ---
    arch_counts: dict[str, int] = {}
    for d in data:
        if not d:
            continue
        for arch in d["archetypes"]:
            arch_counts[arch] = arch_counts.get(arch, 0) + 1

    if arch_counts:
        top_arch  = max(arch_counts, key=lambda k: (arch_counts[k], k))  # ties → alphabetical
        top_count = arch_counts[top_arch]
    else:
        top_arch, top_count = "Teamfight", 0

    coherence = (top_count / 5) * 100

    # --- Damage balance (threat-weighted) ---
    # Each champion's contribution is proportional to their threat level so that
    # low-threat utility picks (e.g. a healing support) don't artificially inflate
    # their damage type's share of the profile.
    phys = magic = 0.0
    for d in data:
        t = float(d["threat"]) if d else 6.0   # unknown → average threat
        if not d or d["dmg"] == "mixed":
            phys  += t / 2
            magic += t / 2
        elif d["dmg"] == "physical":
            phys  += t
        else:  # magic
            magic += t

    total     = phys + magic
    phys_pct  = round((phys / total) * 100)
    magic_pct = 100 - phys_pct
    # Continuous scale: 0 only at pure 100/0, caps at 10 once minority ≥ 20%
    balance_bonus = min(round(min(phys_pct, magic_pct) / 4), 10)

    # --- Threat ---
    known = [d for d in data if d]
    avg_threat   = sum(d["threat"] for d in known) / len(known) if known else 6.0
    threat_score = ((avg_threat - 1) / 9) * 100

    # --- CC ---
    total_cc = sum(d["cc"] for d in known if "cc" in d)
    cc_score = min(total_cc / 40 * 10, 10.0)

    # --- Final score ---
    raw   = (coherence * 0.4) + (threat_score * 0.30) + (balance_bonus * 1.5) + (cc_score * 1.5)
    score = min(100.0, max(0.0, raw))
    grade = score_to_grade(score)

    # --- S&W ---
    sw = ARCHETYPE_SW.get(top_arch, {
        "strengths":  ["Flexible draft with multiple win conditions"],
        "weaknesses": ["Unclear primary identity may hurt execution"],
    })

    extra_strengths: list[str] = []
    extra_weaknesses: list[str] = []

    if threat_score >= 7:
        extra_strengths.append("High damage and snowball potential.")
    elif threat_score <= 5:
        extra_weaknesses.append("Low damage threat, might struggle if behind.")

    if cc_score >= 7:
        extra_strengths.append("Strong crowd control presence across the draft")
    elif cc_score <= 3:
        extra_weaknesses.append("Low crowd control — vulnerable to mobile or tanky threats")

    if balance_bonus >= 9:
        extra_strengths.append("Hard to itemize against")
    elif balance_bonus < 5:
        extra_weaknesses.append("Easy to itemize against — one defensive item type shuts down most damage")

    return TeamResult(
        label      = top_arch,
        grade      = grade,
        score      = round(score, 1),
        phys_pct   = phys_pct,
        magic_pct  = magic_pct,
        strengths  = sw["strengths"] + extra_strengths,
        weaknesses = sw["weaknesses"] + extra_weaknesses,
        breakdown  = [
            BreakdownRow(label="Coherence",   value=round(coherence),   max=100),
            BreakdownRow(label="Threat",       value=round(threat_score), max=100),
            BreakdownRow(label="Dmg Balance",  value=balance_bonus,      max=10),
            BreakdownRow(label="CC",           value=round(cc_score),    max=10),
        ],
    )


# ── Meta score ───────────────────────────────────────────────────────────────

def meta_score(picks: list[str | None]) -> float | None:
    """
    Average win rate of the team's picks, normalised to 0–100.
    Uses the champion's slot index to look up their role-specific win rate;
    falls back to any available role if the exact role isn't cached.

    Normalisation: 46 % WR → 0,  50 % → 50,  54 %+ → 100.
    Returns None when win rate data hasn't been fetched yet.
    """
    if not WINRATE_DB:
        return None

    wrs: list[float] = []
    for i, champ in enumerate(picks):
        if not champ:
            continue
        role_data = WINRATE_DB.get(champ, {})
        if not role_data:
            continue
        role = _SLOT_TO_ROLE[i]
        wr   = role_data.get(role) or next(iter(role_data.values()))
        wrs.append(wr)

    if not wrs:
        return None

    avg = sum(wrs) / len(wrs)
    return round(max(0.0, min(100.0, (avg - 46) / 8 * 100)), 1)


# ── Counterpick notes ─────────────────────────────────────────────────────────

ROLE_LABELS = ["TOP", "JGL", "MID", "BOT", "SUP"]


def get_counterpick_notes(
    my_picks: list[str | None],
    opp_picks: list[str | None],
) -> list[CounterpickNote]:
    """
    Returns same-role counterpick relationships only (slot index = role).
    favorable=True  → my champion counters theirs.
    favorable=False → their champion counters mine.
    """
    if not MATCHUP_DB:
        return []

    notes: list[CounterpickNote] = []
    for i, (my, opp) in enumerate(zip(my_picks, opp_picks)):
        if not my or not opp:
            continue
        data = MATCHUP_DB.get(my, {})
        role = ROLE_LABELS[i]
        if opp in data.get("strong", []):
            notes.append(CounterpickNote(my_champ=my, opp_champ=opp, role=role, favorable=True))
        elif opp in data.get("weak", []):
            notes.append(CounterpickNote(my_champ=my, opp_champ=opp, role=role, favorable=False))

    return notes


# ── Route ─────────────────────────────────────────────────────────────────────

@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest):
    # Flatten and validate — no duplicates across teams
    all_picks = [p for p in (req.blue + req.red) if p]
    if len(all_picks) != len(set(all_picks)):
        raise HTTPException(status_code=400, detail="Duplicate champion detected across teams.")

    blue_result = analyze_team([p for p in req.blue if p])
    red_result  = analyze_team([p for p in req.red  if p])

    blue_meta = meta_score(req.blue)
    red_meta  = meta_score(req.red)

    def extra_rows(m: float | None) -> list[BreakdownRow]:
        return [BreakdownRow(label="Meta", value=round(m), max=100)] if m is not None else []

    blue_notes = get_counterpick_notes(req.blue, req.red)
    red_notes  = get_counterpick_notes(req.red,  req.blue)

    blue_matchup_delta = sum(5 if n.favorable else -5 for n in blue_notes)
    red_matchup_delta  = sum(5 if n.favorable else -5 for n in red_notes)

    blue_adj_score = round(min(100.0, max(0.0, blue_result.score + blue_matchup_delta)), 1)
    red_adj_score  = round(min(100.0, max(0.0, red_result.score  + red_matchup_delta)),  1)

    blue_result = blue_result.model_copy(update={
        "score":        blue_adj_score,
        "grade":        score_to_grade(blue_adj_score),
        "breakdown":    blue_result.breakdown + extra_rows(blue_meta),
        "counterpicks": blue_notes,
    })
    red_result = red_result.model_copy(update={
        "score":        red_adj_score,
        "grade":        score_to_grade(red_adj_score),
        "breakdown":    red_result.breakdown + extra_rows(red_meta),
        "counterpicks": red_notes,
    })

    delta   = abs(blue_result.score - red_result.score)
    favored = "blue" if blue_result.score >= red_result.score else "red"
    edge    = "EVEN" if delta < 5 else "SLIGHT EDGE" if delta < 15 else "CLEAR EDGE"

    return AnalyzeResponse(
        blue    = blue_result,
        red     = red_result,
        verdict = Verdict(
            favored = favored,
            delta   = round(delta, 1),
            edge    = edge,
        ),
    )
