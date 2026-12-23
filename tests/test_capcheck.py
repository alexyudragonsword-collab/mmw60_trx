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
KEY = "derived.decoder_cap_per_check"


#: the entry's rows in order: example 17's 11be rows, then example 18 part A's 11ac rows that have a cap
ENTRY_PARTS = (("11be", "17_decoder_cap_on_calibrated_chains.txt", ""), ("11ac", "18_decoder_cap_coverage.txt", "A"))


def _section(name: str, tag: str, n: int, rows: int) -> list[str]:
    """The table lines of section ``tag + n`` of an accepted output (after its header line)."""
    text = (REPO / "examples" / "expected" / name).read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(text) if ln.startswith(f"== {tag}{n}. "))
    return text[start + 2:start + 2 + rows]


def test_the_entry_is_the_accepted_output_digit_for_digit():
    """data/spec: derived.decoder_cap_per_check against ``examples/expected/17_…txt`` (the 11be rows)
    and part A of ``18_…txt`` (the 11ac rows): the floor of section 2 and every column of section 4,
    as printed."""
    e = spec.survey(KEY)
    v = e.value
    assert e.source == "derived" and KEY == compare.PER_CHECK_KEY
    assert all(name in e.cite for _, name, _ in ENTRY_PARTS)
    assert all(len(v[k]) == 18 for k in v if k != "margin_db") and len(set(v["label"])) == 18
    i = 0
    for std, name, tag in ENTRY_PARTS:
        labels = [lab for lab in (s.label for s in capcheck.schemes(std)) if lab in v["label"]]
        # every row of the standard that has a cap is there; the one 11ac row without is not
        absent = [s.label for s in capcheck.schemes(std) if s.label not in labels]
        assert absent == ([] if std == "11be" else ["be_upclocked 11ac 20M K=1 @60.48 GHz"])
        assert v["label"][i:i + len(labels)] == labels and len(labels) == 9
        for two, four in zip(_section(name, tag, 2, 9), _section(name, tag, 4, 9)):
            lab = v["label"][i]
            assert two.startswith(lab + " ") and four.startswith(lab + " ")
            f2, f4 = two[50:].split(), four[50:].split()
            assert f2[0] in ("run_cal_at", "chip_as_built")
            assert (float(f2[1]), f2[2]) == (v["floor_db"][i], f"MCS{v['cap'][i]}")
            # cap (table), eq. floor, cap (PER) "MCS4" or "MCS4-5", over its line "+0.22 dB", interval, verdict
            assert f4[0] == f"MCS{v['cap'][i]}" and float(f4[1]) == v["floor_eq_db"][i]
            assert f4[2].split("-")[0] == f"MCS{v['cap_per'][i]}"
            assert (float(f4[3]), f4[4]) == (v["over_line_db"][i], "dB")
            assert float(f4[5].strip("[,")) == v["over_line_low_db"][i]
            assert float(f4[6].strip("]")) == v["over_line_high_db"][i]
            assert " ".join(f4[7:]) == v["verdict"][i]
            i += 1
    assert i == 18
    assert [v["verdict"][:9].count(k) for k in ("holds", "on the line", "does not hold")] == [4, 1, 4]
    assert v["verdict"][9:] == ["holds"] * 9


