import db
from fastapi import APIRouter, HTTPException

router = APIRouter()

# Loaded once at startup. Re-start the server after running fetch_winrates.py.
# Format: { "Aatrox": { "top": 49.61 }, "Ahri": { "mid": 51.2 }, ... }
WINRATE_DB: dict[str, dict[str, float]] = db.load_latest_winrates()


@router.get("/winrates/{champion}")
async def get_winrates(champion: str):
    """
    Returns the cached win rate(s) for a champion.
    Run fetch_winrates.py to populate this data.
    """
    data = WINRATE_DB.get(champion)
    if not data:
        raise HTTPException(
            status_code=404,
            detail=f"No win rate data for '{champion}'. Run fetch_winrates.py first.",
        )
    return {"champion": champion, "winrates": data}


@router.get("/winrates")
async def list_winrates():
    """Returns win rates for all cached champions."""
    return {"count": len(WINRATE_DB), "data": WINRATE_DB}
