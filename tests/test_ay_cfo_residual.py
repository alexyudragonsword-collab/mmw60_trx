"""Example 16 (mmw60_trx#97): the ay single-carrier offset estimate's error against SNR.

What is guarded: the first-order formula against the link in white noise (both of its terms), the
accepted entry against the example's accepted output (digit for digit at three significant
figures) and against a smaller re-measurement, the rows being what their names say, and the
example's printer writing the same text from the finished dict as while it is built."""
import contextlib
import dataclasses as dc
import importlib.util
import io
import json

import numpy as np
import pytest

from conftest import REPO
from mmw60 import spec
from mmw60.ay import cfo_residual as cr
from mmw60.config import ay_60ghz
from mmw60.rx import cfo as cfo_est
from mmw60.sim.link import LinkSim

EXAMPLE = REPO / "examples" / "16_ay_sc_cfo_residual.py"
ACCEPTED = REPO / "examples" / "expected" / "16_ay_sc_cfo_residual.txt"
KEY = "derived.ay_sc_cfo_residual_hz"
COLUMNS = cr.ACCEPTED_COLUMNS


def _example():
    s = importlib.util.spec_from_file_location("example16", EXAMPLE)
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


def _is_plain(x) -> bool:
    if type(x) is dict:
        return all(type(k) is str and _is_plain(v) for k, v in x.items())
    if type(x) is list:
        return all(_is_plain(v) for v in x)
    return x is None or type(x) in (float, int, str, bool)


def _printed_rows() -> dict:
    """The accepted output's tables: row name → {snr_db: (rms, p95, packets)}."""
    out, name, packets = {}, None, None
    for ln in ACCEPTED.read_text(encoding="utf-8").splitlines():
        if " — " in ln and "packets per point" in ln:
            name = ln.split(" — ")[0]
            packets = int(ln.rsplit(",", 1)[1].split()[0])
            out[name] = {}
        elif name and ln.strip() and ln.split()[0].replace(".", "").isdigit() and len(ln.split()) == 9:
            f = ln.split()
            out[name][float(f[0])] = (float(f[1]), float(f[2]), packets)
        elif not ln.strip():
            name = None
    return out


def test_the_formula_is_the_estimator_in_white_noise_both_terms():
    """The lag-P estimate on the behavioural link (white noise at the asked per-chip SNR, no chain):
    at 20 dB the first-and-last-period term is the reading; at 5 dB the noise × noise term is most
    of it, and the formula without that term is far below what is read."""
    cfg = cr.cases(ay_60ghz("ay_sc"))["behavioural"][0]
    sim = LinkSim(cfg)
    p, n, fs = sim.stf_period, sim.stf_periods, sim.phy.native_fs
    for k, snr in enumerate((20.0, 5.0)):
        rms = cr.stats(cr.errors_hz(sim, snr, 600, [7, k]))["rms_hz"]
        assert rms == pytest.approx(cr.analytic_rms_hz(snr, p, n, fs), rel=0.10), snr      # measured 0.99 / 0.98
    m = (n - 2) * p
    first_only = fs / (2 * np.pi * p) * np.sqrt(p * 10 ** -0.5 / m ** 2)
    assert cr.analytic_rms_hz(5.0, p, n, fs) > 1.7 * first_only                             # 1.79
    # the bound of a tone of the field's length is below the estimate at every point (it is not efficient)
    for snr in cr.SNRS_DB:
        assert cr.crb_rms_hz(snr, p * n, fs) < 0.6 * cr.analytic_rms_hz(snr, p, n, fs)   # 0.19 … 0.53
    assert cr.crb_rms_hz(19.0, 2176, 1.76e9) == pytest.approx(0.76e3, rel=0.02)            # #97's "about 0.8 kHz"


