"""The comparison table (同台表): every scheme — topology × waveform — on one
front end, one LO chain, one channel, one EIRP ceiling (iron rule 2), with
the K = 1 baseline row, and its budget report (d2d_link's ``report`` method).

``scheme_matrix`` names **every** cell of ``TOPOLOGIES × WAVEFORMS``: the
built ones get a config and numbers (topology B's two waveforms; topology A
with the WiFi 7 waveform, ``mmw60.ifext``), the unbuilt ones a row that says
which milestone brings them (802.11ay: milestone 3) or that the pair is not
a scheme (A keeps the waveform; ay is B's hardware).
A table that silently left a scheme out would not be the comparison the
rules ask for, so ``tests/test_compare.py`` checks the matrix is complete.

Per built row, all from the same objects (``Frontend60`` built once and
handed to every ``LinkSim``):

- numerology after upclocking, the CFO in Hz and in subcarriers and whether
  the L-STF range catches it;
- the analytic EVM floor and its terms (``frontend/grid.py``), the MCS it
  allows, the same with the IQ image at the residual example 03 **measured**
  after calibration (``derived.irr_after_cal_measured_db``), the data rate
  and spectral efficiency at the cap;
- the time-domain EVM of the same cell on the wifitrx chain (flat channel,
  no noise) — the cross-check of the analytic floor;
- wifitrx's own ``EvmBudget`` fed the same terms (the "对账" of ROADMAP A3):
  it integrates the LO over 10 kHz – 100 MHz and removes the per-symbol
  CPE share, this library integrates the ICI weight up to fs_eff / 2; the
  two phase-noise terms are printed side by side and their gap explained;
- the PA operating point against the shared EIRP ceiling (57–71 GHz rows);
- the power blocks of :mod:`mmw60.power` per bit at the cap.

``sensitivity`` reruns the analytic side with every coefficient and
assumption the column leans on at its range ends and lists which rows'
MCS cap or pJ/bit ranking move (d2d's "which guesses decide the verdict").
"""
from __future__ import annotations

import dataclasses as dc
import math
from dataclasses import dataclass, field

import numpy as np

from . import spec
from .config import (AY_WAVEFORMS, TOPOLOGIES, WAVEFORMS, ChannelConfig, Mmw60Config, if_extender_60ghz, ifext_chip_channels_hz,
                     wifi7_chain_k1, zero_if_60ghz)
from .frontend.frontend import Frontend60
from .frontend.grid import (REASON_ZH, analytic_floors, data_rate_bps, decoder_cap, decoder_floor_db,
                            format_cap, max_mcs_for_floor, pa_isolated_evm_db)
from .power import PowerCoefficients, PowerReport, power_report
from .vendor.wifitrx.impairments.phase_noise import cpe_partition
from .vendor.wifitrx.link.evm_budget import PN_BAND_HZ, EvmBudget

#: why a (topology, waveform) cell has no numbers yet
#: the two 802.11ay rows are built since milestone 3 stage 2b (``evaluate_ay``); nothing is pending
PENDING: dict = {}
NOT_A_SCHEME = ("n/a: the ay waveforms are topology B's hardware; topology A's chip makes WiFi 7 numerologies "
                "only, up to its widest channel")
NOT_A_CHIP_CHANNEL = ("n/a: topology A upclocks only the digital baseband, so K x base bandwidth must be one of the "
                      "chip's channels (<= 320 MHz; assumed.ifext_upclock)")


@dataclass
class Scheme:
    label: str
    topology: str
    waveform: str
    cfg: Mmw60Config | None = None
    status: str = "built"            # built | pending | n/a
    reason: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.topology, self.waveform)


def scheme_matrix(ks=(1, 4, 8, 16, 32), standard: str = "11ac", bandwidth_hz: float = 20e6,
                  carrier_hz: float = 60.48e9, k1_carrier_hz: float = 6.0e9, mcs: int = 0) -> list[Scheme]:
    """One ``Scheme`` per built configuration plus one per unbuilt cell, so
    that every ``(topology, waveform)`` pair appears at least once."""
    rows: list[Scheme] = []
    for topo in TOPOLOGIES:
        for wf in WAVEFORMS:
            if (topo, wf) == ("upclock_zero_if", "be"):
                cfg = wifi7_chain_k1(mcs=mcs, standard=standard, bandwidth_hz=bandwidth_hz, carrier_hz=k1_carrier_hz)
                rows.append(Scheme(f"be {standard} {bandwidth_hz / 1e6:g}M K=1 @{k1_carrier_hz / 1e9:g} GHz (WiFi 7 chain)",
                                   topo, wf, cfg))
            elif (topo, wf) == ("upclock_zero_if", "be_upclocked"):
                for k in ks:
                    cfg = zero_if_60ghz(k=k, mcs=mcs, standard=standard, bandwidth_hz=bandwidth_hz, carrier_hz=carrier_hz)
                    rows.append(Scheme(f"be_upclocked {standard} {bandwidth_hz / 1e6:g}M K={k} @{carrier_hz / 1e9:g} GHz",
                                       topo, wf, cfg))
            elif (topo, wf) == ("if_extender", "be"):
                cfg = if_extender_60ghz(mcs=mcs, standard=standard, bandwidth_hz=bandwidth_hz, carrier_hz=carrier_hz)
                rows.append(Scheme(f"be {standard} {bandwidth_hz / 1e6:g}M IF extender @{carrier_hz / 1e9:g} GHz",
                                   topo, wf, cfg))
            elif (topo, wf) == ("if_extender", "be_upclocked"):
                # the chip's analog on its native channel K x base, the digital at K x (K = 1 is the 'be' row)
                chans = ifext_chip_channels_hz()
                for k in (k for k in ks if k > 1):
                    lab = f"be_upclocked {standard} {bandwidth_hz / 1e6:g}M K={k} IF extender @{carrier_hz / 1e9:g} GHz"
                    if k * bandwidth_hz in chans:
                        cfg = if_extender_60ghz(mcs=mcs, standard=standard, bandwidth_hz=bandwidth_hz,
                                                carrier_hz=carrier_hz, k=k)
                        rows.append(Scheme(lab, topo, wf, cfg))
                    else:
                        rows.append(Scheme(lab, topo, wf, None, "n/a", NOT_A_CHIP_CHANNEL))
                if not any(r.key == (topo, wf) for r in rows):
                    rows.append(Scheme(f"{wf} on {topo}", topo, wf, None, "n/a", NOT_A_CHIP_CHANNEL))
            elif topo == "upclock_zero_if" and wf in ("ay_ofdm", "ay_sc"):
                from .config import ay_60ghz
                cfg = ay_60ghz(wf, carrier_hz=carrier_hz)
                rows.append(Scheme(f"{wf} EDMG channel {_ay_channel(carrier_hz)} @{carrier_hz / 1e9:g} GHz", topo, wf, cfg))
            elif (topo, wf) in PENDING:
                rows.append(Scheme(f"{wf} on {topo}", topo, wf, None, "pending", PENDING[(topo, wf)]))
            else:
                rows.append(Scheme(f"{wf} on {topo}", topo, wf, None, "n/a", NOT_A_SCHEME))
    return rows


def _ay_channel(carrier_hz: float) -> int:
    from .ay import edmg
    return edmg.channel_of(carrier_hz)