def test_the_entry_stands_on_the_tables_own_thresholds_and_margin():
    """What would make the stored check stale without a number in it moving: a re-measured
    threshold, or another margin for the rule."""
    v = spec.value(KEY)
    by = {s.label: (std, s.cfg) for std in ("11be", "11ac") for s in capcheck.schemes(std)}
    assert v["margin_db"] == spec.value("assumed.decoder_cap_margin_db")
    for i, lab in enumerate(v["label"]):
        std, cfg = by[lab]
        t = spec.per_threshold_db(std, cfg.phy.bandwidth_hz, v["cap"][i])
        assert v["threshold_db"][i] == t
        # the columns agree with each other at the printed two decimals
        assert v["over_line_db"][i] == pytest.approx(-v["floor_eq_db"][i] - (t + v["margin_db"]), abs=0.011)
        assert v["over_line_low_db"][i] <= v["over_line_db"][i] <= v["over_line_high_db"][i]
        want = ("holds" if v["over_line_low_db"][i] >= 0 else "on the line" if v["over_line_high_db"][i] >= 0
                else "does not hold")
        assert v["verdict"][i] == want
        assert v["cap_per"][i] == decoder_cap(v["floor_eq_db"][i], std, cfg.phy.bandwidth_hz)["mcs"]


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
    assert compare.per_checked_cap("be_upclocked 11ac 20M K=1 @60.48 GHz", floor, 6) is None    # it has no cap
    assert compare.per_checked_cap("be_upclocked 11be 160M K=4 @60.48 GHz", floor, 6) is None   # not a row
    # an 11ac row is found under its own floor and cap, not under an 11be row's
    j = v["label"].index("be_upclocked 11ac 20M K=8 @60.48 GHz")
    assert compare.per_checked_cap(v["label"][j], floor, 6) is None
    assert compare.per_checked_cap(v["label"][j], v["floor_db"][j], 4)["verdict"] == "holds"
    assert compare.per_checked_cap(lab, v["floor_db"][i + 1], 6) is None
    # every swept row is found from its own printed floor
    for j, name in enumerate(v["label"]):
        assert compare.per_checked_cap(name, v["floor_db"][j], v["cap"][j])["verdict"] == v["verdict"][j]


# ---- the two 802.11ay rows: the stored check, its mark and the block profile ----------------------
ACCEPTED_18 = REPO / "examples" / "expected" / "18_decoder_cap_coverage.txt"
AY_KEY = "derived.ay_decoder_cap_per_check"


def _part_b(text: str) -> dict:
    """Part B of example 18's output: per row its screen lines (section B2) and sweep lines (B3)."""
    lines = text.splitlines()
    a = next(i for i, ln in enumerate(lines) if ln.startswith("== B2. "))
    b = next(i for i, ln in enumerate(lines) if ln.startswith("== B3. "))
    c = next(i for i, ln in enumerate(lines) if ln.startswith("== B4. "))
    out = {}
    for lab in (s.label for s in capcheck.ay_schemes()):
        scr = [ln[len(lab):].split() for ln in lines[a:b] if ln.startswith(lab + " ") and "/" in ln]
        swp = [ln[len(lab):].split() for ln in lines[b:c] if ln.startswith(lab + " ") and "[" in ln]
        out[lab] = {"screens": scr, "sweeps": {int(f[0]): f for f in swp},
                    "bottom": next(ln for ln in lines[c:] if ln.startswith(lab + ": "))}
    return out


