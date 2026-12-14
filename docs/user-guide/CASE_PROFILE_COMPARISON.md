# Case-mining comparison for PIX 0.5.2

## Reproduce

Use three separate Python 3.12 environments with PIX, PM4Py 2.7.23.16
and OCPA 1.3.4 respectively. OCPA resolved PM4Py 2.2.32 in its environment.
No reference package is a PIX dependency. Run each command in its own
environment from the checkout with PYTHONHASHSEED=0.

```sh
python tools/compare_case_profiles.py pix > pix.json
python tools/compare_case_profiles.py pm4py > pm.json
python tools/compare_case_profiles.py ocpa > ocpa.json
python tools/check_case_profiles.py pix.json pm.json ocpa.json
```

The probe uses seven hand-defined logs and twenty seeded random logs
(seed 42, A–D, length 1–8). The 27 logs contain 217 cases, single-character
labels, unique within-case seconds, no empty input traces. Indexing starts at zero.
These are semantic regression checks on small inputs. No performance or
general algorithm equivalence follows.

| Compared observable | Logs equal |
|---|---:|
| Directly follows occurrences, start and end frequencies | 27/27 each |
| Exact variant frequencies | 27/27 |
| Sorted observed case durations | 27/27 |
| Classic Alpha internal place input/output labels | 27/27 |
| Heuristics dependency measures rounded to ten decimals | 27/27 |
| Per-trace unit visible alignment cost against sequence ABC | 27/27 |
| Inductive Miner tree structure after XOR and parallel child sorting | 24/27 |
| Inductive Miner accepted words up to length four | 25/27 |
| OCPA single-object projection variant frequencies | 27/27 |

Alignment compares PIX tree DP against PM4Py Petri-net alignments of the
same fixed sequence. Dependency measures do not cover all thresholds or AND
bindings. OCPA is used only for its exploded-table case projection. No
OCPA discovery parity is implied.

For logs 13, 19 and 25 the tree structures differ. In 13, PIX accepts A
and PM4Py excludes it. In 19, PIX accepts DC and PM4Py excludes it, while
PM4Py accepts the empty word and PIX excludes it. In 25 the bounded word
sets match. Tree membership was checked by a separate recursive enumerator
covering silent leaves, choice, sequence, shuffle and binary repetition.
These examples distinguish generalization choices. Neither engine is the
ground truth. Use held-out traces with domain-specific acceptance labels
before changing a miner. No cut or fallback policy was modified.
