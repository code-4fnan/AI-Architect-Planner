# AI House Planner

**Draft, bylaw-compliant, Vastu-aware house plans from a plot size and a plain-English brief, with a 3D walkthrough and a cost estimate. Runs entirely on free, open-source tools.**

Type *"30x40 east facing, G+1, 3BHK with pooja room and parking, parents live with us, budget 45 lakh"* and get 3–5 ranked floor-plan options for an independent house (up to G+2). Each option comes with dimensioned 2D drawings, a 3D model you can walk through, a bill of quantities and a cost estimate. You can then change anything by chat ("make the master bedroom bigger") or by dragging walls.

> **Positioning:** an *AI architect's assistant*, not a replacement for one. Plans are drafts for discussion. A licensed architect or engineer must review them, design the structure and sign anything submitted for approval. Bylaw values in the Bengaluru rule pack are illustrative and must be checked against the current official rules.

![screens](docs/screens.png)

---

## How it works

```
brief ─► Requirement agent (LLM + rule parser) ─► Bylaw engine (YAML rule packs)
      ─► Layout generator: GNN proposals ─► CP-SAT constraint solver
      ─► Validator & scorer (hard checks + Vastu/light/efficiency/privacy/stacking)
      ─► Renderers (SVG · PDF · DXF · GLB 3D) + Cost estimator (BOQ)
      ─► Edit agent (chat / drag) ─► re-plan anchored to the current layout
```

| Stage | What it does | Tech |
|---|---|---|
| Requirement agent | Brief → rooms, sizes, floors, budget, Vastu. Asks follow-up questions for anything missing. Also reads a plot sketch (image/PDF). | Local LLM via **Ollama** (Qwen 2.5) + a rule-based parser that always runs (works offline) |
| Bylaw engine | Setbacks, ground coverage, FAR, floor limit, room minimums; corner plots | Rule packs in YAML (`backend/planner/bylaws/packs/`), each rule with a clause reference |
| Room program | BHK + extras → room list. Picks normal / compact / stilt-parking layouts so small plots (20×30) still work | Python |
| Layout generator | Rooms as rectangles on a 300 mm grid: no overlap, min sizes, shared walls ≥ 900 mm, every room reachable, stair aligned across floors, wet rooms stacked, light on exterior walls, Vastu as soft goals | **Google OR-Tools CP-SAT**, hinted by a **PyTorch graph neural network** |
| Openings | Walls (230/115 mm), a door tree per floor, windows and ventilators, entrance, open parking front | Python geometry |
| Furniture | Beds, wardrobes, sofa and TV, dining table and chairs, L-shaped kitchen counter with sink and hob, WC/basin/shower, mandir, desk, washing machine, car. Placed against walls, clear of door swings, skipped if a room is too small | Python geometry, drawn in 2D, PDF, DXF (own layer) and 3D |
| Validator | Hard checks (setbacks, overlap, area/width minima, FAR, circulation, "no room only through a bedroom") and 0–100 scores | Python |
| Outputs | Dimensioned SVG, A3 PDF with summary, DXF with layers (opens in AutoCAD), GLB 3D model | ezdxf, ReportLab, trimesh |
| Cost | Quantity take-off → BOQ, materials (bricks, cement bags, sand, steel), 3 finish levels, budget fit with suggestions | Editable rate table |
| Edit agent | Chat or drag edit → constraint diff → re-solve, pulling untouched rooms towards their current position | Rules + LLM fallback, CP-SAT |
| Web app | Plot form, brief, questions, room table, compare view, editor with drag handles, 3D orbit/walkthrough, chat, versions, share links | Next.js 15, React 19, Tailwind, Three.js / React Three Fiber |
| API | REST + WebSocket job progress, JWT auth, SQLite/Postgres | FastAPI, SQLAlchemy |

