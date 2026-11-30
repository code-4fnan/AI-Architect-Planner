# AI House Planner

**Describe your plot in one sentence. Get bylaw-compliant, Vastu-aware house plans you can walk through in 3D, with a cost estimate. Free and open source, runs on your own computer.**

Type *"30x40 east facing, G+1, 3BHK with pooja room, study and car parking, budget 60 lakh"* and get the 3 best floor-plan options for an independent house (up to G+2). Every option is furnished, checked against the bylaws and an architect's design rules, and comes with 2D drawings, a 3D model, a bill of quantities and a cost estimate. Change anything by chat ("the kitchen is too small"), by clicking a room in 3D, or by dragging walls, and see exactly what changed.

> **An AI architect's assistant, not a replacement for one.** Plans are drafts for discussion. A licensed architect or engineer must review them, design the structure and sign anything submitted for approval. Bylaw values in the Bengaluru rule pack are illustrative and must be checked against the current official rules.

![Landing page with a live 3D house](docs/hero.jpg)

## What you can do

| | |
|---|---|
| ![Dollhouse view](docs/dollhouse.jpg) | ![Guided tour](docs/tour.jpg) |
| **Dollhouse:** look into every furnished room from above. Click a room to see its size, windows and furniture. | **Guided tour:** the camera walks from the front door through each doorway, room by room, with a mini-map. |
| ![Night view](docs/night.jpg) | ![Exterior view](docs/exterior.jpg) |
| **Morning, noon, golden hour, night:** sun direction follows the plot's facing; at night the lamps come on. | **Exterior:** the whole house with roof, compound wall, driveway and street. |
| ![Room card with edit actions](docs/room-card.jpg) | ![Before and after comparison](docs/compare.jpg) |
| **Click a room to edit it:** bigger, smaller, move to a compass zone, swap, turn into another room, remove. | **See what changed:** every edit lists the changes and shows the old and new plans side by side. |
| ![Three ranked options](docs/options.jpg) | ![Design checks and scores](docs/insights.jpg) |
| **The best 3 options**, ranked by design quality, Vastu, light, efficiency, privacy and plumbing. | **Design checks:** every plan is audited for room proportions, furniture fit, windows, toilet and pooja placement. |

Also: chat edits in plain English (typos are fine), drag-to-edit 2D plans, a step-by-step brief with follow-up questions, plot sketch upload, bylaw envelope (setbacks, FAR, coverage), cost estimate with three finish levels and budget suggestions, version history, share links, and exports to PDF, DXF (AutoCAD), SVG and GLB (3D).

## Run it

