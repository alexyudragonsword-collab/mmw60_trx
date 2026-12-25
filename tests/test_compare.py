"""The comparison table (ROADMAP A3): iron rule 2's full test, the scheme
matrix, the power model, the EvmBudget reconciliation, the LO profile
options and the budget-report command line."""
import dataclasses as dc
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from conftest import REPO, assert_exported_at_the_cited_commit
from mmw60 import compare, spec
from mmw60.config import (PN_MODELS, TOPOLOGIES, WAVEFORMS, WAVEFORMS_BUILT, ChannelConfig, LoConfig, Mmw60Config,
                          PhaseNoiseConfig, if_extender_60ghz, wifi7_baseline_k1, wifi7_chain_k1, zero_if_60ghz)
from mmw60.frontend import Frontend60
from mmw60.impairments.phase_noise import (PoleZeroPhase, load_clock_profile, make_profile, profile_at_carrier,
                                            profile_ratio)
from mmw60.power import NO_MMW_DPD, PowerCoefficients, power_report
from mmw60.sim.link import LinkSim, evm_at
from mmw60.vendor.wifitrx.impairments.phase_noise import DEFAULT_WIFI7_LO_PROFILE

MATRIX = compare.scheme_matrix(ks=(1, 4, 8, 16, 32))
FLAT = ChannelConfig(model="flat")


# ---------------------------------------------------------------- law 2: the full test
def test_law2_matrix_names_every_topology_x_waveform_pair():
    """The table lists every scheme: numbers for the built ones, the
    milestone for the rest; nothing is silently left out."""
    keys = {s.key for s in MATRIX}
    assert keys == {(t, w) for t in TOPOLOGIES for w in WAVEFORMS}
    built = {s.key for s in MATRIX if s.status == "built"}
    # both topologies carry both be waveforms (topology A's upclocking changes only its digital
    # baseband, on the chip's own channels: 11ac 20 MHz x 32 = 640 MHz is past them, an n/a row);
    # the ay waveforms are topology B's (milestone 3; their rows since stage 2b)
    assert built == ({(t, w) for t in TOPOLOGIES for w in ("be", "be_upclocked")}
                     | {("upclock_zero_if", "ay_ofdm"), ("upclock_zero_if", "ay_sc")})
    assert set(WAVEFORMS_BUILT) == set(WAVEFORMS) and not compare.PENDING
    assert not [s for s in MATRIX if s.status == "pending"]
    beyond = [s for s in MATRIX if s.key == ("if_extender", "be_upclocked") and s.status == "n/a"]
    assert [s.label.split()[3] for s in beyond] == ["K=32"] and beyond[0].reason == compare.NOT_A_CHIP_CHANNEL
    for s in MATRIX:
        if s.status == "pending":
            assert "milestone" in s.reason and s.cfg is None
        elif s.status == "n/a":
            assert s.cfg is None
        else:
            assert s.cfg is not None and s.cfg.topology == s.topology and s.cfg.waveform == s.waveform
            LinkSim(s.cfg)
    # the ay rows on topology B run their own link; on topology A they are not a scheme at all
    for s in MATRIX:
        if s.status == "built" and s.waveform in ("ay_ofdm", "ay_sc"):
            assert s.topology == "upclock_zero_if" and type(LinkSim(s.cfg)).__name__ == "AyLinkSim"
        if s.key in {("if_extender", "ay_ofdm"), ("if_extender", "ay_sc")}:
            assert s.status == "n/a" and s.reason == compare.NOT_A_SCHEME


