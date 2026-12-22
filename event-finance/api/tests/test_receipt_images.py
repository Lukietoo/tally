import itertools
import random
from datetime import date

from tally.receipt_images import (
    PHASH_MATCH_BITS,
    ReceiptSpec,
    hamming,
    phash,
    phash_bytes,
    render,
    resubmitted_copy,
    to_jpeg,
)


def specs(n, seed=0):
    rng = random.Random(seed)
    return [
        ReceiptSpec(
            rng.choice(["Uber", "Lyft", "United", "Graduate Berkeley"]),
            date(2026, 10, rng.randint(10, 26)),
            rng.randint(500, 90000),
            "USD",
            rng.choice(["ground", "flight", "lodging", "food"]),
        )
        for _ in range(n)
    ]


def test_render_is_deterministic():
    s = specs(1)[0]
    assert phash(render(s, 3)) == phash(render(s, 3))


def test_copies_match_and_distinct_receipts_dont():
    imgs = [render(s, i) for i, s in enumerate(specs(60, seed=11))]
    hashes = [phash(im) for im in imgs]
    for i, im in enumerate(imgs[:30]):
        assert hamming(hashes[i], phash(resubmitted_copy(im, 500 + i))) <= PHASH_MATCH_BITS
    assert min(hamming(a, b) for a, b in itertools.combinations(hashes, 2)) > PHASH_MATCH_BITS


def test_copy_bytes_differ_but_hash_survives_jpeg_roundtrip():
    im = render(specs(1, seed=5)[0], 1)
    original, copy = to_jpeg(im), to_jpeg(resubmitted_copy(im, 2))
    assert original != copy
    assert hamming(phash_bytes(original), phash_bytes(copy)) <= PHASH_MATCH_BITS


def test_hamming():
    assert hamming("00", "ff") == 8
    assert hamming("a5", "a5") == 0
