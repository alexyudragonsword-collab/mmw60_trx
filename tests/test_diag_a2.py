"""ROADMAP A2: what the DPD step's predistorter does where the final check reads
it (``tools/diag_a2_dpd_on_scoring.py``, cairn/topology-b.md section 3).  The
numbers in the comments are the tool's 24-burst readings (2026-12-24, wifitrx
0.7.54); these tests read 6 bursts.  wifi_trx_cal measured the same chains
first (mmw60_trx#103, B58 there); Part B of the tool reproduces its table."""
import numpy as np
import pytest

import diag_a2_dpd_on_scoring as diag           # tools/ is on sys.path (conftest)

N_BURSTS, LONG = 6, 82


@pytest.fixture(scope="module")
def seed0():
    """The two seed-0 calibrations of example 03's 640 MHz column: 8- and 32-symbol captures."""
    return {n: diag._bursts((32, n, (LONG,), N_BURSTS)) for n in (8, 32)}


def _mean(o: dict, state: str, view: str) -> float:
    return float(np.mean(o[f"{state}_{LONG}_{view}"]))


def test_the_two_captures_leave_the_same_chain_and_different_predistorters(seed0):
    """The DPD step trains on the same 82 symbols both times; a 0.06 dB
    difference in the drive trim is enough for it to keep another pass."""
    assert (seed0[8]["kept"], seed0[32]["kept"]) == (2, 1)
    assert 0.01 < abs(seed0[8]["vga_db"] - seed0[32]["vga_db"]) < 0.15              # -0.689 against -0.750 dB
    for view in diag.VIEWS:                                                            # predistorter out: one chain
        assert abs(_mean(seed0[8], "bypass", view) - _mean(seed0[32], "bypass", view)) < 0.25, view


def test_the_step_judges_in_a_view_that_does_not_see_the_ltf(seed0):
    """Both predistorters improve the isolation view of the data, which is
    what the step keeps a pass by.  The modem form equalises the data with
    the channel taken from the LTF pair: the second pass leaves that estimate
    3.5 dB further from the channel the data went through and reads worse
    than no predistorter; the first pass does not, and reads better."""
    gain = {n: {v: _mean(o, "on", v) - _mean(o, "bypass", v) for v in diag.VIEWS} for n, o in seed0.items()}
    assert gain[8]["iso"] < -0.3 and gain[32]["iso"] < -0.3                           # -0.74 and -0.67 dB
    assert gain[8]["ltf"] > 2.0 and gain[32]["ltf"] < 0.5                             # +3.45 and -0.61 dB
    assert gain[8]["modem"] > 0.5                                                      # +0.91 dB: worse than none
    assert gain[32]["modem"] < -0.3                                                    # -0.59 dB


def test_the_modem_form_is_the_isolation_view_plus_the_ltf_mismatch(seed0):
    """Added as powers the two predict the modem form's reading, predistorter
    in or out (measured: within 0.2 dB on 24 bursts)."""
    for n, o in seed0.items():
        for state in ("on", "bypass"):
            both = diag.power_sum_db(o[f"{state}_{LONG}_iso"], o[f"{state}_{LONG}_ltf"])
            assert abs(float(np.mean(both)) - _mean(o, state, "modem")) < 0.35, (n, state)


def test_the_time_domain_error_grows_on_the_data_as_on_the_preamble(seed0):
    """Unequalised, the predistorter makes the preamble worse (wifi_trx_cal's
    reading, B58 there) -- and the data part by as much: it is not the
    preamble being singled out, the equalisers take most of it away."""
    for n, o in seed0.items():
        pre = _mean(o, "on", "pre") - _mean(o, "bypass", "pre")                       # +4.65 and +2.09 dB
        tdd = _mean(o, "on", "tdd") - _mean(o, "bypass", "tdd")                       # +4.16 and +3.13 dB
        assert pre > 1.5 and tdd > 1.5 and abs(pre - tdd) < 2.0, (n, pre, tdd)
        # two different stretches of the capture: predistorter out, the data part reads -19.3 and the preamble -18.7
        assert _mean(o, "bypass", "tdd") < _mean(o, "bypass", "pre") - 0.3, n


def test_one_burst_with_a_predistorter_in_is_a_draw(seed0):
    """With the predistorter in, the isolation reading scatters several times
    wider from burst to burst than without it, on 82 symbols."""
    for n, o in seed0.items():
        on, out = np.std(o[f"on_{LONG}_iso"]), np.std(o[f"bypass_{LONG}_iso"])
        assert on > 2.0 * out and out < 0.4, (n, on, out)                              # 0.88 / 1.54 against 0.23


def test_the_seed_0_reading_of_example_03_and_what_it_is_compared_with():
    """Example 03's row: 8-symbol captures, TX alone -21.49 dB with the DPD
    step and -21.86 dB without.  The re-read on the run's own scoring waveform
    is the final check's number, and the same chain with its predistorter out
    reads what the separate calibration without the DPD step reads."""
    r = diag._point((32, 8, 0, LONG))
    assert r["kept"] == 2 and r["has_dpd"] and r["trained"] == 82
    assert abs(r["on_final"] - r["on_own_modem"]) < 5e-3 and abs(r["off_final"] - r["off_own_modem"]) < 5e-3
    assert r["on_own_modem"] == pytest.approx(-21.49, abs=0.02)
    assert r["off_own_modem"] == pytest.approx(-21.86, abs=0.02)
    assert abs(r["bypass_own_modem"] - r["off_own_modem"]) < 0.05                      # 0.00 dB: the same drive trim
    assert r["step_after"] < r["step_before"] - 0.3                                   # the step's own -22.25 -> -22.80
