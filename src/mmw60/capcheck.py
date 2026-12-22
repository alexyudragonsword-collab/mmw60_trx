"""Does the decoder carry what the comparison table says it does, on the calibrated chains? (ROADMAP A3)

Example 17's computation (``examples/17_decoder_cap_on_calibrated_chains.py``).
The table's decoder cap on a calibrated chain (example 04 §4b, right of the
bar; ``compare.evaluate_scheme``: ``dec_mcs_cal_td``) is a prediction from an
EVM reading: the chain's floor, measured on a flat channel with no noise, is
taken as one more noise term against the ideal-chain thresholds
(``frontend.grid.decoder_cap``).  On these chains most of that floor is PA
distortion, which is neither white across the tones nor the same from symbol
to symbol, and the cap of every 802.11be row sits 0.3-1.2 dB over an MCS
line.  Example 05 checks the same rule by packet error rate on the *raw*
chain; nothing had run a coded packet on a calibrated one.

So each row is run as the table reads it — the same schemes
(``compare.default_matrix``), the same front-end instance, the same
calibration (``compare.calibrated_link``: wifitrx's sequence on the row's own
chains, topology A's chip as built), flat channel — and its packet error rate
is swept at the cap MCS and at the one above.  The reading is turned back
into the rule's own unit: the **equivalent floor**, the noise term that would
put the PER crossing where it was measured,

    floor_eq = 10·log10( 10^(−T/10) − 10^(−SNR_measured/10) )

and the cap is asked again from that floor.  ``floor_eq − floor`` is what the
EVM reading misses for the decoder.

Beside it, the same chain's error is read symbol by symbol (``symbol_spread``):
an EVM is a mean over a packet's OFDM symbols, an LDPC codeword lives inside
about one of them, and a packet is lost with its worst codeword.  The reading
that goes with a packet error rate of 1e-2 is the worst symbol of the packet
at the 99th percentile; it is taken twice, on the table's front end and on
the same front end with the LO phase noise off (``lo_off``): what of that
tail is the phase noise's, row by row.

The sweep runs on a flat channel, so what it checks is the cap *without* the
channel's tail beyond the guard interval (``dec_mcs_cal_td_flat``); the two
rows where that tail moves the floor (1.28 and 2.56 GHz) are marked, and the
tail stays what it was: an analytic term (ROADMAP A3).
"""
from __future__ import annotations

import dataclasses as dc
import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import compare, spec
from .config import Mmw60Config, zero_if_60ghz
from .frontend import Frontend60
from .frontend.grid import MAX_MCS, decoder_cap
from .rx.receiver import receive
from .sim.curves import CurveSpec, run_curves

#: packet error rate the thresholds are read at (``data/spec/per_thresholds.yaml``)
TARGET = 1e-2
#: SNR points round the predicted crossing [dB]: the step, the stopping rule and the refinement
#: of the two points bracketing the target are the threshold table's own
#: (``tools/measure_thresholds.py``), so the log-linear interpolation is the same on both sides
#: of "predicted / measured"; a sweep stops at the first point past the target, so the points
#: over the crossing cost nothing
GRID_DB = tuple(-1.5 + 0.5 * i for i in range(16))
QUICK_GRID_DB = (-1.0, 1.0, 3.0)
#: packets / packet errors a grid point stops at, then the two points bracketing the target run on
PACKETS, ERRORS = 200, 15
REFINE_ERRORS, REFINE_MAX_PACKETS = 60, 3000
#: noise-free packets the symbol-by-symbol reading takes per row: its tail figure is the packet at
#: the 99th percentile, the fourth worst of these
SPREAD_PACKETS = 400
#: the standard whose rows are checked (the rows whose cap sits within a dB of a line)
STANDARD = "11be"


def reference_config() -> Mmw60Config:
    """The config the table's shared front end is built from (example 04; the interface's
    ``guiutil.reference_config`` at the preset carrier — a test holds the two together)."""
    return zero_if_60ghz(k=8)


def lo_off(cfg: Mmw60Config) -> Mmw60Config:
    """``cfg`` with the LO phase noise off and nothing else changed: the diagnostic front end."""
    return dc.replace(cfg, lo=dc.replace(cfg.lo, phase_noise=dc.replace(cfg.lo.phase_noise, apply="off")))