def test_the_ay_entry_is_the_accepted_output_digit_for_digit():
    """data/spec: derived.ay_decoder_cap_per_check against part B of ``examples/expected/18_…txt``."""
    e = spec.survey(AY_KEY)
    v = e.value
    assert e.source == "derived" and ACCEPTED_18.name in e.cite and AY_KEY == compare.AY_PER_CHECK_KEY
    b = _part_b(ACCEPTED_18.read_text(encoding="utf-8"))
    assert v["label"] == list(b) and all(len(v[k]) == 2 for k in v if k not in ("margin_db", "packets_no_noise"))
    for i, lab in enumerate(v["label"]):
        top = b[lab]["screens"][0]                 # MCS modulation rate Mb/s T floor +x.xx dB errors EVM ...
        lost, sent = map(int, top[8].split("/"))
        assert (int(top[0]), float(top[4]), float(top[5])) == (v["cap"][i], v["threshold_db"][i], v["floor_db"][i])
        assert (lost, sent) == (v["lost_no_noise"][i], v["packets_no_noise"])
        assert b[lab]["bottom"].startswith(f"{lab}: the table's cap MCS{v['cap'][i]} — {v['verdict'][i]}; "
                                           f"by PER: MCS{v['cap_per'][i]}")
        for mcs_, eq, over, lo, hi, verdict in (
                (v["cap"][i], v["floor_eq_db"][i], v["over_line_db"][i], v["over_line_low_db"][i],
                 v["over_line_high_db"][i], v["verdict"][i]),
                (v["cap_per"][i], None, v["cap_per_over_line_db"][i], v["cap_per_over_line_low_db"][i],
                 v["cap_per_over_line_high_db"][i], v["cap_per_verdict"][i])):
            f = b[lab]["sweeps"].get(mcs_)
            if f is None:                           # not swept: lost with no noise
                assert verdict == "error floor" and (eq, over, lo, hi) == (None, None, None, None)
                continue
            # MCS T predicted measured [a, b] eq.floor +x.xx dB [lo, hi] verdict
            assert (float(f[7]), f[8]) == (over, "dB") and " ".join(f[11:]) == verdict
            assert (float(f[9].strip("[,")), float(f[10].strip("]"))) == (lo, hi)
            assert eq is None or float(f[6]) == eq
        rate = next(float(f[3]) for f in b[lab]["screens"] if int(f[0]) == v["cap_per"][i])
        assert round(v["cap_per_rate_mbps"][i]) == rate
    assert v["verdict"] == ["does not hold", "error floor"] and v["cap_per"] == [17, 16]


def test_the_ay_entry_stands_on_the_tables_own_thresholds_and_margin():
    from mmw60.ay import edmg
    v = spec.value(AY_KEY)
    assert v["margin_db"] == spec.value("assumed.decoder_cap_margin_db")
    for i, s in enumerate(capcheck.ay_schemes()):
        t, _ = edmg.threshold_db(s.waveform, v["cap"][i], LinkSim(s.cfg).phy.occupied_bw_hz)
        assert v["threshold_db"][i] == t
        if v["over_line_db"][i] is not None:
            assert v["over_line_db"][i] == pytest.approx(-v["floor_eq_db"][i] - (t + v["margin_db"]), abs=0.011)
            assert v["over_line_low_db"][i] <= v["over_line_db"][i] <= v["over_line_high_db"][i]
        # an error floor has no reading; the PER's own MCS is slower than the table's cap and was swept
        assert (v["verdict"][i] == "error floor") == (v["over_line_db"][i] is None) == (v["lost_no_noise"][i] > 4)
        assert v["cap_per_over_line_high_db"][i] >= 0 and v["cap_per_verdict"][i] in ("holds", "on the line")


def _ay_report(quick=False, chain="calibrated"):
    def check(mcs_, lost, over, ci, verdict, eq, rate):
        return {"mcs": mcs_, "floor_db": -24.3541, "threshold_db": 20.18, "rate_mbps": rate,
                "screen": {"errors": lost, "packets": 400}, "floor_eq_db": eq, "margin_measured_db": over,
                "margin_measured_ci_db": ci, "verdict": verdict}
    row = {"label": "a row", "cap": 21, "cap_per": 16, "verdict": "error floor",
           "checks": [check(21, 131, None, None, "error floor", None, 8085.0),
                      check(18, 3, -1.7812, [-1.93, -1.4], "does not hold", -16.829, 5775.0),
                      check(16, 0, 0.5949, [-0.4561, 1.1449], "on the line", -17.9351, 5390.0)]}
    return {"header": {"quick": quick, "chain": chain, "cap_margin_db": 3.0, "screen_packets": 400}, "rows": [row]}


