"""The FFT cross-correlation must match the direct definition exactly."""

import numpy as np
import pytest

from core.detect_offset import (
    _correlation_metrics,
    _cross_correlate_full,
    _load_pcm_mono,
    _next_fast_len,
)


def _is_235_smooth(n: int) -> bool:
    for p in (2, 3, 5):
        while n % p == 0:
            n //= p
    return n == 1


@pytest.mark.parametrize("n", [1, 2, 7, 97, 1000, 1025, 4_800_001])
def test_next_fast_len_is_smallest_smooth_size(n):
    size = _next_fast_len(n)
    assert size >= n and _is_235_smooth(size)
    assert not any(_is_235_smooth(m) for m in range(n, size))


@pytest.mark.parametrize("n_a,n_b", [(1, 1), (5, 3), (3, 5), (64, 64), (1000, 777)])
def test_cross_correlation_matches_numpy_correlate(n_a, n_b):
    rng = np.random.default_rng(n_a * 1000 + n_b)
    a = rng.normal(size=n_a)
    b = rng.normal(size=n_b)

    corr, lags = _cross_correlate_full(a, b)

    np.testing.assert_allclose(corr, np.correlate(a, b, "full"), atol=1e-9)
    np.testing.assert_array_equal(lags, np.arange(-(n_b - 1), n_a))


def test_source_that_starts_later_gives_negative_lag():
    # The source has 300 extra samples before the same content, so its
    # tracks must be moved earlier to line up with the target.
    rng = np.random.default_rng(7)
    target = rng.normal(size=8000)
    source = np.concatenate((rng.normal(size=300), target))[:8000]

    result = _correlation_metrics(target, source, peak_exclusion_samples=50)

    assert result.lag_samples == -300


def test_empty_input_reports_no_match():
    result = _correlation_metrics(np.array([]), np.array([1.0, 2.0]))
    assert result.peak_ncc == 0.0


def test_load_pcm_mono_reads_little_endian_int16(tmp_path):
    path = tmp_path / "x.pcm"
    np.array([0, 1, -1, 32767, -32768], dtype="<i2").tofile(path)

    data = _load_pcm_mono(str(path))

    assert data.dtype == np.float64
    np.testing.assert_array_equal(data, [0, 1, -1, 32767, -32768])
