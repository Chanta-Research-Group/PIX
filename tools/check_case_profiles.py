"""Compare three isolated JSON runs including all tree words of length <= 4."""

import json
import sys
from functools import lru_cache
from pathlib import Path

LIMIT = 4


@lru_cache(None)
def shuffle(a, b):
    if not a or not b:
        return {a + b}
    return {a[0] + x for x in shuffle(a[1:], b)} | {b[0] + x for x in shuffle(a, b[1:])}


def product(left, right, parallel=False):
    return {
        word
        for a in left
        for b in right
        if len(a) + len(b) <= LIMIT
        for word in (shuffle(a, b) if parallel else {a + b})
    }


def language(tree):
    if tree is None:
        return {""}
    if isinstance(tree, str):
        return {tree}
    op, children = tree
    terms = list(map(language, children))
    if op == "xor":
        return set.union(*terms)
    if op == "loop":
        body, redo = terms
        words = body
        while True:
            more = words | product(product(words, redo), body)
            if more == words:
                return words
            words = more
    assert op in ("parallel", "sequence")
    words = {""}
    for term in terms:
        words = product(words, term, op == "parallel")
    return words


if __name__ == "__main__":
    pix, pm, ocpa = (json.loads(Path(p).read_text()) for p in sys.argv[1:])
    assert len(pix) == len(pm) == len(ocpa) == 27
    for metric in (
        "start",
        "end",
        "dfg",
        "variants",
        "tree",
        "alpha",
        "alignment",
        "durations",
        "dependencies",
    ):
        print(
            metric,
            "differences",
            [i for i, (x, y) in enumerate(zip(pix, pm)) if x[metric] != y[metric]],
        )
    print(
        "OCPA projection differences",
        [
            i
            for i, (x, y) in enumerate(zip(pix, ocpa))
            if x["variants"] != y["variants"]
        ],
    )
    for i, (x, y) in enumerate(zip(pix, pm)):
        a, b = language(x["tree"]), language(y["tree"])
        if a != b:
            print(
                i,
                "shortest PIX-only and PM-only witnesses",
                *[
                    repr(min(z, key=lambda w: (len(w), w), default=None))
                    for z in (a - b, b - a)
                ],
            )