Requirements: **Python 3.11+** and **Node.js 20+**. Optional: [Ollama](https://ollama.com) for the local AI brief parser.

| | First time | Every time |
|---|---|---|
| **Windows** | double-click `setup.bat` | double-click `start.bat` |
| **macOS / Linux** | `./setup.sh` | `./start.sh` |

`start` runs the API on port 8000 and the website on port 3000, then opens http://localhost:3000. Close the two windows (or press Ctrl+C on macOS/Linux) to stop.

**Try it:** paste this on the home page, click **Design my home**, then **Check bylaws & plan the rooms**, then **Design my best 3 plans**.

```
30x40 east facing, G+1, 3BHK with pooja room, study and car parking, budget 60 lakh
```

Other tested briefs: `20x30 north facing, G+1, 2BHK, no car parking, follow Vastu` and `20x40 north facing, G+1, 2BHK with car parking and pooja room`.

**Things to say in the chat:** `the kitchen is too small` · `there are three bedrooms, make it two` · `remove the dining and make it a bedroom instead` · `keep the pooja away from the toilet` · `living room 15 by 12 feet` · `move the stairs outside the house`

<details>
<summary>Step by step, without the scripts</summary>

```bash
# 1. backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install torch --index-url https://download.pytorch.org/whl/cpu   # optional: layout model
uvicorn app.main:app --reload                          # http://localhost:8000/docs

# 2. frontend (new terminal)
cd frontend
npm install
npm run dev                                            # http://localhost:3000

# 3. optional: free local LLM for brief parsing, edits and sketch reading
ollama pull qwen2.5:7b-instruct
ollama pull qwen2.5vl:7b        # for reading plot sketches from photos
```

Without Ollama, the built-in rule parser handles briefs and edits (reading a brief then takes about 10 seconds while it waits for the model), and the UI tells you which one was used. Without PyTorch, the solver runs without model hints.

**Docker:** `docker compose up --build` (add `--profile llm` to also start Ollama). *The Dockerfiles follow the standard FastAPI and Next.js-standalone patterns but haven't been tested; if something fails, use the scripts above.*

</details>

## How it works

```
brief ─► Requirement agent (rule parser + optional local LLM) ─► Bylaw engine (YAML rule packs)
      ─► Layout generator: GNN proposals ─► CP-SAT constraint solver (hard + soft design rules)
      ─► Doors, windows, furniture ─► Checks (bylaws, circulation) + design-quality audit + scores
      ─► Best 3 plans ─► 2D · PDF · DXF · 3D (browser) · cost estimate
      ─► Edit agent (chat / click / drag) ─► re-plan anchored to the current layout ─► what changed
```

| Stage | What it does | Tech |
|---|---|---|
| Requirement agent | Brief → rooms, sizes, floors, budget, Vastu. Asks follow-up questions for anything missing. Also reads a plot sketch (image/PDF). | Rule-based parser that always runs, plus a local LLM via **Ollama** (Qwen 2.5) when available |
| Bylaw engine | Setbacks, ground coverage, FAR, floor limit, room minimums, corner plots | Rule packs in YAML (`backend/planner/bylaws/packs/`), each rule with a clause reference |
| Room program | BHK + extras → room list. Picks normal, compact or stilt-parking layouts so small plots (20×30) still work | Python |
| Layout generator | Rooms as rectangles on a 300 mm grid: no overlap, minimum sizes, every room reachable, stair aligned across floors, wet rooms stacked, light on exterior walls. Design rules: well-proportioned rooms, pooja never against a toilet wall, toilets open off the dining room or a lobby, master bedroom the biggest. Vastu as soft or strict goals | **Google OR-Tools CP-SAT**, hinted by a **PyTorch graph neural network** |
| Openings and furniture | Walls (230/115 mm), doors, windows, ventilators, entrance. Beds, wardrobes, sofa and TV, dining table and chairs, L-shaped kitchen, bathroom fittings, mandir, desk, washing machine, car, all clear of door swings | Python geometry |
| Checks and audit | Hard checks (setbacks, FAR, overlap, minimum sizes, circulation, "no room only through a bedroom") and a design-quality audit (proportions, practical widths, furniture fit, windows, attached baths, toilet and pooja placement) | `planner/validate/` |
| Ranking | Several layouts are tried and the best 3 are kept: plans with design defects never outrank clean ones | Python |
| 3D | Built in the browser from the plan: textured floors, glass windows, open doors, stairs, furniture, plot and street; dollhouse, exterior, guided tour and walk modes; sun by time of day; build-up animation | Three.js, React Three Fiber, postprocessing (AO, bloom) |
| Exports | Dimensioned SVG, A3 PDF with summary, DXF with layers (opens in AutoCAD), GLB 3D model | ezdxf, ReportLab, trimesh |
| Cost | Quantity take-off → bill of quantities, materials (bricks, cement, sand, steel), 3 finish levels, budget fit with suggestions | Editable rate table |
| Edit agent | Chat, click or drag → constraint change → re-solve, keeping untouched rooms where they are; retries with more freedom if the result has design defects; explains changes that can't fit | Rules + LLM fallback, CP-SAT |
| Web app and API | Brief and plot pages, options, plan viewer with a slide-in panel for chat, insights, cost and versions; REST + WebSocket job progress, JWT auth, SQLite/Postgres | Next.js 15, React 19, Tailwind; FastAPI, SQLAlchemy |

## Results

### Design quality

A legal plan isn't automatically a good plan, so every plan is audited against common Indian residential design practice (`backend/planner/validate/quality.py`). Benchmark: `python eval/quality_eval.py`, 12 typical briefs (20×30 to 40×60, 2–4 BHK, G to G+2, with study, rental unit and strict Vastu), 3 plans each. Full write-up: [`eval/QUALITY.md`](eval/QUALITY.md).

| | Before the design rules | Now |
|---|---|---|
| Plans with no major design defect | 36% | **100%** |
| Mean design quality (0–100) | 66 | **95** |
| Long, narrow rooms | 38 | 0 |
| Pooja sharing a wall with a toilet | 16 | 0 |
| Rooms where the key furniture doesn't fit | 12 | 0 |
| Toilets opening into the living room | 27 | 9 |

### Chat edits

`python eval/chat_eval.py`: 47 typical requests, including typos and plain-language complaints, understood by the rule parser alone (no LLM): **47 / 47**. On 20 new phrasings written after the parser was built, it understood 18 on the first try.

### Layout model

The GNN proposes where rooms go; the solver and the checks decide what's valid. It was trained on 2,384 solver layouts that pass the design audit (`ml/data/synthetic_v2.jsonl`).

| | No model | Old model | Current model |
|---|---|---|---|
| Design quality of the first layout (40 unseen cases, 2 s limit) | 89.2 | 89.9 | **91.1** |
| Solver result as good or better than without hints | | 68% | **74%** |
| Predicted rooms overlapping each other | | 0.153 | **0.028** |

With the model on, the full quality benchmark runs about 10% faster with the same results. The gain is real but small: correctness comes from the solver and the checks, not from the model.

<details>
<summary>Earlier system evaluation (eval/run_eval.py, before the design-quality work)</summary>

60 generated briefs, 3 plans each. Full report: [`eval/REPORT.md`](eval/REPORT.md). Generation now tries more layouts per brief, so it takes a little longer than shown here.

| Metric | Result |
|---|---|
| Briefs with at least one valid plan | 93% (the rest are over capacity, e.g. 2BHK on a 20×30 G+1, and the app says so) |
| Compliance rate (plans passing every hard check) | 100% |
| Requirement coverage | 100% |
| Brief parsing accuracy (rule parser, no LLM) | 99.7% |
| Space efficiency (carpet ÷ built-up) | 0.86 |
| Generation time for 3 plans, median / p90 | 15 s / 24 s |
| Estimated cost, median | ₹1,953 / sq ft |

</details>

## Development

```bash
cd backend && LLM_DISABLED=1 python -m pytest -q     # 24 tests: planner, agents, API end to end
cd frontend && npm run build                         # production build + type check
python eval/quality_eval.py --plans 3                # layout design-quality benchmark
python eval/chat_eval.py                             # chat understanding benchmark
python eval/run_eval.py --cases 60 --plans 3         # full system evaluation
```

CI runs the backend tests and the frontend build on every push (`.github/workflows/ci.yml`).

**Retrain the layout model:**

```bash
python -m ml.data.synth --n 3000 --workers 4 --clean --out ml/data/synthetic_v2.jsonl  # design-clean solver layouts
python -m ml.train --data ml/data/synthetic_v2.jsonl --epochs 150                      # -> ml/models/proposer.pt
python -m ml.eval --cases 40 --model ml/models/proposer.pt                             # hints vs solver-only
```

## Project structure

```
backend/
  app/            FastAPI app: routes, auth (JWT), DB models, background jobs
  planner/
    agent/        brief parser, edit agent (chat), sketch reader, Ollama client
    bylaws/       rule engine + city packs (YAML)
    layout/       room program, CP-SAT solver, openings, furniture, voids, GNN proposer
    validate/     hard checks, scores, design-quality audit
    render/       SVG / PDF / DXF / GLB exporters
    cost/         quantity take-off, rates.yaml, budget fit
    pipeline.py   end-to-end generate / replan
  tests/
frontend/
  app/            pages: home, project, plan, share, rates, login
  components/     HouseViewer (3D), three/ (models, lighting, camera rigs), PlanSvg (2D), chat, cards
  lib/            API client, 3D geometry and tour paths, procedural textures, plan diff
ml/               synthetic data, GNN, training, evaluation
eval/             quality and chat benchmarks, system evaluation
setup.bat/.sh     one-time setup
start.bat/.sh     start the app
```

## Deploying for free

| Part | Free option |
|---|---|
| Frontend | Vercel (Hobby) or Netlify: set `NEXT_PUBLIC_API_URL` to your API URL |
| API | Render (free web service), Railway trial, Hugging Face Spaces (Docker), or any free-tier VM (Oracle Cloud Always Free has enough RAM for PyTorch) |
| Database | SQLite on a disk, or free Postgres (Neon / Supabase), set via `DATABASE_URL` |
| LLM | Ollama on your own machine, or skip it (rule parser) |

Set `SECRET_KEY`, `CORS_ORIGINS` (your frontend URL) and `PUBLIC_URL` on the API. Free tiers sleep when idle, so the first request can be slow.

## API overview

`POST /auth/register|login|guest` · `POST /projects` · `POST /projects/{id}/brief` · `POST /projects/{id}/sketch` · `PUT /projects/{id}/requirements` · `GET /projects/{id}/envelope` · `POST /projects/{id}/generate` → job · `GET /jobs/{id}` · `WS /jobs/{id}/stream` · `GET /projects/{id}/plans` · `GET /plans/{id}` · `GET /plans/{id}/versions` · `POST /plans/{id}/edit` (chat `instruction` or direct `ops`) · `GET /plans/{id}/cost?finish=` · `POST /plans/{id}/budget-option` · `GET /plans/{id}/export?format=svg|pdf|dxf|glb|json` · `POST|DELETE /plans/{id}/share` · `GET /share/{token}` · `GET|PUT /rates`. Interactive docs at `/docs`.

## Limitations

- Drafts only: no structural design. Not an approval drawing.
- The Bengaluru rule pack is illustrative and hand-encoded; verify every value against the current bylaws.
- Cost rates are ballpark defaults; edit them on the Rates page with local quotes.
- Rectangular plots and rectangular rooms on a 300 mm grid; independent houses up to G+2.
- Small plots have real limits: some programmes (for example 2BHK plus a study on 20×30) don't fit, and the app says so and suggests what to drop.

## Future work

- Material and colour picker with live cost, and a downloadable walkthrough video
- Irregular, corner-cut and sloping plots
- More city rule packs (Mysuru, Chennai, Hyderabad)
- Structural pre-check: column grid and span limits
- Multi-unit apartments around a shared stair and lift core

## License

MIT. See [LICENSE](LICENSE).
