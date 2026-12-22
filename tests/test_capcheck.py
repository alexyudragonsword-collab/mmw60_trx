"""The decoder cap on the calibrated chains, checked by PER (``mmw60.capcheck``, example 17; ROADMAP A3)."""
import copy
import dataclasses as dc
import json
import math
from pathlib import Path

import numpy as np
import pytest

from mmw60 import capcheck, compare, guiutil, spec
from mmw60.config import ChannelConfig, Mmw60Config, zero_if_60ghz
from mmw60.frontend import Frontend60
from mmw60.frontend.grid import decoder_cap
from mmw60.sim import curves
from mmw60.sim.link import LinkSim, per_sweep

BW = 80e6
REPO = Path(__file__).resolve().parents[1]


# ---- the rule and its inverse -------------------------------------------------------------------
def test_the_prediction_is_decoder_caps_own_required_snr():
    # one rule, not two: what the check predicts is what the table's cap says it needs
    for floor in (-25.0, -20.34, -19.86, -18.0):
        d = decoder_cap(floor, "11be", BW)
        assert capcheck.required_snr_db(d["threshold_db"], floor) == pytest.approx(d["required_snr_db"], abs=1e-12)


def test_the_equivalent_floor_is_the_rule_read_backwards():
    t = spec.per_threshold_db("11be", BW, 6)
    for floor in (-30.0, -20.34, -17.5):
        need = capcheck.required_snr_db(t, floor)
        assert capcheck.equivalent_floor_db(t, need) == pytest.approx(floor, abs=1e-9)
    # a crossing later than predicted is a worse floor, an earlier one a better floor
    need = capcheck.required_snr_db(t, -20.34)
    assert capcheck.equivalent_floor_db(t, need + 0.5) > -20.34 + 0.05
    assert capcheck.equivalent_floor_db(t, need - 0.5) < -20.34 - 0.05


def test_no_floor_explains_a_crossing_at_or_under_the_ideal_threshold():
    t = spec.per_threshold_db("11be", BW, 6)
    assert capcheck.equivalent_floor_db(t, t) is None
    assert capcheck.equivalent_floor_db(t, t - 0.3) is None
    assert capcheck.equivalent_floor_db(t, None) is None
    # and a floor over the threshold has no SNR that reaches it
    assert capcheck.required_snr_db(t, -t) is None and capcheck.required_snr_db(t, -t + 1.0) is None


# ---- the rows are the table's -------------------------------------------------------------------
def test_the_front_end_is_built_from_the_tables_reference_config():
    assert capcheck.reference_config() == guiutil.reference_config()
    # example 17 names the preset itself (iron rule 1): the same call, to the letter
    assert capcheck.reference_config() == zero_if_60ghz(k=8)
    src = (REPO / "examples" / "17_decoder_cap_on_calibrated_chains.py").read_text()
    assert "    fe_cfg = zero_if_60ghz(k=8) " in src and "capcheck.lo_off(fe_cfg) if a.lo_off else fe_cfg" in src


def test_the_rows_are_the_tables_11be_rows():
    full = {s.label: s for s in compare.default_matrix() if s.status == "built"}
    sch = capcheck.schemes()
    assert len(sch) == 9
    for s in sch:
        assert full[s.label].cfg == s.cfg and s.cfg.phy.standard == "11be"
    assert sorted({s.topology for s in sch}) == ["if_extender", "upclock_zero_if"]


def _row(k: int = 4):
    return next(s for s in capcheck.schemes() if s.topology == "upclock_zero_if" and s.cfg.upclock_k == k)


@pytest.fixture(scope="module")
def fe():
    return Frontend60.from_config(capcheck.reference_config())


def test_the_calibrated_link_reads_the_floor_the_table_reads(fe):
    # the chain the PER runs on is the chain the floor was read on: same packets, bit for bit
    s = _row(4)
    row = compare.evaluate_scheme(s, fe)
    sim = compare.calibrated_link(s.cfg, fe)
    assert sim.cfg.channel.model == "flat"
    rng = np.random.default_rng(sim.cfg.seed)
    e = [sim.packet(None, rng).rx.evm_db for _ in range(compare.cal_td_packets())]
    assert e == row.td_cal_packets_db
    assert row.td_cal_source == "run_cal_at" and row.td_cal_evm_db == compare._mean_evm_db(e)
    # and it is not the raw chain's reading
    assert abs(row.td_cal_evm_db - row.td_evm_db) > 0.5
    # a freshly evaluated row carries the stored PER check of that chain beside its cap (2026-12-22):
    # the column's own reading stays MCS6
    assert (row.dec_mcs_cal_td, row.dec_mcs_cal_td_flat) == (6, 6)
    assert (row.dec_mcs_cal_td_per, row.dec_cal_td_per_verdict) == (6, "on the line")
    assert (row.dec_cal_td_per_margin_db, row.dec_cal_td_per_margin_ci_db) == (0.1, (-0.02, 0.28))