def test_accepted_ay_puts_a_full_size_report_into_the_entrys_shape():
    got = capcheck.accepted_ay(_ay_report())
    assert got == {"label": ["a row"], "cap": [21], "floor_db": [-24.35], "threshold_db": [20.18],
                   "lost_no_noise": [131], "floor_eq_db": [None], "over_line_db": [None], "over_line_low_db": [None],
                   "over_line_high_db": [None], "verdict": ["error floor"], "cap_per": [16],
                   "cap_per_rate_mbps": [5390.0], "cap_per_over_line_db": [0.59], "cap_per_over_line_low_db": [-0.46],
                   "cap_per_over_line_high_db": [1.14], "cap_per_verdict": ["on the line"], "packets_no_noise": 400,
                   "margin_db": 3.0}
    assert set(got) == set(spec.value(AY_KEY))
    with pytest.raises(ValueError, match="quick"):
        capcheck.accepted_ay(_ay_report(quick=True))
    with pytest.raises(ValueError, match="calibrated"):
        capcheck.accepted_ay(_ay_report(chain="raw"))
    wrong = _ay_report()
    wrong["rows"][0]["checks"].reverse()
    with pytest.raises(ValueError, match="first check"):
        capcheck.accepted_ay(wrong)
    none = _ay_report()
    none["rows"][0]["cap_per"] = None                  # no swept MCS carried
    got = capcheck.accepted_ay(none)
    assert got["cap_per"] == [None] and got["cap_per_verdict"] == [None] and got["cap_per_rate_mbps"] == [None]


def test_accepted_takes_several_reports_into_one_entry_and_refuses_a_mix():
    row = {"label": "a row", "floor_db": -20.3416, "cap": 6, "floor_eq_db": -19.7349, "cap_measured": 6,
           "margin_measured_db": 0.1036, "margin_measured_ci_db": [-0.0219, 0.2833], "verdict": "on the line",
           "checks": [{"threshold_db": 16.63}]}
    one = {"header": {"quick": False, "cap_margin_db": 3.0}, "rows": [row]}
    two = {"header": {"quick": False, "cap_margin_db": 3.0, "chain": "calibrated"}, "rows": [dict(row, label="b")]}
    got = capcheck.accepted(one, two)
    assert got["label"] == ["a row", "b"] and got["cap"] == [6, 6] and got["margin_db"] == 3.0
    with pytest.raises(ValueError, match="two of the reports"):
        capcheck.accepted(one, one)
    with pytest.raises(ValueError, match="calibrated"):
        capcheck.accepted(one, {"header": dict(two["header"], chain="raw"), "rows": two["rows"]})
    with pytest.raises(ValueError, match="margins"):
        capcheck.accepted(one, {"header": dict(two["header"], cap_margin_db=2.0), "rows": two["rows"]})
    with pytest.raises(ValueError, match="quick"):
        capcheck.accepted(one, {"header": dict(two["header"], quick=True), "rows": two["rows"]})


def test_the_ay_mark_is_kept_only_on_the_chain_that_was_swept():
    v = spec.value(AY_KEY)
    lab, cap, floor = v["label"][1], v["cap"][1], v["floor_db"][1]
    got = compare.ay_per_checked_cap(lab, cap, floor)
    assert got == {"mcs": 16, "rate_mbps": 5390.0, "verdict": "error floor", "over_line_db": None,
                   "over_line_ci_db": None, "lost": 131, "packets": 400, "mcs_over_line_db": 0.59,
                   "mcs_over_line_ci_db": (-0.46, 1.14), "mcs_verdict": "on the line"}
    assert compare.ay_per_checked_cap(lab, cap, floor + 0.01) == got
    assert compare.ay_per_checked_cap(lab, cap, floor - 0.01) == got
    assert compare.ay_per_checked_cap(lab, cap, floor + 0.02) is None
    assert compare.ay_per_checked_cap(lab, cap, floor - 0.02) is None
    assert compare.ay_per_checked_cap(lab, cap - 1, floor) is None
    assert compare.ay_per_checked_cap(lab, cap, floor, 2.0) is None
    assert compare.ay_per_checked_cap(lab, cap, floor, 3.0) == got
    assert compare.ay_per_checked_cap(lab, None, floor) is None and compare.ay_per_checked_cap(lab, cap, None) is None
    assert compare.ay_per_checked_cap(v["label"][0], cap, floor) is None           # the other row's chain
    assert compare.ay_per_checked_cap("ay_sc EDMG channel 3 @62.64 GHz", cap, floor) is None
    ofdm = compare.ay_per_checked_cap(v["label"][0], v["cap"][0], v["floor_db"][0])
    assert (ofdm["mcs"], ofdm["verdict"], ofdm["over_line_db"], ofdm["over_line_ci_db"], ofdm["lost"]) \
        == (17, "does not hold", -1.0, (-1.15, -0.88), 0)