@pytest.mark.parametrize("scheme", MATRIX, ids=[s.label for s in MATRIX])
def test_law2_every_scheme_on_the_shared_frontend_reads_the_k1_evm_when_ideal(scheme):
    """Iron rule 2, the milestone-1 form: one ``Frontend60`` instance for
    every scheme; with ppm = 0, ideal LO, ideal PA (and converters / IQ /
    leakage off) each scheme's EVM is the K = 1 chain's within 0.1 dB — the
    K = 1 chain at the scheme's own oversampling (topology A's chip runs at
    4×, the LPF's group-delay share of the floor depends on it).  Topology A
    ideal is that chain with a transparent 60 GHz stage after it.  The ay
    waveforms have another numerology, so their anchor is their own: on the
    same ideal instance they read below −35 dB."""
    if scheme.status != "built":
        pytest.skip(scheme.reason)
    # the hardware is the instance, not the config: the ideal front end is
    # built once and every scheme runs on it
    fe = Frontend60.from_config(zero_if_60ghz(k=8).ideal())
    assert not fe.pa_enabled and not fe.converters_enabled and fe.lo.profile is None and not fe.tx_iq.enabled
    if scheme.waveform in ("ay_ofdm", "ay_sc"):
        sim = LinkSim(dc.replace(scheme.cfg.ideal(), channel=FLAT), frontend=fe)
        assert sim.frontend is fe and sim.frontend.eirp is fe.eirp and sim.frontend.lo is fe.lo
        assert sim.packet(None, np.random.default_rng(0)).rx.evm_db < -35
        return
    k1 = wifi7_chain_k1().ideal()
    k1 = dc.replace(k1, channel=FLAT, phy=dc.replace(k1.phy, oversampling=scheme.cfg.phy.oversampling))
    ref = evm_at(k1, None, n_packets=1, frontend=fe)["evm_db"]
    sim = LinkSim(dc.replace(scheme.cfg.ideal(), channel=FLAT), frontend=fe)
    assert sim.frontend is fe and sim.frontend.eirp is fe.eirp and sim.frontend.lo is fe.lo
    e = evm_at(dc.replace(scheme.cfg.ideal(), channel=FLAT), None, n_packets=1, frontend=fe)["evm_db"]
    assert abs(e - ref) < 0.1 and e < -35, (scheme.label, e, ref)


def test_law2_report_hands_one_instance_to_every_row_and_the_k1_row_is_the_anchor():
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    rep = compare.build(compare.scheme_matrix(ks=(1, 8)), fe, time_domain=True)
    assert rep["frontend_ids"]["frontend"] == id(fe) and rep["frontend_ids"]["eirp"] == id(fe.eirp)
    labels = [r["label"] for r in rep["rows"]]
    # rows: A be, A be_upclocked K=8 (the chip's 160 MHz channel), B be K=1, B be_upclocked K=1 / 8;
    # the two ay rows on topology B (their own list, the same instance); not a scheme: ay on topology A
    assert len(labels) == 5 and len(rep["ay_rows"]) == 2 and len(rep["pending"]) == 2 and len(rep["matrix"]) == 8
    assert all(r["frontend_id"] == id(fe) for r in rep["ay_rows"])
    assert all(p["status"] == "n/a" for p in rep["pending"])
    # the be rows carry their power at the calibrated cap too (what the ay rows are compared against);
    # where calibration does not move the cap it is the same report
    for r in rep["rows"]:
        assert (r["power_cal"] is None) == (r["rate_cal_mbps"] is None)
        if r["power_cal"] and r["max_mcs_cal"] == r["max_mcs"]:
            assert r["power_cal"] == r["power"]
        if r["power_cal"]:
            assert r["power_cal"]["bit_rate_bps"] == pytest.approx(r["rate_cal_mbps"] * 1e6)
    # the K = 1 chain row reads what evm_at reads for the same config on the same instance
    k1 = next(r for r in rep["rows"] if r["waveform"] == "be" and r["topology"] == "upclock_zero_if")
    e = evm_at(dc.replace(wifi7_chain_k1(), channel=FLAT), None, n_packets=1, frontend=fe)["evm_db"]
    assert k1["td_evm_db"] == pytest.approx(e, abs=1e-9)
    # the shared LO: the sub-7 row's phase-noise term equals the 60 GHz rows' (same profile instance)
    k60 = next(r for r in rep["rows"] if r["k"] == 1 and r["waveform"] == "be_upclocked")
    assert k1["terms_db"]["phase_noise"] == pytest.approx(k60["terms_db"]["phase_noise"])
    # and the bit-exact anchor of milestone 0 is untouched
    r = LinkSim(wifi7_baseline_k1(4)).packet(None, np.random.default_rng(0))
    assert r.rx.evm_db < -100


