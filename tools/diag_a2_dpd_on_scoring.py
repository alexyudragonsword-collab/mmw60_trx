"""Diagnostic (ROADMAP A2): is the predistorter the DPD step writes better than
none where the final check reads it?

Since wifitrx 0.7.53 the calibration sequence's ``dpd`` step trains on its own
burst (at least 6528 Nyquist-rate samples) and keeps the pass that reads best
there, in the isolation view of the data symbols.  The final check reads the
TX EVM in the modem form on the capture-length scoring waveform.  Seed 0 of
example 03's 640 MHz column read 0.4 dB *worse* with the DPD step than
without at 8-symbol captures and 2.5 dB better at 32.

Part A, many calibrations: for every training waveform (``waveform_seed``), K
and capture length the sequence runs twice -- with the DPD step and without
-- each trimmed to the preset back-off as example 03 does.  Each chain is
read on its own scoring waveform (what the final check prints) and on one
long reference burst of independent data (seed 1000 + waveform_seed), and the
DPD run's chain is read again with its predistorter taken out and nothing
else touched (``bypass``).  ``on - bypass`` is the predistorter alone at that
drive; ``on - off`` also carries what the drive trim did differently.

Part B, one calibration, many bursts (wifi_trx_cal's reading in
mmw60_trx#103, B58 there): the two seed-0 calibrations at K = 32 (8- and
32-symbol captures), each chain read on 24 bursts of other data at two
lengths, predistorter in and out.

Every reading is ``sequence.tx_snapshot``'s, in both of its views: the modem
form (LTF channel estimate, pilot CPE: ``tx_evm_modem_db``) and the isolation
view (per-tone equaliser against the reference: what the DPD step judges by).
Three more come from the same capture, alignment and gain:

- ``ltf``: how far the channel the receiver takes from the LTF pair (smoothed
  as the modem form smooths it) is from the channel the data symbols went
  through (per-tone least squares against the reference), as an error power
  relative to the channel, dB.  The modem form equalises the data with the
  first, the isolation view with the second, so ``iso`` and ``ltf`` added as
  powers predict ``modem`` (``sum`` in the tables);
- ``pre`` / ``tdd``: the unequalised time-domain error of the preamble
  (GI2 + two LTFs) and of the data part.

Reading only: the vendored sequence runs unchanged, the chains are
``CalRun.chains``.

    python tools/diag_a2_dpd_on_scoring.py [--seeds 24] [--jobs 4] [--ks 1,32] [--captures 8,32] [--rows]
"""
from __future__ import annotations

import argparse
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

BASE_HZ, STANDARD, OVERSAMPLING, DRIVE = 20e6, "11ac", 2, 0.12
VIEWS = ("modem", "iso", "ltf", "pre", "tdd")


def _cfg_for(k: int, n: int, seed: int):
    """``run_cal_on``'s own choice of scoring waveform at this K."""
    from mmw60.calcheck import scoring_config, upclocked_scoring_config
    cfg, _ = scoring_config(BASE_HZ * k, OVERSAMPLING, n, seed=seed)
    if cfg is None:
        cfg, _ = upclocked_scoring_config(BASE_HZ, k, OVERSAMPLING, n, standard=STANDARD, seed=seed)
    return cfg