def required_snr_db(threshold_db: float, floor_db: float) -> float | None:
    """SNR at which a floor taken as noise leaves the ideal threshold: the rule of
    ``frontend.grid.decoder_cap``.  None where the floor alone is over the threshold."""
    lin = 10 ** (-threshold_db / 10) - 10 ** (floor_db / 10)
    return None if lin <= 0 else float(-10 * math.log10(lin))


def equivalent_floor_db(threshold_db: float, measured_snr_db: float | None) -> float | None:
    """The rule read backwards: the floor that, as noise, puts the crossing at ``measured_snr_db``.
    None where there is no crossing, or where it is at or under the ideal threshold (no floor at
    all would explain it)."""
    if measured_snr_db is None:
        return None
    lin = 10 ** (-threshold_db / 10) - 10 ** (-measured_snr_db / 10)
    return None if lin <= 0 else float(10 * math.log10(lin))


def symbol_spread(sim, n_packets: int = SPREAD_PACKETS) -> dict:
    """The chain's error OFDM symbol by OFDM symbol, no noise: ``sim.packet``'s three steps with
    the equalised symbols kept, on the stream ``sim.cfg`` seeds.  ``evm_db`` is the packets' mean
    (the reading the table's floor is, at this link's MCS); ``symbol_std_db`` how far one symbol's
    EVM scatters round it; ``white_std_db`` what that scatter would be were the error white noise
    of the same power (each symbol averages its data tones); ``worst_symbol_db`` the mean over
    packets of the worst symbol's error power, ``worst_symbol_p99_db`` that worst symbol at the
    99th percentile of the packets (the packet a packet error rate of 1e-2 is decided on)."""
    if sim.cfg.rx.genie_csi:
        raise ValueError("symbol_spread reads the link's own channel estimate")
    rng = np.random.default_rng(sim.cfg.seed)
    per_symbol, per_packet = [], []
    tones = 0
    for _ in range(int(n_packets)):
        ref, frame = sim.transmit(rng)
        y, _, _ = sim.impair(frame.x, rng, None)
        res = receive(y, frame, ref, sim.phy, sim.cfg.rx, True)
        tx = ref.symbols[:, ref.data_cols]
        err = np.abs(res.eq_symbols[:, ref.data_cols] - tx) ** 2 / np.mean(np.abs(tx) ** 2)
        per_symbol.append(err.mean(axis=1))
        per_packet.append(float(err.mean()))
        tones = int(err.shape[1])
    worst = [float(s.max()) for s in per_symbol]
    every = np.concatenate(per_symbol)
    db = lambda p: float(10 * np.log10(p))                                  # noqa: E731
    return {"packets": int(n_packets), "symbols_per_packet": int(per_symbol[0].size), "data_tones": tones,
            "evm_db": db(np.mean(per_packet)), "symbol_std_db": float(np.std(10 * np.log10(every))),
            "white_std_db": float(10 / math.log(10) / math.sqrt(tones)),
            "worst_symbol_db": db(np.mean(worst)), "worst_symbol_p99_db": db(np.quantile(worst, 0.99)),
            "symbol_max_db": db(every.max()), "symbol_min_db": db(every.min())}


def _spread_job(job: tuple) -> dict:
    """One row's ``symbol_spread`` on its calibrated chains, from dicts: built where it runs, as a
    sweep's link is (``sim.curves._run``)."""
    cfg, fe_cfg, n_packets = job
    sim = compare.calibrated_link(Mmw60Config.from_dict(cfg), Frontend60.from_config(Mmw60Config.from_dict(fe_cfg)))
    return symbol_spread(sim, n_packets)


def spreads(rows: list[dict], sch: list, fe_cfg: Mmw60Config, n_packets: int = SPREAD_PACKETS,
            jobs: int = 1) -> None:
    """Each row's error symbol by symbol at its cap MCS, into the row: ``spread`` on the front end
    ``fe_cfg`` builds, ``spread_lo_off`` on the same one with the LO phase noise off (None where
    ``fe_cfg`` has none to switch off)."""
    by_label = {s.label: s for s in sch}
    names = [("spread", fe_cfg)] + ([("spread_lo_off", lo_off(fe_cfg))] if fe_cfg.lo.phase_noise.enabled else [])
    todo = [(r, name, (_with_mcs(by_label[r["label"]].cfg, r["cap"]).to_dict(), cfg.to_dict(), int(n_packets)))
            for r in rows for name, cfg in names]
    for r in rows:
        r["spread_lo_off"] = None
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            done = list(pool.map(_spread_job, [t[2] for t in todo]))
    else:
        done = [_spread_job(t[2]) for t in todo]
    for (r, name, _), sp in zip(todo, done):
        r[name] = sp