def test_the_error_is_the_links_own_estimate_and_the_estimator_named():
    """``errors_hz`` reads the packet's ``cfo_hat_hz − cfo_true_hz``; the link's estimate is
    ``stf_coarse_cfo`` on the matched-filtered field with the periods the header prints."""
    cfg = cr.cases(ay_60ghz("ay_sc"))[cr.ACCEPTED_ROW][0]
    sim = LinkSim(cfg)
    e = cr.errors_hz(sim, 20.0, 3, 11)
    rng = np.random.default_rng(11)
    again = [sim.packet(20.0, rng) for _ in range(3)]
    assert np.array_equal(e, [p.rx.cfo_hat_hz - p.cfo_true_hz for p in again])
    assert again[0].cfo_true_hz == sim.cfo.cfo_hz == pytest.approx(40e-6 * 60.48e9)
    # the rms carries the mean; the 95 % point and the largest are of the magnitude
    s = cr.stats(np.array([-3.0, -3.0, -3.0, -5.0]))
    assert (s["rms_hz"], s["mean_hz"], s["max_abs_hz"]) == (pytest.approx(np.sqrt(13.0)), -3.5, 5.0)
    assert s["p95_abs_hz"] == pytest.approx(4.7) and s["mean_se_hz"] == pytest.approx(np.sqrt(0.75) / 2)
    h = cr.header(ay_60ghz("ay_sc"))
    assert (h["period"], h["periods"], h["products"], h["field_chips"]) == (128, 16, 1792, 2048)
    assert h["range_hz"] == pytest.approx(1.76e9 / 256) and h["estimator"] == "stf"
    # the estimator on a noiseless repeated field with a known rotation returns the rotation
    x = np.tile(np.exp(2j * np.pi * np.random.default_rng(0).random(128)), 16)
    x = x * np.exp(2j * np.pi * 1.0e6 * np.arange(x.size) / 1.76e9)
    assert cfo_est.stf_coarse_cfo(x, 128, 16, 1.76e9) == pytest.approx(1.0e6, abs=1e-3)


def test_the_rows_are_what_their_names_say():
    assert COLUMNS == {"": "ideal chain", "_phase_noise": "phase noise",
                       "_calibrated_chain": "preset chain, calibrated"}
    preset = ay_60ghz("ay_sc")
    rows = cr.cases(preset)
    ideal = rows[cr.ACCEPTED_ROW][0]
    assert ideal.channel.model == "flat" and not ideal.lo.phase_noise.enabled and ideal.ay.units == cr.UNITS
    assert ideal.frontend.pa.model == "ideal" and not ideal.frontend.iq.enabled
    assert ideal.frontend.lo_leak_dbc is None and ideal.frontend.rx_dc_dbc is None
    assert (ideal.xo_ppm_tx, ideal.xo_ppm_rx) == (preset.xo_ppm_tx, preset.xo_ppm_rx)
    # every other row is the ideal one with exactly one thing replaced (or the whole preset, flat)
    def differs(name):
        c = rows[name][0]
        return sorted(f.name for f in dc.fields(c) if getattr(c, f.name) != getattr(ideal, f.name))
    assert differs("no offset") == ["xo_ppm_rx", "xo_ppm_tx"] == differs("offset reversed")
    assert differs("phase noise") == ["lo"] and rows["phase noise"][0].lo == preset.lo
    assert differs("CR channel") == ["channel"] and rows["CR channel"][0].channel == preset.channel
    assert differs("64 blocks") == ["ay"] and rows["64 blocks"][0].ay.units == preset.ay.units
    for name in ("behavioural", "PA alone", "converters alone", "IQ mismatch alone (raw)",
                 "TX LO leakage alone (raw)", "RX DC alone (raw)"):
        assert differs(name) == ["frontend"], name
    raw, cal = rows["preset chain, raw"], rows["preset chain, calibrated"]
    assert raw[0] == cal[0] == cr.short(dc.replace(preset, channel=cr.FLAT))
    assert (raw[1], cal[1]) == ("fresh", "calibrated")
    assert [rows[n][2] for n in COLUMNS.values()] == [cr.PACKETS] * 3