def evaluate_ay(s: Scheme, fe: Frontend60, coeffs: PowerCoefficients | None = None, cal=None) -> dict:
    """One 802.11ay row (milestone 3, EVM only): no analytic floor — the
    time-domain EVM of the waveform on the shared front end, raw and on the
    chains wifitrx's sequence calibrated at the preset back-off (iron rule 4;
    ``calcheck.run_cal_ay``, ``cal`` lets both ay rows share one run: the
    same chain).  The floor is read per payload constellation (the highest
    MCS of each), and the conformance cap is the passing MCS with the
    highest rate (``ay.edmg``) under the be rows' rule: the floor
    ``assumed.mcs_evm_margin_db`` under the MCS's TX EVM limit (iron rule 2:
    one reading for every row); ``cap_cal_at_limit`` is the cap with no
    margin, example 15's reading.  pJ/bit at both caps; the decoder is not
    counted (EVM only)."""
    import copy

    from .ay import edmg
    from .calcheck import run_cal_ay
    from .sim.link import LinkSim
    cfg = dc.replace(s.cfg, channel=ChannelConfig(model="flat"))
    wf = cfg.waveform
    run = cal if cal is not None else run_cal_ay(fe, cfg)
    table = edmg.mcs_table(wf)
    rep_mcs = {}
    for e in table:
        rep_mcs[e.tone_order] = max(rep_mcs.get(e.tone_order, 0), e.mcs)

    def floor(m, chains):
        c = dc.replace(cfg, ay=dc.replace(cfg.ay, mcs=m))
        sim = LinkSim(c, frontend=fe, chains=None if chains is None else copy.deepcopy(chains))
        rng = np.random.default_rng(cfg.seed)
        return float(sim.packet(None, rng).rx.evm_db)

    raw = {o: floor(m, None) for o, m in sorted(rep_mcs.items())}
    cald = {o: floor(m, run.chains[:2]) for o, m in sorted(rep_mcs.items())}

    margin = float(spec.value("assumed.mcs_evm_margin_db"))

    def cap(fl, m=margin):
        ok = [e for e in table if fl[e.tone_order] <= e.evm_limit_db - m]
        return max(ok, key=lambda e: (e.rate_bps(cfg.ay.gi), e.mcs)) if ok else None

    c_raw, c_cal, c_lim = cap(raw), cap(cald), cap(cald, 0.0)
    sim = LinkSim(cfg, frontend=fe)
    phy = sim.phy
    dec_margin = float(spec.value("assumed.decoder_cap_margin_db"))

    def dec_cap(fl):
        """The decoder's cap, the be rows' rule (``decoder_cap``) and the array layer's
        (``arraylink.ay_array_budget``): the fastest MCS whose floor sits the margin under the noise
        its measured threshold tolerates.  No conformance condition."""
        ok = []
        for e in table:
            t, _ = edmg.threshold_db(wf, e.mcs, phy.occupied_bw_hz)
            if t is not None and -fl[e.tone_order] >= t + dec_margin:
                ok.append(e)
        return max(ok, key=lambda e: (e.rate_bps(cfg.ay.gi), e.mcs)) if ok else None
    d_raw, d_cal = dec_cap(raw), dec_cap(cald)
    unit_s = (phy.num.symbol_samples / phy.num.fs_hz if wf == "ay_ofdm" else phy.num.block / phy.num.fs_hz)
    stf_range = phy.native_fs / (2 * sim.stf_period)
    out = {"label": s.label, "topology": s.topology, "waveform": wf, "channel": phy.channel, "gi": cfg.ay.gi,
           "fs_eff_hz": phy.fs_eff, "bw_eff_hz": phy.bandwidth_eff, "occupied_bw_hz": phy.occupied_bw_hz,
           "unit_s": unit_s, "scs_hz": phy.num.scs_hz if wf == "ay_ofdm" else None,
           "cfo_hz": cfg.cfo_hz, "stf_range_hz": stf_range, "cfo_captured": abs(cfg.cfo_hz) < stf_range,
           "floor_raw_db": raw, "floor_cal_db": cald,
           "cap_raw": None if c_raw is None else c_raw.mcs, "cap_cal": None if c_cal is None else c_cal.mcs,
           "rate_raw_mbps": None if c_raw is None else c_raw.rate_bps(cfg.ay.gi) / 1e6,
           "rate_cal_mbps": None if c_cal is None else c_cal.rate_bps(cfg.ay.gi) / 1e6,
           "cap_margin_db": margin, "cap_cal_at_limit": None if c_lim is None else c_lim.mcs,
           "rate_cal_at_limit_mbps": None if c_lim is None else c_lim.rate_bps(cfg.ay.gi) / 1e6,
           "cal_irr_db": min(r.value for r in run.rows if r.step in ("tx_iq", "rx_iq") and r.value is not None),
           "cal_lo_leak_dbc": next((r.value for r in run.rows if r.step == "tx_lo_leak_loopback"), None),
           "pout_dbm": sim.pout_dbm, "eirp": None, "power_raw": None, "power_cal": None, "frontend_id": id(sim.frontend),
           # the decoder's cap (uncalibrated chain, calibrated chain), its rate, and the power blocks there
           "dec_margin_db": dec_margin,
           "dec_mcs": None if d_raw is None else d_raw.mcs, "dec_mcs_cal": None if d_cal is None else d_cal.mcs,
           "dec_rate_mbps": None if d_raw is None else d_raw.rate_bps(cfg.ay.gi) / 1e6,
           "dec_rate_cal_mbps": None if d_cal is None else d_cal.rate_bps(cfg.ay.gi) / 1e6,
           "power_dec": None, "power_dec_cal": None,
           # the calibrated decoder cap as the stored PER check reads it (example 18 part B), beside the
           # column, as on the be rows: None wherever this is not the chain that was checked
           "dec_mcs_cal_per": None, "dec_rate_cal_per_mbps": None, "dec_cal_per_verdict": None,
           "dec_cal_per_margin_db": None, "dec_cal_per_margin_ci_db": None, "dec_cal_per_lost": None}
    per = ay_per_checked_cap(s.label, out["dec_mcs_cal"], None if d_cal is None else cald[d_cal.tone_order], dec_margin)
    if per is not None:
        out.update(dec_mcs_cal_per=per["mcs"], dec_rate_cal_per_mbps=per["rate_mbps"],
                   dec_cal_per_verdict=per["verdict"], dec_cal_per_margin_db=per["over_line_db"],
                   dec_cal_per_margin_ci_db=None if per["over_line_ci_db"] is None else list(per["over_line_ci_db"]),
                   dec_cal_per_lost=[per["lost"], per["packets"]])
    if fe.eirp is not None and fe.pa_enabled:
        out["eirp"] = fe.eirp.check(fe.target_pout_dbm(), fe.antenna_gain_dbi)
    for key, c in (("power_raw", c_raw), ("power_cal", c_cal), ("power_dec", d_raw), ("power_dec_cal", d_cal)):
        if c is not None:
            out[key] = power_report(cfg, fe, c.rate_bps(cfg.ay.gi), coeffs, phy).as_dict()
    return out


def measured_irr_after_cal_db(bw_eff_hz: float, table: dict | None = None) -> tuple[float, float]:
    """Example 03's calibrated IRR at the largest measured bandwidth not
    above ``bw_eff_hz`` (the residual only gets worse with bandwidth);
    returns (irr_db, bandwidth it was measured at).  ``table`` is another
    calibration's result in the same form (bandwidth in Hz -> IRR in dB:
    ``calcheck.irr_after_cal``); the default is the accepted one,
    ``derived.irr_after_cal_measured_db``."""
    table = {float(k): float(v) for k, v in
             (spec.value("derived.irr_after_cal_measured_db") if table is None else table).items()}
    below = [b for b in table if b <= bw_eff_hz * (1 + 1e-9)]
    b = max(below) if below else min(table)
    return table[b], b


# ------------------------------------------------------------------ one row
@dataclass
class Row:
    scheme: Scheme
    k: int
    standard: str
    base_bw_hz: float
    bw_eff_hz: float
    fs_eff_hz: float
    scs_eff_hz: float
    t_symbol_eff_s: float
    carrier_hz: float
    cfo_hz: float
    cfo_subcarriers: float
    cfo_captured: bool
    stf_capture_hz: float
    terms_db: dict
    floor_db: float
    dominant: str | None
    max_mcs: int | None
    irr_cal_db: float
    irr_cal_measured_at_hz: float
    floor_cal_db: float
    max_mcs_cal: int | None
    rate_mbps: float | None
    rate_cal_mbps: float | None
    bits_per_s_per_hz: float | None
    plan_ok: bool | None            # None = sub-7 carrier, the 57–71 GHz plan does not apply
    verdict: str
    reason: str
    #: the verdict as a flag: the uncalibrated chain carries data (the CFO is caught, the frequency
    #: plan holds and the floor reaches an MCS).  A row that is not usable still carries the numbers
    #: its analytic side gives; a page ranks it after the usable ones
    usable: bool = True
    #: the same question on the calibrated chain (the CFO is caught, the plan holds and the calibrated
    #: floor reaches an MCS): a row whose raw IQ image blocks every MCS can be the fastest once calibrated
    usable_cal: bool = True
    td_evm_db: float | None = None
    evm_budget: dict = field(default_factory=dict)
    eirp: dict | None = None
    power: dict | None = None
    #: the power blocks at the calibrated cap (``max_mcs_cal``): the reading the 802.11ay rows,
    #: whose uncalibrated chain reaches no MCS, are compared against (section 1b of example 04)
    power_cal: dict | None = None
    pout_dbm: float | None = None
    #: the decoder's cap (``frontend/grid.py::decoder_cap``): uncalibrated, at
    #: the calibrated IRR, the SNR it needs there and what the floor costs
    dec_mcs: int | None = None
    dec_mcs_cal: int | None = None
    dec_required_snr_db: float | None = None
    dec_penalty_db: float | None = None
    dec_rate_mbps: float | None = None
    dec_rate_cal_mbps: float | None = None
    power_dec: dict | None = None
    power_dec_cal: dict | None = None       # the power blocks at the calibrated decoder cap (``dec_mcs_cal``)
    dec_floor_db: float | None = None       # analytic floor, or the time-domain EVM when that reads worse
    #: the decoder caps at the two ends of the threshold intervals and the margin to the
    #: next MCS line (``decoder_cap``'s ``mcs_range`` / ``next_margin_db``; ROADMAP C6)
    dec_mcs_range: tuple | None = None
    dec_next_margin_db: float | None = None
    dec_mcs_cal_range: tuple | None = None
    dec_cal_next_margin_db: float | None = None
    #: the calibrated chain read the way the 802.11ay rows are (ROADMAP A3, 2026-12-05): the row's
    #: waveform, flat, no noise, on chains wifitrx's sequence calibrated at the preset back-off
    #: (``calcheck.run_cal_at``, no DPD: the floor takes the PA without predistortion); topology A's
    #: chip is calibrated as its chains are built, so its reading is ``td_evm_db``.  Time-domain only
    #: (None without it).  The ``*_cal`` fields above stay the lookup: the analytic sum with example
    #: 03's measured IRR, the comparison column
    #: Since 2026-12-10 the reading is the mean over ``assumed.cal_td_packets`` packets
    #: (``td_cal_packets_db`` keeps each one): a single packet scatters by 0.5-0.9 dB on a 56-tone base
    td_cal_evm_db: float | None = None
    td_cal_packets_db: list | None = None
    td_cal_source: str | None = None
    td_cal_irr_db: float | None = None          # min(tx_iq, rx_iq) of that run (zero-IF rows)
    max_mcs_cal_td: int | None = None
    rate_cal_td_mbps: float | None = None
    power_cal_td: dict | None = None
    usable_cal_td: bool | None = None
    #: the decoder's cap over that measured floor, its range and margin to the next MCS, the rate and
    #: the power blocks there.  The floor the decoder is asked about (``dec_floor_cal_td_db``) is the
    #: measured reading plus the one term a flat run cannot contain, the channel's tail beyond the GI
    #: (``calibrated_decoder_floor_db``); ``dec_mcs_cal_td_flat`` is the cap without that term, the
    #: sensitivity to adding it.  ``dec_mcs_cal`` stays the cap over the looked-up analytic floor,
    #: the comparison column
    dec_floor_cal_td_db: float | None = None
    dec_mcs_cal_td: int | None = None
    dec_mcs_cal_td_flat: int | None = None
    dec_mcs_cal_td_range: tuple | None = None
    dec_cal_td_next_margin_db: float | None = None
    dec_rate_cal_td_mbps: float | None = None
    power_dec_cal_td: dict | None = None
    #: that cap checked by PER (2026-12-22): where example 17 (11be) or 18 part A (11ac) swept this very chain
    #: (``per_checked_cap``), the cap its equivalent floor gives by the same rule, how far that floor
    #: clears the line of ``dec_mcs_cal_td_flat`` with the interval, and the verdict (holds / on the
    #: line / does not hold).  A mark beside the column: the cap, the rate and the pJ/bit above stay
    #: the EVM floor's reading.  None where the check was not run on this chain
    dec_mcs_cal_td_per: int | None = None
    dec_cal_td_per_margin_db: float | None = None
    dec_cal_td_per_margin_ci_db: tuple | None = None
    dec_cal_td_per_verdict: str | None = None

    @property
    def label(self) -> str:
        return self.scheme.label