def test_topology_a_needs_no_hand_off_and_a_behavioural_row_has_no_calibrated_chain(fe):
    a = next(s for s in capcheck.schemes() if s.topology == "if_extender")
    sim = compare.calibrated_link(a.cfg, fe)
    assert sim.cfg.channel.model == "flat" and sim.frontend is fe
    z = _row(4).cfg
    behavioural = dc.replace(z, frontend=dc.replace(z.frontend, model="behavioural"))
    assert compare.calibrated_link(behavioural, fe) is None


def test_the_raw_link_is_the_chain_as_built_and_either_link_can_keep_the_rows_channel(fe):
    s = _row(4)
    raw = compare.raw_link(s.cfg, fe)
    assert raw.cfg == dc.replace(s.cfg, channel=ChannelConfig(model="flat")) and raw.frontend is fe
    # the uncalibrated column's reading, to the bit: the link the table's time-domain check builds
    built = LinkSim(raw.cfg, frontend=fe)
    a, b = (np.random.default_rng(raw.cfg.seed) for _ in range(2))
    assert [raw.packet(None, a).rx.evm_db for _ in range(2)] == [built.packet(None, b).rx.evm_db for _ in range(2)]
    # the row's own channel instead of the flat one: the preset's, on the same chains
    assert s.cfg.channel.model == "tdl_exp"
    for link in (compare.raw_link, compare.calibrated_link):
        assert link(s.cfg, fe, flat=False).cfg == s.cfg
    kept, flat = compare.calibrated_link(s.cfg, fe, flat=False), compare.calibrated_link(s.cfg, fe)
    # the calibration never saw the channel: the same corrections on both
    assert json.dumps(kept.tx.correction_state(), sort_keys=True, default=str) \
        == json.dumps(flat.tx.correction_state(), sort_keys=True, default=str)
    assert kept.tx.correction_state() != compare.raw_link(s.cfg, fe).tx.correction_state()
    assert capcheck.LINKS == {"calibrated": compare.calibrated_link, "raw": compare.raw_link}


def test_the_ay_rows_run_on_the_tables_one_ay_calibration(fe):
    sch = capcheck.ay_schemes()
    assert [s.waveform for s in sch] == ["ay_ofdm", "ay_sc"] and compare.ay_calibration_config() == sch[0].cfg
    from mmw60.ay import coding
    for s in sch:
        cfg = capcheck.ay_config(s.cfg, 12)
        # the packet the ay thresholds were measured with: a 4096-byte PSDU in whole codewords
        assert cfg.ay.mcs == 12 and cfg.ay.units == coding.threshold_config(12, waveform=s.waveform).ay.units
        assert dc.replace(cfg, ay=s.cfg.ay) == s.cfg


def test_a_sweep_can_ask_for_the_raw_chain_the_rows_channel_and_the_ay_packet(monkeypatch):
    seen = []
    monkeypatch.setattr(curves, "_run", lambda d: seen.append(d) or {"name": d["name"], "snr_at_target": None})
    cfg, ref = _coded(), capcheck.reference_config()
    curves.run_curves([curves.CurveSpec("cal", cfg, [20.0], 1, 1, calibrated_on=ref),
                       curves.CurveSpec("other", cfg, [20.0], 1, 1, calibrated_on=ref, chain="raw",
                                        keep_channel=True, packet="ay_coded")], log=lambda s: None)
    # the three keys exist only where they are asked for: the stored check's cache keys stay what they were
    assert not {"chain", "keep_channel", "packet"} & set(seen[0])
    assert (seen[1]["chain"], seen[1]["keep_channel"], seen[1]["packet"]) == ("raw", True, "ay_coded")


def test_an_unknown_packet_or_chain_is_refused_not_ignored():
    cfg, ref = _coded(), capcheck.reference_config()
    base = {"name": "x", "cfg": cfg.to_dict(), "snr_db": [19.0], "max_packets": 1, "min_errors": 1,
            "stop_below": 1e-3, "tags": {}, "target": 1e-2, "calibrated_on": ref.to_dict()}
    with pytest.raises(KeyError):
        curves._run(dict(base, chain="half-calibrated"))
    with pytest.raises(ValueError, match="unknown packet"):
        curves._run(dict(base, packet="uncoded"))


# ---- the sweep on a ready link ------------------------------------------------------------------
def _coded(k=4, mcs=6):
    c = dc.replace(zero_if_60ghz(k=k, standard="11be", bandwidth_hz=BW), channel=ChannelConfig(model="flat"))
    return dc.replace(c, phy=dc.replace(c.phy, mcs=mcs))