# ---------------------------------------------------------------- the rows
def test_rows_cross_check_and_the_uncaught_cfo_row_is_flagged():
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    rep = compare.build(compare.scheme_matrix(ks=(1, 8, 32)), fe, time_domain=True)
    by = {r["label"]: r for r in rep["rows"]}
    k1_60 = by["be_upclocked 11ac 20M K=1 @60.48 GHz"]
    assert not k1_60["cfo_captured"] and k1_60["verdict"] == "不能" and "CFO" in k1_60["reason"]
    assert k1_60["cfo_subcarriers"] == pytest.approx(2.4192e6 / 312.5e3, rel=1e-3)
    for c in rep["cross_checks"]:
        r = by[c["label"]]
        if r["cfo_captured"]:
            assert c["td_ok"] is True, c
            assert abs(c["budget_delta_db"]) < 1.0, c
        else:
            assert c["td_ok"] is None
    k8 = by["be_upclocked 11ac 20M K=8 @60.48 GHz"]
    # the measured PA since 2026-11-12 (ROADMAP C10): MCS3 at 208 Mb/s; the 11ad EM shape read MCS2, 156 Mb/s
    assert k8["cfo_captured"] and k8["max_mcs"] == 3 and k8["rate_mbps"] == pytest.approx(208, abs=1)
    pout = fe.psat_dbm - fe.obo_db
    # the EIRP column carries the preset's antenna gain since 2026-11-18 (assumed.preset_antenna)
    assert fe.antenna_gain_tx_dbi == spec.value("rx60.comm_asada2011")["antenna_gain_dbi"] > 0
    assert k8["eirp"]["ok"]
    assert k8["eirp"]["margin_avg_db"] == pytest.approx(fe.eirp.avg_dbm - pout - fe.antenna_gain_tx_dbi)
    k1_6 = by["be 11ac 20M K=1 @6 GHz (WiFi 7 chain)"]
    assert k1_6["eirp"] is None and k1_6["plan_ok"] is None
    # the EvmBudget's phase-noise convention is the optimistic one (no floor above 100 MHz, no 1–10 kHz)
    assert k8["evm_budget"]["pn_budget_db"] < k8["evm_budget"]["pn_ici_db"]
    assert 0 < k8["evm_budget"]["cpe_tracked_fraction"] < 1
    # IQcal uses example 03's measured residual at the row's bandwidth
    table = {float(k): float(v) for k, v in spec.value("derived.irr_after_cal_measured_db").items()}
    assert k8["irr_cal_db"] == table[160e6] and k8["irr_cal_measured_at_hz"] == 160e6
    k32 = by["be_upclocked 11ac 20M K=32 @60.48 GHz"]
    assert k32["max_mcs_cal"] >= k32["max_mcs"]
    # the decoder's cap: never below the conformance cap, priced at its own rate
    for r in rep["rows"]:
        assert r["dec_mcs"] is not None and r["dec_mcs"] >= r["max_mcs"] and r["dec_mcs_cal"] >= r["dec_mcs"]
        assert r["dec_rate_mbps"] >= r["rate_mbps"] and r["dec_penalty_db"] <= 3.03
        assert r["power_dec"]["pj_per_bit"] <= r["power"]["pj_per_bit"] * 1.001