def _pn_terms(cfg: Mmw60Config, fe: Frontend60, phy) -> dict:
    """This library's ICI term (to fs/2) next to wifitrx EvmBudget's
    (10 kHz–100 MHz IPN less the CPE-tracked share), both for the sides on."""
    out = {"n_lo": {"both": 2, "tx": 1, "rx": 1}.get(cfg.lo.phase_noise.apply, 0)}
    lo = fe.lo.at(cfg.lo_hz)              # topology A: the fixed LO at f_c − f_IF
    if lo.profile is None or not cfg.lo.phase_noise.enabled:
        out.update(ici_rad2=0.0, budget_rad2=0.0, tracked_fraction=None, ipn_dbc=None)
        return out
    t_fft, fs = phy.t_fft_eff, phy.fs_eff
    part = cpe_partition(lo.profile.psd, t_fft, 1e3, fs / 2)
    band = cpe_partition(lo.profile.psd, t_fft, PN_BAND_HZ[0], PN_BAND_HZ[1])
    # wifitrx's ipn_dbc is the single-sideband convention (phase power / 2): the phase
    # variance EvmBudget takes is twice 10^(dBc/10).  (Until A1 this line left the 2 out
    # and the budget's phase-noise term read 3.0 dB low — cairn/comparison-table.md §3.)
    ipn_rad2 = 2 * 10 ** (lo.lo_model().ipn_dbc(*PN_BAND_HZ) / 10)
    out.update(ici_rad2=out["n_lo"] * part["ici_rad2"],
               budget_rad2=out["n_lo"] * ipn_rad2 * (1 - band["tracked_fraction"]),
               tracked_fraction=float(band["tracked_fraction"]),
               ipn_dbc=float(lo.lo_model().ipn_dbc(*PN_BAND_HZ)), ipn_rad2=ipn_rad2)
    return out


def evm_budget_reconciliation(cfg: Mmw60Config, fe: Frontend60, a: dict, pa_evm_db: float | None, phy) -> dict:
    """wifitrx's ``EvmBudget`` fed this row's terms; what it predicts and
    where it parts from the analytic floor (only the phase-noise term can)."""
    pn = _pn_terms(cfg, fe, phy)
    t = a["terms_db"]
    lo = fe.lo.at(cfg.lo_hz)
    kw = dict(lo_profile=lo.profile if lo.profile is not None else EvmBudget().lo_profile,
              t_fft_s=phy.t_fft_eff, pn_band_hz=PN_BAND_HZ)
    if "iq_image" in t:
        kw["irr_db"] = -t["iq_image"]
    if "converters" in t:
        kw["sqnr_db"] = -t["converters"]
    if "pa" in t:
        kw["pa_nmse_db"] = t["pa"]
    if pn["n_lo"] and pn.get("ipn_rad2"):
        kw["ipn_rad2"] = pn["n_lo"] * pn["ipn_rad2"]
    extra = {k: v for k, v in t.items() if k not in ("phase_noise", "iq_image", "converters", "pa")}
    if extra:
        kw["extra_db"] = extra        # GI-tail ISI; topology A's chip residual and chip-LO ICI
    b = EvmBudget(**kw)
    rep = b.report()
    return {"predicted_evm_db": rep["predicted_evm_db"], "components_db": rep["components_db"],
            "cpe_tracked_fraction": rep["cpe_tracked_fraction"],
            "pn_ici_db": 10 * np.log10(max(pn["ici_rad2"], 1e-30)) if pn["n_lo"] else None,
            "pn_budget_db": 10 * np.log10(max(pn["budget_rad2"], 1e-30)) if pn["n_lo"] else None,
            "ipn_dbc_10k_100m": pn["ipn_dbc"], "delta_vs_floor_db": rep["predicted_evm_db"] - a["floor_db"]}


#: the PER check of the calibrated chains' decoder cap, as accepted (``capcheck.accepted``): example 17's
#: 11be rows, then example 18 part A's 11ac rows
PER_CHECK_KEY = "derived.decoder_cap_per_check"
#: the entry keeps each floor as the examples print it, two decimals: a row reading within this of
#: it is the chain the check ran on
PER_CHECK_FLOOR_TOL_DB = 0.01


def per_checked_cap(label: str, td_cal_evm_db: float | None, cap_flat: int | None,
                    dec_margin_db: float | None = None) -> dict | None:
    """What the PER sweeps of examples 17 and 18 (part A) say of a row's decoder cap over its calibrated chain
    (data/spec: derived.decoder_cap_per_check), or None where they do not speak for this chain.

    The check is hours of sweeps on eighteen chains and is stored, not rerun; it applies to a row
    only while that row is still what was swept: the same label, the measured floor it started
    from (within ``PER_CHECK_FLOOR_TOL_DB``), the cap it asked about and the rule's margin.  A
    changed front end, back-off or margin moves one of them and the mark goes, rather than a PER
    result standing beside a chain it was not measured on.  The sweeps are flat: the cap asked
    about is the one without the channel's tail (``dec_mcs_cal_td_flat``)."""
    if td_cal_evm_db is None or cap_flat is None:
        return None
    v = spec.value(PER_CHECK_KEY)
    if label not in v["label"]:
        return None
    i = v["label"].index(label)
    margin = spec.value("assumed.decoder_cap_margin_db") if dec_margin_db is None else dec_margin_db
    if (abs(float(td_cal_evm_db) - v["floor_db"][i]) > PER_CHECK_FLOOR_TOL_DB + 1e-9 or int(cap_flat) != v["cap"][i]
            or float(margin) != v["margin_db"] or v["cap_per"][i] is None):
        return None
    return {"mcs": int(v["cap_per"][i]), "over_line_db": float(v["over_line_db"][i]),
            "over_line_ci_db": (v["over_line_low_db"][i], v["over_line_high_db"][i]),
            "floor_eq_db": float(v["floor_eq_db"][i]), "verdict": v["verdict"][i]}


#: the two 802.11ay rows' decoder caps checked by PER (example 18 part B; ``capcheck.accepted_ay``)
AY_PER_CHECK_KEY = "derived.ay_decoder_cap_per_check"


