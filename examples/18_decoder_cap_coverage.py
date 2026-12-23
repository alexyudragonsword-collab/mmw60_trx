"""Example 18 — the decoder cap by packet error rate, where example 17 did not look (ROADMAP A3).

Example 17 checks the comparison table's decoder cap on the calibrated chains
of the nine 802.11be rows, flat channel.  What it leaves out is run here, each
part the same check on the same front end instance (``mmw60.capcheck``):

A. the 11ac rows on their calibrated chains (BCC, 20 MHz base; cap MCS and
   the one above, as example 17 runs the 11be rows);
B. the two 802.11ay rows on the table's one ay calibration: coded PSDUs with
   no noise down the MCS ladder from the table's cap (an error floor shows
   there before any sweep), then the sweeps of the MCS that pass;
C. the 11be rows on the preset channel instead of the flat one: the ideal
   chain on that channel (what the channel alone costs, against the table's
   one term for it — the tail beyond the guard interval) and the calibrated
   chain on it (what the table's rule is asked about);
D. the table's uncalibrated column, 11be rows: the chains as built, the cap
   asked from their own measured floor;
E. the same for the 11ac rows;
F. the same for the two 802.11ay rows.

Every sweep is the threshold table's own method (0.5 dB grid, 200 packets or
15 errors a point, the two points bracketing PER 1e-2 run on to 60 errors or
3000 packets, 95 % bootstrap intervals); every reading is turned back into
the rule's unit, the equivalent floor, and the cap's line is asked again
with both intervals (example 17's header).

    python examples/18_decoder_cap_coverage.py --jobs 4 --cache DIR   # hours on 4 cores; --cache resumes
    python examples/18_decoder_cap_coverage.py --part B --jobs 4      # one part
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from mmw60 import ENGINE_BANNER, __version__, capcheck, compare, spec  # noqa: E402
from mmw60.config import zero_if_60ghz  # noqa: E402

# example 17's printers: parts A, D and E are its report on other rows
_ex17 = importlib.util.spec_from_file_location(
    "example_17", Path(__file__).with_name("17_decoder_cap_on_calibrated_chains.py"))
ex17 = importlib.util.module_from_spec(_ex17)
_ex17.loader.exec_module(ex17)
_f, _iv = ex17._f, ex17._iv

PARTS = {"A": "the 11ac rows, calibrated chains, flat channel",
         "B": "the two 802.11ay rows, the table's ay calibration, flat channel",
         "C": "the 11be rows, calibrated chains, the preset channel",
         "D": "the 11be rows, chains as built (the uncalibrated column), flat channel",
         "E": "the 11ac rows, chains as built (the uncalibrated column), flat channel",
         "F": "the two 802.11ay rows, chains as built (the uncalibrated column), flat channel"}


def _ci(ci, none="—"):
    if not ci:
        return none
    return f"[{ci[0]:+.2f}, " + ("no floor]" if ci[1] is None else f"{ci[1]:+.2f}]")


def _points(sw):
    return " ".join(f"{s:g}:{e}/{n}" for s, e, n in zip(sw["snr_db"], sw["n_errors"], sw["n_packets"]))


class AyPrinter:
    """Part B / F: ``capcheck.build_ay``'s report as it comes."""

    def __init__(self, quick: bool, tag: str):
        self.quick, self.tag, self.raw = quick, tag, False

    def __call__(self, section, value):
        getattr(self, f"_{section}", lambda v: None)(value)
        sys.stdout.flush()

    def _header(self, h):
        self.raw, self.h = h["chain"] == "raw", h
        which = ("the chains as built (example 04 §1b: dec cap, raw)" if self.raw
                 else "the chains of the table's one ay calibration (compare.ay_calibration_config; example 04 §1b: "
                      "dec cap, calibrated)")
        print(f"\n== {self.tag}1. what is checked ==")
        print(f"the table's decoder cap of each 802.11ay row on {which}: the fastest MCS whose floor, at the points "
              f"its tones or chips carry, sits {h['cap_margin_db']:g} dB "
              f"({ex17.src_tag('assumed.decoder_cap_margin_db')}) under the noise its measured threshold tolerates "
              "(data/spec/ay_per_thresholds.yaml)")
        print(f"the check: a 4096-byte PSDU in whole codewords, the packet those thresholds were measured with "
              f"(ay.coding.sweep_packet); down the ladder from the cap by rate, {h['ladder']} MCS deep, "
              f"{h['screen_packets']} packets with no noise each, on the table's front end and with its LO phase "
              f"noise off; the first {h['sweeps']} MCS with fewer packet errors than the target are swept")
        if self.quick:
            print("QUICK — a few packets and three thin points a sweep; the numbers below mean nothing")

    def _screen(self, rows):
        print(f"\n== {self.tag}2. coded PSDUs with no noise, down the ladder from the table's cap ==")
        print(f"{'row':<36} {'MCS':>4} {'modulation':<12} {'rate':>5} {'Mb/s':>7} {'T':>6} {'floor':>7} "
              f"{'over its line':>13} {'errors':>9} {'EVM here':>8}   {'LO off: errors':>14} {'EVM':>7}")
        for r in rows:
            if r["cap"] is None:
                print(f"{r['label']:<36} the table has no cap on this column")
            for c in r["checks"]:
                sc, no = c["screen"], c.get("screen_lo_off")
                print(f"{r['label']:<36} {c['mcs']:>4} {c['modulation']:<12} {c['code_rate']:>5} {c['rate_mbps']:7.0f} "
                      f"{c['threshold_db']:6.2f} {c['floor_db']:7.2f} {c['table_margin_db']:+10.2f} dB "
                      f"{str(sc['errors']) + '/' + str(sc['packets']):>9} {sc['evm_db']:8.2f}   "
                      + ("" if no is None else
                         f"{str(no['errors']) + '/' + str(no['packets']):>14} {no['evm_db']:7.2f}"))
        print("floor = the table's, at the points this MCS's tones / chips carry (one short packet); over its line = "
              "how far it is under T + margin; errors = packets lost with no noise at all; EVM here = the mean EVM of "
              "these 4096-byte packets.  The first row of each block is the table's cap.")
        for r in rows:
            bp = r.get("block_profile")
            if not bp:
                continue
            print(f"\n{r['label']} MCS{bp['mcs']}, no noise: where in the block the error sits "
                  f"({bp['lo_on']['packets']} packets, {bp['lo_on']['blocks']} blocks of "
                  f"{bp['lo_on']['data_per_block']} data symbols; a codeword rides on {bp['lo_on']['run_symbols']})")
            print(f"{'front end':<20} {'EVM':>7}   by eighth of the block, guard to guard"
                  f"{'':>22} one codeword's symbols: {'median':>7} {'p99':>7} {'worst':>7} {'p99 − EVM':>10}")
            for name, tag in (("lo_on", "the table's"), ("lo_off", "LO phase noise off")):
                b = bp[name]
                if b is None:
                    continue
                print(f"{tag:<20} {b['evm_db']:7.2f}   {' '.join(f'{v:6.2f}' for v in b['by_eighth_db'])}"
                      f"{'':>24} {b['run_median_db']:7.2f} {b['run_p99_db']:7.2f} {b['run_max_db']:7.2f} "
                      f"{b['run_p99_db'] - b['evm_db']:+8.2f} dB")
            print("the receiver follows the phase with a straight line between the two guard intervals of a block "
                  f"({ex17.src_tag('assumed.ay_receiver')}: sc_phase); what the LO's phase does inside the block stays "
                  "on the data.  The floor the table reads is the EVM column; a codeword is decoded on its own run "
                  "of symbols, and a packet is lost with its worst codeword.")

    def _rows(self, rows):
        print(f"\n== {self.tag}3. the sweeps ==")
        print(f"{'row':<36} {'MCS':>4} {'T':>6} {'predicted':>9} {'measured':>9} {'interval':<16} {'eq. floor':>9} "
              f"{'over its line':>13} {'interval':<16} verdict")
        for r in rows:
            for c in r["checks"]:
                if not c["swept"]:
                    continue
                print(f"{r['label']:<36} {c['mcs']:>4} {c['threshold_db']:6.2f} {_f(c['predicted_snr_db']):>9} "
                      f"{_f(c['measured_snr_db']):>9} {_iv(c['measured_ci_db']):<16} "
                      f"{_f(c['floor_eq_db'], '{:.2f}', '—'):>9} {_f(c['margin_measured_db'], '{:+.2f} dB', '—'):>13} "
                      f"{_ci(c['margin_measured_ci_db']):<16} {c['verdict']}")
        print("points (SNR:errors/packets):")
        for r in rows:
            for c in r["checks"]:
                if c["swept"]:
                    print(f"  {r['label']} MCS{c['mcs']}: {_points(c['sweep'])}")
        print(f"\n== {self.tag}4. the table's cap, and the fastest MCS the packet error rate carries ==")
        for r in rows:
            if r["cap"] is None:
                print(f"{r['label']}: no cap on this column")
                continue
            lost = [f"MCS{c['mcs']} {c['screen']['errors']}/{c['screen']['packets']}" for c in r["checks"]
                    if c["verdict"] == "error floor"]
            print(f"{r['label']}: the table's cap MCS{r['cap']} — {r['verdict']}; by PER: "
                  + ("none of the MCS swept" if r["cap_per"] is None else f"MCS{r['cap_per']}")
                  + (f"; packets lost with no noise: {', '.join(lost)}" if lost else ""))
        print("by PER = the fastest swept MCS whose own line the equivalent floor clears or straddles (measured at "
              "that MCS; the be rows' 'cap (PER)' is the cap MCS's equivalent floor asked again).  error floor = "
              "the chain loses that MCS's packets with no noise: no sweep can cross.")