def test_the_calibrated_reading_is_the_mean_of_its_packets_and_the_decoder_cap_stands_on_it():
    """ROADMAP A3 (2026-12-10): the calibrated chain is read over ``assumed.cal_td_packets`` packets
    and the decoder's cap is taken over that measured floor, next to the cap over the lookup."""
    from mmw60.frontend.grid import data_rate_bps, decoder_cap
    zero_if, as_built, stuck, wide = (
        "be_upclocked 11ac 20M K=4 @60.48 GHz", "be 11ac 20M IF extender @60.48 GHz",
        "be_upclocked 11ac 20M K=1 @60.48 GHz", "be_upclocked 11ac 20M K=32 @60.48 GHz")
    sch = [s for s in MATRIX if s.label in (zero_if, as_built, stuck, wide)]
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    by = {r["label"]: r for r in compare.build(sch, fe, time_domain=True)["rows"]}
    n = spec.value("assumed.cal_td_packets")
    assert n == compare.cal_td_packets() == 12 and spec.all_entries()["assumed.cal_td_packets"].source == "assumed"
    margin = spec.value("assumed.decoder_cap_margin_db")
    for lab in (zero_if, as_built, wide):
        r, cfg = by[lab], next(s.cfg for s in sch if s.label == lab)
        pk = np.array(r["td_cal_packets_db"])
        assert len(pk) == n and len(set(pk)) == n                  # twelve different packets, not one twelve times
        assert r["td_cal_evm_db"] == pytest.approx(10 * np.log10(np.mean(10 ** (pk / 10))), abs=1e-12)
        assert pk.min() < r["td_cal_evm_db"] < pk.max()
        # the decoder's cap over the measured floor: decoder_cap on that number, priced at its own rate
        # ... which is the reading plus the channel's tail beyond the GI, the one term a flat run cannot contain
        isi = r["terms_db"]["isi"]
        assert r["dec_floor_cal_td_db"] == compare.calibrated_decoder_floor_db(r["td_cal_evm_db"], isi)
        assert r["dec_floor_cal_td_db"] == pytest.approx(
            10 * np.log10(10 ** (r["td_cal_evm_db"] / 10) + 10 ** (isi / 10)), abs=1e-12)
        d = decoder_cap(r["dec_floor_cal_td_db"], cfg.phy.standard, cfg.phy.bandwidth_hz, margin)
        assert r["dec_mcs_cal_td_flat"] == decoder_cap(r["td_cal_evm_db"], cfg.phy.standard, cfg.phy.bandwidth_hz,
                                                       margin)["mcs"]
        assert (r["dec_mcs_cal_td"], r["dec_cal_td_next_margin_db"]) == (d["mcs"], d["next_margin_db"])
        assert tuple(r["dec_mcs_cal_td_range"]) == tuple(d["mcs_range"])
        assert r["dec_mcs_cal_td"] >= r["max_mcs_cal_td"]          # never below the conformance cap there
        # the PER mark beside it: example 18 part A swept these chains (2026-12-22), and MCS4 holds on each
        per = compare.per_checked_cap(lab, r["td_cal_evm_db"], r["dec_mcs_cal_td_flat"])
        assert per is not None and (per["mcs"], per["verdict"]) == (4, "holds") and per["over_line_db"] > 1.0
        assert (r["dec_mcs_cal_td_per"], r["dec_cal_td_per_margin_db"], r["dec_cal_td_per_margin_ci_db"],
                r["dec_cal_td_per_verdict"]) == (4, per["over_line_db"], per["over_line_ci_db"], "holds")
        rate = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, d["mcs"], cfg.upclocked().t_symbol_eff)
        assert r["dec_rate_cal_td_mbps"] == rate / 1e6 == r["power_dec_cal_td"]["bit_rate_bps"] / 1e6
        # not the lookup's: the two floors differ, so do the margins (measured -2.12 / -1.98 / -2.34 against
        # -1.90 / -2.22 / -2.38)
        assert r["dec_cal_td_next_margin_db"] != r["dec_cal_next_margin_db"]
        assert r["dec_cal_td_next_margin_db"] - r["dec_cal_next_margin_db"] == pytest.approx(
            r["floor_cal_db"] - r["dec_floor_cal_td_db"], abs=1e-9)
    z, a = by[zero_if], by[as_built]
    # measured 2026-12-10: -19.81 dB over 12 packets, the first one -19.22 and the worst of the twelve
    # (tools/diag_a3_readings_sign.py reads the same numbers)
    assert z["td_cal_evm_db"] == pytest.approx(-19.81, abs=0.02)
    assert z["td_cal_packets_db"][0] == max(z["td_cal_packets_db"]) == pytest.approx(-19.22, abs=0.02)
    assert (z["td_cal_source"], a["td_cal_source"]) == ("run_cal_at", "chip_as_built")
    # topology A's chip is calibrated as it is built: its first packet is the uncalibrated column's reading,
    # and that column still reads one packet, the same one a one-packet run returns
    assert a["td_cal_packets_db"][0] == a["td_evm_db"]
    for lab in (zero_if, as_built):
        cfg = next(s.cfg for s in sch if s.label == lab)
        assert by[lab]["td_evm_db"] == evm_at(dc.replace(cfg, channel=FLAT), None, n_packets=1, frontend=fe)["evm_db"]
    # a row whose CFO is not caught has a reading and no cap on it
    s_ = by[stuck]
    assert s_["td_cal_evm_db"] > 0 and len(s_["td_cal_packets_db"]) == n and not s_["cfo_captured"]
    assert s_["dec_mcs_cal_td"] is None and s_["dec_cal_td_next_margin_db"] is None and s_["power_dec_cal_td"] is None
    assert s_["dec_floor_cal_td_db"] is None and s_["dec_mcs_cal_td_flat"] is None
    # the term in numbers: nothing where it is absent or far down, 1.2 dB of floor where it is -25.9 dB (2.56 GHz)
    tail = compare.calibrated_decoder_floor_db
    assert tail(-20.80, None) == tail(-20.80, -np.inf) == -20.80
    assert tail(-20.80, -134.5) == pytest.approx(-20.80, abs=1e-9)
    assert tail(-20.80, -25.92) == pytest.approx(-19.64, abs=0.005)
    # on the 640 MHz row the tail is in the floor the cap stands on: -20.74 read, -19.59 asked about (measured)
    w = by[wide]
    assert w["terms_db"]["isi"] == pytest.approx(-25.92, abs=0.01)
    assert w["td_cal_evm_db"] == pytest.approx(-20.74, abs=0.03)
    assert w["dec_floor_cal_td_db"] == pytest.approx(-19.59, abs=0.03)
    assert w["dec_floor_cal_td_db"] - w["td_cal_evm_db"] == pytest.approx(1.15, abs=0.02)
    # without the time-domain run there is no measured floor and nothing built on it
    ana = compare.build([s for s in sch if s.label == zero_if], fe, time_domain=False)["rows"][0]
    for f in ("td_cal_evm_db", "td_cal_packets_db", "dec_floor_cal_td_db", "dec_mcs_cal_td", "dec_mcs_cal_td_flat",
              "dec_mcs_cal_td_range", "dec_cal_td_next_margin_db", "dec_rate_cal_td_mbps", "power_dec_cal_td",
              "dec_mcs_cal_td_per", "dec_cal_td_per_margin_db", "dec_cal_td_per_margin_ci_db",
              "dec_cal_td_per_verdict"):
        assert ana[f] is None, f