def test_the_ay_rows_of_the_table_carry_the_mark_and_lose_it_with_the_chain(fe):
    """``compare.evaluate_ay``: the six fields beside the calibrated decoder cap, from the stored
    check; another back-off is another chain and takes the mark away, the cap staying the table's."""
    sch = capcheck.ay_schemes()
    rows = {s.waveform: compare.evaluate_ay(s, fe) for s in sch}
    r = rows["ay_sc"]
    assert (r["dec_mcs_cal"], r["dec_mcs_cal_per"], r["dec_rate_cal_per_mbps"], r["dec_cal_per_verdict"],
            r["dec_cal_per_margin_db"], r["dec_cal_per_margin_ci_db"], r["dec_cal_per_lost"]) \
        == (21, 16, 5390.0, "error floor", None, None, [131, 400])
    r = rows["ay_ofdm"]
    assert (r["dec_mcs_cal"], r["dec_mcs_cal_per"], r["dec_cal_per_verdict"], r["dec_cal_per_margin_db"],
            r["dec_cal_per_margin_ci_db"], r["dec_cal_per_lost"]) == (18, 17, "does not hold", -1.0, [-1.15, -0.88],
                                                                      [0, 400])
    json.dumps(rows)
    # the mark does not replace the reading: the rate and the power block stay the table's cap's
    assert rows["ay_sc"]["dec_rate_cal_mbps"] == pytest.approx(8085.0) and rows["ay_sc"]["power_dec_cal"] is not None
    other = Frontend60.from_config(dc.replace(capcheck.reference_config(), frontend=dc.replace(
        capcheck.reference_config().frontend, pa=dc.replace(capcheck.reference_config().frontend.pa, obo_db=12.0))))
    moved = compare.evaluate_ay(sch[1], other)
    assert moved["dec_mcs_cal"] is not None and moved["dec_cal_per_verdict"] is None
    assert moved["dec_mcs_cal_per"] is None and moved["dec_cal_per_lost"] is None


def test_the_single_carrier_block_profile_finds_the_phase_noise_inside_the_block(fe):
    """``sc_block_profile``: with the LO's phase noise on, the error is higher in the middle of a
    block than next to the guards the phase is read at, and one codeword's run of symbols scatters
    far above the mean; with it off the block is flat."""
    s = capcheck.ay_schemes()[1]
    cfg = capcheck.ay_config(s.cfg, 21)
    on = capcheck.sc_block_profile(compare.calibrated_link(cfg, fe), 3)
    off_fe = Frontend60.from_config(capcheck.lo_off(capcheck.reference_config()))
    off = capcheck.sc_block_profile(compare.calibrated_link(cfg, off_fe), 3)
    for b in (on, off):
        assert b["packets"] == 3 and b["data_per_block"] == 448 and b["run_symbols"] == 112   # 672 bits / 6
        assert len(b["by_eighth_db"]) == 8
        # eight equal parts: their mean power is the packets' EVM
        assert 10 * np.log10(np.mean(10 ** (np.array(b["by_eighth_db"]) / 10))) == pytest.approx(b["evm_db"], abs=1e-9)
        assert b["run_median_db"] <= b["run_p99_db"] <= b["run_max_db"]
    mid = lambda b: np.mean(b["by_eighth_db"][3:5]) - np.mean([b["by_eighth_db"][0], b["by_eighth_db"][7]])  # noqa: E731
    assert mid(on) > 1.0 and abs(mid(off)) < 0.5        # measured +2.0 / +0.0 dB at three packets
    assert on["run_p99_db"] - on["evm_db"] > 4.0 and off["run_p99_db"] - off["evm_db"] < 2.5   # measured 5.4 / 1.9
    assert on["evm_db"] > off["evm_db"] + 2.0           # measured -23.6 against -27.1
    with pytest.raises(ValueError, match="single-carrier"):
        capcheck.sc_block_profile(compare.calibrated_link(capcheck.ay_config(capcheck.ay_schemes()[0].cfg, 18), fe), 1)