def test_per_sweep_on_a_given_link_is_the_sweep_it_builds_itself():
    cfg = _coded()
    a = per_sweep(cfg, [18.0, 24.0], 6, 2)
    b = per_sweep(cfg, [18.0, 24.0], 6, 2, sim=LinkSim(cfg))
    assert a == b


def test_a_curve_on_the_calibrated_chain_is_not_the_raw_curve_and_is_the_calibrated_links(fe):
    s = _row(4)
    cfg = dc.replace(s.cfg, phy=dc.replace(s.cfg.phy, mcs=6))
    ref = capcheck.reference_config()
    base = {"name": "x", "cfg": cfg.to_dict(), "snr_db": [19.0], "max_packets": 8, "min_errors": 3,
            "stop_below": 1e-3, "tags": {}, "target": 1e-2}
    raw = curves._run(dict(base))
    cal = curves._run(dict(base, calibrated_on=ref.to_dict()))
    sim = compare.calibrated_link(cfg, fe)
    assert cal["sweep"] == per_sweep(sim.cfg, [19.0], 8, 3, sim=sim)
    assert cal["sweep"] != raw["sweep"]
    # the raw chain's floor (-18.5 dB) cannot carry MCS6 at 19 dB at all; the calibrated one starts to
    assert raw["sweep"]["per"][0] == 1.0 and cal["sweep"]["per"][0] < 1.0


def test_run_curves_hands_the_calibration_request_to_the_worker(monkeypatch):
    seen = []
    monkeypatch.setattr(curves, "_run", lambda d: seen.append(d) or {"name": d["name"], "snr_at_target": None})
    cfg, ref = _coded(), capcheck.reference_config()
    curves.run_curves([curves.CurveSpec("plain", cfg, [20.0], 1, 1),
                       curves.CurveSpec("cal", cfg, [20.0], 1, 1, calibrated_on=ref)], log=lambda s: None)
    assert "calibrated_on" not in seen[0]                       # other curves' cache keys stay what they were
    assert Mmw60Config.from_dict(seen[1]["calibrated_on"]) == ref


def test_every_sweep_of_the_check_asks_for_the_calibrated_chain(fe):
    rows = [{"label": _row(4).label, "checks": [{"mcs": 6, "predicted_snr_db": 19.04, "threshold_db": 16.63},
                                                {"mcs": 7, "predicted_snr_db": None, "threshold_db": 18.42}]}]
    ref = capcheck.reference_config()
    specs = capcheck.curve_specs(rows, capcheck.schemes(), ref)
    assert [s.cfg.phy.mcs for s in specs] == [6, 7]
    assert all(s.calibrated_on == ref for s in specs)
    assert specs[0].snr_db == [round(19.04 + d, 2) for d in capcheck.GRID_DB]
    assert specs[1].snr_db[0] == round(18.42 + 6.0 + capcheck.GRID_DB[0], 2)     # no prediction: T + 6 dB
    assert all(s.refine_errors == capcheck.REFINE_ERRORS and s.max_packets == capcheck.PACKETS for s in specs)


def test_the_sweeps_are_measured_the_way_the_thresholds_were():
    # both sides of "predicted / measured" go through the same log-linear interpolation on the
    # same step, the same stopping rule and the same refinement of the two bracketing points
    import importlib.util
    path = REPO / "tools" / "measure_thresholds.py"
    sp = importlib.util.spec_from_file_location("measure_thresholds", path)
    tool = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(tool)
    assert (capcheck.REFINE_ERRORS, capcheck.REFINE_MAX_PACKETS) == (tool.REFINE_ERRORS, tool.REFINE_MAX_PACKETS)
    src = path.read_text()
    assert 'ap.add_argument("--step", type=float, default=0.5)' in src
    assert 'ap.add_argument("--max-packets", type=int, default=200)' in src
    assert 'ap.add_argument("--min-errors", type=int, default=15)' in src
    steps = {round(b - a, 9) for a, b in zip(capcheck.GRID_DB, capcheck.GRID_DB[1:])}
    assert steps == {0.5} and (capcheck.PACKETS, capcheck.ERRORS) == (200, 15)
    assert capcheck.GRID_DB[0] <= -1.5 and capcheck.GRID_DB[-1] >= 4.0 and capcheck.TARGET == 1e-2