def _read(tx, cfg, n_warmup: int = 512, n_guard: int = 64) -> dict:
    """``tx_snapshot``'s capture, alignment and gain, scored in both views, plus what the module docstring lists."""
    from mmw60.vendor.wifitrx.cal.sequence import (DEFAULT_CE_SMOOTH_TONES, channel_estimate, demodulate_ofdm,
                                                   score_views, scoring_frame, smooth_channel_estimate)
    from mmw60.vendor.wifitrx.cal.sync import align_delay, compensate_delay
    frame, cols, pilots = scoring_frame(cfg)
    x = frame.x * DRIVE
    xp = np.concatenate([x[-n_warmup:], x, x[:n_guard]])
    y = tx(xp)
    y = compensate_delay(y, align_delay(xp, y, max_lag=n_guard // 2)[2]["lag_total"], n_warmup, len(x))
    yn = y / (np.vdot(x, y) / np.vdot(x, x)) / DRIVE
    v = score_views(yn, frame, cols, pilots, cfg.n_symbols)
    n = frame.preamble_len

    def nmse_db(a, b) -> float:
        return 10.0 * np.log10(float((np.abs(a - b) ** 2).sum() / (np.abs(b) ** 2).sum()))

    data = np.ones(frame.config.n_active, dtype=bool)
    data[cols] = False
    ref = frame.data.tx_symbols[:cfg.n_symbols]
    syms = demodulate_ofdm(yn[n:], frame.data)[:cfg.n_symbols]
    h_data = (np.conj(ref) * syms).sum(0) / (np.abs(ref) ** 2).sum(0)       # the channel the data symbols went through
    plan = frame.config.plan()
    h_ltf = smooth_channel_estimate(channel_estimate(yn, frame), DEFAULT_CE_SMOOTH_TONES,
                                    None if plan.is_contiguous else plan.segments())
    return {"modem": float(v["evm_modem_db"]), "iso": float(v["evm_db"]), "ltf": nmse_db(h_ltf[data], h_data[data]),
            "pre": nmse_db(yn[:n], frame.x[:n]), "tdd": nmse_db(yn[n:], frame.x[n:])}


def power_sum_db(a, b):
    """Two error powers in dB, added."""
    return 10.0 * np.log10(10.0 ** (np.asarray(a) / 10.0) + 10.0 ** (np.asarray(b) / 10.0))


def _calibrate(k: int, n_sym: int, seed: int, with_dpd: bool):
    from mmw60.calcheck import run_cal_at
    from mmw60.config import zero_if_60ghz
    from mmw60.frontend import Frontend60
    fe = Frontend60.from_config(zero_if_60ghz(k=8))
    run = run_cal_at(fe, k, BASE_HZ, standard=STANDARD, n_symbols=n_sym, obo_db=fe.obo_db, with_dpd=with_dpd,
                     waveform_seed=seed)
    return fe, run, run.chains[0]


def _point(args: tuple) -> dict:
    """Part A: one training waveform, both calibrations, both bursts."""
    k, n_sym, seed, ref_symbols = args
    bursts = {"own": _cfg_for(k, n_sym, seed), "ref": _cfg_for(k, ref_symbols, 1000 + seed)}
    out = {"k": k, "n_sym": n_sym, "seed": seed}
    for name, with_dpd in (("on", True), ("off", False)):
        fe, run, tx = _calibrate(k, n_sym, seed, with_dpd)
        out[f"{name}_final"] = float(run.final_views["tx_evm_modem_db"])
        out[f"{name}_obo"] = float(fe.psat_dbm - run.pout_dbm)
        for b, cfg in bursts.items():
            out.update({f"{name}_{b}_{v}": x for v, x in _read(tx, cfg).items()})
        if with_dpd:
            out.update(kept=int(run.dpd_kept or 0), trained=int(run.dpd_train_symbols), has_dpd=tx.dpd is not None,
                       step_before=float(run.dpd_before_db), step_after=float(run.dpd_after_db))
            tx.dpd = None                              # the same chain without its predistorter
            for b, cfg in bursts.items():
                out.update({f"bypass_{b}_{v}": x for v, x in _read(tx, cfg).items()})
    return out


def _bursts(args: tuple) -> dict:
    """Part B: one calibration (seed 0), its chain read on many bursts, predistorter in and out."""
    k, n_sym, lengths, n_bursts = args
    _, run, tx = _calibrate(k, n_sym, 0, True)
    dpd = tx.dpd
    out = {"k": k, "n_sym": n_sym, "kept": int(run.dpd_kept or 0), "vga_db": float(tx.params.vga_gain_db)}
    for n in lengths:
        for state, d in (("on", dpd), ("bypass", None)):
            tx.dpd = d
            rows = [_read(tx, _cfg_for(k, n, s)) for s in range(n_bursts)]
            for v in VIEWS:
                out[f"{state}_{n}_{v}"] = [r[v] for r in rows]
    return out


def _stats(d: np.ndarray) -> str:
    return (f"{d.mean():+6.2f} {np.median(d):+6.2f} {d.min():+6.2f} {d.max():+6.2f} "
            f"{int((d > 0.05).sum()):>3}/{len(d)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, default=24)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--ks", default="1,32")
    ap.add_argument("--captures", default="8,32")
    ap.add_argument("--ref-symbols", type=int, default=82)
    ap.add_argument("--rows", action="store_true", help="print every training waveform's readings")
    a = ap.parse_args(argv)
    ks = [int(x) for x in a.ks.split(",")]
    caps = [int(x) for x in a.captures.split(",")]
    jobs = [(k, n, s, a.ref_symbols) for k in ks for n in caps for s in range(a.seeds)]
    part_b = [(max(ks), n, (8, a.ref_symbols), a.seeds) for n in caps]
    t0 = time.time()
    if a.jobs > 1:
        with ProcessPoolExecutor(a.jobs) as pool:
            res = list(pool.map(_point, jobs, chunksize=2))
            one = list(pool.map(_bursts, part_b))
    else:
        res, one = [_point(j) for j in jobs], [_bursts(j) for j in part_b]
    print("engine: upclocked wifitrx time-domain baseband (linearised PA / PN models, no cycle-accurate PLL) -- "
          "spur / IM conclusions not endorsed")
    print("11ac 20 MHz base x K, the preset front end at its preset back-off; TX-alone EVM at the PA output, dB: "
          "modem = the modem form (what the final check prints), iso = the isolation view (what the DPD step judges "
          "by), ltf = the LTF channel estimate against the channel the data went through, sum = iso and ltf added as "
          f"powers, pre / tdd = the unequalised time-domain error of the preamble / of the data part  "
          f"[{time.time() - t0:.0f} s]")
    print(f"\n== A. {a.seeds} calibrations per cell (waveform_seed 0-{a.seeds - 1}), each with the DPD step (on) and "
          "without (off); bypass = the on chain with its predistorter taken out; own = the run's scoring waveform, "
          f"ref = {a.ref_symbols} symbols of other data ==")
    if a.rows:
        print(f"{'K':>3} {'cap':>4} {'seed':>4} {'kept':>4} {'step b/a':>13}   {'own: on':>8} {'bypass':>7} "
              f"{'off':>7}   {'ref: on':>8} {'bypass':>7} {'off':>7}   {'ref iso: on':>11} {'bypass':>7}   "
              f"{'ref ltf: on':>11} {'bypass':>7}")
        for r in res:
            print(f"{r['k']:>3} {r['n_sym']:>4} {r['seed']:>4} {r['kept']:>4} "
                  f"{r['step_before']:6.2f}/{r['step_after']:6.2f}   "
                  f"{r['on_own_modem']:8.2f} {r['bypass_own_modem']:7.2f} {r['off_own_modem']:7.2f}   "
                  f"{r['on_ref_modem']:8.2f} {r['bypass_ref_modem']:7.2f} {r['off_ref_modem']:7.2f}   "
                  f"{r['on_ref_iso']:11.2f} {r['bypass_ref_iso']:7.2f}   "
                  f"{r['on_ref_ltf']:11.2f} {r['bypass_ref_ltf']:7.2f}")
        print()
    print(f"{'K':>3} {'cap':>4} {'written':>8} {'trained':>8}   {'own: on':>8} {'bypass':>7} {'off':>7}   "
          f"{'ref: on':>8} {'bypass':>7} {'off':>7}   {'obo: on':>8} {'off':>6}   "
          "(mean modem-form EVM; back-off from Psat at the final check)")
    cells = {}
    for k in ks:
        for n in caps:
            rr = [r for r in res if r["k"] == k and r["n_sym"] == n]
            c = {key: np.array([r[key] for r in rr]) for key in rr[0] if key not in ("k", "n_sym", "seed", "has_dpd")}
            cells[k, n] = c
            assert all(abs(r["on_final"] - r["on_own_modem"]) < 5e-3 and abs(r["off_final"] - r["off_own_modem"]) < 5e-3
                       for r in rr), "the re-read on the run's own scoring waveform is not the final check's number"
            assert all(bool(r["kept"]) == r["has_dpd"] for r in rr), "kept and the chain's predistorter disagree"
            trained = "/".join(str(x) for x in sorted(set(c["trained"].tolist())))
            wrote = f"{int((c['kept'] > 0).sum())}/{len(rr)}"
            print(f"{k:>3} {n:>4} {wrote:>8} {trained:>8}   {c['on_own_modem'].mean():8.2f} "
                  f"{c['bypass_own_modem'].mean():7.2f} {c['off_own_modem'].mean():7.2f}   "
                  f"{c['on_ref_modem'].mean():8.2f} {c['bypass_ref_modem'].mean():7.2f} "
                  f"{c['off_ref_modem'].mean():7.2f}   {c['on_obo'].mean():8.2f} {c['off_obo'].mean():6.2f}")
    print("\npaired differences over the calibrations (dB; negative = better with the predistorter); mean, median, "
          "best, worst, how many read worse by more than 0.05 dB")
    print(f"{'K':>3} {'cap':>4}   {'difference':<40} {'mean':>6} {'median':>6} {'best':>6} {'worst':>6} {'worse':>6}")
    for (k, n), c in cells.items():
        for label, d in (("modem, on - off, own scoring waveform", c["on_own_modem"] - c["off_own_modem"]),
                         ("modem, on - off, reference burst", c["on_ref_modem"] - c["off_ref_modem"]),
                         ("modem, on - bypass, own scoring waveform", c["on_own_modem"] - c["bypass_own_modem"]),
                         ("modem, on - bypass, reference burst", c["on_ref_modem"] - c["bypass_ref_modem"]),
                         ("modem, bypass - off, reference burst", c["bypass_ref_modem"] - c["off_ref_modem"]),
                         ("iso, on - bypass, reference burst", c["on_ref_iso"] - c["bypass_ref_iso"]),
                         ("step's own reading, after - before", c["step_after"] - c["step_before"])):
            print(f"{k:>3} {n:>4}   {label:<40} {_stats(d)}")
    print("\nby the pass the step kept (the calibrations that wrote a predistorter; on - bypass on the reference "
          "burst, mean dB; positive = worse with the predistorter)")
    print(f"{'K':>3} {'cap':>4} {'kept':>5} {'n':>3}   {'step':>6} {'iso':>6} {'modem':>6} {'ltf':>6} {'pre':>6} "
          f"{'tdd':>6}   {'modem worse':>11}   {'ltf: on':>8} {'bypass':>7}")
    for (k, n), c in cells.items():
        for kept in sorted(set(c["kept"].tolist()) - {0}):
            m = c["kept"] == kept
            d_modem = (c["on_ref_modem"] - c["bypass_ref_modem"])[m]
            worse = f"{int((d_modem > 0.05).sum())}/{int(m.sum())}"
            print(f"{k:>3} {n:>4} {kept:>5} {int(m.sum()):>3}   {(c['step_after'] - c['step_before'])[m].mean():+6.2f} "
                  f"{(c['on_ref_iso'] - c['bypass_ref_iso'])[m].mean():+6.2f} {d_modem.mean():+6.2f} "
                  f"{(c['on_ref_ltf'] - c['bypass_ref_ltf'])[m].mean():+6.2f} "
                  f"{(c['on_ref_pre'] - c['bypass_ref_pre'])[m].mean():+6.2f} "
                  f"{(c['on_ref_tdd'] - c['bypass_ref_tdd'])[m].mean():+6.2f}   {worse:>11}   "
                  f"{c['on_ref_ltf'][m].mean():8.2f} {c['bypass_ref_ltf'][m].mean():7.2f}")
    print("\nscatter of one reading across the calibrations (dB, standard deviation of the modem form)")
    print(f"{'K':>3} {'cap':>4}   {'off: own':>9} {'ref':>6}   {'on: own':>9} {'ref':>6}")
    for (k, n), c in cells.items():
        print(f"{k:>3} {n:>4}   {c['off_own_modem'].std():9.2f} {c['off_ref_modem'].std():6.2f}   "
              f"{c['on_own_modem'].std():9.2f} {c['on_ref_modem'].std():6.2f}")
    print(f"\n== B. one calibration (waveform_seed 0) at K = {max(ks)}, its chain read on {a.seeds} bursts of other "
          f"data (data seed 0-{a.seeds - 1}), predistorter in / taken out: mean and standard deviation over the "
          "bursts ==")
    print(f"{'cap':>4} {'kept':>5} {'VGA dB':>7} {'burst':>6}   {'iso: in':>8} {'out':>7} {'sd in':>6} {'sd out':>6}   "
          f"{'modem: in':>9} {'out':>7} {'in - out':>8} {'worse':>6}   {'ltf: in':>8} {'out':>7}   {'sum: in':>8} "
          f"{'out':>7}   {'pre: in':>8} {'out':>7}   {'tdd: in':>8} {'out':>7}")
    for o in one:
        for n in (8, a.ref_symbols):
            g = {f"{s}_{v}": np.array(o[f"{s}_{n}_{v}"]) for s in ("on", "bypass") for v in VIEWS}
            d = g["on_modem"] - g["bypass_modem"]
            worse = f"{int((d > 0.05).sum())}/{len(d)}"
            print(f"{o['n_sym']:>4} {o['kept']:>5} {o['vga_db']:7.3f} {n:>6}   {g['on_iso'].mean():8.2f} "
                  f"{g['bypass_iso'].mean():7.2f} {g['on_iso'].std():6.2f} {g['bypass_iso'].std():6.2f}   "
                  f"{g['on_modem'].mean():9.2f} {g['bypass_modem'].mean():7.2f} {d.mean():+8.2f} {worse:>6}   "
                  f"{g['on_ltf'].mean():8.2f} {g['bypass_ltf'].mean():7.2f}   "
                  f"{power_sum_db(g['on_iso'], g['on_ltf']).mean():8.2f} "
                  f"{power_sum_db(g['bypass_iso'], g['bypass_ltf']).mean():7.2f}   "
                  f"{g['on_pre'].mean():8.2f} {g['bypass_pre'].mean():7.2f}   "
                  f"{g['on_tdd'].mean():8.2f} {g['bypass_tdd'].mean():7.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