def test_measured_irr_lookup_takes_the_largest_bandwidth_not_above():
    table = {float(k): float(v) for k, v in spec.value("derived.irr_after_cal_measured_db").items()}
    assert sorted(table) == [20e6, 80e6, 160e6, 320e6, 640e6, 2560e6]
    assert compare.measured_irr_after_cal_db(160e6) == (table[160e6], 160e6)
    assert compare.measured_irr_after_cal_db(200e6) == (table[160e6], 160e6)
    assert compare.measured_irr_after_cal_db(10e6) == (table[20e6], 20e6)
    assert compare.measured_irr_after_cal_db(5.12e9) == (table[2560e6], 2560e6)
    # the table is example 03's own tx_iq / rx_iq readings (the smaller of the two per bandwidth)
    text = (REPO / "examples" / "expected" / "03_calibration_at_k.txt").read_text(encoding="utf-8")
    rows = {ln.split()[0]: ln for ln in text.splitlines() if ln.startswith(("tx_iq ", "rx_iq "))}
    for col, bw in enumerate(sorted(table)):
        cells = [float(rows[name].split()[2 + 2 * col]) for name in ("tx_iq", "rx_iq")]
        assert min(cells) == table[bw], (bw, cells)


def test_markdown_lists_every_scheme_and_json_round_trips(tmp_path):
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    sch = compare.scheme_matrix(ks=(8,))
    rep = compare.build(sch, fe, time_domain=False)
    md = compare.to_markdown(rep)
    for s in sch:
        assert s.label in md
    assert "802.11ay rows" in md and "IF extender" in md
    json.loads(json.dumps(compare.report_json(rep), default=str))


