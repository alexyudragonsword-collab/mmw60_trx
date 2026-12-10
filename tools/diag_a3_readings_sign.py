"""Diagnostic (ROADMAP A3): why the calibrated time-domain reading parts from the
looked-up analytic floor with opposite signs on the two bases.

Example 04 section 1b reads every zero-IF 802.11be row twice: on its calibrated
chain in the time domain ("measured") and as the analytic sum with the measured
IRR ("looked up").  On the 11ac 20 MHz base the measured reading is worse than
the looked-up one, on the 11be 80 MHz base better.  This script takes the
difference apart by isolation (one impairment on, read directly; never
all-minus-one) and by replacing the receiver's two estimators with genies on
the same packets:

1. the raw chain with the IQ mismatch off and only the PA, or only the two LOs'
   phase noise, on: the analytic term, the reading with a genie common phase
   and a genie channel estimate, and what the receiver's own channel estimate
   and pilot phase add back;
2. the PA alone on a band-limited Gaussian envelope: the error over all
   frequencies (what the analytic term counts) and the part that falls on the
   occupied band (what a receiver reads);
3. the calibrated chains, everything on (example 04 section 1b's reading), split the
   same way, against the looked-up floor without the multipath ISI;
4. the calibrated chains again with the channel-estimate smoothing span forced
   to 1, 3 and 9 tones: the reading, and the error the channel estimate adds.

Genie common phase: each symbol rotated by its LS phase over every tone against
the reference (wifitrx's ``correct_cpe``).  Genie channel estimate: after that,
each tone divided by its LS gain over the packet's symbols; the fit takes
1 / n_symbols of an error that is independent from symbol to symbol with it,
and the reading is corrected by that factor.

Reading only: nothing in the library is changed.  Linearised time-domain engine
(iron rule 6): no spur or intermodulation conclusion here.

    python tools/diag_a3_readings_sign.py [--packets 6] [--quick]
"""
from __future__ import annotations

import argparse
import copy
import dataclasses as dc
import time

import numpy as np


def _db(x: float) -> float:
    return float(10 * np.log10(max(float(x), 1e-30)))


def _evm(eq: np.ndarray, ref) -> float:
    tx = ref.symbols[:, ref.data_cols]
    return float(np.mean(np.abs(eq[:, ref.data_cols] - tx) ** 2) / np.mean(np.abs(tx) ** 2))


def split(cfg, fe, chains=None, n_packets: int = 6) -> dict:
    """One row's reading with the receiver as it is, with a genie common phase,
    and with a genie channel estimate as well (linear power ratios, the mean
    over ``n_packets``); ``first_db`` is the first packet as the receiver
    reads it, example 04's single-packet number."""
    from mmw60.rx.receiver import receive
    from mmw60.rx.tracking import smoothed_cpe
    from mmw60.sim.link import LinkSim
    from mmw60.vendor.wifitrx.metrics.cpe import correct_cpe, correct_cpe_pilots

    off = dc.replace(cfg, rx=dc.replace(cfg.rx, cpe_tracking=False))
    sim = LinkSim(off, frontend=fe, chains=None if chains is None else copy.deepcopy(chains))
    rng = np.random.default_rng(cfg.seed)
    acc = {"rx": [], "genie_cpe": [], "genie": []}
    spans = []
    for _ in range(n_packets):
        ref, frame = sim.transmit(rng)
        y, _, _ = sim.impair(frame.x, rng, None)
        r = receive(y, frame, ref, sim.phy, off.rx, True)
        eq = r.eq_symbols                               # equalised by the receiver's estimate, no phase tracking yet
        spans.append(r.ce_span)
        if cfg.rx.cpe_window_symbols > 1:               # the receiver's own tracker, as rx.receiver applies it
            own = smoothed_cpe(eq, ref.pilot_cols, ref.pilots, cfg.rx.cpe_window_symbols)
        else:
            own = correct_cpe_pilots(eq, ref.pilot_cols, ref.pilots)
        acc["rx"].append(_evm(own, ref))
        e1 = correct_cpe(eq, ref.symbols)
        acc["genie_cpe"].append(_evm(e1, ref))
        h = np.sum(e1 * np.conj(ref.symbols), axis=0) / np.sum(np.abs(ref.symbols) ** 2, axis=0)
        e2 = correct_cpe(e1 / h, ref.symbols)
        acc["genie"].append(_evm(e2, ref) / (1.0 - 1.0 / eq.shape[0]))
    out = {k: float(np.mean(v)) for k, v in acc.items()}
    out.update(first_db=_db(acc["rx"][0]), packets_db=[_db(v) for v in acc["rx"]],
               spans=sorted(set(spans)), n_pilots=int(len(ref.pilot_cols)),
               n_data=int(len(ref.data_cols)), n_symbols=int(eq.shape[0]))
    return out