# ---- the other columns and footings the check covers (example 18) ---------------------------------
def test_the_raw_column_is_read_as_the_calibrated_one_is_and_asked_from_that_floor(fe):
    """``table_rows(chain="raw")``: the chains as built, the mean of the table's packets (not the
    table's own raw column, which is one packet under the worse of it and the analytic sum — that
    stays beside it as the reading "with the tail")."""
    sch = [s for s in capcheck.schemes() if s.topology == "upclock_zero_if" and s.cfg.upclock_k in (1, 4)]
    skipped = []
    rows = capcheck.table_rows(sch, fe, chain="raw", above=False, skipped=skipped)
    table = {r["label"]: r for r in compare.build(sch, fe)["rows"]}
    assert [r["label"] for r in rows] == [s.label for s in sch] and skipped == []
    for s, r in zip(sch, rows):
        assert r["source"] == "as_built" and r["floor_db"] == capcheck.raw_floor_db(s.cfg, fe)
        assert r["cap"] == decoder_cap(r["floor_db"], "11be", BW)["mcs"]
        assert [c["mcs"] for c in r["checks"]] == [r["cap"]]
        t = table[r["label"]]
        assert (r["floor_with_tail_db"], r["cap_with_tail"]) == (t["dec_floor_db"], t["dec_mcs"])
        assert r["floor_db"] > t["td_cal_evm_db"]                     # calibration bought something
    assert [(round(r["floor_db"], 2), r["cap"]) for r in rows] == [(-19.88, 6), (-18.92, 5)]     # measured
    assert capcheck.table_rows(sch[:1], fe, chain="raw")[0]["checks"][1]["mcs"] == 7     # above=True: one MCS up
    with pytest.raises(ValueError, match="chain must be one of"):
        capcheck.table_rows(sch, fe, chain="ideal")


def test_a_row_without_a_cap_is_named_in_skipped(fe, monkeypatch):
    s = _row(4)
    monkeypatch.setattr(capcheck, "raw_floor_db", lambda cfg, fe_: 3.0)       # no MCS decodes over +3 dB
    skipped = []
    assert capcheck.table_rows([s], fe, chain="raw", skipped=skipped) == []
    assert skipped == [{"label": s.label, "floor_db": 3.0}]
    assert capcheck.table_rows([s], fe, chain="raw") == []                    # and without a list: left out


def test_build_on_the_raw_chain_sweeps_the_raw_chain():
    s = _row(4)
    rep = capcheck.build(quick=True, labels=[s.label], chain="raw", above=False)
    (r,) = rep["rows"]
    assert rep["header"]["chain"] == "raw" and r["source"] == "as_built" and r["cap"] == 5
    assert [c["mcs"] for c in r["checks"]] == [5] and json.loads(json.dumps(rep)) == rep
    with pytest.raises(ValueError, match="calibrated"):
        capcheck.accepted(dict(rep, header=dict(rep["header"], quick=False)))