def ay_per_checked_cap(label: str, cap: int | None, floor_db: float | None,
                       dec_margin_db: float | None = None) -> dict | None:
    """What example 18's PER check says of an 802.11ay row's decoder cap over its calibrated chain
    (data/spec: derived.ay_decoder_cap_per_check), or None where it does not speak for this chain:
    the same conditions as ``per_checked_cap`` — the label, the cap asked about, the floor it was
    read from (at the cap's constellation, within ``PER_CHECK_FLOOR_TOL_DB``) and the rule's margin.

    ``verdict`` is the table's cap's: "error floor" where its packets are lost with no noise at
    all (``lost`` of ``packets``; no crossing to read, ``over_line_db`` None), else the be rows'
    words.  ``mcs`` is the fastest MCS the PER carries, read at that MCS (``mcs_over_line_db``)."""
    if cap is None or floor_db is None:
        return None
    v = spec.value(AY_PER_CHECK_KEY)
    if label not in v["label"]:
        return None
    i = v["label"].index(label)
    margin = spec.value("assumed.decoder_cap_margin_db") if dec_margin_db is None else dec_margin_db
    if (abs(float(floor_db) - v["floor_db"][i]) > PER_CHECK_FLOOR_TOL_DB + 1e-9 or int(cap) != v["cap"][i]
            or float(margin) != v["margin_db"]):
        return None
    return {"mcs": v["cap_per"][i], "rate_mbps": v["cap_per_rate_mbps"][i], "verdict": v["verdict"][i],
            "over_line_db": v["over_line_db"][i],
            "over_line_ci_db": (None if v["over_line_low_db"][i] is None
                                else (v["over_line_low_db"][i], v["over_line_high_db"][i])),
            "lost": int(v["lost_no_noise"][i]), "packets": int(v["packets_no_noise"]),
            "mcs_over_line_db": v["cap_per_over_line_db"][i],
            "mcs_over_line_ci_db": (None if v["cap_per_over_line_low_db"][i] is None
                                    else (v["cap_per_over_line_low_db"][i], v["cap_per_over_line_high_db"][i])),
            "mcs_verdict": v["cap_per_verdict"][i]}


def evaluate_scheme(s: Scheme, fe: Frontend60, coeffs: PowerCoefficients | None = None,
                    pa_evm_db: float | None = None, time_domain: bool = True,
                    irr_cal_db: float | None = None, dec_margin_db: float | None = None,
                    irr_table: dict | None = None) -> Row:
    from .sim.link import evm_at
    cfg = s.cfg
    assert cfg is not None
    phy = cfg.upclocked()
    if pa_evm_db is None and fe.pa_enabled and cfg.frontend.pa.enabled:
        pa_evm_db = pa_isolated_evm_db(fe.pa_model, fe.obo_db, fe.obo_reference)
    a = analytic_floors(cfg, fe, pa_evm_db)
    mcs = max_mcs_for_floor(a["floor_db"], cfg.phy.standard)
    if irr_cal_db is None:
        irr_cal_db, meas_at = measured_irr_after_cal_db(phy.bandwidth_eff, irr_table)
    else:
        meas_at = float("nan")
    a_cal = analytic_floors(cfg, fe, pa_evm_db, irr_cal_db)
    mcs_cal = max_mcs_for_floor(a_cal["floor_db"], cfg.phy.standard)
    mmwave = fe.eirp is not None and fe.eirp.in_band(cfg.carrier_hz - phy.bandwidth_eff / 2,
                                                     cfg.carrier_hz + phy.bandwidth_eff / 2)
    plan_ok = a["plan"]["ok"] if cfg.carrier_hz >= 50e9 else None
    reasons = []
    if not a["cfo_captured"]:
        reasons.append(REASON_ZH["cfo"])
    if plan_ok is False:
        reasons.append(REASON_ZH["plan"])
    ok = a["cfo_captured"] and plan_ok is not False and mcs is not None
    if mcs is None and a["dominant"]:
        reasons.append(REASON_ZH[a["dominant"]])
    reason = ", ".join(reasons) if reasons else (REASON_ZH.get(a["dominant"], "") + " 限 MCS")
    rate = rate_cal = None
    if mcs is not None:
        rate = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, mcs, phy.t_symbol_eff)
    if mcs_cal is not None:
        rate_cal = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, mcs_cal, phy.t_symbol_eff)
    row = Row(scheme=s, k=cfg.upclock_k, standard=cfg.phy.standard, base_bw_hz=cfg.phy.bandwidth_hz,
              bw_eff_hz=phy.bandwidth_eff, fs_eff_hz=phy.fs_eff, scs_eff_hz=phy.scs_eff,
              t_symbol_eff_s=phy.t_symbol_eff, carrier_hz=cfg.carrier_hz, cfo_hz=cfg.cfo_hz,
              cfo_subcarriers=cfg.cfo_hz / phy.scs_eff, cfo_captured=bool(a["cfo_captured"]),
              stf_capture_hz=phy.stf_capture_hz, terms_db=a["terms_db"], floor_db=a["floor_db"],
              dominant=a["dominant"], max_mcs=mcs, irr_cal_db=irr_cal_db, irr_cal_measured_at_hz=meas_at,
              floor_cal_db=a_cal["floor_db"], max_mcs_cal=mcs_cal,
              rate_mbps=None if rate is None else rate / 1e6,
              rate_cal_mbps=None if rate_cal is None else rate_cal / 1e6,
              bits_per_s_per_hz=None if rate is None else rate / phy.bandwidth_eff,
              plan_ok=plan_ok, verdict="能" if ok else "不能", reason=reason, usable=bool(ok),
              usable_cal=bool(a["cfo_captured"] and plan_ok is not False and mcs_cal is not None))
    row.evm_budget = evm_budget_reconciliation(cfg, fe, a, pa_evm_db, phy)
    if fe.pa_enabled and cfg.frontend.pa.enabled:
        row.pout_dbm = fe.target_pout_dbm()
        if mmwave:
            row.eirp = fe.eirp.check(row.pout_dbm, fe.antenna_gain_dbi)
    if rate is not None:
        row.power = power_report(cfg, fe, rate, coeffs, phy, mcs_index=mcs).as_dict()
    if rate_cal is not None:
        row.power_cal = power_report(cfg, fe, rate_cal, coeffs, phy, mcs_index=mcs_cal).as_dict()
    if time_domain:
        flat = dc.replace(cfg, channel=ChannelConfig(model="flat"))
        # topology A's chip is calibrated as its chains are built: one build serves the single
        # packet this column has always read and the packets the calibrated reading averages
        as_built = cfg.topology == "if_extender"
        raw = evm_at(flat, None, n_packets=cal_td_packets() if as_built else 1, frontend=fe)
        row.td_evm_db = _mean_evm_db(raw["evm_db_packets"][:1])
        calibrated_td(row, cfg, fe, coeffs, phy, plan_ok, raw["evm_db_packets"] if as_built else None)
    if cfg.coded:
        row.dec_floor_db = decoder_floor_db(a["floor_db"], row.td_evm_db, bool(a["cfo_captured"]))
        d = decoder_cap(row.dec_floor_db, cfg.phy.standard, cfg.phy.bandwidth_hz, dec_margin_db)
        d_cal = decoder_cap(a_cal["floor_db"], cfg.phy.standard, cfg.phy.bandwidth_hz, dec_margin_db)
        row.dec_mcs, row.dec_mcs_cal = d["mcs"], d_cal["mcs"]
        row.dec_mcs_range, row.dec_next_margin_db = d["mcs_range"], d["next_margin_db"]
        row.dec_mcs_cal_range, row.dec_cal_next_margin_db = d_cal["mcs_range"], d_cal["next_margin_db"]
        row.dec_required_snr_db, row.dec_penalty_db = d["required_snr_db"], d["penalty_db"]
        if d["mcs"] is not None:
            r_dec = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, d["mcs"], phy.t_symbol_eff)
            row.dec_rate_mbps = r_dec / 1e6
            row.power_dec = power_report(cfg, fe, r_dec, coeffs, phy, mcs_index=d["mcs"]).as_dict()
        if d_cal["mcs"] is not None:
            r_dec_cal = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, d_cal["mcs"], phy.t_symbol_eff)
            row.dec_rate_cal_mbps = r_dec_cal / 1e6
            row.power_dec_cal = power_report(cfg, fe, r_dec_cal, coeffs, phy, mcs_index=d_cal["mcs"]).as_dict()
        if row.td_cal_evm_db is not None and a["cfo_captured"]:
            # the same cap over the floor the calibrated chain was measured to have
            row.dec_floor_cal_td_db = calibrated_decoder_floor_db(row.td_cal_evm_db, a["terms_db"].get("isi"))
            row.dec_mcs_cal_td_flat = decoder_cap(row.td_cal_evm_db, cfg.phy.standard, cfg.phy.bandwidth_hz,
                                                  dec_margin_db)["mcs"]
            d_td = decoder_cap(row.dec_floor_cal_td_db, cfg.phy.standard, cfg.phy.bandwidth_hz, dec_margin_db)
            row.dec_mcs_cal_td, row.dec_mcs_cal_td_range = d_td["mcs"], d_td["mcs_range"]
            row.dec_cal_td_next_margin_db = d_td["next_margin_db"]
            per = per_checked_cap(s.label, row.td_cal_evm_db, row.dec_mcs_cal_td_flat, dec_margin_db)
            if per is not None:
                row.dec_mcs_cal_td_per, row.dec_cal_td_per_verdict = per["mcs"], per["verdict"]
                row.dec_cal_td_per_margin_db = per["over_line_db"]
                row.dec_cal_td_per_margin_ci_db = per["over_line_ci_db"]
            if d_td["mcs"] is not None:
                r_td = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, d_td["mcs"], phy.t_symbol_eff)
                row.dec_rate_cal_td_mbps = r_td / 1e6
                row.power_dec_cal_td = power_report(cfg, fe, r_td, coeffs, phy, mcs_index=d_td["mcs"]).as_dict()
    return row


