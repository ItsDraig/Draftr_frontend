# draftr.gg

A League of Legends draft analysis tool. Enter both teams' picks and get a live breakdown of each side's team-comp identity, damage balance, crowd control, meta win-rate strength, and lane-by-lane counterpick notes — plus a favored-side verdict.

Live at [draftr.win](https://draftr.win/).

## How it works

Draftr scores each team across four axes and rolls them into a single grade (S/A/B/C/D):

- **Coherence** — how strongly the five picks lean into one archetype (Teamfight, Dive, Poke, Split, Pick, Peel)
- **Threat** — average damage/kill threat across the comp
- **Damage balance** — physical vs. magic split, rewarding comps that are harder to itemize against
- **CC** — total crowd control across the team

If win-rate data has been fetched, a **Meta** score (normalized patch win rate by role) is folded in too. Lane matchups also apply a small score adjustment based on known counter relationships, and the app surfaces which lanes are favorable or unfavorable.

## Stack

| Layer    | Tech                            |
|----------|----------------------------------|
| Frontend | React 18, Vite 5                |
| Backend  | Python 3.11+, FastAPI, uvicorn   |
| Data     | SQLite (win rates) + curated JSON |

## Data pipelines

Draftr is fed by three custom pipelines, no manual data entry:

1. **Champion data** — pulled from Riot's official Data Dragon CDN (`/api/version` always resolves the latest patch)
2. **`fetch_winrates.py`** — scrapes per-role champion win rates and stores them in SQLite (`backend/data/winrates.db`), safe to re-run every patch
3. **`fetch_matrices.py`** — scrapes general counter relationships (strong/weak matchups) into `backend/data/matchups.json`

## Project structure

```
draftr/
├── setup.sh                One-time setup script
├── package.json             Root scripts (runs both servers together)
├── backend/
│   ├── main.py               App entry point + CORS
│   ├── db.py                  SQLite helpers for win rates
│   ├── requirements.txt
│   ├── routers/
│   │   ├── version.py          GET  /api/version
│   │   ├── champions.py        GET  /api/champions, /api/champions/{id}
│   │   ├── analyze.py          POST /api/analyze
│   │   ├── matchups.py         GET  /api/matchups/{champion}
│   │   └── winrates.py         GET  /api/winrates, /api/winrates/{champion}
│   ├── models/
│   │   └── schemas.py           Pydantic request/response models
│   └── data/
│       ├── champions.json        Full champion database
│       ├── matchups.json         Counter relationships
│       ├── winrates.db           SQLite win-rate store
│       ├── fetch_matrices.py     Counter-data scraper
│       └── fetch_winrates.py     Win-rate scraper
└── frontend/
    └── src/
        ├── components/     DraftBoard, Slot, ChampionInput, AnalysisPanel,
        │                   SidePanel, TeamCard, GradeBadge, Breakdown,
        │                   CounterpickNotes, DamageBar, Nav, AlgoFooter, Toast
        ├── hooks/          useDraft.js
        ├── lib/            api.js
        └── styles/         globals.css, components.css
```

## Quick start

**Prerequisites:** Python 3.11+, Node.js 18+

```bash
# One-time setup
chmod +x setup.sh && ./setup.sh

# Every time you work on it
source backend/venv/bin/activate   # Windows: backend\venv\Scripts\Activate.ps1
npm run dev
```

- Frontend: http://localhost:5173
- Backend: http://localhost:3001
- API docs: http://localhost:3001/docs

To pull fresh win rate / matchup data, run the two fetch scripts from `backend/` and restart the server:

```bash
python data/fetch_winrates.py
python data/fetch_matrices.py
```

## API endpoints

| Method | Path                    | Description                          |
|--------|--------------------------|----------------------------------------|
| GET    | `/health`                | Health check                          |
| GET    | `/api/version`           | Latest Data Dragon patch version      |
| GET    | `/api/champions`         | Full champion database                |
| GET    | `/api/champions/{id}`    | Single champion                       |
| GET    | `/api/matchups/{champ}`  | Strong/weak counter list              |
| GET    | `/api/winrates`          | Cached win rates for all champions    |
| GET    | `/api/winrates/{champ}`  | Cached win rate(s) for one champion   |
| POST   | `/api/analyze`           | Full draft analysis for both teams    |
| GET    | `/docs`                  | Interactive Swagger UI                |

## Roadmap

- [x] Full champion DB
- [x] React + FastAPI split
- [x] Matchup / synergy matrices
- [x] Live patch win rates
- [ ] Claude API natural-language analysis