def schemes(standard: str = STANDARD) -> list:
    """The table's own rows of one base standard, in the table's order."""
    return [s for s in compare.default_matrix()
            if s.status == "built" and s.waveform not in compare.AY_WAVEFORMS and s.cfg.phy.standard == standard]


def _with_mcs(cfg: Mmw60Config, mcs: int) -> Mmw60Config:
    return dc.replace(cfg, phy=dc.replace(cfg.phy, mcs=int(mcs)))


def curve_specs(rows: list[dict], sch: list, fe_cfg: Mmw60Config, quick: bool = False) -> list[CurveSpec]:
    """Two sweeps per row: the cap MCS and the one above, the grid round each prediction."""
    by_label = {s.label: s for s in sch}
    out = []
    for r in rows:
        for c in r["checks"]:
            centre = c["predicted_snr_db"] if c["predicted_snr_db"] is not None else c["threshold_db"] + 6.0
            grid = [round(centre + d, 2) for d in (QUICK_GRID_DB if quick else GRID_DB)]
            kw = {} if quick else {"refine_errors": REFINE_ERRORS, "refine_max_packets": REFINE_MAX_PACKETS}
            out.append(CurveSpec(f"{r['label']} MCS{c['mcs']}", _with_mcs(by_label[r["label"]].cfg, c["mcs"]), grid,
                                 6 if quick else PACKETS, 2 if quick else ERRORS,
                                 tags={"label": r["label"], "mcs": c["mcs"]}, calibrated_on=fe_cfg, **kw))
    return out


def _check(standard: str, bandwidth_hz: float, mcs: int, floor_db: float) -> dict:
    t = spec.per_threshold_db(standard, bandwidth_hz, mcs)
    ci = spec.per_threshold_ci_db(standard, bandwidth_hz, mcs)
    return {"mcs": int(mcs), "threshold_db": float(t),
            "threshold_ci_db": None if ci is None else [float(v) for v in ci],
            "predicted_snr_db": required_snr_db(t, floor_db)}


def table_rows(sch: list, fe: Frontend60, progress=None) -> list[dict]:
    """What the comparison table says of each row (``compare.build`` on the same instance): the
    calibrated floor, the cap from it with and without the channel's tail, and the sweeps the
    check will run.  Rows without a calibrated cap are left out."""
    rep = compare.build(sch, fe, progress=progress)
    m = float(spec.value("assumed.decoder_cap_margin_db"))
    out = []
    for r in rep["rows"]:
        cap, floor = r["dec_mcs_cal_td_flat"], r["td_cal_evm_db"]
        if cap is None or floor is None:
            continue
        std, bw = r["standard"], r["base_bw_hz"]
        checks = [_check(std, bw, cap, floor)]
        if cap + 1 <= MAX_MCS[std] and spec.per_threshold_db(std, bw, cap + 1) is not None:
            checks.append(_check(std, bw, cap + 1, floor))
        out.append({"label": r["label"], "topology": r["topology"], "k": int(r["k"]), "base_bw_hz": float(bw),
                    "bw_eff_hz": float(r["bw_eff_hz"]), "standard": std, "source": r["td_cal_source"],
                    "floor_db": float(floor), "floor_with_tail_db": float(r["dec_floor_cal_td_db"]),
                    "cap": int(cap), "cap_with_tail": r["dec_mcs_cal_td"],
                    "cap_with_tail_range": list(r["dec_mcs_cal_td_range"]),
                    # how far the measured floor is over the cap's own line (positive = the cap holds)
                    "margin_db": float(-floor - (checks[0]["threshold_db"] + m)), "cap_margin_rule_db": m,
                    "checks": checks})
    return out