CAL_TD_SOURCES = {"run_cal_at": "wifitrx's sequence on the row's own chains at the preset back-off, no DPD",
                  "chip_as_built": "topology A: the chip's chains, calibrated as they are built (the chain td_evm_db "
                                   "reads one packet of)"}


def calibrated_decoder_floor_db(td_cal_evm_db: float, isi_db: float | None) -> float:
    """The floor the decoder's cap on the calibrated chain starts from: the measured time-domain EVM
    with the channel's tail beyond the guard interval added in power.  The reading is taken on a flat
    channel (it is the transmitter's and the receiver's own floor), so that tail is the one term of
    the analytic sum it cannot contain, and the decoder works on the preset channel: every other
    decoder column carries the term through the analytic floor.  It is below -40 dB up to 1.28 GHz
    and -25.9 dB at 2.56 GHz, where it costs 1.2 dB of floor (2026-12-10)."""
    if isi_db is None or not math.isfinite(isi_db):
        return float(td_cal_evm_db)
    return float(10 * np.log10(10 ** (td_cal_evm_db / 10) + 10 ** (isi_db / 10)))


def cal_td_packets() -> int:
    """How many packets the calibrated time-domain reading averages (data/spec:
    assumed.cal_td_packets)."""
    return int(spec.value("assumed.cal_td_packets"))


def _mean_evm_db(packets_db) -> float:
    """Packets' EVM averaged in power (``sim.link.evm_at``'s own expression: one packet comes
    back as ``evm_at`` returns it, bit for bit)."""
    e = np.array(packets_db)
    return float(10 * np.log10(np.mean(10 ** (e / 10))))


def calibrated_run(cfg: Mmw60Config, fe: Frontend60):
    """wifitrx's sequence on a zero-IF row's own chains as the table runs it: at the row's K and
    base, the preset back-off, no DPD (``calcheck.run_cal_at``).  One place for the arguments, so
    the calibrated reading (``calibrated_td``) and a link built on the same chains
    (``calibrated_link``) cannot drift apart."""
    from .calcheck import run_cal_at
    return run_cal_at(fe, cfg.upclock_k, cfg.phy.bandwidth_hz, oversampling=cfg.phy.oversampling,
                      standard=cfg.phy.standard, obo_db=fe.obo_db if fe.pa_enabled else None, with_dpd=False)


def ay_calibration_config() -> Mmw60Config:
    """The config the table calibrates the 802.11ay chain on: its first built ay row's (``build``:
    one chain, one calibration, both ay rows)."""
    return next(s.cfg for s in default_matrix() if s.status == "built" and s.waveform in AY_WAVEFORMS)


def calibrated_link(cfg: Mmw60Config, fe: Frontend60, flat: bool = True):
    """The row's link on its calibrated chains, flat channel — the link ``calibrated_td`` reads its
    floor on, for whoever wants more than the EVM from it (the packet error rate:
    ``capcheck``).  Zero-IF rows: fresh chains through ``calibrated_run``; topology A: the chip's
    chains, calibrated as they are built; the 802.11ay rows: the chains of the table's one ay
    calibration (``ay_calibration_config``).  None where the row has no calibrated chain (the
    behavioural front end, or a sequence that did not leave chains).  ``flat=False`` keeps the
    row's own channel (the calibration is the same: it never sees the channel)."""
    import copy

    from .sim.link import LinkSim
    c = dc.replace(cfg, channel=ChannelConfig(model="flat")) if flat else cfg
    if cfg.waveform in AY_WAVEFORMS:
        from .calcheck import run_cal_ay
        run = run_cal_ay(fe, ay_calibration_config())
        return None if run.chains is None else LinkSim(c, frontend=fe, chains=copy.deepcopy(run.chains[:2]))
    if cfg.topology == "if_extender":
        return LinkSim(c, frontend=fe)
    if cfg.frontend.model != "zero_if_chain":
        return None
    run = calibrated_run(cfg, fe)
    if run.chains is None:
        return None
    return LinkSim(c, frontend=fe, chains=copy.deepcopy(run.chains[:2]))


def raw_link(cfg: Mmw60Config, fe: Frontend60, flat: bool = True):
    """The row's link on its chains as they are built, under the shared front end: the link the
    table's uncalibrated column reads (``evaluate_scheme``'s time-domain check, ``evaluate_ay``'s raw
    floor).  Topology A's chip is calibrated as it is built, so this is ``calibrated_link``'s link
    there."""
    from .sim.link import LinkSim
    return LinkSim(dc.replace(cfg, channel=ChannelConfig(model="flat")) if flat else cfg, frontend=fe)


def calibrated_td(row: Row, cfg: Mmw60Config, fe: Frontend60, coeffs, phy, plan_ok,
                  as_built_packets_db: list | None = None) -> None:
    """The row on its calibrated chain, read as the 802.11ay rows are: the time-domain EVM of the
    row's waveform (flat, no noise) and the conformance cap, rate and power blocks there.  Zero-IF
    rows run wifitrx's sequence on their own chains (``calcheck.run_cal_at``, the preset back-off,
    no DPD) and hand the chains to the link (``LinkSim(chains=)``); topology A's chip is calibrated
    as its chains are built, so its packets are the caller's (``as_built_packets_db``).

    The reading is the mean over ``cal_td_packets()`` packets, each kept in ``td_cal_packets_db``:
    one packet's reading scatters by 0.5-0.9 dB on the 56-tone base (min ... max of 12), and the
    first one, which this read alone until 2026-12-10, is the worst of the 12 on every 11ac row
    (``tools/diag_a3_readings_sign.py``, cairn/comparison-table.md section 2c)."""
    import copy

    from .sim.link import evm_at
    if cfg.topology == "if_extender":
        if as_built_packets_db is None:
            return
        row.td_cal_packets_db = [float(v) for v in as_built_packets_db]
        row.td_cal_evm_db, row.td_cal_source = _mean_evm_db(as_built_packets_db), "chip_as_built"
    elif cfg.frontend.model == "zero_if_chain":
        run = calibrated_run(cfg, fe)
        if run.chains is None:
            return
        flat = dc.replace(cfg, channel=ChannelConfig(model="flat"))
        read = evm_at(flat, None, n_packets=cal_td_packets(), frontend=fe, chains=copy.deepcopy(run.chains[:2]))
        row.td_cal_evm_db, row.td_cal_packets_db = read["evm_db"], [float(v) for v in read["evm_db_packets"]]
        row.td_cal_source = "run_cal_at"
        irr = [r.value for r in run.rows if r.step in ("tx_iq", "rx_iq") and r.value is not None]
        row.td_cal_irr_db = min(irr) if irr else None
    else:
        return
    row.max_mcs_cal_td = max_mcs_for_floor(row.td_cal_evm_db, cfg.phy.standard)
    row.usable_cal_td = bool(row.cfo_captured and plan_ok is not False and row.max_mcs_cal_td is not None)
    if row.max_mcs_cal_td is not None:
        r = data_rate_bps(cfg.phy.standard, cfg.phy.bandwidth_hz, row.max_mcs_cal_td, phy.t_symbol_eff)
        row.rate_cal_td_mbps = r / 1e6
        row.power_cal_td = power_report(cfg, fe, r, coeffs, phy, mcs_index=row.max_mcs_cal_td).as_dict()


# ------------------------------------------------------------------ the report
def default_matrix(quick: bool = False, carrier_hz: float = 60.48e9) -> list[Scheme]:
    """The comparison table's own list of schemes (example 04 and the
    interface's compute layer read the same one): the 11ac 20 MHz base at
    K = 1 ... 32 on both topologies with the two 802.11ay rows, the 11be
    80 MHz base at K = 4 ... 32, topology A on the chip's widest channel,
    and that row again with the chip's PA bypassed."""
    ks = (1, 8) if quick else (1, 4, 8, 16, 32)
    schemes = scheme_matrix(ks=ks, standard="11ac", bandwidth_hz=20e6, carrier_hz=carrier_hz)
    if not quick:
        # the 802.11ay rows do not depend on the WiFi base: they come once, with the first matrix
        schemes += [s for s in scheme_matrix(ks=(4, 8, 16, 32), standard="11be", bandwidth_hz=80e6, carrier_hz=carrier_hz)
                    if s.status == "built" and s.waveform not in AY_WAVEFORMS]
        # topology A on the widest channel the chip has: the same 320 MHz at 60 GHz as 80 MHz × 4
        a320 = [s for s in scheme_matrix(ks=(), standard="11be", bandwidth_hz=320e6, carrier_hz=carrier_hz)
                if s.key == ("if_extender", "be")]
        schemes += a320
        # the same row with the chip's PA bypassed: the IF taken at its mixer output, the PA
        # powered down (assumed.ifext_chip_pa_bypass; the chip's calibration runs on that chain)
        schemes += [Scheme(s.label.replace("IF extender", "IF ext. PA bypass"), s.topology, s.waveform,
                           dc.replace(s.cfg, ifext=dc.replace(s.cfg.ifext, chip_pa_bypass=True)))
                    for s in a320]
    return schemes