# ---------------------------------------------------------------- power model
def test_power_model_bookkeeping_matches_its_coefficients():
    cfg = zero_if_60ghz(k=8)
    fe = Frontend60.from_config(cfg)
    k = PowerCoefficients.from_spec()
    rep = power_report(cfg, fe, 156e6, k)
    names = [b.name for b in rep.blocks]
    assert names == ["pa", "lo", "converters", "fft", "decoder"]
    # no predistorter in the floor (the 60 GHz PA is taken without one), so none is paid for (ROADMAP C8)
    assert NO_MMW_DPD in rep.omitted
    assert rep.total_w == pytest.approx(sum(b.watts for b in rep.blocks))
    assert rep.pj_per_bit == pytest.approx(rep.total_w / 156e6 * 1e12)
    phy = cfg.upclocked()
    enob = fe.converters.enob(phy.fs_eff)
    # the Walden figure is read, not written here (70.815 fJ since spec_sources 0.5.0; 70 before)
    assert k.walden_fom_j == pytest.approx(spec.value("adc_survey.walden_fom_fj") * 1e-15)
    assert rep.watts("converters") == pytest.approx(4 * k.walden_fom_j * 2 ** enob * phy.fs_eff)
    assert rep.watts("lo") == pytest.approx(2 * 40e-3)
    # one more ENOB bit doubles the converters (Walden), the digital blocks follow the node scale
    rep7 = power_report(cfg, fe, 156e6, k.with_(node_scale=0.175))
    assert rep7.watts("fft") == pytest.approx(0.175 * rep.watts("fft"))
    assert rep7.watts("converters") == rep.watts("converters") and rep7.watts("pa") == rep.watts("pa")
    fe_more = dc.replace(fe, converters=dc.replace(fe.converters, enob_ref=fe.converters.enob_ref + 1))
    assert power_report(cfg, fe_more, 156e6, k).watts("converters") == pytest.approx(2 * rep.watts("converters"))
    # the 11be base has the LDPC decoder block (min-sum ops per info bit at the max iterations)
    be = zero_if_60ghz(k=8, standard="11be", bandwidth_hz=80e6)
    r_be = power_report(be, fe, 1e9, k)
    dec = next(b for b in r_be.blocks if b.name == "decoder")
    assert "LDPC" in dec.note and r_be.omitted == (NO_MMW_DPD,)
    from mmw60.phy.eht import ldpc_decoder_ops_per_info_bit
    assert dec.watts == pytest.approx(ldpc_decoder_ops_per_info_bit("1/2") * k.add_j() * 1e9)
    # the EVM-only 11ac 40 MHz base has none and says so
    r40 = power_report(zero_if_60ghz(k=8, standard="11ac", bandwidth_hz=40e6), fe, 1e9, k)
    assert "decoder" not in [b.name for b in r40.blocks] and any("decoder" in o for o in r40.omitted)
    # ideal PA: no PA and no DPD block
    r_ideal = power_report(cfg.ideal(), Frontend60.from_config(cfg.ideal()), 156e6, k)
    assert {b.name for b in r_ideal.blocks} == {"lo", "fft", "decoder"}
    assert "class-B" in rep.blocks[0].note and rep.table().count("pJ/b") == len(rep.blocks) + 1


def test_pa_pae_knob_flows_from_config_to_the_shared_pa():
    cfg = zero_if_60ghz(k=8)
    pick = spec.value("assumed.pa60_surveyed_pick")
    assert cfg.frontend.pa_pae_max == spec.value(pick["source"])["pae_peak"]
    fe = Frontend60.from_config(dc.replace(cfg, frontend=dc.replace(cfg.frontend, pa_pae_max=0.3)))
    assert fe.scaled_pa().pae_max == 0.3
    assert fe.scaled_pa().pae(fe.psat_dbm) == pytest.approx(0.3)
    assert fe.scaled_pa().pae(fe.psat_dbm - 6.0) == pytest.approx(0.15, abs=1e-3)