All 30 features from the architecture doc are implemented, plus automatic furniture layout and a 3D "dollhouse" cutaway: input (form, brief, wizard, sketch upload), bylaws (setbacks, FAR/coverage, floors, room minimums, city packs), layout (room graph, solver, GNN proposals, multi-floor, doors/windows, rental unit), validation (circulation, light, Vastu, ranking), output (2D, DXF/PDF, 3D, compare), cost (quantities, cost, budget fit), edit agent (chat, drag), and platform (accounts, saved versions, share links).

## Results

From `eval/run_eval.py` on generated test briefs with a fixed seed. Full report: [`eval/REPORT.md`](eval/REPORT.md).

| Metric | Result | Target |
|---|---|---|
| Briefs with at least one valid plan | 93% (the rest are honestly over capacity, e.g. 2BHK on a 20×30 G+1, and the app says so) | — |
| Compliance rate (plans passing every hard check) | **100%** | above 95% |
| Requirement coverage | **100%** | above 98% |
| Brief parsing accuracy (field by field, rule parser, no LLM) | **99.7%** | above 90% |
| Space efficiency (carpet ÷ built-up) | **0.86** | above 0.75 |
| Vastu score when Vastu is wanted | **76** | above 75 |
| Generation time for 3 plans, median / p90 | **15 s / 24 s** | under 30 s |
| Chat edits applied correctly and still compliant | **95%** | above 85% |
| Rooms moved by an edit, median (besides the edited ones) | 0 | as few as possible |
| Estimated cost, median | ₹1,953 / sq ft | — |

*60 briefs, 3 plans each, 2-core CPU. Test briefs are generated from templates, so parsing accuracy on real user writing will be lower; the local LLM path is there for that.*

Layout model (`ml/eval.py`, held-out cases): see [`ml/models/metrics.json`](ml/models/metrics.json) and [`ml/models/eval.json`](ml/models/eval.json).

| Layout model metric | Result |
|---|---|
| Training data | 1,929 solver-generated layouts on Indian plot sizes (x2 with mirror augmentation) |
| Box IoU on held-out layouts | 0.099 (mean-box baseline 0.059) |
| Solver success, 2 s limit: solver only vs GNN hints | 92.5% vs 92.5% (40 cases) |
| Mean objective, 2 s limit: solver only vs GNN hints | 3327.6 vs 3327.7 |
| Solver success, 0.6 s limit: solver only vs GNN hints | 92.5% vs 90.0% |

**Honest finding:** on houses this size, CP-SAT finds optimal or near-optimal layouts within a couple of seconds on its own, so hints from a GNN trained on the solver's *own* output don't measurably help. The model can only learn what the solver already knows. The model, training and RPLAN converter are in place for the next step: pre-training on real, architect-drawn plans (RPLAN) and using the model to bias layouts towards human design habits, which is where a learned model can add something the solver doesn't have.

## Run it locally (free)