def test_the_entry_is_the_accepted_output_digit_for_digit():
    """data/spec: derived.ay_sc_cfo_residual_hz against ``examples/expected/16_…txt``: every rms and
    95 % point is the printed reading at three significant figures, the packets and offset as printed."""
    e = spec.survey(KEY)
    v = e.value
    assert e.source == "derived" and "examples/expected/16_ay_sc_cfo_residual.txt" in e.cite
    printed = _printed_rows()
    assert set(COLUMNS.values()) <= set(printed) and len(printed) == len(cr.cases(ay_60ghz("ay_sc")))
    assert v["snr_db"] == list(cr.SNRS_DB)
    for suffix, row in COLUMNS.items():
        for i, snr in enumerate(v["snr_db"]):
            rms, p95, packets = printed[row][snr]
            assert v["rms" + suffix + "_hz"][i] == float(f"{rms:.3g}"), (row, snr)
            assert v["p95_abs" + suffix + "_hz"][i] == float(f"{p95:.3g}"), (row, snr)
            assert packets == v["packets"] == cr.PACKETS
    assert v["cfo_true_hz"] == pytest.approx(40e-6 * 60.48e9)
    # read the way a consumer reads it
    assert spec.ref(KEY + "#rms_hz@snr_db=20") == v["rms_hz"][4]
    assert spec.ref(KEY + "#p95_abs_phase_noise_hz@snr_db=15") == v["p95_abs_phase_noise_hz"][3]


def test_the_entrys_shape_white_noise_falls_phase_noise_floors():
    v = spec.value(KEY)
    p, n, fs = 128, 16, 1.76e9
    for i, snr in enumerate(v["snr_db"]):
        assert v["rms_hz"][i] == pytest.approx(cr.analytic_rms_hz(snr, p, n, fs), rel=0.06), snr
        assert v["p95_abs_hz"][i] / v["rms_hz"][i] == pytest.approx(1.96, rel=0.06), snr     # Gaussian errors
    assert all(a > b for a, b in zip(v["rms_hz"], v["rms_hz"][1:]))
    # with the preset's phase noise the error stops falling: 20 and 30 dB read the same floor
    pn, cal = v["rms_phase_noise_hz"], v["rms_calibrated_chain_hz"]
    assert pn[5] == pytest.approx(pn[4], rel=0.08) and pn[5] > 20 * v["rms_hz"][5]
    assert cal[4] == pytest.approx(pn[4], rel=0.15) and cal[5] == pytest.approx(pn[5], rel=0.15)


def test_a_smaller_run_reads_the_entry_again():
    """300 packets at 20 dB on the two accepted rows that need no calibration run: within the
    statistics of 300 packets (4 % of the rms, 1 σ) of the entry's 4000-packet readings."""
    v = spec.value(KEY)
    rows = cr.cases(ay_60ghz("ay_sc"))
    for suffix, name in (("", "ideal chain"), ("_phase_noise", "phase noise")):
        rms = cr.stats(cr.errors_hz(LinkSim(rows[name][0]), 20.0, 300, [3, len(suffix)]))["rms_hz"]
        assert rms == pytest.approx(v["rms" + suffix + "_hz"][4], rel=0.15), name


@pytest.mark.slow
def test_the_quick_report_is_plain_data_and_prints_the_same_from_the_dict():
    seen = []
    ex = _example()
    out = ex.Printer(True)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rep = cr.build(quick=True, progress=lambda s, v: (seen.append(s), out(s, v)))
        out.close()
    assert _is_plain(rep) and json.loads(json.dumps(rep)) == rep
    assert seen == ["header"] + ["row"] * len(cr.cases(ay_60ghz("ay_sc")))
    assert [r["row"] for r in rep["rows"]] == list(cr.cases(ay_60ghz("ay_sc")))
    again = io.StringIO()
    with contextlib.redirect_stdout(again):
        ex.print_report(json.loads(json.dumps(rep)), quick=True)
    assert again.getvalue() == buf.getvalue()
    assert all(p["packets"] == 20 for r in rep["rows"] for p in r["points"])
    # the accepted shape comes out of a report
    acc = cr.accepted(rep)
    assert sorted(acc) == sorted(k for k in spec.value(KEY)) and acc["packets"] == 20
    with pytest.raises(ValueError, match="single-carrier"):
        cr.build(ay_60ghz("ay_ofdm", 12), quick=True)