def test_sensitivity_runs_every_knob_and_the_back_off_moves_the_cap():
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    sch = compare.scheme_matrix(ks=(8, 32))
    sens = compare.sensitivity(sch, fe)
    names = {e["knob"] for e in sens["knobs"]}
    assert names == {k["name"] for k in compare.sensitivity_knobs()} and len(names) == 8
    margin = [e for e in sens["knobs"] if e["knob"] == "decoder-cap margin"]
    assert [e["value"] for e in margin] == [1.0, 6.0] and not any(e["mcs_moved"] for e in margin)
    assert any(e["dec_mcs_moved"] for e in margin), "1 / 6 dB of margin must move a decoder cap"
    assert set(sens["base"]["dec_mcs"]) == set(sens["base"]["mcs"])
    obo = [e for e in sens["knobs"] if e["knob"] == "PA back-off"]
    assert any(e["mcs_moved"] for e in obo), "±2 dB of back-off must move a PA-limited MCS cap"
    irr = next(e for e in sens["knobs"] if e["knob"] == "calibrated IRR")
    assert irr["value"] == 45.0
    walden = [e for e in sens["knobs"] if e["knob"] == "Walden FoM"]
    assert walden[0]["pj_ratio_max"] < 1 < walden[1]["pj_ratio_min"]
    assert "ranking" in sens["base"] and compare.sensitivity_markdown(sens).count("|") > 20


# ---------------------------------------------------------------- LO models
def test_lo_profile_models_load_scale_and_refuse_bad_input():
    pz = make_profile(PhaseNoiseConfig(), 60e9)
    assert isinstance(pz, PoleZeroPhase) and pz.psd0_dbchz == -93.0
    assert make_profile(PhaseNoiseConfig(model="wifitrx_wifi7"), 6e9) is DEFAULT_WIFI7_LO_PROFILE
    assert make_profile(PhaseNoiseConfig(apply="off"), 60e9) is None
    prof = load_clock_profile("bench_wu19_spll_frac_52m_6p253g.yaml")
    assert prof["f0_hz"] == pytest.approx(spec.value("survey.clock_profile_wu19")["f0_hz"], rel=1e-6)
    assert prof["multiply_by"] == 1 and prof["floor_dbchz"] is None
    f = np.array([1e4, 1e6, 1e8])
    at_f0 = profile_at_carrier(prof, prof["f0_hz"]).psd(f)
    at_60 = profile_at_carrier(prof, 8 * prof["f0_hz"]).psd(f)
    assert np.allclose(10 * np.log10(at_60 / at_f0), 20 * np.log10(8))
    with pytest.raises(ValueError, match="profile_path"):
        Mmw60Config(lo=LoConfig(phase_noise=PhaseNoiseConfig(model="profile")))
    with pytest.raises(ValueError, match="phase_noise.model"):
        Mmw60Config(lo=LoConfig(phase_noise=PhaseNoiseConfig(model="leeson")))
    assert set(PN_MODELS) == {"pole_zero", "wifitrx_wifi7", "profile", "off"}
    x10 = spec.value("survey.clock_profile_wu19_x10")
    cfg = dc.replace(zero_if_60ghz(k=8), lo=LoConfig(phase_noise=PhaseNoiseConfig(
        model="profile", profile_path=x10["file"])))
    fe = Frontend60.from_config(cfg)
    assert fe.describe()["lo_profile"].startswith("profile:") and -40 < fe.lo.ipn_dbc() < -25
    assert LinkSim(cfg).describe()["frontend"]["lo_profile"] == fe.describe()["lo_profile"]