def _fill(row: dict, results: dict) -> None:
    """The sweeps' readings into a row: the crossing, its interval, the equivalent floor of each,
    and the cap asked again from the cap MCS's equivalent floor."""
    for c in row["checks"]:
        r = results[(row["label"], c["mcs"])]
        ci = r.get("ci") or {}
        c["measured_snr_db"] = r["snr_at_target"]
        c["measured_ci_db"] = None if ci.get("lo_db") is None else [float(ci["lo_db"]), float(ci["hi_db"])]
        c["errors_at_bracket"] = ci.get("errors_at_bracket")
        c["delta_db"] = (None if c["measured_snr_db"] is None or c["predicted_snr_db"] is None
                         else float(c["measured_snr_db"] - c["predicted_snr_db"]))
        c["floor_eq_db"] = equivalent_floor_db(c["threshold_db"], c["measured_snr_db"])
        c["floor_eq_ci_db"] = (None if c["measured_ci_db"] is None else
                               [equivalent_floor_db(c["threshold_db"], v) for v in c["measured_ci_db"]])
        c["floor_gap_db"] = None if c["floor_eq_db"] is None else float(c["floor_eq_db"] - row["floor_db"])
        c["sweep"] = {k: r["sweep"][k] for k in ("snr_db", "per", "n_packets", "n_errors")}
    cap = row["checks"][0]
    row["floor_eq_db"], row["floor_eq_ci_db"] = cap["floor_eq_db"], cap["floor_eq_ci_db"]
    row["cap_measured"] = row["cap_measured_range"] = row["margin_measured_db"] = None
    row["margin_measured_ci_db"] = None
    row["verdict"] = "no crossing"
    if cap["floor_eq_db"] is None:
        return
    std, bw, m = row["standard"], row["base_bw_hz"], row["cap_margin_rule_db"]
    row["cap_measured"] = decoder_cap(cap["floor_eq_db"], std, bw)["mcs"]
    row["margin_measured_db"] = float(-cap["floor_eq_db"] - (cap["threshold_db"] + m))
    ends = [e for e in (cap["floor_eq_ci_db"] or []) if e is not None]
    if len(ends) == 2:
        # the interval's ends, the worse floor first: (low, high), as decoder_cap's own range is written
        row["cap_measured_range"] = [decoder_cap(e, std, bw)["mcs"] for e in (max(ends), min(ends))]
    # how far the equivalent floor clears the cap's line, over both intervals at once: the measured
    # crossing's and the threshold's own (the line moves with T, and so does the floor read back
    # through it), corner to corner
    low, high = row["margin_measured_db"], row["margin_measured_db"]
    if cap["measured_ci_db"] is not None:
        corners = []
        for t in (cap.get("threshold_ci_db") or [cap["threshold_db"]] * 2):
            for snr in cap["measured_ci_db"]:
                e = equivalent_floor_db(t, snr)                 # None: under the threshold, no floor at all
                corners.append(math.inf if e is None else -e - (t + m))
        low, high = float(min(corners)), float(max(corners))
        row["margin_measured_ci_db"] = [low, None if math.isinf(high) else high]
    row["verdict"] = "holds" if low >= 0 else "on the line" if high >= 0 else "does not hold"


def header(fe: Frontend60, fe_cfg: Mmw60Config, quick: bool) -> dict:
    d = fe.describe()
    return {"standard": STANDARD, "target_per": TARGET, "grid_db": list(GRID_DB), "packets": PACKETS, "errors": ERRORS,
            "refine_errors": REFINE_ERRORS, "refine_max_packets": REFINE_MAX_PACKETS, "quick": bool(quick),
            "cap_margin_db": float(spec.value("assumed.decoder_cap_margin_db")),
            "floor_packets": compare.cal_td_packets(), "spread_packets": 4 if quick else SPREAD_PACKETS,
            "frontend": {"pa": d["pa"], "obo_db": d["obo_db"], "obo_reference": d["obo_reference"],
                         "pout_dbm": d["pout_dbm"], "lo_ipn_dbc": d["lo_ipn_dbc"],
                         "lo_phase_noise": bool(fe_cfg.lo.phase_noise.enabled)},
            "frontend_from": {"topology": fe_cfg.topology, "k": int(fe_cfg.upclock_k),
                              "carrier_hz": float(fe_cfg.carrier_hz)}}


def build(sch: list | None = None, fe_cfg: Mmw60Config | None = None, quick: bool = False, jobs: int = 1,
          progress=None, cache_dir=None, labels=None) -> dict:
    """The report: ``{"header": ..., "rows": [...]}``, JSON-safe.  ``progress(section, value)`` is
    called as each part is ready; ``labels`` picks rows by label; ``quick`` cuts every sweep to
    three thin points (the numbers then mean nothing); ``cache_dir`` keeps finished sweeps
    (``sim.curves.run_curves``).  ``fe_cfg`` other than the table's (``lo_off`` of it, say) checks
    the rule on that front end: the rows' floors and caps are then that front end's own."""
    say = progress if progress is not None else (lambda section, value: None)
    fe_cfg = reference_config() if fe_cfg is None else fe_cfg
    fe = Frontend60.from_config(fe_cfg)
    sch = schemes() if sch is None else sch
    if labels is not None:
        sch = [s for s in sch if s.label in labels]
    rep = {"header": header(fe, fe_cfg, quick), "rows": []}
    say("header", rep["header"])
    rows = table_rows(sch, fe)
    say("table", rows)
    spreads(rows, sch, fe_cfg, 4 if quick else SPREAD_PACKETS, jobs)
    specs = curve_specs(rows, sch, fe_cfg, quick)
    res = run_curves(specs, TARGET, jobs, log=lambda line: say("curve", line), cache_dir=cache_dir)
    got = {(r["tags"]["label"], r["tags"]["mcs"]): r for r in res}
    for r in rows:
        _fill(r, got)
        rep["rows"].append(r)
    say("rows", rep["rows"])
    return rep