Requirements: Python 3.11+, Node 20+. Optional: [Ollama](https://ollama.com) for the AI brief parser.

### Quick start

| | First time | Every time |
|---|---|---|
| **Windows** | double-click `setup.bat` | double-click `start.bat` |
| **macOS / Linux** | `./setup.sh` | `./start.sh` |

`start` runs the API on port 8000 and the website on port 3000, then opens http://localhost:3000.
Close the two windows (or press Ctrl+C on macOS/Linux) to stop. Try this brief on the home page:

```
30x40 east facing, G+1, 3BHK with pooja room, study and car parking, budget 60 lakh
```

### Step by step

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

Without Ollama, the built-in rule parser handles briefs and edits, and the UI tells you which one was used. Without PyTorch, the solver runs without model hints.

**Docker:** `docker compose up --build` (add `--profile llm` to also start Ollama). *The Dockerfiles follow the standard FastAPI and Next.js-standalone patterns, but couldn't be tested in the build environment. If something fails, run it the local way above.*

### Tests

```bash
cd backend && LLM_DISABLED=1 python -m pytest -q     # 24 tests: planner, agents, API end to end
cd frontend && npm run build                         # type-checks the app
```

CI runs both on every push (`.github/workflows/ci.yml`).

### Train the layout model

```bash
python -m ml.data.synth --n 3000 --workers 4 --clean --out ml/data/synthetic_v2.jsonl  # design-clean solver layouts
python -m ml.train --data ml/data/synthetic_v2.jsonl --epochs 150   # -> ml/models/proposer.pt, metrics.json (MLflow optional)
python -m ml.eval --cases 60                     # GNN hints vs solver-only baseline
# optional pre-training on RPLAN (request access from its authors):
python -m ml.data.rplan --src path/to/rplan --out ml/data/rplan.jsonl
python -m ml.train --rplan ml/data/rplan.jsonl
```

### Evaluate the whole system

```bash
python eval/run_eval.py --cases 60 --plans 3    # -> eval/results.json, eval/REPORT.md
```

## Deploying for free

| Part | Free option |
|---|---|
| Frontend | Vercel (Hobby) or Netlify: set `NEXT_PUBLIC_API_URL` to your API URL |
| API | Render (free web service), Railway trial, Hugging Face Spaces (Docker), or any free-tier VM (Oracle Cloud Always Free has enough RAM for PyTorch) |
| Database | SQLite on a disk, or free Postgres (Neon / Supabase), set via `DATABASE_URL` |
| LLM | Ollama on your own machine, or skip it (rule parser) |

Set `SECRET_KEY`, `CORS_ORIGINS` (your frontend URL) and `PUBLIC_URL` on the API. Free tiers sleep when idle, so the first request can be slow.

## Project structure

```
backend/
  app/            FastAPI app: routes, auth (JWT), DB models, background jobs
  planner/
    agent/        requirement agent, edit agent, sketch reader, Ollama client
    bylaws/       rule engine + city packs (YAML)
    layout/       room program, CP-SAT solver, openings, voids, GNN proposer, features
    validate/     hard checks and scores
    render/       drawing primitives -> SVG / PDF / DXF / GLB
    cost/         quantity take-off, rates.yaml, budget fit
    pipeline.py   end-to-end generate / replan
  tests/
frontend/         Next.js app (pages under app/, components/, lib/)
ml/               synthetic data, RPLAN converter, GNN, training, evaluation
eval/             system evaluation and report
```

## API overview

`POST /auth/register|login|guest` · `POST /projects` · `POST /projects/{id}/brief` · `POST /projects/{id}/sketch` · `PUT /projects/{id}/requirements` · `GET /projects/{id}/envelope` · `POST /projects/{id}/generate` → job · `GET /jobs/{id}` · `WS /jobs/{id}/stream` · `GET /projects/{id}/plans` · `GET /plans/{id}` · `GET /plans/{id}/versions` · `POST /plans/{id}/edit` · `GET /plans/{id}/cost?finish=` · `POST /plans/{id}/budget-option` · `GET /plans/{id}/export?format=svg|pdf|dxf|glb|json` · `POST|DELETE /plans/{id}/share` · `GET /share/{token}` · `GET|PUT /rates`. Interactive docs at `/docs`.

## Limitations

- Drafts only: no structural design. Not an approval drawing.
- The Bengaluru rule pack is illustrative and hand-encoded; verify every value against the current bylaws.
- Cost rates are ballpark defaults; edit them on the Rates page with local quotes.
- Rectangular plots and rectangular rooms on a 300 mm grid; independent houses up to G+2.
- The layout model is small and trained on solver-generated data. It speeds up and guides the solver, but every plan's validity comes from the solver and the validator, not the model.

## Future work

- Multi-unit apartments: each unit as a sub-problem around a shared stair/lift core
- Irregular and sloping plots
- More city rule packs (Mysuru, Chennai, Hyderabad)
- Structural pre-check: column grid and span limits
- Furniture and electrical layout
- Research paper: hybrid generative + constraint-solving layout for Indian residential plots

## License

MIT. See [LICENSE](LICENSE).