def test_lo_profile_is_an_integer_multiplier_or_refused(tmp_path):
    """pll_simulator#71: only an integer f_c / f0 is a multiplier that can be
    built; a file that already went through pllsim's xN block (its floor
    included) is used at its own carrier only."""
    x10 = spec.value("survey.clock_profile_wu19_x10")
    floors = {}
    for name in (x10["file"], *x10["sensitivity_files"]):
        p = load_clock_profile(name)
        assert p["multiply_by"] == x10["multiply_by"] == 10
        assert p["f0_hz"] == pytest.approx(x10["f0_hz"]) and p["f_in_hz"] == pytest.approx(x10["f_in_hz"])
        assert p["spur_rejection_db"] == spec.value("assumed.lo_multiplier_spur_rejection_db")
        assert_exported_at_the_cited_commit(p, "survey.clock_profile_wu19_x10")
        floors[p["floor_dbchz"]] = profile_at_carrier(p, 60.48e9)
    base = load_clock_profile(x10["file"])
    assert base["floor_dbchz"] == spec.value("assumed.lo_multiplier_floor_dbchz")
    assert sorted(floors) == [-160.0, -150.0, -140.0, -130.0]
    # the profile is used as written (no second shift), and a higher floor only raises the far-out PSD
    ssb = 10 * np.log10(floors[-150.0].psd(np.array(base["f_hz"])) / 2)        # psd() is S_phi = 2 L(f)
    assert np.allclose(ssb, base["l_dbc_hz"])
    far = [10 * np.log10(floors[f].psd(np.array([1e9]))[0]) for f in sorted(floors)]
    assert far == sorted(far) and far[-1] - far[0] > 3.0
    close = [10 * np.log10(floors[f].psd(np.array([1e5]))[0]) for f in sorted(floors)]
    assert max(close) - min(close) < 0.01
    for carrier in (54.0e9, 2 * 60.48e9, 73.44e9):
        with pytest.raises(ValueError, match="integer multiple|already multiplied"):
            profile_at_carrier(base, carrier)
    raw = load_clock_profile(spec.value("survey.clock_profile_wu19")["file"])
    with pytest.raises(ValueError, match="not an integer multiple"):
        profile_at_carrier(raw, 60.48e9)                     # x9.672: the row the table used to carry
    with pytest.raises(ValueError, match="not an integer multiple"):
        profile_at_carrier(raw, raw["f0_hz"] / 2)            # a divider is not modelled either
    assert profile_ratio(raw, 9 * raw["f0_hz"]) == 9
    bad = tmp_path / "bad.yaml"
    text = Path(base["path"]).read_text(encoding="utf-8")
    bad.write_text(text.replace("multiply_by: 10", "multiply_by: 9"), encoding="utf-8")
    assert "multiply_by: 9" in bad.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="is not f0_hz"):
        load_clock_profile(bad)
    bad.write_text("\n".join(ln for ln in text.splitlines() if not ln.startswith("floor_dbchz")), encoding="utf-8")
    assert "floor_dbchz" not in yaml.safe_load(bad.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="must state 'floor_dbchz'"):
        load_clock_profile(bad)
    with pytest.raises(ValueError, match="integer multiple"):
        Frontend60.from_config(dc.replace(if_extender_60ghz(mcs=4, carrier_hz=62.64e9), lo=LoConfig(
            phase_noise=PhaseNoiseConfig(model="profile", profile_path=x10["file"]))))


def test_wifi7_chain_k1_preset_is_the_zero_if_chain_at_1x_with_the_wifi7_lo():
    c = wifi7_chain_k1()
    assert c.upclock_k == 1 and c.waveform == "be" and c.carrier_hz == 6e9
    assert c.frontend.model == "zero_if_chain" and c.frontend.converters.enabled and c.frontend.iq.enabled
    assert c.lo.phase_noise.model == "wifitrx_wifi7"
    assert c.cfo_hz == pytest.approx(40e-6 * 6e9)
    assert Frontend60.from_config(c).describe()["lo_profile"] == "wifi7_lo"


# ---------------------------------------------------------------- the command line
def test_budget_report_cli_writes_markdown_and_json(tmp_path):
    sys.path.insert(0, str(REPO / "tools"))
    import budget_report
    md, js = tmp_path / "t.md", tmp_path / "t.json"
    assert budget_report.main(["--k", "1,8", "--no-time-domain", "-o", str(md), "--json", str(js)]) == 0
    text = md.read_text(encoding="utf-8")
    assert "be_upclocked 11ac 20M K=8 @60.48 GHz" in text and "pending or n/a" in text and "pJ/bit" in text
    d = json.loads(js.read_text(encoding="utf-8"))
    assert len(d["rows"]) == 5 and len(d["ay_rows"]) == 2 and len(d["pending"]) == 2 and "_rows" not in d
    assert "802.11ay rows" in text
    with pytest.raises(ValueError, match="unique"):
        compare.build(compare.scheme_matrix(ks=(8, 8)), time_domain=False)
    # no front end is guessed from the rows (2026-12-22): the first row's config is topology A's, and a
    # front end built from it is not the one any table uses
    with pytest.raises(ValueError, match="needs the front end every row shares"):
        compare.build(compare.scheme_matrix(ks=(8,)), time_domain=False)
    assert budget_report.parse_base("11be:80e6") == ("11be", 80e6)