def build(schemes: list[Scheme], fe: Frontend60 | None = None, coeffs: PowerCoefficients | None = None,
          time_domain: bool = True, progress=None, irr_table: dict | None = None) -> dict:
    built = [s for s in schemes if s.status == "built" and s.waveform not in AY_WAVEFORMS]
    ay_built = [s for s in schemes if s.status == "built" and s.waveform in AY_WAVEFORMS]
    labels = [s.label for s in built + ay_built]
    if len(set(labels)) != len(labels):
        raise ValueError(f"scheme labels must be unique (they key the report): {labels}")
    if fe is None:
        # no default (2026-12-22): one used to be built from the first row's config, and the first
        # row of the default matrix is topology A's, whose config has the 60 GHz stage's IQ, TX
        # leakage, RX DC and converters off — the zero-IF rows then ran on a front end no table uses
        # (K = 4: calibrated floor -20.354 dB for -20.342).  Iron rule 2: the front end is one
        # instance, and it is the caller's
        raise ValueError("compare.build needs the front end every row shares: pass "
                         "Frontend60.from_config(<the reference config>) (example 04 and the interface use "
                         "zero_if_60ghz(k=8)); none is guessed from the rows")
    coeffs = coeffs or PowerCoefficients.from_spec()
    pa_evm = pa_isolated_evm_db(fe.pa_model, fe.obo_db, fe.obo_reference) if fe.pa_enabled else None
    rows = []
    for s in built:
        rows.append(evaluate_scheme(s, fe, coeffs, pa_evm, time_domain, irr_table=irr_table))
        if progress:
            progress(rows[-1])
    ay_rows = []
    if ay_built:
        from .calcheck import run_cal_ay
        cal = run_cal_ay(fe, ay_built[0].cfg)            # one chain, one calibration, both ay rows
        ay_rows = [evaluate_ay(s, fe, coeffs, cal) for s in ay_built]
    rep = {"frontend": fe.describe(), "frontend_ids": {"frontend": id(fe), "lo": id(fe.lo), "eirp": id(fe.eirp),
                                                       "converters": id(fe.converters)},
           "pa_isolated_evm_db": pa_evm, "coefficients": coeffs.describe(),
           "rows": [row_dict(r) for r in rows],
           "ay_rows": ay_rows,
           "pending": [{"label": s.label, "topology": s.topology, "waveform": s.waveform, "status": s.status,
                        "reason": s.reason} for s in schemes if s.status != "built"],
           "matrix": sorted({(s.topology, s.waveform) for s in schemes}),
           "cross_checks": cross_checks(rows)}
    rep["_rows"] = rows
    return rep


def row_dict(r: Row) -> dict:
    # the scheme's config stays out of the copy: asdict would walk every field of it, and the
    # interface's read tracing (tests/config_trace.py) would then see every knob as read
    bare = dc.replace(r, scheme=Scheme(r.scheme.label, r.scheme.topology, r.scheme.waveform))
    d = {k: v for k, v in dc.asdict(bare).items() if k != "scheme"}
    d.update(label=r.label, topology=r.scheme.topology, waveform=r.scheme.waveform)
    return d


def cross_checks(rows: list[Row], td_tol_db: float = 2.0, linear_limit_db: float = -8.0) -> list[dict]:
    """Per row: analytic floor vs time-domain EVM (within ``td_tol_db`` while
    the floor is below ``linear_limit_db``; above it the IQ image is no
    longer a small perturbation and the linear sum is not expected to
    hold) and EvmBudget vs floor (the phase-noise term's two conventions)."""
    out = []
    for r in rows:
        c = {"label": r.label, "floor_db": r.floor_db, "td_evm_db": r.td_evm_db,
             "budget_db": r.evm_budget.get("predicted_evm_db")}
        if r.td_evm_db is not None:
            c["td_delta_db"] = r.td_evm_db - r.floor_db
            # an uncaught CFO makes the time-domain reading meaningless (the
            # floor assumes a locked receiver): no verdict on that row
            c["td_ok"] = (abs(c["td_delta_db"]) <= td_tol_db
                          if (r.floor_db <= linear_limit_db and r.cfo_captured) else None)
        c["budget_delta_db"] = r.evm_budget.get("delta_vs_floor_db")
        out.append(c)
    return out


_HDR = ("| scheme | K | BW_eff | SCS | T_sym | CFO | STF catches | floor | TD EVM | EvmBudget | max MCS | "
        "IQcal (meas.) | rate @cap | b/s/Hz | Pout / EIRP margin | pJ/bit | verdict |")


#: a dB term below this is absent: −300 dB is how a term that is zero to double precision reads
ABSENT_DB = -150.0


def _f(v, fmt="{:.1f}", none="—"):
    if v is None or (isinstance(v, float) and (not math.isfinite(v) or v < ABSENT_DB)):
        return none
    return fmt.format(v)