# ---- the error symbol by symbol -----------------------------------------------------------------
def test_symbol_spread_reads_the_links_own_packets(fe):
    s = _row(4)
    cfg = dc.replace(s.cfg, phy=dc.replace(s.cfg.phy, mcs=6))
    sp = capcheck.symbol_spread(compare.calibrated_link(cfg, fe), 6)
    sim = compare.calibrated_link(cfg, fe)
    rng = np.random.default_rng(sim.cfg.seed)
    e = np.array([sim.packet(None, rng).rx.evm_db for _ in range(6)])
    assert sp["evm_db"] == pytest.approx(float(10 * np.log10(np.mean(10 ** (e / 10)))), abs=1e-9)
    assert (sp["packets"], sp["symbols_per_packet"], sp["data_tones"]) == (6, 8, 980)
    assert sp["white_std_db"] == pytest.approx(10 / math.log(10) / math.sqrt(980))
    # the chain's error is not white from symbol to symbol: measured 0.52 dB against 0.14 dB
    assert sp["symbol_std_db"] > 2.5 * sp["white_std_db"]
    assert sp["symbol_min_db"] < sp["evm_db"] < sp["worst_symbol_db"] < sp["symbol_max_db"]
    assert 0.4 < sp["worst_symbol_db"] - sp["evm_db"] < 1.2                  # measured 0.75 (40 packets)
    # the tail figure is a packet's worst symbol, taken over the packets: between their mean and the worst of all
    assert sp["worst_symbol_db"] < sp["worst_symbol_p99_db"] <= sp["symbol_max_db"]
    # each symbol's error in two parts: what one rotation of the symbol takes out, and the rest.  They add up.
    lin = lambda v: 10 ** (v / 10)                                            # noqa: E731
    assert lin(sp["common_db"]) + lin(sp["rest_db"]) == pytest.approx(lin(sp["evm_db"]), rel=1e-9)
    assert sp["rest_db"] < sp["evm_db"] and 0.0 < sp["worst_common_share"] < 1.0
    # on this chain the pilots leave little behind: the common part is 15.8 dB under the error, 4 % of
    # the packets' worst symbols (measured -36.05 against -20.23 dB, share 0.044; six packets)
    assert -19.0 < sp["common_db"] - sp["evm_db"] < -12.5 and sp["worst_common_share"] < 0.12
    assert sp["rest_worst_p99_db"] > sp["rest_db"] + 0.4                      # measured 1.18 dB


def test_lo_off_changes_the_phase_noise_and_nothing_else():
    ref = capcheck.reference_config()
    off = capcheck.lo_off(ref)
    assert ref.lo.phase_noise.enabled and not off.lo.phase_noise.enabled
    assert dc.replace(off, lo=ref.lo) == ref and dc.replace(off.lo, phase_noise=ref.lo.phase_noise) == ref.lo
    # and it reaches the chains the packets run on
    s = _row(4)
    assert compare.calibrated_link(s.cfg, Frontend60.from_config(ref)).tx.params.lo.enabled
    assert not compare.calibrated_link(s.cfg, Frontend60.from_config(off)).tx.params.lo.enabled


def test_spreads_fills_each_row_on_both_front_ends(fe):
    s = _row(4)
    ref = capcheck.reference_config()
    rows = [{"label": s.label, "cap": 6}]
    capcheck.spreads(rows, [s], ref, 3)
    cfg6 = dc.replace(s.cfg, phy=dc.replace(s.cfg.phy, mcs=6))
    assert rows[0]["spread"] == capcheck.symbol_spread(compare.calibrated_link(cfg6, fe), 3)
    off = Frontend60.from_config(capcheck.lo_off(ref))
    assert rows[0]["spread_lo_off"] == capcheck.symbol_spread(compare.calibrated_link(cfg6, off), 3)
    assert rows[0]["spread_lo_off"]["evm_db"] < rows[0]["spread"]["evm_db"] - 1.0      # measured -22.2 against -20.3
    # worker processes read what the serial path reads
    again = [{"label": s.label, "cap": 6}]
    capcheck.spreads(again, [s], ref, 3, jobs=2)
    assert again == rows
    # a front end with no phase noise has nothing to switch off
    bare = [{"label": s.label, "cap": 6}]
    capcheck.spreads(bare, [s], capcheck.lo_off(ref), 3)
    assert bare[0]["spread_lo_off"] is None and bare[0]["spread"] == rows[0]["spread_lo_off"]


@pytest.mark.slow
def test_the_symbol_scatter_grows_with_k_only_through_the_phase_noise():
    # example 17 §5 / §6, here at 16 packets: with the LO phase noise the scatter of one symbol's EVM is 0.55 dB
    # at K = 4 and 0.67 dB at K = 32; without it 0.43 and 0.41 dB (the four calibrations are most of the time)
    ref = capcheck.reference_config()
    rows = [{"label": _row(k).label, "cap": 6} for k in (4, 32)]
    capcheck.spreads(rows, [_row(4), _row(32)], ref, 16)
    on = [r["spread"]["symbol_std_db"] for r in rows]
    off = [r["spread_lo_off"]["symbol_std_db"] for r in rows]
    assert on[1] - on[0] > 0.08 and abs(off[1] - off[0]) < 0.05
    assert on[1] - off[1] > 0.15


