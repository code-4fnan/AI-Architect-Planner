# Evaluation report

60 generated test briefs (fixed seed), 3 plans per brief, local LLM off (rule-based parser only). Run time 19.5 min.

| Metric | Result | Target (doc) |
| --- | --- | --- |
| Plan success (at least one valid plan) | 93% | — |
| Compliance rate (plans passing every hard check) | 100.0% | above 95% |
| Requirement coverage | 100.0% | above 98% |
| Parsing accuracy (field by field) | 99.7% | above 90% |
| Space efficiency (carpet / built-up) | 0.86 | above 0.75 |
| Vastu score (when Vastu wanted) | 76 | above 75 |
| Generation time, median / p90 | 15 s / 24 s | under 30 s |
| Edit success | 95% | above 85% |
| Rooms moved by an edit (median) | 0.0 | as few as possible |
| Estimated cost per sq ft (median) | Rs 1,953 | — |

## Briefs with no valid plan

- 20x30 ft, 2BHK, 3 floor(s): No valid layout found (INFEASIBLE). Try fewer rooms, smaller sizes, more floors or a bigger plot.
- 20x30 ft, 2BHK, 2 floor(s): Floor 1: rooms need at least 43.8 m2 but only 36.5 m2 can be built per floor
- 20x30 ft, 2BHK, 2 floor(s): Floor 1: rooms need at least 36.8 m2 but only 36.5 m2 can be built per floor
- 25x40 ft, 3BHK, 1 floor(s): No valid layout found (INFEASIBLE). Try fewer rooms, smaller sizes, more floors or a bigger plot.

## Parsing errors by field

- bhk: 2

## Failed edits

- "make the living room 15% larger": No valid layout found (INFEASIBLE). Try fewer rooms, smaller sizes, more floors or a bigger plot.
- "add a study": No valid layout found (INFEASIBLE). Try fewer rooms, smaller sizes, more floors or a bigger plot.
- "add a study": study present
