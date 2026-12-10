"""ROADMAP A3: why the calibrated time-domain reading parts from the looked-up
analytic floor with opposite signs on the two bases (``tools/diag_a3_readings_sign.py``,
cairn/comparison-table.md section 2c).  The numbers in the comments are the
readings of these tests' own 4 packets (2026-12-10); the tool's 12-packet table is in the note."""
import numpy as np
import pytest

import diag_a3_readings_sign as diag            # tools/ is on sys.path (conftest)
from mmw60.config import zero_if_60ghz
from mmw60.frontend import Frontend60
from mmw60.frontend.grid import analytic_floors, pa_isolated_evm_db

BASES = (("11ac", 20e6), ("11be", 80e6))


def _db(x: float) -> float:
    return float(10 * np.log10(x))


@pytest.fixture(scope="module")
def pn_only():
    out = {}
    for standard, bw in BASES:
        cfg = diag.isolate(zero_if_60ghz(k=8, standard=standard, bandwidth_hz=bw), pa=False, pn=True)
        fe = Frontend60.from_config(cfg)
        out[standard] = (analytic_floors(cfg, fe)["floor_db"], diag.split(cfg, fe, None, 4))
    return out


def test_the_ici_term_is_right_on_both_tone_spacings(pn_only):
    """With a genie common phase and a genie channel estimate the phase noise
    alone reads the analytic ICI term on both bases: the formula is not what
    separates them (the candidate cairn/comparison-table.md carried until
    2026-12-10)."""
    for standard, (analytic, r) in pn_only.items():
        assert abs(_db(r["genie"]) - analytic) < 0.4, standard      # measured -0.06 (11ac), +0.03 (11be)


def test_the_receivers_estimates_cost_the_56_tone_base_more(pn_only):
    """What the receiver's own channel estimate and pilot phase add back is
    what differs: three tones of 56 and four pilots against nine of 996 and
    sixteen."""
    ac, be = pn_only["11ac"][1], pn_only["11be"][1]
    assert ac["spans"] == [3] and 9 in be["spans"]
    assert (ac["n_pilots"], be["n_pilots"]) == (4, 16)
    ce = {k: _db(r["genie_cpe"] / r["genie"]) for k, r in (("ac", ac), ("be", be))}
    pilots = {k: _db(r["rx"] / r["genie_cpe"]) for k, r in (("ac", ac), ("be", be))}
    assert ce["ac"] > 0.55 and ce["be"] < 0.40               # measured +1.00 and +0.31
    assert pilots["ac"] > 0.25 and pilots["be"] < 0.20       # measured +0.38 and +0.10
    for r in (ac, be):
        # the split is of the receiver's own reading: the three readings are ordered
        assert r["genie"] < r["genie_cpe"] < r["rx"]


def test_a_third_of_the_pa_distortion_falls_off_the_band():
    """The analytic PA term counts the distortion at every frequency; on a
    band-limited envelope a third of it (-1.76 dB) lands outside the occupied
    band, where no receiver reads it."""
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    white = pa_isolated_evm_db(fe.pa_model, fe.obo_db, fe.obo_reference)
    for frac in (56 / 128, 996 / 2048):
        total, in_band = diag.pa_in_band(fe, frac)
        assert abs(total - white) < 0.4                       # measured -20.88 / -20.87 against -21.09
        assert -1.95 < in_band - total < -1.60                # measured -1.76 / -1.74