def test_symbol_spread_of_white_noise_is_the_white_figure():
    # the ideal chain in noise: one symbol's EVM scatters as the mean of its tones does
    c = _coded()
    ideal = dc.replace(c.ideal(), channel=ChannelConfig(model="flat"))
    sim = LinkSim(ideal)

    class Noisy:                                   # the same link, read at 20 dB instead of noise-free
        cfg, phy, transmit = sim.cfg, sim.phy, sim.transmit

        @staticmethod
        def impair(x, rng, snr_db):
            return sim.impair(x, rng, 20.0)
    sp = capcheck.symbol_spread(Noisy, 12)
    assert sp["evm_db"] == pytest.approx(-20.0, abs=0.25)
    assert sp["symbol_std_db"] == pytest.approx(sp["white_std_db"], rel=0.35)
    # white noise has no common rotation of its own; what one rotation a symbol takes out here is what
    # the receiver's two estimates leave.  Measured under the error (12 packets, 20 dB): pilot tracking
    # on (the preset, 17 symbols combined) -20.1 dB; tracking off, the preamble's CFO estimate alone
    # -15.0 dB; both off -31.8 dB, the least-squares rotation of noise itself: one real number of a
    # symbol's 2 x 980, -32.9 dB
    assert sp["common_db"] - sp["evm_db"] == pytest.approx(-20.1, abs=1.0)
    assert sp["rest_db"] == pytest.approx(sp["evm_db"], abs=0.06) and sp["worst_common_share"] < 0.03
    assert sp["rest_symbol_std_db"] == pytest.approx(sp["symbol_std_db"], rel=0.1)        # 0.125 against 0.132

    def noisy(**rx):
        on = LinkSim(dc.replace(ideal, rx=dc.replace(ideal.rx, **rx)))

        class Link:
            cfg, phy, transmit = on.cfg, on.phy, on.transmit

            @staticmethod
            def impair(x, rng, snr_db):
                return on.impair(x, rng, 20.0)
        got = capcheck.symbol_spread(Link, 12)
        return got["common_db"] - got["evm_db"]
    assert noisy(cpe_tracking=False) == pytest.approx(-15.0, abs=1.0)
    assert noisy(cpe_tracking=False, cfo_estimation="off") == pytest.approx(-10 * math.log10(2 * 980), abs=1.5)


# ---- the verdict --------------------------------------------------------------------------------
def _filled(measured, ci, floor=-20.34, cap=6):
    t = spec.per_threshold_db("11be", BW, cap)
    m = float(spec.value("assumed.decoder_cap_margin_db"))
    row = {"label": "r", "standard": "11be", "base_bw_hz": BW, "floor_db": floor, "cap": cap, "cap_margin_rule_db": m,
           "checks": [{"mcs": cap, "threshold_db": t, "predicted_snr_db": capcheck.required_snr_db(t, floor)}]}
    sweep = {"snr_db": [1.0], "per": [0.0], "n_packets": [1], "n_errors": [0]}
    res = {("r", cap): {"snr_at_target": measured, "sweep": sweep,
                        "ci": {} if ci is None else {"lo_db": ci[0], "hi_db": ci[1], "errors_at_bracket": [50, 50]}}}
    capcheck._fill(row, res)
    return row


def test_verdicts_follow_the_interval_of_the_equivalent_floor():
    t = spec.per_threshold_db("11be", BW, 6)
    line = -(t + float(spec.value("assumed.decoder_cap_margin_db")))        # the floor MCS6 needs
    at = lambda floor: capcheck.required_snr_db(t, floor)                   # noqa: E731
    holds = _filled(at(line - 0.5), [at(line - 0.7), at(line - 0.3)])
    assert holds["verdict"] == "holds" and holds["cap_measured"] == 6 and holds["cap_measured_range"] == [6, 6]
    assert holds["floor_eq_db"] == pytest.approx(line - 0.5) and holds["margin_measured_db"] == pytest.approx(0.5)
    edge = _filled(at(line + 0.1), [at(line - 0.2), at(line + 0.4)])
    assert edge["verdict"] == "on the line" and edge["cap_measured"] == 5 and edge["cap_measured_range"] == [5, 6]
    out = _filled(at(line + 0.6), [at(line + 0.4), at(line + 0.8)])
    assert out["verdict"] == "does not hold" and out["cap_measured"] == 5 and out["cap_measured_range"] == [5, 5]
    assert out["checks"][0]["floor_gap_db"] == pytest.approx(line + 0.6 + 20.34)
    # the interval of the floor is the interval of the crossing, end for end (a later crossing is a worse floor)
    lo, hi = out["floor_eq_ci_db"]
    assert lo < out["floor_eq_db"] < hi