def test_build_channel_quick_sweeps_the_ideal_and_the_calibrated_chain_on_the_rows_channel(monkeypatch):
    s = _row(4)
    seen = []
    real = capcheck.run_curves

    def spy(specs, *a, **kw):
        seen.extend(specs)
        return real(specs, *a, **kw)
    monkeypatch.setattr(capcheck, "run_curves", spy)
    said = []
    rep = capcheck.build_channel(quick=True, labels=[s.label], progress=lambda sec, v: said.append(sec))
    assert said == ["header", "table", "curve", "curve", "rows"] and rep["header"]["channel"] == "preset"
    assert json.loads(json.dumps(rep)) == rep
    (r,) = rep["rows"]
    assert r["channel"]["model"] == s.cfg.channel.model != "flat" and r["cap"] == 6 and r["threshold_db"] == 16.63
    # the two sweeps: the ideal chain on the channel, and the calibrated chain keeping it
    ideal, chain = seen
    assert ideal.cfg == dc.replace(s.cfg, phy=dc.replace(s.cfg.phy, mcs=6)).ideal() and ideal.calibrated_on is None
    assert chain.calibrated_on == capcheck.reference_config() and chain.keep_channel is True
    assert chain.cfg.channel == s.cfg.channel and ideal.cfg.channel == s.cfg.channel
    assert r["floor_db"] >= r["floor_flat_db"] and r["margin_db"] == pytest.approx(-r["floor_db"] - (16.63 + 3.0))
    assert set(r["ideal"]) >= {"predicted_snr_db", "measured_snr_db", "floor_eq_db"} <= set(r["chain"])
    assert r["verdict"] in ("holds", "on the line", "does not hold", "no crossing") and "floor_eq_chain_db" in r


def test_build_ay_quick_screens_profiles_and_sweeps_the_single_carrier_row():
    said = []
    rep = capcheck.build_ay(quick=True, waveforms=["ay_sc"], progress=lambda sec, v: said.append(sec))
    assert said[:2] == ["header", "screen"] and said[-1] == "rows" and said.count("curve") == 2
    assert json.loads(json.dumps(rep)) == rep and rep["header"]["chain"] == "calibrated"
    assert rep["header"]["standard"] == "11ay" and rep["header"]["quick"] is True
    (r,) = rep["rows"]
    row = compare.evaluate_ay(capcheck.ay_schemes()[1], Frontend60.from_config(capcheck.reference_config()))
    assert r["waveform"] == "ay_sc" and r["cap"] == row["dec_mcs_cal"] == 21
    assert r["checks"][0]["mcs"] == 21 and r["checks"][0]["floor_db"] == row["floor_cal_db"][64] == r["floors_db"]["64"]
    rates = [c["rate_mbps"] for c in r["checks"]]
    assert rates == sorted(rates, reverse=True)                              # down the ladder by rate
    for c in r["checks"]:
        assert c["screen"]["packets"] == c["screen_lo_off"]["packets"] == 4
        assert c["screen_lo_off"]["evm_db"] < c["screen"]["evm_db"]
    bp = r["block_profile"]
    assert bp["mcs"] == 21 and bp["lo_on"]["packets"] == bp["lo_off"]["packets"] == 2
    assert bp["lo_on"]["evm_db"] > bp["lo_off"]["evm_db"] + 2.0
    with pytest.raises(ValueError, match="quick"):
        capcheck.accepted_ay(rep)


def test_build_ay_on_the_raw_chain_asks_about_the_raw_cap():
    rep = capcheck.build_ay(quick=True, waveforms=["ay_sc"], chain="raw")
    (r,) = rep["rows"]
    row = compare.evaluate_ay(capcheck.ay_schemes()[1], Frontend60.from_config(capcheck.reference_config()))
    assert rep["header"]["chain"] == "raw" and r["cap"] == row["dec_mcs"] == 8 and r["checks"][0]["mcs"] == 8
    assert r["checks"][0]["floor_db"] == pytest.approx(min(row["floor_raw_db"].values()), abs=3.0)
    with pytest.raises(ValueError, match="calibrated"):
        capcheck.accepted_ay(dict(rep, header=dict(rep["header"], quick=False)))

