import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from publish_social import MB, tiktok_chunks  # noqa: E402


def _check(size, chunk=10 * MB):
    r = tiktok_chunks(size, chunk)
    assert r[0][0] == 0 and r[-1][1] == size - 1
    assert all(b[0] == a[1] + 1 for a, b in zip(r, r[1:]))          # contiguous, no gaps
    return r


def test_small_file_is_one_chunk():
    assert _check(4 * MB) == [(0, 4 * MB - 1)]


def test_docs_example_50mb():
    r = _check(50_000_123, 10_000_000)           # TikTok's own worked example
    assert len(r) == 5 and r[-1][1] - r[-1][0] + 1 == 10_000_123


def test_typical_reel_110mb_last_chunk_within_limit():
    r = _check(110 * MB + 12345)
    assert len(r) == 11 and r[-1][1] - r[-1][0] + 1 <= 128 * MB
    assert all(5 * MB <= b - a + 1 <= 64 * MB for a, b in r[:-1])
