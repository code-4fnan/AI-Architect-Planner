# Layout quality: before and after

Legal is not the same as good. Every plan already passed the bylaw and circulation checks, but many
still had defects an architect would reject. `backend/planner/validate/quality.py` now audits every
plan against common Indian residential design practice, and the generator was changed to avoid
these defects instead of just reporting them.

## What the audit checks

| Major defect (the room or plan doesn't really work) | Minor defect (works, but a designer would fix it) |
|---|---|
| Bedroom or living room more than 2:1 long | Bedroom or living room more than about 1.6:1 |
| Room narrower than practical (bedroom under 9 ft, living under 10 ft…) | Toilet opening straight into the living room |
| Key furniture doesn't fit (bed, sofa, dining table, kitchen counter) | Kitchen sharing a wall with a toilet |
| Bedroom, living room or kitchen without a window | Dining room with 5 or more doors (a corridor) |
| Attached bath not next to, or not opening from, its bedroom | Master bedroom smaller than another bedroom |
| Toilet opening into the kitchen | |
| Pooja sharing a wall with a toilet or bath (when Vastu is on) | |

## Results

`python eval/quality_eval.py --plans 3`: 12 typical briefs (20×30 to 40×60, 2–4 BHK, G to G+2, with study,
rental unit, strict Vastu), 3 plans each, 36 plans in total.

| | Before | After |
|---|---|---|
| Plans with no major defect | 13 / 36 (36%) | **36 / 36 (100%)** |
| Major defects per plan | 0.92 | **0** |
| Minor defects per plan | 2.31 | **0.72** |
| Mean design quality (0–100) | 66.1 | **95.7** |
| Long, narrow rooms | 38 | 0 |
| Toilet opening into the living room | 27 | 9 |
| Pooja sharing a wall with a toilet | 16 | 0 |
| Room where the key furniture doesn't fit | 12 | 0 |

## What changed in the generator

* **Proportions:** tighter hard limits per room type (bedroom and living 1.8:1), and a reward for rooms at 1.5:1 or better.
* **Neighbours:** the pooja never shares a wall with a toilet or bath, and a common toilet opens off the dining room
  or a lobby. Both are hard rules first and relax only if no layout exists otherwise. The kitchen keeps away from toilet
  walls (soft), and the master bedroom is preferred as the biggest.
* **Gap filling:** small gaps are no longer filled if doing so would put the pooja against a toilet (the gap stays as a duct).
* **Doors:** toilets and the pooja open off the dining room or a lobby before the living room.
* **Furniture:** the dining table tries smaller sizes and tighter clearances and searches the whole room.
* **Choosing options:** more layouts are tried than shown and the best 3 are kept, ranked first by design defects.
  Design quality is half of the overall score.
* **Edits:** a re-plan that comes out with design defects is retried with more freedom for the rooms.

## Chat edits

`python eval/chat_eval.py`: 40 typical requests, including typos ("kitchn", "staris") and plain-language complaints
("the kitchen is too small"). Understood before: **22/40 (55%)**. After: **40/40**. On 20 new phrasings written
afterwards and not used while building the parser, 18/20 were understood on the first try; both misses were then fixed.

New edit types: put a room next to another, keep rooms apart, exact sizes ("living room 15 by 12 feet"; if it
doesn't fit, the closest size that does is used and the chat says so), attached bathroom for a bedroom,
one more or one less floor, and room-to-floor moves.

## Layout model (GNN) retrained on the improved layouts

The proposal model gives the solver a starting guess (hints). Correctness always comes from the solver and the
checks above; the model only speeds things up and nudges the search. It was retrained on layouts from the improved
solver, keeping only those that pass the design audit:

    python -m ml.data.synth --n 3000 --workers 11 --clean --out ml/data/synthetic_v2.jsonl   # 2,384 clean layouts
    python -m ml.train --data ml/data/synthetic_v2.jsonl --epochs 150                         # ~3 min on CPU
    python -m ml.eval --cases 40 --time 2 --model ml/models/proposer.pt --out ml/models/eval_v2_newsolver.json

| Held-out test layouts | v1 (old data) | v2 (clean data) | naive guess |
|---|---|---|---|
| Room box IoU with the final layout | 0.099 | 0.102 | 0.059 |
| Predicted rooms overlapping each other | 0.153 | 0.028 | |

40 unseen cases, improved solver, 2 s limit, one layout per case:

| | no model | v1 | v2 |
|---|---|---|---|
| Layout found | 95% | 95% | 95% |
| Design quality of the plan | 89.2 | 89.9 | 91.1 |
| Solver objective as good or better than without hints | | 68% | 74% |

Full quality benchmark with v2 switched on: still 36/36 plans without a major defect (mean quality 95.3, the same
as without the model within noise), about 10% faster (229 s vs 253 s for the whole benchmark). The old model is
kept as `ml/models/proposer_v1.pt`.