def to_markdown(rep: dict) -> str:
    fe = rep["frontend"]
    lines = ["# 同台表 / comparison table", "",
             f"front end (one instance for every row): PA {fe['pa']} Psat {fe['psat_dbm']:g} dBm OBO {fe['obo_db']:g} dB "
             f"from {fe['obo_reference']} → Pout {_f(fe['pout_dbm'])} dBm; LO profile {fe.get('lo_profile')} "
             f"IPN {_f(fe['lo_ipn_dbc'])} dBc (10 kHz–100 MHz); TX leak {fe['tx_leak_dbc']} dBc; RX DC {fe['rx_dc_dbc']} dBc; "
             f"PA isolated EVM {_f(rep['pa_isolated_evm_db'])} dB. The LO chain is part of that instance: every row, "
             f"the sub-7 GHz K = 1 row included, runs on the same profile (its own ``lo.phase_noise`` setting is used "
             f"only when it is simulated on its own — example 04's LO section). So is the receive front end: every row "
             f"runs on the instance's 60 GHz ladder (assumed.preset_rx_front); the K = 1 row's own WiFi 7 ladder is "
             f"likewise used only when it is simulated on its own. The table's axis is SNR, so the receive noise figure "
             f"sets no column of it.", "",
             _HDR, "|" + "---|" * (_HDR.count("|") - 1)]
    for r in rep["rows"]:
        eirp = "—" if not r["eirp"] else f"{r['pout_dbm']:.0f} dBm / {r['eirp']['margin_avg_db']:+.0f} dB"
        pj = "—" if not r["power"] else f"{r['power']['pj_per_bit']:.0f}"
        lines.append(
            f"| {r['label']} | {r['k']} | {r['bw_eff_hz'] / 1e6:g} MHz | {r['scs_eff_hz'] / 1e6:g} MHz | "
            f"{r['t_symbol_eff_s'] * 1e9:.0f} ns | {r['cfo_hz'] / 1e6:.2f} MHz = {r['cfo_subcarriers']:.2f} sc | "
            f"{'yes' if r['cfo_captured'] else 'NO'} (±{r['stf_capture_hz'] / 1e6:.2f} MHz) | {r['floor_db']:.1f} | "
            f"{_f(r['td_evm_db'])} | {_f(r['evm_budget'].get('predicted_evm_db'))} | {_f(r['max_mcs'], 'MCS{}')} | "
            f"{_f(r['max_mcs_cal'], 'MCS{}')} ({r['irr_cal_db']:.0f} dB) | {_f(r['rate_mbps'], '{:.0f} Mb/s')} | "
            f"{_f(r['bits_per_s_per_hz'], '{:.2f}')} | {eirp} | {pj} | {r['verdict']} {r['reason']} |")
    if rep.get("ay_rows"):
        lines += ["", "## the two 802.11ay rows (same front end instance; EVM only; time-domain floors, raw and on the "
                  "chains wifitrx's sequence calibrated; caps under the be rows' rule, the floor "
                  f"{rep['ay_rows'][0]['cap_margin_db']:g} dB under the EDMG TX EVM limit)", "",
                  "| scheme | fs | occupied | unit | CFO / STF range | floor raw (worst) | floor calibrated (worst) | "
                  "cap raw | cap calibrated | rate @cal cap | EIRP | pJ/bit @cal cap | cal cap at the limit (no margin) |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in rep["ay_rows"]:
            eirp = "—" if not r["eirp"] else f"{r['pout_dbm']:.0f} dBm / {r['eirp']['margin_avg_db']:+.0f} dB"
            pj = "—" if not r["power_cal"] else f"{r['power_cal']['pj_per_bit']:.0f}"
            lines.append(f"| {r['label']} | {r['fs_eff_hz'] / 1e9:.2f} GS/s | {r['occupied_bw_hz'] / 1e9:.3f} GHz | "
                         f"{r['unit_s'] * 1e9:.1f} ns | {r['cfo_hz'] / 1e6:.2f} / ±{r['stf_range_hz'] / 1e6:.2f} MHz | "
                         f"{max(r['floor_raw_db'].values()):.1f} | {max(r['floor_cal_db'].values()):.1f} | "
                         f"{_f(r['cap_raw'], 'MCS{}')} | {_f(r['cap_cal'], 'MCS{}')} | "
                         f"{_f(r['rate_cal_mbps'], '{:.0f} Mb/s')} | {eirp} | {pj} | "
                         f"{_f(r['cap_cal_at_limit'], 'MCS{}')} ({_f(r['rate_cal_at_limit_mbps'], '{:.0f} Mb/s')}) |")
    lines += ["", "## the decoder's cap (EVM floor as a noise term against the measured ideal thresholds)", "",
              "| scheme | floor used (worse of analytic / time-domain) | conformance cap | decoder cap | to the next MCS line | SNR needed there | floor costs | decoder cap, IQ calibrated | rate @dec cap | pJ/bit @dec cap |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["rows"]:
        pjd = "—" if not r["power_dec"] else f"{r['power_dec']['pj_per_bit']:.0f}"
        lines.append(f"| {r['label']} | {_f(r['dec_floor_db'])} | {_f(r['max_mcs'], 'MCS{}')} | "
                     f"{format_cap(r['dec_mcs'], r['dec_mcs_range'])} | {_f(r['dec_next_margin_db'], '{:+.2f} dB')} | "
                     f"{_f(r['dec_required_snr_db'], '{:.1f} dB')} | {_f(r['dec_penalty_db'], '{:.1f} dB')} | "
                     f"{format_cap(r['dec_mcs_cal'], r['dec_mcs_cal_range'])} | {_f(r['dec_rate_mbps'], '{:.0f} Mb/s')} | {pjd} |")
    lines += ["", "## rows without numbers (pending or n/a)", ""]
    for p in rep["pending"]:
        lines.append(f"- **{p['label']}** — {p['reason']}")
    lines += ["", "## analytic terms [dB] and the EvmBudget reconciliation", "",
              "| scheme | pn (ICI to fs/2) | pn (EvmBudget: IPN 10k–100M × (1−tracked)) | tracked share | iq | conv | pa | isi | floor | EvmBudget | Δ |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["rows"]:
        t, b = r["terms_db"], r["evm_budget"]
        lines.append(f"| {r['label']} | {_f(b.get('pn_ici_db'))} | {_f(b.get('pn_budget_db'))} | "
                     f"{_f(b.get('cpe_tracked_fraction'), '{:.1%}')} | {_f(t.get('iq_image'))} | {_f(t.get('converters'))} | "
                     f"{_f(t.get('pa'))} | {_f(t.get('isi'))} | {r['floor_db']:.1f} | {_f(b.get('predicted_evm_db'))} | "
                     f"{_f(b.get('delta_vs_floor_db'), '{:+.1f}')} |")
    lines += ["", "## power blocks per bit at the MCS cap [pJ/bit] (ratios, not totals)", "",
              "| scheme | rate | pa | lo | converters | chip DPD (A) | fft | decoder | total | not counted |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["rows"]:
        p = r["power"]
        if not p:
            lines.append(f"| {r['label']} | — | | | | | | | — | no MCS reachable |")
            continue
        bl = p["blocks"]
        cell = lambda n: _f(bl[n]["pj_per_bit"], "{:.0f}") if n in bl else "—"  # noqa: E731
        lines.append(f"| {r['label']} | {p['bit_rate_bps'] / 1e6:.0f} Mb/s | {cell('pa')} | {cell('lo')} | {cell('converters')} | "
                     f"{cell('chip_dpd')} | {cell('fft')} | {cell('decoder')} | {p['pj_per_bit']:.0f} | {'; '.join(p['omitted']) or '—'} |")
    c = rep["coefficients"]
    lines += ["", f"coefficients: Walden {c['walden_fom_fj']:g} fJ/step, Horowitz {c['mult32_pj']:g} / {c['add32_pj']:g} pJ "
              f"(32-bit mult / add, 45 nm) × node scale {c['node_scale']:g}, {c['word_bits']} bit; synthesizers "
              f"{c['pll60_mw']:g} mW (60 GHz) / {c['pll_sub7_mw']:g} mW (sub-7); DPD {c['dpd_model']}", ""]
    if rep.get("sensitivity"):
        lines += sensitivity_markdown(rep["sensitivity"]).splitlines()
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ the LO models side by side
def lo_models() -> list[dict]:
    """The LO phase-noise models example 04 puts side by side: the presets' pole-zero shape, the
    WiFi 7 synthesizer's, and pllsim's wu19 profile through its x10 block at the assumed multiplier
    floor and at the floors of its sensitivity files.  Each with the spec keys behind it."""
    from .config import PhaseNoiseConfig
    from .impairments.phase_noise import load_clock_profile
    x10 = spec.value("survey.clock_profile_wu19_x10")
    assumed_floor = spec.value("assumed.lo_multiplier_floor_dbchz")
    out = [{"name": "pole_zero (11ad EM shape, Liu numbers)", "pn": PhaseNoiseConfig(), "kind": "pole_zero",
            "floor_dbchz": None, "sources": ("liu2025.pn_psd0_dbchz", "liu2025.pn_f_pole_hz", "liu2025.pn_f_zero_hz")},
           {"name": "wifitrx_wifi7 (the WiFi 7 synthesizer)", "pn": PhaseNoiseConfig(model="wifitrx_wifi7"),
            "kind": "wifitrx_wifi7", "floor_dbchz": None, "sources": ()}]
    for path in (x10["file"], *x10["sensitivity_files"]):
        floor = load_clock_profile(path)["floor_dbchz"]
        tag = " (assumed)" if floor == assumed_floor else ""
        out.append({"name": f"pllsim wu19 x{x10['multiply_by']}, floor {floor:.0f} dBc/Hz{tag}",
                    "pn": PhaseNoiseConfig(model="profile", profile_path=path), "kind": "pllsim_profile",
                    "floor_dbchz": floor,
                    "sources": ("survey.clock_profile_wu19_x10", "assumed.lo_multiplier_floor_dbchz")})
    return out


def lo_comparison(pa_evm_db: float | None, ks=(1, 8, 32), time_domain: bool = True, base=None, models=None,
                  progress=None) -> list[dict]:
    """One row per (LO model, K): the model on its own ``Frontend60`` (the LO is the one block the
    schemes do not share here), its integrated phase noise, the phase-noise ICI term, the analytic
    floor, the conformance cap and — ``time_domain`` — the time-domain EVM on a flat channel.
    ``base(k)`` is the config the LO is swapped into (default: the zero-IF preset at that K)."""
    from .config import LoConfig
    from .sim.link import evm_at
    base = zero_if_60ghz if base is None else base
    rows = []
    for m in (lo_models() if models is None else models):
        for k in ks:
            cfg = base(k=k)
            cfg = dc.replace(cfg, lo=LoConfig(phase_noise=m["pn"]))
            fe_k = Frontend60.from_config(cfg)
            fl = analytic_floors(cfg, fe_k, pa_evm_db)
            td = None
            if time_domain:
                flat = dc.replace(cfg, channel=dc.replace(cfg.channel, model="flat"))
                td = float(evm_at(flat, None, n_packets=1, frontend=fe_k)["evm_db"])
            rows.append({"model": m["name"], "kind": m["kind"], "floor_dbchz": m["floor_dbchz"],
                         "sources": list(m["sources"]), "k": k, "bw_eff_hz": cfg.phy.bandwidth_hz * k,
                         "ipn_dbc": float(fe_k.lo.ipn_dbc()), "pn_ici_db": float(fl["terms_db"]["phase_noise"]),
                         "floor_db": float(fl["floor_db"]), "td_evm_db": td,
                         "max_mcs": max_mcs_for_floor(fl["floor_db"], cfg.phy.standard)})
            if progress:
                progress(rows[-1])
    return rows


# ------------------------------------------------------------------ sensitivity
def sensitivity_knobs() -> list[dict]:
    """Every number the power column and the MCS cap lean on, with the ends
    it is moved to; ``kind`` says what is changed (coefficient, front end,
    or the calibrated-IRR source)."""
    lo, hi = (float(v) for v in spec.value("adc_survey.walden_fom_range_fj"))
    # ``mode`` says how an end reads: an absolute value, a change relative to the preset, or a factor
    # on it; ``sources`` are the spec keys behind the knob (``source`` is the same as one line of text)
    return [
        {"name": "Walden FoM", "name_zh": "Walden FoM（转换器）", "kind": "coeff", "field": "walden_fom_j",
         "values": (lo * 1e-15, hi * 1e-15), "unit": "J/conv.-step", "mode": "absolute",
         "source": "adc_survey.walden_fom_range_fj", "sources": ("adc_survey.walden_fom_range_fj",)},
        {"name": "digital node 45 → 7 nm", "name_zh": "数字工艺 45 → 7 nm", "kind": "coeff", "field": "node_scale",
         "values": (float(spec.value("deepscale.node_scale_45_to_7nm")),), "unit": "", "mode": "scale",
         "source": "deepscale.node_scale_45_to_7nm", "sources": ("deepscale.node_scale_45_to_7nm",)},
        {"name": "synthesizer power", "name_zh": "频综功耗", "kind": "coeff_scale", "field": ("pll60_w", "pll_sub7_w"),
         "values": (0.5, 2.0), "unit": "", "mode": "scale",
         "source": "assumed.pll60_power_mw / assumed.pll_sub7_power_mw",
         "sources": ("assumed.pll60_power_mw", "assumed.pll_sub7_power_mw")},
        {"name": "PA peak PAE", "name_zh": "PA 峰值 PAE", "kind": "frontend", "field": "pa_pae_max",
         "values": (0.10, 0.30), "unit": "", "mode": "absolute",
         "source": "assumed.pa60_pae_max", "sources": ("assumed.pa60_pae_max",)},
        # the ends are around the front end's own back-off, which the presets take from the EVM-limit rule
        # (until 2026-11-20 this named liu2025.pa_obo_db, the back-off the presets left on 2026-11-13)
        {"name": "PA back-off", "name_zh": "PA 回退", "kind": "frontend", "field": "obo_db", "values": ("-2", "+2"),
         "unit": "dB", "mode": "relative", "source": "derived.pa60_obo_at_evm_limit_db",
         "sources": ("derived.pa60_obo_at_evm_limit_db",)},
        {"name": "converter ENOB law", "name_zh": "转换器 ENOB 规律", "kind": "converters", "field": "bits_per_octave",
         "values": (1.0,), "unit": "bit/octave", "mode": "absolute",
         "source": "assumed.converter_bits_per_octave", "sources": ("assumed.converter_bits_per_octave",)},
        {"name": "calibrated IRR", "name_zh": "校准后的 IRR", "kind": "irr", "field": "irr_after_cal_db",
         "values": (float(spec.value("assumed.irr_after_cal_db")),), "unit": "dB", "mode": "absolute",
         "source": "assumed.irr_after_cal_db (vs measured)", "sources": ("assumed.irr_after_cal_db",),
         "source_note": "in place of the measured table"},
        {"name": "decoder-cap margin", "name_zh": "解码器上限的余量", "kind": "dec_margin",
         "field": "decoder_cap_margin_db", "values": (1.0, 6.0), "unit": "dB", "mode": "absolute",
         "source": "assumed.decoder_cap_margin_db", "sources": ("assumed.decoder_cap_margin_db",)},
    ]


def _variant(fe: Frontend60, coeffs: PowerCoefficients, knob: dict, v):
    irr = margin = None
    if knob["kind"] == "dec_margin":
        margin = v
    if knob["kind"] == "coeff":
        coeffs = coeffs.with_(**{knob["field"]: v})
    elif knob["kind"] == "coeff_scale":
        coeffs = coeffs.with_(**{f: getattr(coeffs, f) * v for f in knob["field"]})
    elif knob["kind"] == "frontend":
        cur = getattr(fe, knob["field"])
        val = cur + float(v) if isinstance(v, str) else v
        fe = dc.replace(fe, **{knob["field"]: val})
    elif knob["kind"] == "converters":
        fe = dc.replace(fe, converters=dc.replace(fe.converters, **{knob["field"]: v}))
    elif knob["kind"] == "irr":
        irr = v
    return fe, coeffs, irr, margin


def sensitivity(schemes: list[Scheme], fe: Frontend60, coeffs: PowerCoefficients | None = None,
                progress=None) -> dict:
    """The analytic side rerun at every knob end; per knob the rows whose MCS
    cap changed and whether the pJ/bit ranking of the rows changed."""
    coeffs = coeffs or PowerCoefficients.from_spec()
    # the 802.11ay rows are measured on the calibrated chain only (no analytic side): not rerun here
    built = [s for s in schemes if s.status == "built" and s.waveform not in AY_WAVEFORMS]

    def run(fe_, co_, irr_, margin_=None):
        pa_evm = pa_isolated_evm_db(fe_.pa_model, fe_.obo_db, fe_.obo_reference) if fe_.pa_enabled else None
        return [evaluate_scheme(s, fe_, co_, pa_evm, time_domain=False, irr_cal_db=irr_, dec_margin_db=margin_)
                for s in built]

    base = run(fe, coeffs, None)
    base_dec = {r.label: r.dec_mcs for r in base}
    base_dec_cal = {r.label: r.dec_mcs_cal for r in base}
    base_pj = {r.label: (r.power or {}).get("pj_per_bit") for r in base}
    base_mcs = {r.label: r.max_mcs for r in base}
    base_rank = _rank(base_pj)
    out = {"base": {"mcs": base_mcs, "dec_mcs": base_dec, "pj_per_bit": base_pj, "ranking": base_rank}, "knobs": []}
    for knob in sensitivity_knobs():
        for v in knob["values"]:
            fe_, co_, irr_, margin_ = _variant(fe, coeffs, knob, v)
            rows = run(fe_, co_, irr_, margin_)
            dec = {r.label: (r.dec_mcs_cal if knob["kind"] == "irr" else r.dec_mcs) for r in rows}
            ref_dec = base_dec_cal if knob["kind"] == "irr" else base_dec
            dec_moved = {lab: (ref_dec[lab], dec[lab]) for lab in dec if dec[lab] != ref_dec[lab]}
            pj = {r.label: (r.power or {}).get("pj_per_bit") for r in rows}
            mcs = {r.label: (r.max_mcs_cal if knob["kind"] == "irr" else r.max_mcs) for r in rows}
            ref_mcs = {r.label: r.max_mcs_cal for r in base} if knob["kind"] == "irr" else base_mcs
            moved = {lab: (ref_mcs[lab], mcs[lab]) for lab in mcs if mcs[lab] != ref_mcs[lab]}
            entry = {"knob": knob["name"], "value": v, "source": knob["source"], "mcs_moved": moved,
                     "dec_mcs_moved": dec_moved,
                     "pj_per_bit": pj, "ranking": _rank(pj), "ranking_changed": _rank(pj) != base_rank,
                     "pj_ratio_max": max((pj[lab] / base_pj[lab] for lab in pj if pj[lab] and base_pj[lab]), default=None),
                     "pj_ratio_min": min((pj[lab] / base_pj[lab] for lab in pj if pj[lab] and base_pj[lab]), default=None)}
            out["knobs"].append(entry)
            if progress:
                progress(entry)
    return out


def knob_value_text(v) -> str:
    """A knob end as printed: floats to 12 significant digits (an end computed from a spec value in
    fJ, × 1e-15, carries a binary tail otherwise), anything else as it is."""
    return repr(float(f"{v:.12g}")) if isinstance(v, float) else str(v)


def _rank(pj: dict) -> list[str]:
    return [lab for lab, v in sorted(pj.items(), key=lambda kv: (kv[1] is None, kv[1] or 0))]


def sensitivity_markdown(sens: dict) -> str:
    lines = ["## sensitivity: which guesses decide the verdict", "",
             "base pJ/bit ranking (best first): " + " < ".join(sens["base"]["ranking"]), "",
             "| knob (source) | at | conformance cap moved | decoder cap moved | pJ/bit × (min … max over rows) | ranking changed |",
             "|---|---|---|---|---|---|"]
    for e in sens["knobs"]:
        moved = ", ".join(f"{lab}: {a}→{b}" for lab, (a, b) in e["mcs_moved"].items()) or "none"
        dmoved = ", ".join(f"{lab}: {a}→{b}" for lab, (a, b) in e["dec_mcs_moved"].items()) or "none"
        ratio = ("—" if e["pj_ratio_min"] is None else f"{e['pj_ratio_min']:.2f} … {e['pj_ratio_max']:.2f}")
        lines.append(f"| {e['knob']} ({e['source']}) | {knob_value_text(e['value'])} | {moved} | {dmoved} | {ratio} | "
                     f"{'YES' if e['ranking_changed'] else 'no'} |")
    return "\n".join(lines) + "\n"


def report_json(rep: dict) -> dict:
    """The report without the live ``Row`` objects."""
    return {k: v for k, v in rep.items() if not k.startswith("_")}


__all__ = ["Scheme", "Row", "PENDING", "NOT_A_SCHEME", "NOT_A_CHIP_CHANNEL", "scheme_matrix", "measured_irr_after_cal_db",
           "evaluate_scheme", "build", "default_matrix", "to_markdown", "cross_checks", "sensitivity", "sensitivity_knobs",
           "sensitivity_markdown", "report_json", "PowerReport", "evaluate_ay", "knob_value_text"]