class ChannelPrinter:
    """Part C: ``capcheck.build_channel``'s report as it comes."""

    def __init__(self, quick: bool, tag: str):
        self.quick, self.tag = quick, tag

    def __call__(self, section, value):
        getattr(self, f"_{section}", lambda v: None)(value)
        sys.stdout.flush()

    def _header(self, h):
        print(f"\n== {self.tag}1. what is checked ==")
        print("the table's calibrated decoder cap with its one term for the channel: the tail beyond the guard "
              "interval, taken as noise and added to the flat-channel floor (compare.calibrated_decoder_floor_db); "
              "the thresholds stay the flat ones")
        print("the check: at that cap MCS, the ideal chain on the rows' own channel (what the channel alone costs) "
              "and the calibrated chain on it; SNR = received signal over noise, packet by packet (no fading margin "
              "in it)")
        if self.quick:
            print("QUICK — three thin points a sweep; the numbers below mean nothing")

    def _table(self, rows):
        if rows:
            ch = rows[0]["channel"]
            print(f"channel: {ch['model']}, rms delay {ch['rms_delay_ns']:g} ns "
                  f"({ex17.src_tag('assumed.cr_rms_delay_ns')}), LOS K {ch['los_k_db']:g} dB "
                  f"({ex17.src_tag('assumed.cr_los_k_db')}), one realisation a packet")
        print(f"\n== {self.tag}2. what the table says ==")
        print(f"{'row':<50} {'flat floor':>10} {'tail term':>9} {'floor':>7} {'cap':>5} {'over its line':>13}")
        for r in rows:
            print(f"{r['label']:<50} {r['floor_flat_db']:10.2f} {_f(r['isi_db'], '{:.1f}', '—'):>9} "
                  f"{r['floor_db']:7.2f} {'MCS' + str(r['cap']):>5} {r['margin_db']:+10.2f} dB")

    def _rows(self, rows):
        stored = spec.value(compare.PER_CHECK_KEY)
        flat_eq = dict(zip(stored["label"], stored["floor_eq_db"]))
        print(f"\n== {self.tag}3. the packet error rate on the channel, at the cap MCS ==")
        print(f"{'row':<50} {'T flat':>6} | {'ideal: pred.':>12} {'measured':>8} {'interval':<16} {'eq. floor':>9} | "
              f"{'chain: pred.':>12} {'measured':>8} {'interval':<16} {'eq. floor':>9}")
        for r in rows:
            i, c = r["ideal"], r["chain"]
            print(f"{r['label']:<50} {r['threshold_db']:6.2f} | {_f(i['predicted_snr_db']):>12} "
                  f"{_f(i['measured_snr_db']):>8} {_iv(i['measured_ci_db']):<16} "
                  f"{_f(i['floor_eq_db'], '{:.2f}', '—'):>9} | "
                  f"{_f(c['predicted_snr_db']):>12} {_f(c['measured_snr_db']):>8} {_iv(c['measured_ci_db']):<16} "
                  f"{_f(c['floor_eq_db'], '{:.2f}', '—'):>9}")
        print("ideal = the ideal chain on the channel: its crossing is the channel's own threshold; read back through "
              "the flat threshold it is the channel's equivalent floor (the table's tail term is its prediction; "
              "'—' = the crossing is at or under the flat threshold).  chain = the calibrated chain on the channel.")
        print("points (SNR:errors/packets):")
        for r in rows:
            for name in ("ideal", "chain"):
                print(f"  {r['label']} {name}: {_points(r[name]['sweep'])}")
        print(f"\n== {self.tag}4. the cap's line, asked on the channel ==")
        print(f"{'row':<50} {'cap':>5} {'floor (table)':>13} {'eq. floor':>9} {'over its line':>13} {'interval':<16} "
              f"{'verdict':<14} {'chain alone':>11} {'flat (ex. 17)':>13}")
        for r in rows:
            print(f"{r['label']:<50} {'MCS' + str(r['cap']):>5} {r['floor_db']:13.2f} "
                  f"{_f(r['chain']['floor_eq_db'], '{:.2f}', '—'):>9} "
                  f"{_f(r['margin_measured_db'], '{:+.2f} dB', '—'):>13} "
                  f"{_ci(r['margin_measured_ci_db']):<16} {r['verdict']:<14} "
                  f"{_f(r['floor_eq_chain_db'], '{:.2f}', '—'):>11} {_f(flat_eq.get(r['label']), '{:.2f}', '—'):>13}")
        print("eq. floor = the chain's crossing on the channel read back through the flat threshold: what the "
              "table's rule is asked about.  chain alone = the same crossing read back through the channel's own "
              "threshold (the ideal chain's crossing): what the chain adds on this channel; flat (ex. 17) = its "
              f"equivalent floor on the flat channel ({compare.PER_CHECK_KEY}, stored).")


