"""Example 17 — the decoder cap on the calibrated chains, checked by packet error rate (ROADMAP A3).

The comparison table's decoder cap on a calibrated chain (example 04 §4b,
right of the bar) is read off an EVM: the chain's floor, measured on a flat
channel with no noise, is taken as one more noise term against the
ideal-chain thresholds.  Every 802.11be row lands on MCS6, 0.3-1.2 dB over
that MCS's line — and most of that floor is PA distortion, not Gaussian
noise.  Example 05 checks the rule by PER on the raw chain; this example
runs coded packets on the calibrated ones.

Each row is the table's own: the same schemes, the same front-end instance,
the same calibration (wifitrx's sequence on the row's own chains at the
preset back-off, no DPD; topology A's chip as built), flat channel.

1. what is checked, and with what;
2. what the table says of each row: the calibrated floor, the cap from it,
   how far the floor is over the cap's line;
3. the packet error rate at the cap MCS and at the one above: the SNR at
   PER 1e-2 the rule predicts, the one measured, and the **equivalent
   floor** — the noise term that would put the crossing where it was
   measured — beside the EVM floor;
4. the cap asked again from the equivalent floor, with the interval of the
   measured crossing carried through;
5. the same chains' error read OFDM symbol by OFDM symbol: an EVM is a mean
   over a packet's symbols, a codeword lives inside about one of them; the
   worst symbol of the packet at the 99th percentile beside the equivalent
   floor;
6. that reading again with the LO phase noise off.

The sweeps run on a flat channel: what they check is the cap without the
channel's tail beyond the guard interval.  The rows where that tail moves
the floor are marked in section 2; the tail itself stays an analytic term.

The computation is ``mmw60.capcheck.build``; this file names the preset and
prints.

    python examples/17_decoder_cap_on_calibrated_chains.py [--quick] [--jobs N] [--cache DIR] [--json FILE]
                                                         [--lo-off] [--rows TEXT ...]

``--lo-off`` runs the whole check on the diagnostic front end (the table's with
the LO phase noise off: floors and caps are then that front end's own, not
the table's); ``--rows`` keeps the rows whose label contains one of the texts.
Full size takes about an hour and a half on four cores (``--jobs 4``, the
default where there are four); ``--cache`` lets a stopped run resume.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from mmw60 import ENGINE_BANNER, __version__, capcheck, spec       # noqa: E402
from mmw60.config import zero_if_60ghz                             # noqa: E402


def src_tag(key):
    src = spec.survey(key).source
    return f"{key} [{'survey, unverified' if src == 'survey' else src}]"


def _f(v, fmt="{:.2f}", none="never"):
    return none if v is None else fmt.format(v)


def _iv(ci, none="—"):
    if not ci or any(v is None for v in ci):
        return none
    return f"[{ci[0]:.2f}, {ci[1]:.2f}]"


def _span(v, none="—"):
    return none if v is None else f"{v[0]:+.2f} … {v[1]:+.2f} dB"


#: how a report's column reads in the text (``header["chain"]``; example 18 prints the raw one)
CHAIN = {"calibrated": "calibrated chain", "raw": "chain as built (the table's uncalibrated column)"}


def print_header(h: dict, quick: bool, tag: str = "") -> None:
    fe, src = h["frontend"], h["frontend_from"]
    chain = CHAIN[h.get("chain", "calibrated")]
    which = ("table's front end" if fe["lo_phase_noise"] else
             "table's front end with the LO PHASE NOISE OFF — a diagnostic, not the table's rows")
    print(f"mmw60 {__version__}; {'QUICK' if quick else 'full'}; the comparison table's {h['standard']} rows on the "
          f"{which} (built from the {src['topology']} K = {src['k']} preset at "
          f"{src['carrier_hz'] / 1e9:.2f} GHz, as example 04 builds it)")
    print("[spec] = read in the original, quoted in data/spec; [survey, unverified] = read from a search snippet "
          "only; [assumed] = this library's choice; [derived] = computed from entries")
    print(f"\n== {tag}1. what is checked ==")
    print(f"front end (one instance for every row): PA {fe['pa']}, back-off {fe['obo_db']:g} dB from "
          f"{fe['obo_reference']}, Pout {fe['pout_dbm']:.1f} dBm; "
          + (f"LO IPN {fe['lo_ipn_dbc']:.1f} dBc" if fe["lo_phase_noise"] else "LO phase noise off"))
    print(f"the rule (frontend/grid.py::decoder_cap): the highest MCS whose ideal-chain threshold T "
          f"(data/spec/per_thresholds.yaml, PER {h['target_per']:g}) the floor clears by "
          f"{h['cap_margin_db']:g} dB ({src_tag('assumed.decoder_cap_margin_db')}); the SNR it then needs is "
          f"-10 log10(10^(-T/10) - 10^(floor/10))")
    print(f"the floor: mean EVM of {h['floor_packets']} packets on the {chain}, flat channel, no noise "
          f"({src_tag('assumed.cal_td_packets')})")
    print("the check: coded packets on that same chain; equivalent floor = "
          "10 log10(10^(-T/10) - 10^(-SNR measured/10)), the noise term that would put the crossing where it was "
          "measured")
    if quick:
        print("sweeps: QUICK — three thin points each; the numbers below mean nothing")
    else:
        print(f"sweeps: {h['grid_db'][1] - h['grid_db'][0]:g} dB grid from {h['grid_db'][0]:+g} to "
              f"{h['grid_db'][-1]:+g} dB round the prediction (a sweep stops at the first point past the target), "
              f"{h['packets']} packets or {h['errors']} errors a point; the two points bracketing PER "
              f"{h['target_per']:g} run on to {h['refine_errors']} errors or {h['refine_max_packets']} packets; "
              "intervals are 95 % bootstrap — the threshold table's own method (tools/measure_thresholds.py)")
    print("SNR = per active subcarrier Es/N0; channel flat (the channel's tail beyond the guard interval is not in "
          "the sweep)")


def print_table(rows: list[dict], tag: str = "", chain: str = "calibrated") -> None:
    raw = chain == "raw"
    print(f"\n== {tag}2. what the table says (example 04 §4b, "
          + ("left of the bar) and the chains as built read as the calibrated ones are ==" if raw
             else "right of the bar) =="))
    last = "the table's own column (analytic sum / one packet)" if raw else "with the channel's tail"
    print(f"{'row':<50} {'chains':<14} {'floor':>7} {'cap':>5} {'over its line':>13}   {last}")
    for r in rows:
        lo, hi = r["cap_with_tail_range"]
        tail = (f"floor {r['floor_with_tail_db']:.2f}, cap "
                + ("none" if hi is None else f"MCS{hi}" if lo == hi else f"MCS{lo}-{hi}")
                if raw or abs(r["floor_with_tail_db"] - r["floor_db"]) >= 0.005 else "same")
        print(f"{r['label']:<50} {r['source']:<14} {r['floor_db']:7.2f} {'MCS' + str(r['cap']):>5} "
              f"{r['margin_db']:+10.2f} dB   {tail}")
    if raw:
        print("chains: as_built = no calibration sequence run by this library (topology A's chip is calibrated as it "
              "is built: the same chains as its calibrated column).  The cap is asked from the measured floor; "
              "'over its line' = how far that floor is under T + margin of the cap MCS.")
    else:
        print("chains: run_cal_at = wifitrx's sequence on the row's own chains; chip_as_built = topology A's chip, "
              "calibrated as it is built.  'over its line' = how far the floor is under T + margin of the cap MCS.")


def print_rows(rows: list[dict], tag: str = "", chain: str = "calibrated") -> None:
    print(f"\n== {tag}3. the packet error rate on the " + ("chains as built ==" if chain == "raw"
                                                           else "calibrated chains =="))
    print(f"{'row':<50} {'MCS':>4} {'T':>6} {'predicted':>9} {'measured':>9} {'interval':<16} {'meas-pred':>9} "
          f"{'eq. floor':>9} {'interval':<18} {'eq-EVM floor':>12}")
    for r in rows:
        for c in r["checks"]:
            print(f"{r['label']:<50} {c['mcs']:>4} {c['threshold_db']:6.2f} {_f(c['predicted_snr_db']):>9} "
                  f"{_f(c['measured_snr_db']):>9} {_iv(c['measured_ci_db']):<16} "
                  f"{_f(c['delta_db'], '{:+.2f}', '—'):>9} "
                  f"{_f(c['floor_eq_db'], '{:.2f}', '—'):>9} {_iv(c['floor_eq_ci_db']):<18} "
                  f"{_f(c['floor_gap_db'], '{:+.2f}', '—'):>12}")
    print("predicted 'never' = the floor alone is over that MCS's threshold; measured 'never' = no crossing between "
          "the points the sweep ran: it ends at the grid's last point, or at the first point with no error in the "
          "coarse pass — and the refinement can then lift that point back over the target (the interval beside it is "
          "still the bootstrap's).  eq-EVM floor > 0: the decoder sees more than the EVM reading says.")
    print("\npoints (SNR:errors/packets):")
    for r in rows:
        for c in r["checks"]:
            sw = c["sweep"]
            print(f"  {r['label']} MCS{c['mcs']}: "
                  + " ".join(f"{s:g}:{e}/{n}" for s, e, n in zip(sw["snr_db"], sw["n_errors"], sw["n_packets"])))
    print(f"\n== {tag}4. the cap asked again from the equivalent floor of the cap MCS ==")
    print(f"{'row':<50} {'cap (table)':>11} {'eq. floor':>9} {'cap (PER)':>10} {'over its line':>13} {'interval':<16} "
          "verdict")
    for r in rows:
        rng = r["cap_measured_range"]
        if r["cap_measured"] is None and not rng:
            cap = "—"
        elif not rng or rng[0] == rng[1]:
            cap = f"MCS{r['cap_measured']}"
        else:
            cap = f"MCS{rng[0]}-{rng[1]}"
        ci = r["margin_measured_ci_db"]
        iv = "—" if not ci else f"[{ci[0]:+.2f}, " + ("no floor]" if ci[1] is None else f"{ci[1]:+.2f}]")
        print(f"{r['label']:<50} {'MCS' + str(r['cap']):>11} {_f(r['floor_eq_db'], '{:.2f}', '—'):>9} {cap:>10} "
              f"{_f(r['margin_measured_db'], '{:+.2f} dB', '—'):>13} {iv:<16} {r['verdict']}")
    print("over its line = how far the equivalent floor clears T + margin of the table's cap; its interval takes the "
          "measured crossing's interval and the threshold's own (data/spec/per_thresholds.yaml, ci_db) corner to "
          "corner.  holds = the whole interval clears the line; on the line = it straddles the line; does not hold = "
          "none of it clears.  cap (PER) carries the crossing's interval only.")
    print(f"\n== {tag}5. the same chains' error, OFDM symbol by OFDM symbol (no noise, at the cap MCS) ==")
    print(f"{'row':<50} {'symbols':>7} {'tones':>6} {'EVM':>7} {'symbol std':>10} {'if white':>8} {'worst symbol':>12} "
          f"{'at 1 %':>7} {'eq. floor':>9} {'eq-EVM':>7} {'eq-1 %':>7}")
    for r in rows:
        sp, eq = r["spread"], r["floor_eq_db"]
        print(f"{r['label']:<50} {sp['symbols_per_packet']:>7} {sp['data_tones']:>6} {sp['evm_db']:7.2f} "
              f"{sp['symbol_std_db']:7.2f} dB {sp['white_std_db']:5.2f} dB {sp['worst_symbol_db']:12.2f} "
              f"{sp['worst_symbol_p99_db']:7.2f} {_f(eq, '{:.2f}', '—'):>9} "
              f"{_f(None if eq is None else eq - sp['evm_db'], '{:+.2f}', '—'):>7} "
              f"{_f(None if eq is None else eq - sp['worst_symbol_p99_db'], '{:+.2f}', '—'):>7}")
    print(f"{rows[0]['spread']['packets']} packets a row.  symbols = OFDM data symbols a packet; EVM = their mean (the "
          "floor's reading, at the cap MCS); symbol std = the scatter of one symbol's EVM; if white = that scatter for "
          "white noise of the same power; worst symbol = the mean over packets of the worst symbol's error; at 1 % = "
          "that worst symbol at the 99th percentile of the packets; eq-EVM, eq-1 % = the equivalent floor less each.")
    s = capcheck.summary({"rows": rows})
    g = s["floor_gap_db"]
    print(f"equivalent floor between the EVM and the mean worst symbol: {len(s['between_mean_and_worst_symbol'])} of "
          f"{len(rows)} rows; equivalent floor less the worst symbol at 1 %: {_span(s['floor_eq_minus_tail_db'])}")
    if any(r.get("spread_lo_off") for r in rows):
        print(f"\n== {tag}6. the same reading with the LO phase noise off (the front end's one change) ==")
        print(f"{'row':<50} {'EVM':>7} {'symbol std':>10} {'worst symbol':>12} {'at 1 %':>7} {'1 %-EVM':>8}   "
              f"{'with the phase noise: 1 %-EVM':>29}")
        for r in rows:
            sp, on = r["spread_lo_off"], r["spread"]
            print(f"{r['label']:<50} {sp['evm_db']:7.2f} {sp['symbol_std_db']:7.2f} dB {sp['worst_symbol_db']:12.2f} "
                  f"{sp['worst_symbol_p99_db']:7.2f} {sp['worst_symbol_p99_db'] - sp['evm_db']:+8.2f}   "
                  f"{on['worst_symbol_p99_db'] - on['evm_db']:+29.2f}")
        t = s["tail_over_evm_db"]
        print(f"worst symbol at 1 % over the EVM: {_span(t['lo_on'])} with the LO phase noise, {_span(t['lo_off'])} "
              "without.  Each row is calibrated again on the changed front end; the MCS is section 5's.")
    print(f"\n== {tag}7. each symbol's error in two parts: one rotation of the whole symbol (the common phase the "
          "pilots' estimate left), and the rest ==")
    off = any(r.get("spread_lo_off") for r in rows)
    print(f"{'row':<50} {'common':>7} {'rest':>7} {'rest std':>8} {'rest: 1 %-mean':>14} {'common in worst':>15}"
          + (f"   {'LO off: common':>14} {'rest':>7} {'rest std':>8} {'rest: 1 %-mean':>14}" if off else ""))
    for r in rows:
        sp, no = r["spread"], r.get("spread_lo_off")
        line = (f"{r['label']:<50} {sp['common_db']:7.2f} {sp['rest_db']:7.2f} {sp['rest_symbol_std_db']:5.2f} dB "
                f"{sp['rest_worst_p99_db'] - sp['rest_db']:+14.2f} {100 * sp['worst_common_share']:13.1f} %")
        if no:
            line += (f"   {no['common_db']:14.2f} {no['rest_db']:7.2f} {no['rest_symbol_std_db']:5.2f} dB "
                     f"{no['rest_worst_p99_db'] - no['rest_db']:+14.2f}")
        print(line)
    p = s["parts"]
    print("common, rest = the two parts' mean power (dB; they add up to section 5's EVM); rest std = the scatter of "
          "one symbol's rest; rest: 1 %-mean = the worst symbol's rest at the 99th percentile of the packets over "
          "the rest's mean; common in worst = the common part's share of the error in the packets' worst symbols.")
    print(f"the rest's tail over its mean: {_span(p['rest_tail_db']['lo_on'])} with the LO phase noise, "
          f"{_span(p['rest_tail_db']['lo_off'])} without; the common part in the worst symbols: "
          + ("—" if p["worst_common_share"] is None else
             f"{100 * p['worst_common_share'][0]:.1f} … {100 * p['worst_common_share'][1]:.1f} %"))
    print("\nequivalent floor - EVM floor: "
          + "; ".join(f"at the {'cap MCS' if k == 'cap' else 'MCS above'} "
                      + ("—" if v is None else f"{v[0]:+.2f} … {v[1]:+.2f} dB") for k, v in g.items()))
    print("verdicts: " + "; ".join(f"{k}: {len(v)}" for k, v in s["verdicts"].items()))


class Printer:
    def __init__(self, quick: bool, tag: str = ""):
        self.quick, self.tag, self.chain = quick, tag, "calibrated"

    def __call__(self, section, value):
        if section == "header":
            self.chain = value.get("chain", "calibrated")
            print_header(value, self.quick, self.tag)
        elif section == "table":
            print_table(value, self.tag, self.chain)
        elif section == "rows":
            print_rows(value, self.tag, self.chain)
        sys.stdout.flush()


def print_report(rep: dict, quick: bool = False, tag: str = "") -> None:
    """Print a finished report (``build``'s return value, or that dict read back from JSON)."""
    out = Printer(quick, tag)
    out("header", rep["header"])
    out("table", rep["rows"])
    out("rows", rep["rows"])


def main(argv=None) -> int:
    print(ENGINE_BANNER)
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    ap.add_argument("--cache", type=Path, default=None, help="keep finished sweeps here (a stopped run resumes)")
    ap.add_argument("--json", type=Path, default=None, help="also write the report here")
    ap.add_argument("--lo-off", action="store_true",
                    help="diagnostic: the whole check on the table's front end with the LO phase noise off")
    ap.add_argument("--rows", nargs="*", default=None, help="keep the rows whose label contains one of these")
    a = ap.parse_args(argv)
    quick = a.quick or os.environ.get("MMW60_SMOKE") == "1"
    t0 = time.time()
    # the table's rows and the table's front end, named here (iron rule 1); quick: two rows
    sch = capcheck.schemes()
    labels = [s.label for s in sch if s.cfg.upclock_k == 4][:2] if quick else None
    if a.rows:
        labels = [s.label for s in sch if any(t in s.label for t in a.rows)]
    fe_cfg = zero_if_60ghz(k=8)            # example 04's front end (capcheck.reference_config; a test holds them)
    rep = capcheck.build(sch, capcheck.lo_off(fe_cfg) if a.lo_off else fe_cfg, quick=quick, jobs=a.jobs,
                         progress=Printer(quick), cache_dir=a.cache, labels=labels)
    if a.json is not None:
        a.json.write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(f"\n[{time.time() - t0:.0f}s]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
