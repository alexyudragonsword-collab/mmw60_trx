"""Example 16 — what the ay single-carrier receiver's carrier-offset estimate leaves, against SNR (mmw60_trx#97).

jcas60's bistatic sensing rows (two devices, each with its own LO) take one
phase per packet from the direct path; what stays inside a packet is the
rotation the receiver did not take out — the error of its offset estimate.
The direct path's Golay range sidelobes stop cancelling in proportion to
it, so whether that term matters hangs on whether the error is 1 kHz or
20 kHz.  This example reads it off the link.

The estimate (``rx.cfo.stf_coarse_cfo``, called by ``sim.ay_link``): this
library's SC training field — a 128-chip Golay sequence sent 16 times
(data/spec: assumed.ay_preamble; not the standard's L-STF, whose composition
is not in the tables this library reads) — the phase of Σ conj(r[n])·r[n + 128]
over periods 1 … 14 against 2 … 15, one sample per chip after the matched
filter.  Nothing finer follows it: the L-CEF is not sent, and the guards'
phase per block tracks the data, not the offset.

Every reading is the link's own packet (``LinkSim(cfg).packet``): the error
is ``rx.cfo_hat_hz − cfo_true_hz``.  The SNR is in band, per chip (noise
bandwidth = the chip rate, 1.76 GHz).

1. what the estimate runs on, read from the preset and the link;
2. the accepted rows — the ideal chain in white noise (the estimator alone),
   the same with the preset's LO phase noise, and the preset's whole chain
   after wifitrx's calibration sequence — each beside the first-order
   formula and the Cramér–Rao bound of a tone of the field's length;
3. what does not move it (the offset's size and sign, the payload length,
   the chain's filters, the PA, the converters, multipath) and what does
   when left uncalibrated (IQ mismatch, TX LO leakage, RX DC, each alone —
   the isolation reading — and all together).

The computation is ``mmw60.ay.cfo_residual.build``; this file names the
preset and prints.  The rms and 95 % columns of section 2 are data/spec:
derived.ay_sc_cfo_residual_hz.

    python examples/16_ay_sc_cfo_residual.py [--quick]
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from mmw60 import ENGINE_BANNER, __version__, spec                # noqa: E402
from mmw60.ay import cfo_residual                                 # noqa: E402
from mmw60.config import ay_60ghz                                 # noqa: E402

#: section 2's rows (the entry's three pairs of columns); the rest is section 3
ACCEPTED = tuple(cfo_residual.ACCEPTED_COLUMNS.values())


def tag(key):
    src = spec.survey(key).source
    return f"{key} [{'survey, unverified' if src == 'survey' else src}]"


def print_header(h: dict, quick: bool) -> None:
    pn = h["phase_noise"]
    print(f"mmw60 {__version__}; {'QUICK' if quick else 'full'}; {h['waveform']} at {h['carrier_hz'] / 1e9:.2f} GHz, "
          f"{h['fs_hz'] / 1e9:.2f} Gchip/s; crystals {h['xo_ppm'][0]:g} + {h['xo_ppm'][1]:g} ppm: offset "
          f"{h['cfo_true_hz'] / 1e6:.4f} MHz")
    print("[spec] = read in the original, quoted in data/spec; [survey, unverified] = read from a search snippet "
          "only; [assumed] = this library's choice; [derived] = computed from entries")
    print("\n== 1. what the estimate runs on ==")
    print(f"training field: {h['period']} chips x {h['periods']} = {h['field_chips']} chips "
          f"({tag(h['preamble']['key'])}); this library's field, not the standard's L-STF")
    print(f"estimator: '{h['estimator']}' — phase of the lag-{h['period']} autocorrelation over {h['products']} "
          f"products (the first {h['skip_periods']} period skipped), one sample per chip after the matched filter; "
          f"range +/-{h['range_hz'] / 1e6:.3f} MHz; no finer step after it")
    print(f"SNR: {h['snr_definition']}")
    print(f"the preset's LO phase noise: {pn['model']}, {pn['psd0_dbchz']:g} dBc/Hz, pole "
          f"{pn['f_pole_hz'] / 1e6:g} MHz, zero {pn['f_zero_hz'] / 1e6:g} MHz, applied on {pn['apply']} sides "
          f"({tag('assumed.pn_apply_sides')})")
    print(f"the preset's channel: {h['channel']['model']}, rms delay {h['channel']['rms_delay_ns']:g} ns "
          f"({tag('assumed.cr_rms_delay_ns')}); every row but 'CR channel' is flat")
    print("error = estimate - true offset [Hz]; rms includes the mean; p95 and max are of |error|; "
          "mean +/- its standard error")


def print_row(row: dict) -> None:
    pts = row["points"]
    print(f"\n{row['row']} — {row['what']} (offset {row['cfo_true_hz'] / 1e6:+.4f} MHz, {row['units']} blocks, "
          f"{row['frontend_model']}, {pts[0]['packets']} packets per point)")
    print(f"{'SNR dB':>7} {'rms':>9} {'p95':>9} {'max':>9} {'mean':>9} {'+/-':>7} {'formula':>9} {'rms/form.':>9} "
          f"{'CRB':>8}")
    for p in pts:
        print(f"{p['snr_db']:7.0f} {p['rms_hz']:9.0f} {p['p95_abs_hz']:9.0f} {p['max_abs_hz']:9.0f} "
              f"{p['mean_hz']:9.0f} {p['mean_se_hz']:7.0f} {p['analytic_rms_hz']:9.0f} "
              f"{p['rms_hz'] / p['analytic_rms_hz']:9.2f} {p['crb_rms_hz']:8.0f}")


class Printer:
    """Prints the report as ``cfo_residual.build`` fills it: the header, section 2's rows as they
    come, section 3's after them (the report's order is the cases' order, which mixes the two)."""

    def __init__(self, quick: bool):
        self.quick = quick
        self.later = []
        self.seen = 0

    def __call__(self, section, value):
        if section == "header":
            print_header(value, self.quick)
            print("\n== 2. the accepted rows (data/spec: derived.ay_sc_cfo_residual_hz) ==")
            print("(formula, white noise alone: fs / (2 pi P) x sqrt(P / (M^2 SNR) + 1 / (2 M SNR^2)), P = the period, "
                  "M = the products; CRB: a tone of the field's length in white noise, amplitude and phase unknown)")
        elif value["row"] in ACCEPTED:
            print_row(value)
            sys.stdout.flush()
        else:
            self.later.append(value)

    def close(self) -> None:
        print("\n== 3. what does not move it, and what does when left uncalibrated ==")
        for row in self.later:
            print_row(row)


def print_report(rep: dict, quick: bool = False) -> None:
    """Print a finished report (``build``'s return value, or that dict read back from JSON)."""
    out = Printer(quick)
    out("header", rep["header"])
    for row in rep["rows"]:
        out("row", row)
    out.close()


def main(argv=None) -> int:
    print(ENGINE_BANNER)
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--jobs", type=int, default=1, help="accepted for symmetry; this example is serial")
    a = ap.parse_args(argv)
    quick = a.quick or os.environ.get("MMW60_SMOKE") == "1"
    t0 = time.time()
    cfg = ay_60ghz("ay_sc")                     # the preset, named here (iron rule 1)
    out = Printer(quick)
    cfo_residual.build(cfg, quick=quick, progress=out)
    out.close()
    print(f"\n[{time.time() - t0:.0f}s]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
