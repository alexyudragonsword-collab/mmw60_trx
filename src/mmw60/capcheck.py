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

Example 18 (``examples/18_decoder_cap_coverage.py``) takes the same check to
what example 17 leaves out: the 11ac rows (``build(standard="11ac")``), the
table's uncalibrated column (``chain="raw"``: the chains as built, the cap
asked from their own measured floor), the preset channel in place of the
flat one (``build_channel``: the ideal chain and the calibrated one on that
channel, so what the channel costs and what the chain costs on it are read
apart), and the two 802.11ay rows (``build_ay``: coded PSDUs on the table's
one ay calibration, down the MCS ladder from the table's cap).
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
#: the chains a check runs on: the table's calibrated column, or its uncalibrated one
LINKS = {"calibrated": compare.calibrated_link, "raw": compare.raw_link}
#: 802.11ay: coded PSDUs with no noise at each MCS of the ladder (an error floor shows here before
#: any sweep), how far down the ladder from the table's cap they are read, and how many of the
#: MCS that pass (fewer packet errors than the target) are then swept
AY_SCREEN_PACKETS = 400
AY_LADDER = 8
AY_SWEEPS = 3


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
    99th percentile of the packets (the packet a packet error rate of 1e-2 is decided on).

    Each symbol's error is also split in two (2026-12-22): what one rotation of the whole symbol
    takes out — the common phase the pilots' estimate left behind; the least-squares rotation,
    angle(Σ eq·conj(tx)) — and the rest, which for a phase-noise error is the inter-carrier part.
    ``common_db`` / ``rest_db`` are the two means (they add up to ``evm_db``), ``rest_symbol_std_db``
    the scatter of one symbol's rest, ``rest_worst_p99_db`` the worst symbol's rest at the 99th
    percentile of the packets, ``worst_common_share`` the share of the common part in the packets'
    worst symbols (error power summed over the packets)."""
    if sim.cfg.rx.genie_csi:
        raise ValueError("symbol_spread reads the link's own channel estimate")
    rng = np.random.default_rng(sim.cfg.seed)
    per_symbol, per_packet, per_rest = [], [], []
    tones = 0
    for _ in range(int(n_packets)):
        ref, frame = sim.transmit(rng)
        y, _, _ = sim.impair(frame.x, rng, None)
        res = receive(y, frame, ref, sim.phy, sim.cfg.rx, True)
        tx = ref.symbols[:, ref.data_cols]
        eq = res.eq_symbols[:, ref.data_cols]
        err = np.abs(eq - tx) ** 2 / np.mean(np.abs(tx) ** 2)
        per_symbol.append(err.mean(axis=1))
        per_packet.append(float(err.mean()))
        tones = int(err.shape[1])
        # one rotation a symbol, the least-squares one; what is left of the error after it
        rot = np.exp(-1j * np.angle(np.sum(eq * np.conj(tx), axis=1, keepdims=True)))
        per_rest.append((np.abs(eq * rot - tx) ** 2 / np.mean(np.abs(tx) ** 2)).mean(axis=1))
    worst = [float(s.max()) for s in per_symbol]
    every = np.concatenate(per_symbol)
    rest = np.concatenate(per_rest)
    at_worst = [int(np.argmax(s)) for s in per_symbol]
    worst_rest = float(sum(r[i] for r, i in zip(per_rest, at_worst)))
    db = lambda p: float(10 * np.log10(p)) if p > 0 else -math.inf          # noqa: E731
    return {"packets": int(n_packets), "symbols_per_packet": int(per_symbol[0].size), "data_tones": tones,
            "evm_db": db(np.mean(per_packet)), "symbol_std_db": float(np.std(10 * np.log10(every))),
            "white_std_db": float(10 / math.log(10) / math.sqrt(tones)),
            "worst_symbol_db": db(np.mean(worst)), "worst_symbol_p99_db": db(np.quantile(worst, 0.99)),
            "symbol_max_db": db(every.max()), "symbol_min_db": db(every.min()),
            "common_db": db(float(np.mean(every) - np.mean(rest))), "rest_db": db(float(np.mean(rest))),
            "rest_symbol_std_db": float(np.std(10 * np.log10(rest))),
            "rest_worst_p99_db": db(float(np.quantile([float(r.max()) for r in per_rest], 0.99))),
            "worst_common_share": float(1.0 - worst_rest / sum(worst))}


def _spread_job(job: tuple) -> dict:
    """One row's ``symbol_spread`` on its calibrated chains, from dicts: built where it runs, as a
    sweep's link is (``sim.curves._run``)."""
    cfg, fe_cfg, n_packets, chain = job
    sim = LINKS[chain](Mmw60Config.from_dict(cfg), Frontend60.from_config(Mmw60Config.from_dict(fe_cfg)))
    return symbol_spread(sim, n_packets)


def spreads(rows: list[dict], sch: list, fe_cfg: Mmw60Config, n_packets: int = SPREAD_PACKETS,
            jobs: int = 1, chain: str = "calibrated") -> None:
    """Each row's error symbol by symbol at its cap MCS, into the row: ``spread`` on the front end
    ``fe_cfg`` builds, ``spread_lo_off`` on the same one with the LO phase noise off (None where
    ``fe_cfg`` has none to switch off)."""
    by_label = {s.label: s for s in sch}
    names = [("spread", fe_cfg)] + ([("spread_lo_off", lo_off(fe_cfg))] if fe_cfg.lo.phase_noise.enabled else [])
    todo = [(r, name, (_with_mcs(by_label[r["label"]].cfg, r["cap"]).to_dict(), cfg.to_dict(), int(n_packets), chain))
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


def curve_specs(rows: list[dict], sch: list, fe_cfg: Mmw60Config, quick: bool = False,
                chain: str = "calibrated") -> list[CurveSpec]:
    """A sweep per check of each row (the cap MCS, and the one above where the row carries it), the
    grid round each prediction."""
    by_label = {s.label: s for s in sch}
    out = []
    for r in rows:
        for c in r["checks"]:
            centre = c["predicted_snr_db"] if c["predicted_snr_db"] is not None else c["threshold_db"] + 6.0
            grid = [round(centre + d, 2) for d in (QUICK_GRID_DB if quick else GRID_DB)]
            kw = {} if quick else {"refine_errors": REFINE_ERRORS, "refine_max_packets": REFINE_MAX_PACKETS}
            out.append(CurveSpec(f"{r['label']} MCS{c['mcs']}", _with_mcs(by_label[r["label"]].cfg, c["mcs"]), grid,
                                 6 if quick else PACKETS, 2 if quick else ERRORS,
                                 tags={"label": r["label"], "mcs": c["mcs"]}, calibrated_on=fe_cfg, chain=chain,
                                 **kw))
    return out


def _check(standard: str, bandwidth_hz: float, mcs: int, floor_db: float) -> dict:
    t = spec.per_threshold_db(standard, bandwidth_hz, mcs)
    ci = spec.per_threshold_ci_db(standard, bandwidth_hz, mcs)
    return {"mcs": int(mcs), "threshold_db": float(t),
            "threshold_ci_db": None if ci is None else [float(v) for v in ci],
            "predicted_snr_db": required_snr_db(t, floor_db)}


def raw_floor_db(cfg: Mmw60Config, fe: Frontend60) -> float:
    """The row's chains as built, read as the calibrated ones are (``compare.calibrated_td``): the
    mean EVM of ``compare.cal_td_packets()`` packets, flat channel, no noise.  The table's own raw
    reading is one packet (``td_evm_db``) under the worse of it and the analytic sum."""
    from .sim.link import evm_at
    flat = dc.replace(cfg, channel=dc.replace(cfg.channel, model="flat"))
    return float(evm_at(flat, None, n_packets=compare.cal_td_packets(), frontend=fe)["evm_db"])


def table_rows(sch: list, fe: Frontend60, progress=None, chain: str = "calibrated", above: bool = True,
               skipped: list | None = None) -> list[dict]:
    """What the comparison table says of each row (``compare.build`` on the same instance) and the
    sweeps the check will run.  ``chain="calibrated"``: the calibrated floor and the cap from it
    with and without the channel's tail.  ``chain="raw"``: the chains as built — the floor is
    ``raw_floor_db``, the cap is asked from it, and "with the tail" holds the table's own raw column
    (``dec_floor_db`` / ``dec_mcs``: the worse of the analytic sum and one packet).  Rows without a
    cap are left out (and named in ``skipped``); ``above=False`` sweeps the cap MCS only."""
    if chain not in LINKS:
        raise ValueError(f"chain must be one of {sorted(LINKS)}")
    rep = compare.build(sch, fe, progress=progress)
    by_label = {s.label: s for s in sch}
    m = float(spec.value("assumed.decoder_cap_margin_db"))
    out = []
    for r in rep["rows"]:
        std, bw = r["standard"], r["base_bw_hz"]
        if chain == "calibrated":
            cap, floor, source = r["dec_mcs_cal_td_flat"], r["td_cal_evm_db"], r["td_cal_source"]
            with_tail = (r["dec_floor_cal_td_db"], r["dec_mcs_cal_td"], r["dec_mcs_cal_td_range"])
        else:
            floor, source = raw_floor_db(by_label[r["label"]].cfg, fe), "as_built"
            cap = decoder_cap(floor, std, bw)["mcs"]
            with_tail = (r["dec_floor_db"], r["dec_mcs"], r["dec_mcs_range"])
        if cap is None or floor is None:
            if skipped is not None:
                skipped.append({"label": r["label"], "floor_db": None if floor is None else float(floor)})
            continue
        checks = [_check(std, bw, cap, floor)]
        if above and cap + 1 <= MAX_MCS[std] and spec.per_threshold_db(std, bw, cap + 1) is not None:
            checks.append(_check(std, bw, cap + 1, floor))
        out.append({"label": r["label"], "topology": r["topology"], "k": int(r["k"]), "base_bw_hz": float(bw),
                    "bw_eff_hz": float(r["bw_eff_hz"]), "standard": std, "source": source,
                    "floor_db": float(floor), "floor_with_tail_db": float(with_tail[0]),
                    "cap": int(cap), "cap_with_tail": with_tail[1],
                    "cap_with_tail_range": list(with_tail[2]),
                    "isi_db": r["terms_db"].get("isi"),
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
    low, high, row["verdict"] = over_line(cap["threshold_db"], cap.get("threshold_ci_db"), cap["measured_ci_db"],
                                          row["margin_measured_db"], m)
    if cap["measured_ci_db"] is not None:
        row["margin_measured_ci_db"] = [low, None if math.isinf(high) else high]


def over_line(threshold_db: float, threshold_ci_db, measured_ci_db, margin_db: float, rule_margin_db: float) -> tuple:
    """How far an equivalent floor clears a cap's line, over both intervals at once — the measured
    crossing's and the threshold's own (the line moves with T, and so does the floor read back
    through it), corner to corner: ``(low, high, verdict)``.  holds = the whole interval clears;
    on the line = it straddles; does not hold = none of it clears."""
    low, high = margin_db, margin_db
    if measured_ci_db is not None:
        corners = []
        for t in (threshold_ci_db or [threshold_db] * 2):
            for snr in measured_ci_db:
                e = equivalent_floor_db(t, snr)                 # None: under the threshold, no floor at all
                corners.append(math.inf if e is None else -e - (t + rule_margin_db))
        low, high = float(min(corners)), float(max(corners))
    return low, high, "holds" if low >= 0 else "on the line" if high >= 0 else "does not hold"


def header(fe: Frontend60, fe_cfg: Mmw60Config, quick: bool, standard: str = STANDARD,
           chain: str = "calibrated") -> dict:
    d = fe.describe()
    return {"standard": standard, "chain": chain, "target_per": TARGET, "grid_db": list(GRID_DB),
            "packets": PACKETS, "errors": ERRORS,
            "refine_errors": REFINE_ERRORS, "refine_max_packets": REFINE_MAX_PACKETS, "quick": bool(quick),
            "cap_margin_db": float(spec.value("assumed.decoder_cap_margin_db")),
            "floor_packets": compare.cal_td_packets(), "spread_packets": 4 if quick else SPREAD_PACKETS,
            "frontend": {"pa": d["pa"], "obo_db": d["obo_db"], "obo_reference": d["obo_reference"],
                         "pout_dbm": d["pout_dbm"], "lo_ipn_dbc": d["lo_ipn_dbc"],
                         "lo_phase_noise": bool(fe_cfg.lo.phase_noise.enabled)},
            "frontend_from": {"topology": fe_cfg.topology, "k": int(fe_cfg.upclock_k),
                              "carrier_hz": float(fe_cfg.carrier_hz)}}


def build(sch: list | None = None, fe_cfg: Mmw60Config | None = None, quick: bool = False, jobs: int = 1,
          progress=None, cache_dir=None, labels=None, standard: str = STANDARD, chain: str = "calibrated",
          above: bool = True) -> dict:
    """The report: ``{"header": ..., "rows": [...]}``, JSON-safe.  ``progress(section, value)`` is
    called as each part is ready; ``labels`` picks rows by label; ``quick`` cuts every sweep to
    three thin points (the numbers then mean nothing); ``cache_dir`` keeps finished sweeps
    (``sim.curves.run_curves``).  ``fe_cfg`` other than the table's (``lo_off`` of it, say) checks
    the rule on that front end: the rows' floors and caps are then that front end's own.
    ``standard`` picks the table's rows of that base, ``chain`` the column (``table_rows``),
    ``above=False`` leaves out the sweep one MCS over the cap; ``skipped`` names the rows that have
    no cap to check."""
    say = progress if progress is not None else (lambda section, value: None)
    fe_cfg = reference_config() if fe_cfg is None else fe_cfg
    fe = Frontend60.from_config(fe_cfg)
    sch = schemes(standard) if sch is None else sch
    if labels is not None:
        sch = [s for s in sch if s.label in labels]
    rep = {"header": header(fe, fe_cfg, quick, standard, chain), "rows": [], "skipped": []}
    say("header", rep["header"])
    rows = table_rows(sch, fe, chain=chain, above=above, skipped=rep["skipped"])
    say("table", rows)
    spreads(rows, sch, fe_cfg, 4 if quick else SPREAD_PACKETS, jobs, chain)
    specs = curve_specs(rows, sch, fe_cfg, quick, chain)
    res = run_curves(specs, TARGET, jobs, log=lambda line: say("curve", line), cache_dir=cache_dir)
    got = {(r["tags"]["label"], r["tags"]["mcs"]): r for r in res}
    for r in rows:
        _fill(r, got)
        rep["rows"].append(r)
    say("rows", rep["rows"])
    return rep


# ---- the preset channel in place of the flat one (example 18) ------------------------------------

def _reading(res: dict) -> dict:
    ci = res.get("ci") or {}
    return {"measured_snr_db": res["snr_at_target"],
            "measured_ci_db": None if ci.get("lo_db") is None else [float(ci["lo_db"]), float(ci["hi_db"])],
            "sweep": {k: res["sweep"][k] for k in ("snr_db", "per", "n_packets", "n_errors")}}


def _grid(centre: float, quick: bool) -> list[float]:
    return [round(centre + d, 2) for d in (QUICK_GRID_DB if quick else GRID_DB)]


def _sweep_kw(quick: bool) -> dict:
    kw = {"max_packets": 6 if quick else PACKETS, "min_errors": 2 if quick else ERRORS}
    if not quick:
        kw.update(refine_errors=REFINE_ERRORS, refine_max_packets=REFINE_MAX_PACKETS)
    return kw


def build_channel(sch: list | None = None, fe_cfg: Mmw60Config | None = None, quick: bool = False, jobs: int = 1,
                  progress=None, cache_dir=None, labels=None, standard: str = STANDARD) -> dict:
    """The calibrated column on the rows' own channel (the preset's, ``Mmw60Config.channel``)
    instead of the flat one.  The table adds one term for it, the channel's tail beyond the guard
    interval as noise (``compare.calibrated_decoder_floor_db``), and still reads the flat
    thresholds.  Two sweeps a row at the table's cap MCS with that term (``dec_mcs_cal_td``):

    - ``ideal``: the ideal chain on the channel.  Its crossing is the channel's own threshold
      ``T_ch``; read back through the flat threshold it is the channel's equivalent floor, to set
      against the table's tail term (``isi_db``);
    - ``chain``: the calibrated chain on the channel.  Read back through the flat threshold it is
      what the table's rule is asked about (``verdict``, against the cap's line); read back through
      ``T_ch`` it is what the chain alone adds on this channel (``floor_eq_chain_db``).

    The SNR is the received signal over the noise packet by packet (``LinkSim.impair``), so no
    fading margin is in any of this."""
    say = progress if progress is not None else (lambda section, value: None)
    fe_cfg = reference_config() if fe_cfg is None else fe_cfg
    fe = Frontend60.from_config(fe_cfg)
    sch = schemes(standard) if sch is None else sch
    if labels is not None:
        sch = [s for s in sch if s.label in labels]
    by_label = {s.label: s for s in sch}
    rep = {"header": dict(header(fe, fe_cfg, quick, standard), channel="preset"), "rows": []}
    say("header", rep["header"])
    m = rep["header"]["cap_margin_db"]
    rows, specs = [], []
    for r in table_rows(sch, fe):
        cap = r["cap_with_tail"]
        if cap is None:
            continue
        cfg = _with_mcs(by_label[r["label"]].cfg, cap)
        t = spec.per_threshold_db(r["standard"], r["base_bw_hz"], cap)
        ci = spec.per_threshold_ci_db(r["standard"], r["base_bw_hz"], cap)
        isi = r["isi_db"] if r["isi_db"] is not None and r["isi_db"] > compare.ABSENT_DB else None
        row = {"label": r["label"], "k": r["k"], "standard": r["standard"], "base_bw_hz": r["base_bw_hz"],
               "channel": dc.asdict(cfg.channel), "cap": int(cap), "threshold_db": float(t),
               "threshold_ci_db": None if ci is None else [float(v) for v in ci],
               "floor_flat_db": r["floor_db"], "isi_db": isi, "floor_db": r["floor_with_tail_db"],
               "margin_db": float(-r["floor_with_tail_db"] - (t + m)),
               "ideal": {"predicted_snr_db": float(t) if isi is None else required_snr_db(t, isi)},
               "chain": {"predicted_snr_db": required_snr_db(t, r["floor_with_tail_db"])}}
        rows.append(row)
        on_chain = {"calibrated_on": fe_cfg, "keep_channel": True}
        for name, c, kw in (("ideal", cfg.ideal(), {}), ("chain", cfg, on_chain)):
            centre = row[name]["predicted_snr_db"]
            specs.append(CurveSpec(f"{r['label']} MCS{cap} {name} on the channel", c,
                                   _grid(t + 6.0 if centre is None else centre, quick),
                                   tags={"label": r["label"], "what": name}, **_sweep_kw(quick), **kw))
    say("table", rows)
    res = run_curves(specs, TARGET, jobs, log=lambda line: say("curve", line), cache_dir=cache_dir)
    got = {(x["tags"]["label"], x["tags"]["what"]): x for x in res}
    for row in rows:
        t = row["threshold_db"]
        for name in ("ideal", "chain"):
            row[name].update(_reading(got[(row["label"], name)]))
            row[name]["floor_eq_db"] = equivalent_floor_db(t, row[name]["measured_snr_db"])
            ci = row[name]["measured_ci_db"]
            row[name]["floor_eq_ci_db"] = None if ci is None else [equivalent_floor_db(t, v) for v in ci]
        ideal, chain = row["ideal"], row["chain"]
        # what the chain adds on this channel: its crossing read back through the channel's own threshold
        row["floor_eq_chain_db"] = (None if ideal["measured_snr_db"] is None
                                    else equivalent_floor_db(ideal["measured_snr_db"], chain["measured_snr_db"]))
        row["margin_measured_db"] = row["margin_measured_ci_db"] = None
        row["verdict"] = "no crossing"
        if chain["floor_eq_db"] is not None:
            row["margin_measured_db"] = float(-chain["floor_eq_db"] - (t + m))
            low, high, row["verdict"] = over_line(t, row["threshold_ci_db"], chain["measured_ci_db"],
                                                  row["margin_measured_db"], m)
            if chain["measured_ci_db"] is not None:
                row["margin_measured_ci_db"] = [low, None if math.isinf(high) else high]
        rep["rows"].append(row)
    say("rows", rep["rows"])
    return rep


# ---- the two 802.11ay rows (example 18) ----------------------------------------------------------

def ay_schemes() -> list:
    return [s for s in compare.default_matrix() if s.status == "built" and s.waveform in compare.AY_WAVEFORMS]


def ay_config(cfg: Mmw60Config, mcs: int) -> Mmw60Config:
    """The row at ``mcs`` with a payload that holds a 4096-byte PSDU in whole codewords — the packet
    the ay thresholds are measured with (``ay.coding.threshold_config``)."""
    from .ay import coding
    units = coding.threshold_config(int(mcs), waveform=cfg.waveform).ay.units
    return dc.replace(cfg, ay=dc.replace(cfg.ay, mcs=int(mcs), units=units))


def _ay_screen_job(job: tuple) -> dict:
    """Coded PSDUs with no noise on one row's chains: an error floor is read here, before any sweep."""
    from .ay import coding
    cfg, fe_cfg, n_packets, chain = job
    sim = LINKS[chain](Mmw60Config.from_dict(cfg), Frontend60.from_config(Mmw60Config.from_dict(fe_cfg)))
    rng = np.random.default_rng(sim.cfg.seed)
    got = [coding.sweep_packet(sim, None, rng) for _ in range(int(n_packets))]
    evm = np.array([g[1] for g in got])
    return {"packets": int(n_packets), "errors": int(sum(bool(g[0]) for g in got)),
            "evm_db": float(10 * np.log10(np.mean(10 ** (evm / 10))))}


#: packets a single-carrier block profile reads
SC_PROFILE_PACKETS = 40


def sc_block_profile(sim, n_packets: int = SC_PROFILE_PACKETS) -> dict:
    """Where a single-carrier link's error sits inside its blocks, no noise: ``by_eighth_db`` the
    error by position in the block (eight equal parts, the guard intervals on either side), and the
    error over one codeword's length of symbols (``run_symbols`` = the code's bits over the bits a
    symbol carries; consecutive runs inside a block) — its median, 99th percentile and worst against
    the packets' mean ``evm_db``.  The mean is what the table's floor reads; a codeword is decoded
    on its own run."""
    from .ay import coding
    if sim.cfg.waveform != "ay_sc":
        raise ValueError("a block profile is the single-carrier waveform's")
    rng = np.random.default_rng(sim.cfg.seed)
    errs = []
    for _ in range(int(n_packets)):
        ref, frame = sim.transmit(rng)
        y, _, _ = sim.impair(frame.x, rng, None)
        res = sim.receive(y, ref, None, keep_symbols=True)
        tx = np.asarray(ref.symbols)
        errs.append(np.abs(np.asarray(res.eq_symbols) - tx) ** 2 / np.mean(np.abs(tx) ** 2))
    e = np.concatenate(errs)                                # (blocks, data symbols per block)
    d = int(e.shape[1])
    run = int(coding.ay_code(sim).n // int(np.log2(sim.mcs.order)))
    runs = np.stack([e[:, i:i + run].mean(axis=1) for i in range(0, d - run + 1, run)], axis=1)
    db = lambda p: float(10 * np.log10(p))                                   # noqa: E731
    pos = e.mean(axis=0)
    return {"packets": int(n_packets), "blocks": int(e.shape[0]), "data_per_block": d, "run_symbols": run,
            "evm_db": db(e.mean()), "by_eighth_db": [db(pos[i * d // 8:(i + 1) * d // 8].mean()) for i in range(8)],
            "run_median_db": db(np.median(runs)), "run_p99_db": db(np.quantile(runs, 0.99)),
            "run_max_db": db(runs.max())}


def _sc_profile_job(job: tuple) -> dict:
    cfg, fe_cfg, n_packets, chain = job
    sim = LINKS[chain](Mmw60Config.from_dict(cfg), Frontend60.from_config(Mmw60Config.from_dict(fe_cfg)))
    return sc_block_profile(sim, n_packets)


def build_ay(fe_cfg: Mmw60Config | None = None, quick: bool = False, jobs: int = 1, progress=None, cache_dir=None,
             chain: str = "calibrated", waveforms=None) -> dict:
    """The table's decoder cap of the two 802.11ay rows (``compare.evaluate_ay``: ``dec_mcs_cal``,
    or ``dec_mcs`` with ``chain="raw"``), by packet error rate on the table's own chains.

    Down the row's MCS ladder from that cap (by rate, ``AY_LADDER`` deep), each MCS first sends
    ``AY_SCREEN_PACKETS`` coded PSDUs with no noise — on the table's front end and on the same one
    with the LO phase noise off (``lo_off``): a chain that loses packets with no noise at all has
    no crossing to sweep.  The first ``AY_SWEEPS`` MCS that pass (fewer errors than the target) are
    swept as the be rows are, and read back the same way: equivalent floor, how far it clears that
    MCS's own line, verdict.  ``cap_per`` is the fastest swept MCS whose verdict is not "does not
    hold" — measured at that MCS, where the be rows' is the cap MCS's equivalent floor asked again."""
    from .ay import edmg
    say = progress if progress is not None else (lambda section, value: None)
    fe_cfg = reference_config() if fe_cfg is None else fe_cfg
    fe = Frontend60.from_config(fe_cfg)
    sch = [s for s in ay_schemes() if waveforms is None or s.waveform in waveforms]
    m = float(spec.value("assumed.decoder_cap_margin_db"))
    rep = {"header": dict(header(fe, fe_cfg, quick, "11ay", chain), screen_packets=4 if quick else AY_SCREEN_PACKETS,
                          ladder=AY_LADDER, sweeps=AY_SWEEPS), "rows": []}
    say("header", rep["header"])
    # both rows, whichever are checked: the table calibrates the ay chain once, on its first ay row
    table = {r["label"]: r for r in compare.build(ay_schemes(), fe)["ay_rows"]}
    rows, screens = [], []
    for s in sch:
        t = table[s.label]
        cap = t["dec_mcs_cal" if chain == "calibrated" else "dec_mcs"]
        floors = {int(k): float(v) for k, v in t["floor_cal_db" if chain == "calibrated" else "floor_raw_db"].items()}
        entries = {e.mcs: e for e in edmg.mcs_table(s.waveform)}
        row = {"label": s.label, "waveform": s.waveform, "cap": cap, "occupied_bw_hz": float(t["occupied_bw_hz"]),
               # by constellation size; the keys as JSON keeps them, so a report read back is the report
               "floors_db": {str(k): v for k, v in floors.items()}, "cap_margin_rule_db": m, "checks": []}
        rows.append(row)
        if cap is None:
            continue
        gi = s.cfg.ay.gi
        ladder = sorted((e for e in entries.values() if e.rate_bps(gi) <= entries[cap].rate_bps(gi)
                         and edmg.threshold_db(s.waveform, e.mcs, t["occupied_bw_hz"])[0] is not None),
                        key=lambda e: (-e.rate_bps(gi), -e.mcs))[:2 if quick else AY_LADDER]
        for e in ladder:
            thr = float(edmg.threshold_db(s.waveform, e.mcs, t["occupied_bw_hz"])[0])
            ci = spec.ay_per_threshold_ci_db(s.waveform, e.mcs)
            floor = floors[e.tone_order]
            c = {"mcs": int(e.mcs), "modulation": e.modulation, "code_rate": str(e.code_rate),
                 "rate_mbps": float(e.rate_bps(gi) / 1e6), "tone_order": int(e.tone_order), "threshold_db": thr,
                 "threshold_ci_db": None if ci is None else [float(v) for v in ci], "floor_db": floor,
                 "table_margin_db": float(-floor - (thr + m)), "predicted_snr_db": required_snr_db(thr, floor)}
            row["checks"].append(c)
            cfg = ay_config(s.cfg, e.mcs)
            for name, f in (("screen", fe_cfg), ("screen_lo_off", lo_off(fe_cfg))):
                if name == "screen" or fe_cfg.lo.phase_noise.enabled:
                    screens.append((c, name, (cfg.to_dict(), f.to_dict(), rep["header"]["screen_packets"], chain)))
    # the single-carrier row at its cap: where in the block the error sits, on the same two front ends
    profiles = []
    for s, row in zip(sch, rows):
        row["block_profile"] = None
        if s.waveform == "ay_sc" and row["cap"] is not None:
            row["block_profile"] = {"mcs": int(row["cap"]), "lo_on": None, "lo_off": None}
            cfg = ay_config(s.cfg, row["cap"])
            for name, f in (("lo_on", fe_cfg), ("lo_off", lo_off(fe_cfg))):
                if name == "lo_on" or fe_cfg.lo.phase_noise.enabled:
                    profiles.append((row["block_profile"], name,
                                     (cfg.to_dict(), f.to_dict(), 2 if quick else SC_PROFILE_PACKETS, chain)))
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            done = list(pool.map(_ay_screen_job, [x[2] for x in screens]))
            shapes = list(pool.map(_sc_profile_job, [x[2] for x in profiles]))
    else:
        done = [_ay_screen_job(x[2]) for x in screens]
        shapes = [_sc_profile_job(x[2]) for x in profiles]
    for (c, name, _), d in zip(screens, done):
        c[name] = d
    for (target, name, _), d in zip(profiles, shapes):
        target[name] = d
    say("screen", rows)
    by_label = {s.label: s for s in sch}
    specs = []
    for row in rows:
        passed = [c for c in row["checks"] if quick or c["screen"]["errors"] < TARGET * c["screen"]["packets"]]
        for c in passed[:AY_SWEEPS]:
            centre = c["predicted_snr_db"] if c["predicted_snr_db"] is not None else c["threshold_db"] + 6.0
            specs.append(CurveSpec(f"{row['label']} MCS{c['mcs']}", ay_config(by_label[row["label"]].cfg, c["mcs"]),
                                   _grid(centre, quick), tags={"label": row["label"], "mcs": c["mcs"]},
                                   calibrated_on=fe_cfg, chain=chain, packet="ay_coded", **_sweep_kw(quick)))
    res = run_curves(specs, TARGET, jobs, log=lambda line: say("curve", line), cache_dir=cache_dir)
    got = {(x["tags"]["label"], x["tags"]["mcs"]): x for x in res}
    for row in rows:
        row["cap_per"] = None
        for c in row["checks"]:
            c["swept"] = (row["label"], c["mcs"]) in got
            c["verdict"] = "no crossing"
            c["measured_snr_db"] = c["measured_ci_db"] = c["floor_eq_db"] = c["margin_measured_db"] = None
            c["margin_measured_ci_db"] = c["sweep"] = None
            if not c["swept"]:
                c["verdict"] = ("error floor" if c["screen"]["errors"] >= TARGET * c["screen"]["packets"]
                                else "not swept")
                continue
            c.update(_reading(got[(row["label"], c["mcs"])]))
            c["floor_eq_db"] = equivalent_floor_db(c["threshold_db"], c["measured_snr_db"])
            if c["floor_eq_db"] is None:
                continue
            c["margin_measured_db"] = float(-c["floor_eq_db"] - (c["threshold_db"] + m))
            low, high, c["verdict"] = over_line(c["threshold_db"], c["threshold_ci_db"], c["measured_ci_db"],
                                                c["margin_measured_db"], m)
            if c["measured_ci_db"] is not None:
                c["margin_measured_ci_db"] = [low, None if math.isinf(high) else high]
            if row["cap_per"] is None and c["verdict"] in ("holds", "on the line"):
                row["cap_per"] = c["mcs"]
        row["verdict"] = row["checks"][0]["verdict"] if row["checks"] else "no cap"
        rep["rows"].append(row)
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
    # the split of each symbol's error (one rotation, and the rest): the rest's own tail, and how
    # much of the packets' worst symbols the common part is
    rest_tail = {name: [r[name]["rest_worst_p99_db"] - r[name]["rest_db"] for r in rep["rows"] if r.get(name)]
                 for name in ("spread", "spread_lo_off")}
    parts = {"rest_tail_db": {"lo_on": span(rest_tail["spread"]), "lo_off": span(rest_tail["spread_lo_off"])},
             "worst_common_share": span([r["spread"]["worst_common_share"] for r in rep["rows"] if r.get("spread")])}
    return {"verdicts": out, "between_mean_and_worst_symbol": between, "parts": parts,
            "floor_gap_db": {k: span(v) for k, v in gaps.items()},
            "tail_over_evm_db": {"lo_on": span(tail["spread"]), "lo_off": span(tail["spread_lo_off"])},
            "floor_eq_minus_tail_db": span(under)}


def accepted(rep: dict, *more: dict) -> dict:
    """A full-size report in the shape of data/spec: derived.decoder_cap_per_check
    (``compare.PER_CHECK_KEY``) — per row the floor the check ran on, the table's cap and its
    threshold, and what the PER says of that cap, every figure at the two decimals example 17 prints.
    ``compare.per_checked_cap`` reads the entry to mark the table's column.  Further reports
    (``more``: example 18's 11ac rows after example 17's 11be rows) add their rows to the same
    entry; all of them are the calibrated chains' check under one margin."""
    for r in (rep, *more):
        if r["header"]["quick"]:
            raise ValueError("a quick report's numbers mean nothing; the entry is the full-size run's")
        if r["header"].get("chain", "calibrated") != "calibrated":
            raise ValueError("the entry is the calibrated chains' check")
        if r["header"]["cap_margin_db"] != rep["header"]["cap_margin_db"]:
            raise ValueError("the reports were run under different margins")

    def two(v):
        return None if v is None else float(f"{v:.2f}")
    rows = [row for r in (rep, *more) for row in r["rows"]]
    if len({row["label"] for row in rows}) != len(rows):
        raise ValueError("a row is in two of the reports")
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


def accepted_ay(rep: dict) -> dict:
    """A full-size ``build_ay`` report in the shape of data/spec: derived.ay_decoder_cap_per_check
    (``compare.AY_PER_CHECK_KEY``) — per row the table's cap, the floor and threshold it was read
    from, what the PER says of it (packets lost with no noise; where swept, its equivalent floor and
    how far that clears the line) and the fastest MCS the PER carries with that MCS's own reading.
    Every figure at the two decimals example 18 prints; ``compare.ay_per_checked_cap`` reads it."""
    if rep["header"]["quick"]:
        raise ValueError("a quick report's numbers mean nothing; the entry is the full-size run's")
    if rep["header"]["chain"] != "calibrated":
        raise ValueError("the entry is the calibrated chains' check")

    def two(v):
        return None if v is None else float(f"{v:.2f}")

    def ends(c):
        lo, hi = c["margin_measured_ci_db"] or [None, None]
        return two(lo), two(hi)
    out = {k: [] for k in ("label", "cap", "floor_db", "threshold_db", "lost_no_noise", "floor_eq_db", "over_line_db",
                           "over_line_low_db", "over_line_high_db", "verdict", "cap_per", "cap_per_rate_mbps",
                           "cap_per_over_line_db", "cap_per_over_line_low_db", "cap_per_over_line_high_db",
                           "cap_per_verdict")}
    for r in rep["rows"]:
        c = r["checks"][0]                                     # the table's cap: the ladder starts there
        if c["mcs"] != r["cap"]:
            raise ValueError(f"{r['label']}: the first check is MCS{c['mcs']}, the table's cap MCS{r['cap']}")
        p = next((x for x in r["checks"] if x["mcs"] == r["cap_per"]), None)
        out["label"].append(r["label"])
        out["cap"].append(int(r["cap"]))
        out["floor_db"].append(two(c["floor_db"]))
        out["threshold_db"].append(float(c["threshold_db"]))
        out["lost_no_noise"].append(int(c["screen"]["errors"]))
        out["floor_eq_db"].append(two(c["floor_eq_db"]))
        out["over_line_db"].append(two(c["margin_measured_db"]))
        lo, hi = ends(c)
        out["over_line_low_db"].append(lo)
        out["over_line_high_db"].append(hi)
        out["verdict"].append(c["verdict"])
        out["cap_per"].append(None if p is None else int(p["mcs"]))
        out["cap_per_rate_mbps"].append(None if p is None else two(p["rate_mbps"]))
        out["cap_per_over_line_db"].append(None if p is None else two(p["margin_measured_db"]))
        lo, hi = ends(p) if p is not None else (None, None)
        out["cap_per_over_line_low_db"].append(lo)
        out["cap_per_over_line_high_db"].append(hi)
        out["cap_per_verdict"].append(None if p is None else p["verdict"])
    out["packets_no_noise"] = int(rep["header"]["screen_packets"])
    out["margin_db"] = float(rep["header"]["cap_margin_db"])
    return out


__all__ = ["TARGET", "GRID_DB", "QUICK_GRID_DB", "PACKETS", "ERRORS", "REFINE_ERRORS", "REFINE_MAX_PACKETS",
           "STANDARD", "SPREAD_PACKETS", "symbol_spread", "spreads", "reference_config", "lo_off", "required_snr_db",
           "equivalent_floor_db", "schemes", "curve_specs", "table_rows", "header", "build", "summary", "accepted",
           "LINKS", "AY_SCREEN_PACKETS", "AY_LADDER", "AY_SWEEPS", "raw_floor_db", "over_line", "build_channel",
           "ay_schemes", "ay_config", "build_ay", "accepted_ay", "SC_PROFILE_PACKETS",
           "sc_block_profile"]