def test_the_thresholds_own_interval_is_carried_into_the_verdict():
    # a crossing whose interval clears the line by 0.02 dB holds only if T is taken as exact; T's own interval
    # (16.59 ... 16.70 for this entry) moves the line and the floor read back through it
    t = spec.per_threshold_db("11be", BW, 6)
    ci = spec.per_threshold_ci_db("11be", BW, 6)
    assert ci[0] < t < ci[1]
    m = float(spec.value("assumed.decoder_cap_margin_db"))
    line = -(t + m)
    at = lambda floor: capcheck.required_snr_db(t, floor)                   # noqa: E731
    args = (at(line - 0.10), [at(line - 0.21), at(line - 0.02)])
    exact = _filled(*args)
    assert exact["verdict"] == "holds" and exact["margin_measured_ci_db"] == [pytest.approx(0.02), pytest.approx(0.21)]
    row = {"label": "r", "standard": "11be", "base_bw_hz": BW, "floor_db": -20.34, "cap": 6, "cap_margin_rule_db": m,
           "checks": [{"mcs": 6, "threshold_db": t, "threshold_ci_db": list(ci),
                       "predicted_snr_db": capcheck.required_snr_db(t, -20.34)}]}
    res = {("r", 6): {"snr_at_target": args[0], "sweep": {"snr_db": [1.0], "per": [0.0], "n_packets": [1],
                                                           "n_errors": [0]},
                      "ci": {"lo_db": args[1][0], "hi_db": args[1][1], "errors_at_bracket": [50, 50]}}}
    capcheck._fill(row, res)
    lo, hi = row["margin_measured_ci_db"]
    assert row["verdict"] == "on the line" and lo < 0 < 0.02 and hi > 0.21
    assert row["margin_measured_db"] == exact["margin_measured_db"] and row["cap_measured_range"] == [6, 6]
    # a crossing at or under the threshold needs no floor at all: that end of the interval is open
    free = _filled(t + 3.0, [t - 0.1, t + 3.2])
    assert free["margin_measured_ci_db"][1] is None and free["verdict"] in ("holds", "on the line")


def test_over_line_reads_both_intervals_corner_to_corner():
    t, m = spec.per_threshold_db("11be", BW, 6), 3.0
    at = lambda floor: capcheck.required_snr_db(t, floor)                   # noqa: E731
    over = lambda floor: -floor - (t + m)                                     # noqa: E731
    # no interval at all: the point decides
    assert capcheck.over_line(t, None, None, 0.2, m) == (0.2, 0.2, "holds")
    assert capcheck.over_line(t, None, None, -0.2, m) == (-0.2, -0.2, "does not hold")
    # the crossing's interval alone
    low, high, verdict = capcheck.over_line(t, None, [at(-20.2), at(-19.2)], 0.0, m)
    assert (low, high) == (pytest.approx(over(-19.2)), pytest.approx(over(-20.2))) and verdict == "on the line"
    assert capcheck.over_line(t, None, [at(-21.0), at(-20.0)], 0.0, m)[2] == "holds"
    assert capcheck.over_line(t, None, [at(-19.5), at(-19.0)], 0.0, m)[2] == "does not hold"
    # the threshold's own interval widens it: the line moves with T, and so does the floor read back through it
    wide = capcheck.over_line(t, [t - 0.1, t + 0.1], [at(-20.2), at(-19.2)], 0.0, m)
    assert wide[0] < low and wide[1] > high
    # a crossing at or under the ideal threshold leaves no floor at all: nothing to hold the cap back
    assert capcheck.over_line(t, None, [t - 0.2, at(-20.0)], 0.0, m)[1] == math.inf


def test_a_sweep_that_never_crosses_gives_no_verdict_on_the_cap():
    r = _filled(None, None)
    assert r["verdict"] == "no crossing" and r["cap_measured"] is None and r["floor_eq_db"] is None
    assert r["margin_measured_ci_db"] is None
    assert r["checks"][0]["delta_db"] is None


def test_summary_counts_every_row_once():
    t = spec.per_threshold_db("11be", BW, 6)
    at = lambda floor: capcheck.required_snr_db(t, floor)                   # noqa: E731
    a = _filled(at(-20.6), [at(-20.7), at(-20.5)])
    b = _filled(None, None)
    s = capcheck.summary({"rows": [a, b]})
    assert s["verdicts"]["holds"] == ["r"] and s["verdicts"]["no crossing"] == ["r"]
    assert s["floor_gap_db"]["cap"] == [pytest.approx(-0.26), pytest.approx(-0.26)]
    assert s["floor_gap_db"]["above"] is None
    # rows without the symbol-by-symbol reading leave its lines empty
    assert s["tail_over_evm_db"] == {"lo_on": None, "lo_off": None} and s["floor_eq_minus_tail_db"] is None
    assert s["parts"] == {"rest_tail_db": {"lo_on": None, "lo_off": None}, "worst_common_share": None}
    a["spread"] = {"evm_db": -20.3, "worst_symbol_db": -19.6, "worst_symbol_p99_db": -18.5, "rest_db": -21.0,
                   "rest_worst_p99_db": -20.1, "worst_common_share": 0.4}
    a["spread_lo_off"] = {"evm_db": -22.1, "worst_symbol_db": -21.5, "worst_symbol_p99_db": -20.6, "rest_db": -22.2,
                          "rest_worst_p99_db": -21.9, "worst_common_share": 0.1}
    s = capcheck.summary({"rows": [a, b]})
    assert s["parts"]["rest_tail_db"] == {"lo_on": [pytest.approx(0.9)] * 2, "lo_off": [pytest.approx(0.3)] * 2}
    assert s["parts"]["worst_common_share"] == [0.4, 0.4]
    assert s["tail_over_evm_db"]["lo_on"] == [pytest.approx(1.8)] * 2
    assert s["tail_over_evm_db"]["lo_off"] == [pytest.approx(1.5)] * 2
    assert s["floor_eq_minus_tail_db"] == [pytest.approx(-20.6 + 18.5)] * 2
    assert s["between_mean_and_worst_symbol"] == []                           # -20.6 is under the mean, -20.3