def summary(rep: dict) -> dict:
    """The report's bottom line: per verdict the labels, and the spread of ``floor_eq − floor`` at
    the cap MCS and at the one above."""
    out = {"holds": [], "on the line": [], "does not hold": [], "no crossing": []}
    gaps = {"cap": [], "above": []}
    for r in rep["rows"]:
        out[r["verdict"]].append(r["label"])
        for name, c in zip(("cap", "above"), r["checks"]):
            if c.get("floor_gap_db") is not None:
                gaps[name].append(c["floor_gap_db"])
    # where the cap MCS's equivalent floor sits against the same chain's symbol-by-symbol reading
    between = [r["label"] for r in rep["rows"]
               if r.get("floor_eq_db") is not None and r.get("spread")
               and r["spread"]["evm_db"] <= r["floor_eq_db"] <= r["spread"]["worst_symbol_db"]]
    span = lambda v: None if not v else [float(min(v)), float(max(v))]       # noqa: E731
    # the tail of the symbol-by-symbol reading over its mean, with the LO phase noise and without;
    # and where the equivalent floor sits against that tail
    tail = {name: [r[name]["worst_symbol_p99_db"] - r[name]["evm_db"] for r in rep["rows"] if r.get(name)]
            for name in ("spread", "spread_lo_off")}
    under = [r["floor_eq_db"] - r["spread"]["worst_symbol_p99_db"] for r in rep["rows"]
             if r.get("floor_eq_db") is not None and r.get("spread")]
    return {"verdicts": out, "between_mean_and_worst_symbol": between,
            "floor_gap_db": {k: span(v) for k, v in gaps.items()},
            "tail_over_evm_db": {"lo_on": span(tail["spread"]), "lo_off": span(tail["spread_lo_off"])},
            "floor_eq_minus_tail_db": span(under)}


def accepted(rep: dict) -> dict:
    """A full-size report in the shape of data/spec: derived.decoder_cap_per_check
    (``compare.PER_CHECK_KEY``) — per row the floor the check ran on, the table's cap and its
    threshold, and what the PER says of that cap, every figure at the two decimals example 17 prints.
    ``compare.per_checked_cap`` reads the entry to mark the table's column."""
    if rep["header"]["quick"]:
        raise ValueError("a quick report's numbers mean nothing; the entry is the full-size run's")

    def two(v):
        return None if v is None else float(f"{v:.2f}")
    rows = rep["rows"]
    ci = [r["margin_measured_ci_db"] or [None, None] for r in rows]
    return {"label": [r["label"] for r in rows],
            "floor_db": [two(r["floor_db"]) for r in rows],
            "cap": [int(r["cap"]) for r in rows],
            "threshold_db": [float(r["checks"][0]["threshold_db"]) for r in rows],
            "floor_eq_db": [two(r["floor_eq_db"]) for r in rows],
            "cap_per": [r["cap_measured"] for r in rows],
            "over_line_db": [two(r["margin_measured_db"]) for r in rows],
            "over_line_low_db": [two(c[0]) for c in ci],
            "over_line_high_db": [two(c[1]) for c in ci],
            "verdict": [r["verdict"] for r in rows],
            "margin_db": float(rep["header"]["cap_margin_db"])}


__all__ = ["TARGET", "GRID_DB", "QUICK_GRID_DB", "PACKETS", "ERRORS", "REFINE_ERRORS", "REFINE_MAX_PACKETS",
           "STANDARD", "SPREAD_PACKETS", "symbol_spread", "spreads", "reference_config", "lo_off", "required_snr_db",
           "equivalent_floor_db", "schemes", "curve_specs", "table_rows", "header", "build", "summary", "accepted"]