def isolate(cfg, pa: bool, pn: bool):
    """The row's config on a flat channel with the IQ mismatch and the
    converters off and only the named impairments on."""
    from mmw60.config import ChannelConfig
    fe = cfg.frontend
    fe = dc.replace(fe, pa=dc.replace(fe.pa, model=fe.pa.model if pa else "ideal"),
                    converters=dc.replace(fe.converters, enabled=False), iq=dc.replace(fe.iq, enabled=False))
    lo = dc.replace(cfg.lo, phase_noise=dc.replace(cfg.lo.phase_noise, apply="both" if pn else "off"))
    return dc.replace(cfg, frontend=fe, lo=lo, channel=ChannelConfig(model="flat"))


def pa_in_band(fe, occupied_fraction: float, n: int = 1 << 16, seed: int = 3) -> tuple[float, float]:
    """The PA alone at the front end's back-off on a Gaussian envelope that
    fills ``occupied_fraction`` of the sampled band: the LS-gain-removed error
    over all frequencies and its part on the occupied band, both in dB against
    the signal."""
    from mmw60.pa.rapp import drive_for_obo
    rng = np.random.default_rng(seed)
    m = max(int(round(n * occupied_fraction / 2)), 1)
    f = np.fft.fftfreq(n) * n
    band = np.abs(f) <= m
    spec_x = np.where(band, rng.standard_normal(n) + 1j * rng.standard_normal(n), 0.0)
    x = np.fft.ifft(spec_x)
    x = x / np.sqrt(np.mean(np.abs(x) ** 2))
    y = fe.pa_model(drive_for_obo(fe.pa_model, x, fe.obo_db, reference=fe.obo_reference) * x)
    g = np.vdot(x, y) / np.vdot(x, x)
    e = np.fft.fft(y - g * x)
    sig = float(np.sum(np.abs(np.fft.fft(g * x)) ** 2))
    return _db(np.sum(np.abs(e) ** 2) / sig), _db(np.sum(np.abs(e[band]) ** 2) / sig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--packets", type=int, default=12, help="packets averaged per reading (default 12)")
    ap.add_argument("--quick", action="store_true", help="K = 8 on each base, 2 packets: a smoke run")
    args = ap.parse_args()
    n = 2 if args.quick else args.packets

    from mmw60 import __version__, compare
    from mmw60.calcheck import run_cal_at
    from mmw60.config import ChannelConfig, zero_if_60ghz
    from mmw60.frontend import Frontend60
    from mmw60.frontend.grid import analytic_floors, pa_isolated_evm_db
    from mmw60.sim.link import evm_at

    print(f"mmw60 {__version__}; linearised time-domain baseband engine: no spur or intermodulation "
          "conclusion can be read here (iron rule 6)")
    print(f"ROADMAP A3: the measured and the looked-up calibrated readings, taken apart; {n} packets per reading")
    t0 = time.time()
    rows = [s for s in compare.default_matrix() if s.status == "built" and s.topology == "upclock_zero_if"
            and s.waveform in ("be", "be_upclocked") and s.cfg.frontend.model == "zero_if_chain"]
    if args.quick:
        rows = [s for s in rows if s.cfg.upclock_k == 8]

    def name(s) -> str:
        c = s.cfg
        at = "" if c.carrier_hz > 50e9 else f" @{c.carrier_hz / 1e9:g}G"
        return f"{c.phy.standard} {c.phy.bandwidth_hz / 1e6:g}M x{c.upclock_k}{at}"

    captured = [s for s in rows if analytic_floors(s.cfg, Frontend60.from_config(s.cfg))["cfo_captured"]]
    for s in rows:
        if s not in captured:
            print(f"left out: {s.label} (its CFO is outside the estimator's range: the reading is not a floor)")
    rows = captured

    print("\n== 1. isolation on the raw chain (IQ mismatch and converters off, flat, no noise; 60 GHz rows): one "
          "impairment on, dB")
    print("   analytic = the term the looked-up floor uses; genie = common phase and channel estimate both ideal;")
    print("   +CE = what the receiver's own channel estimate adds, +pilots = what its pilot phase adds on top")
    print("   (none on: the chain's own floor, for scale)")
    print(f"{'row':<18}{'only':<5}{'analytic':>9}{'genie':>8}{'genie-an.':>10}{'+CE':>7}{'+pilots':>8}"
          f"{'receiver':>9}{'rx-an.':>8}  span  pilots/data")
    for s in rows:
        if s.cfg.upclock_k == 1:
            continue                                   # the K = 1 rows are the 6 GHz WiFi 7 chain: section 3 has them
        for what, (pa, pn) in (("PA", (True, False)), ("PN", (False, True)), ("none", (False, False))):
            c = isolate(s.cfg, pa, pn)
            fe = Frontend60.from_config(c)
            r = split(c, fe, None, n)
            if what == "none":
                print(f"{name(s):<18}{what:<5}{'':9}{_db(r['genie']):8.2f}{'':25}{_db(r['rx']):9.2f}{'':8}  "
                      f"{r['spans']}", flush=True)
                continue
            a = analytic_floors(c, fe)["floor_db"]
            print(f"{name(s):<18}{what:<5}{a:9.2f}{_db(r['genie']):8.2f}{_db(r['genie']) - a:+10.2f}"
                  f"{_db(r['genie_cpe'] / r['genie']):+7.2f}{_db(r['rx'] / r['genie_cpe']):+8.2f}"
                  f"{_db(r['rx']):9.2f}{_db(r['rx']) - a:+8.2f}  {r['spans']}  {r['n_pilots']}/{r['n_data']}",
                  flush=True)

    fe = Frontend60.from_config(zero_if_60ghz(k=8))    # example 04's one front end
    pa_evm = pa_isolated_evm_db(fe.pa_model, fe.obo_db, fe.obo_reference)
    print(f"\n== 2. the PA alone at {fe.obo_db:g} dB from {fe.obo_reference} on a band-limited Gaussian envelope, dB")
    print(f"   the analytic term (white envelope, every sample in band): {pa_evm:.2f}")
    print(f"{'occupied fraction of fs':<44}{'all frequencies':>16}{'on the band':>13}{'difference':>12}")
    seen = set()
    for s in rows:
        base = s.cfg.upclocked().base
        frac = base.n_active / (base.fft_size * base.oversampling)
        if (s.cfg.phy.standard, s.cfg.phy.bandwidth_hz) in seen:
            continue
        seen.add((s.cfg.phy.standard, s.cfg.phy.bandwidth_hz))
        tot, inb = pa_in_band(fe, frac)
        lab = (f"{frac:.3f} ({s.cfg.phy.standard} {s.cfg.phy.bandwidth_hz / 1e6:g}M: {base.n_active} of "
               f"{base.fft_size} x {base.oversampling})")
        print(f"{lab:<44}{tot:16.2f}{inb:13.2f}{inb - tot:+12.2f}")

    print("\n== 3. the calibrated chains, everything on (example 04 section 1b's measured reading), dB")
    print("   looked up = the analytic sum with the measured IRR, without the multipath ISI; table = the single")
    print("   packet example 04 reads; the other columns are the mean over the packets, the last their spread")
    print(f"{'row':<18}{'looked up':>10}{'table':>8}{'table-l.u.':>11}{'genie':>8}{'genie-l.u.':>11}{'+CE':>7}"
          f"{'+pilots':>8}{'receiver':>9}{'rx-l.u.':>9}{'packets min … max':>19}  span")
    cal = {}
    for s in rows:
        c = s.cfg
        phy = c.upclocked()
        run = run_cal_at(fe, c.upclock_k, c.phy.bandwidth_hz, oversampling=c.phy.oversampling,
                         standard=c.phy.standard, obo_db=fe.obo_db if fe.pa_enabled else None, with_dpd=False)
        if run.chains is None:
            print(f"{name(s):<18}  no scoring waveform at this width")
            continue
        flat = dc.replace(c, channel=ChannelConfig(model="flat"))
        cal[s.label] = (flat, run.chains[:2])
        irr, _ = compare.measured_irr_after_cal_db(phy.bandwidth_eff)
        look = analytic_floors(flat, fe, pa_evm, irr)["floor_db"]
        table = evm_at(flat, None, n_packets=1, frontend=fe, chains=copy.deepcopy(run.chains[:2]))["evm_db"]
        r = split(flat, fe, run.chains[:2], n)
        if abs(r["first_db"] - table) > 1e-6:
            raise SystemExit(f"{name(s)}: the replayed receiver reads {r['first_db']:.6f} dB, the link "
                             f"{table:.6f} dB: the split is not the receiver's own reading")
        print(f"{name(s):<18}{look:10.2f}{table:8.2f}{table - look:+11.2f}{_db(r['genie']):8.2f}"
              f"{_db(r['genie']) - look:+11.2f}{_db(r['genie_cpe'] / r['genie']):+7.2f}"
              f"{_db(r['rx'] / r['genie_cpe']):+8.2f}{_db(r['rx']):9.2f}{_db(r['rx']) - look:+9.2f}"
              f"{min(r['packets_db']):10.2f} …{max(r['packets_db']):7.2f}  {r['spans']}", flush=True)

    print("\n== 4. the calibrated chains with the channel-estimate smoothing span forced, dB")
    print("   reading = the receiver's; (CE) = the error its channel estimate adds, against the signal: the reading")
    print("   with a genie common phase less the reading with a genie channel estimate as well")
    print(f"{'row':<18}{'1 tone':>18}{'3 tones':>18}{'9 tones':>18}{'auto':>18}  auto span")
    for s in rows:
        if s.label not in cal:
            continue
        flat, chains = cal[s.label]
        cells = []
        for span in (1, 3, 9, None):
            c = flat if span is None else dc.replace(
                flat, rx=dc.replace(flat.rx, ce_smooth_auto=False, ce_smooth_tones=span))
            r = split(c, fe, chains, n)
            cells.append(f"{_db(r['rx']):9.2f} ({_db(r['genie_cpe'] - r['genie']):6.1f})")
        print(f"{name(s):<18}" + "".join(cells) + f"  {r['spans']}", flush=True)
    print(f"\n{time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