# ---- the whole thing, thin ----------------------------------------------------------------------
@pytest.mark.slow
def test_build_quick_runs_one_row_end_to_end_and_is_json_safe():
    s = _row(4)
    said = []
    rep = capcheck.build(quick=True, labels=[s.label], progress=lambda sec, v: said.append(sec))
    assert said[0] == "header" and said[1] == "table" and said[-1] == "rows" and said.count("curve") == 2
    assert json.loads(json.dumps(rep)) == rep
    (r,) = rep["rows"]
    row = compare.evaluate_scheme(s, Frontend60.from_config(capcheck.reference_config()))
    assert r["floor_db"] == row.td_cal_evm_db and r["cap"] == row.dec_mcs_cal_td_flat == 6
    assert [c["mcs"] for c in r["checks"]] == [6, 7]
    assert r["margin_db"] == pytest.approx(-r["floor_db"] - (16.63 + 3.0)) and 0 < r["margin_db"] < 1.5
    assert math.isclose(r["checks"][0]["predicted_snr_db"], decoder_cap(r["floor_db"], "11be", BW)["required_snr_db"])
    assert copy.deepcopy(rep["header"])["quick"] is True
    assert rep["header"]["frontend"]["lo_phase_noise"] is True
    assert r["spread"]["packets"] == r["spread_lo_off"]["packets"] == 4
    assert r["spread_lo_off"]["evm_db"] < r["spread"]["evm_db"]


# ---- the accepted rows as a data-table entry, and the mark the comparison table takes from it ------
ACCEPTED = REPO / "examples" / "expected" / "17_decoder_cap_on_calibrated_chains.txt"
KEY = "derived.decoder_cap_per_check"


def _section(n: int) -> list[str]:
    """The table lines of section ``n`` of the accepted output (between its header line and its footnote)."""
    text = ACCEPTED.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(text) if ln.startswith(f"== {n}. "))
    return text[start + 2:start + 2 + len(capcheck.schemes())]


def test_the_entry_is_the_accepted_output_digit_for_digit():
    """data/spec: derived.decoder_cap_per_check against ``examples/expected/17_…txt``: the floor of
    section 2 and every column of section 4, as printed."""
    e = spec.survey(KEY)
    v = e.value
    assert e.source == "derived" and ACCEPTED.name in e.cite and KEY == compare.PER_CHECK_KEY
    labels = [s.label for s in capcheck.schemes()]
    assert v["label"] == labels and all(len(v[k]) == 9 for k in v if k != "margin_db")
    for i, (two, four) in enumerate(zip(_section(2), _section(4))):
        assert two.startswith(labels[i] + " ") and four.startswith(labels[i] + " ")
        f2, f4 = two[50:].split(), four[50:].split()
        assert f2[0] in ("run_cal_at", "chip_as_built")
        assert (float(f2[1]), f2[2]) == (v["floor_db"][i], f"MCS{v['cap'][i]}")
        # cap (table), eq. floor, cap (PER), over its line "+0.22 dB", interval "[+0.07, +0.39]", verdict
        assert f4[0] == f"MCS{v['cap'][i]}" and float(f4[1]) == v["floor_eq_db"][i]
        assert f4[2] == f"MCS{v['cap_per'][i]}"
        assert (float(f4[3]), f4[4]) == (v["over_line_db"][i], "dB")
        assert float(f4[5].strip("[,")) == v["over_line_low_db"][i]
        assert float(f4[6].strip("]")) == v["over_line_high_db"][i]
        assert " ".join(f4[7:]) == v["verdict"][i]
    assert [v["verdict"].count(k) for k in ("holds", "on the line", "does not hold")] == [4, 1, 4]