def verdicts(rep: dict) -> str:
    count = {}
    for r in rep["rows"]:
        count[r["verdict"]] = count.get(r["verdict"], 0) + 1
    return "; ".join(f"{k}: {v}" for k, v in count.items()) or "no rows"


def main(argv=None) -> int:
    print(ENGINE_BANNER)
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    ap.add_argument("--cache", type=Path, default=None, help="keep finished sweeps here (a stopped run resumes)")
    ap.add_argument("--json", type=Path, default=None, help="also write the reports here")
    ap.add_argument("--part", nargs="*", default=None, choices=sorted(PARTS), help="run these parts only")
    ap.add_argument("--all-rows", action="store_true",
                    help="with --quick: every row and both ay waveforms of each part, not one (a dry pass over "
                         "the rows before the hours of the full size; the numbers still mean nothing)")
    a = ap.parse_args(argv)
    quick = a.quick or os.environ.get("MMW60_SMOKE") == "1"
    few = quick and not a.all_rows
    t0 = time.time()
    fe_cfg = zero_if_60ghz(k=8)            # example 04's front end (capcheck.reference_config; a test holds them)
    print(f"mmw60 {__version__}; {'QUICK' if quick else 'full'}; the comparison table's rows on the table's front end "
          f"(built from the {fe_cfg.topology} K = {fe_cfg.upclock_k} preset at {fe_cfg.carrier_hz / 1e9:.2f} GHz, as "
          "example 04 builds it)")
    # quick: one row a part, one ay waveform a part, and part E (part A's path on part D's column) left out
    parts = [p for p in (a.part or sorted(PARTS)) if not (few and a.part is None and p == "E")]
    kw = {"quick": quick, "jobs": a.jobs, "cache_dir": a.cache}

    def one(standard):
        return [s.label for s in capcheck.schemes(standard) if s.cfg.upclock_k == 4][-1:] if few else None

    reports = {}
    for p in parts:
        print(f"\n######## part {p}: {PARTS[p]} ########")
        if p == "A":
            reports[p] = capcheck.build(None, fe_cfg, progress=ex17.Printer(quick, p), labels=one("11ac"),
                                        standard="11ac", **kw)
        elif p == "B":
            reports[p] = capcheck.build_ay(fe_cfg, progress=AyPrinter(quick, p),
                                           waveforms=("ay_sc",) if few else None, **kw)
        elif p == "C":
            reports[p] = capcheck.build_channel(None, fe_cfg, progress=ChannelPrinter(quick, p), labels=one("11be"),
                                                **kw)
        elif p in ("D", "E"):
            std = "11be" if p == "D" else "11ac"
            reports[p] = capcheck.build(None, fe_cfg, progress=ex17.Printer(quick, p), labels=one(std), standard=std,
                                        chain="raw", above=False, **kw)
        else:
            reports[p] = capcheck.build_ay(fe_cfg, progress=AyPrinter(quick, p), chain="raw",
                                           waveforms=("ay_ofdm",) if few else None, **kw)
    print("\n######## verdicts ########")
    for p in parts:
        skipped = reports[p].get("skipped") or []
        print(f"{p}. {PARTS[p]}: {verdicts(reports[p])}"
              + (f"; no cap to check: {', '.join(s['label'] for s in skipped)}" if skipped else ""))
    if a.json is not None:
        a.json.write_text(json.dumps(reports, indent=1, sort_keys=True))
    print(f"\n[{time.time() - t0:.0f}s]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