def test_the_entry_stands_on_the_tables_own_thresholds_and_margin():
    """What would make the stored check stale without a number in it moving: a re-measured
    threshold, or another margin for the rule."""
    v = spec.value(KEY)
    by = {s.label: s.cfg for s in capcheck.schemes()}
    assert v["margin_db"] == spec.value("assumed.decoder_cap_margin_db")
    for i, lab in enumerate(v["label"]):
        t = spec.per_threshold_db("11be", by[lab].phy.bandwidth_hz, v["cap"][i])
        assert v["threshold_db"][i] == t
        # the columns agree with each other at the printed two decimals
        assert v["over_line_db"][i] == pytest.approx(-v["floor_eq_db"][i] - (t + v["margin_db"]), abs=0.011)
        assert v["over_line_low_db"][i] <= v["over_line_db"][i] <= v["over_line_high_db"][i]
        want = ("holds" if v["over_line_low_db"][i] >= 0 else "on the line" if v["over_line_high_db"][i] >= 0
                else "does not hold")
        assert v["verdict"][i] == want
        assert v["cap_per"][i] == decoder_cap(v["floor_eq_db"][i], "11be", by[lab].phy.bandwidth_hz)["mcs"]


def test_accepted_puts_a_full_size_report_into_the_entrys_shape():
    row = {"label": "a row", "floor_db": -20.3416, "cap": 6, "floor_eq_db": -19.7349, "cap_measured": 6,
           "margin_measured_db": 0.1036, "margin_measured_ci_db": [-0.0219, 0.2833], "verdict": "on the line",
           "checks": [{"threshold_db": 16.63}, {"threshold_db": 18.42}]}
    none = dict(row, label="no crossing", floor_eq_db=None, cap_measured=None, margin_measured_db=None,
                margin_measured_ci_db=None, verdict="no crossing")
    rep = {"header": {"quick": False, "cap_margin_db": 3.0}, "rows": [row, none]}
    got = capcheck.accepted(rep)
    assert got == {"label": ["a row", "no crossing"], "floor_db": [-20.34, -20.34], "cap": [6, 6],
                   "threshold_db": [16.63, 16.63], "floor_eq_db": [-19.73, None], "cap_per": [6, None],
                   "over_line_db": [0.1, None], "over_line_low_db": [-0.02, None], "over_line_high_db": [0.28, None],
                   "verdict": ["on the line", "no crossing"], "margin_db": 3.0}
    assert set(got) == set(spec.value(KEY))
    with pytest.raises(ValueError, match="quick"):
        capcheck.accepted({"header": {"quick": True, "cap_margin_db": 3.0}, "rows": [row]})


def test_the_mark_is_kept_only_on_the_chain_that_was_swept():
    """``compare.per_checked_cap``: the stored check speaks for a row while its label, its floor, the
    cap it asked about and the rule's margin are the swept ones, and for nothing else."""
    v = spec.value(KEY)
    i = v["label"].index("be_upclocked 11be 80M K=8 @60.48 GHz")
    lab, floor = v["label"][i], v["floor_db"][i]
    got = compare.per_checked_cap(lab, floor, 6)
    assert got == {"mcs": 5, "over_line_db": -0.38, "over_line_ci_db": (-0.56, -0.17), "floor_eq_db": -19.25,
                   "verdict": "does not hold"}
    # the floor as the table reads it, not as printed: anywhere inside the printed digits
    assert compare.per_checked_cap(lab, -20.431212581682544, 6) == got
    assert compare.per_checked_cap(lab, floor + 0.01, 6) == got and compare.per_checked_cap(lab, floor - 0.01, 6) == got
    assert compare.PER_CHECK_FLOOR_TOL_DB == 0.01
    # another chain under the same name: the front end with its LO phase noise off reads -22.18 dB
    assert compare.per_checked_cap(lab, -22.18, 7) is None
    assert compare.per_checked_cap(lab, floor + 0.02, 6) is None
    assert compare.per_checked_cap(lab, floor - 0.02, 6) is None
    assert compare.per_checked_cap(lab, floor, 5) is None                 # not the cap that was asked about
    assert compare.per_checked_cap(lab, floor, 6, 2.0) is None            # not the margin it was asked with
    assert compare.per_checked_cap(lab, floor, 6, 3.0) == got
    assert compare.per_checked_cap(lab, None, 6) is None and compare.per_checked_cap(lab, floor, None) is None
    # a row that was never swept, whatever it reads; and the neighbour's floor under this row's name
    assert compare.per_checked_cap("be_upclocked 11ac 20M K=8 @60.48 GHz", floor, 6) is None
    assert compare.per_checked_cap(lab, v["floor_db"][i + 1], 6) is None
    # every swept row is found from its own printed floor
    for j, name in enumerate(v["label"]):
        assert compare.per_checked_cap(name, v["floor_db"][j], v["cap"][j])["verdict"] == v["verdict"][j]
