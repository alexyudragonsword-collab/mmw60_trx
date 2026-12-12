"""What the ay single-carrier receiver's carrier-offset estimate leaves, against SNR (mmw60_trx#97).

Example 16's computation (``examples/16_ay_sc_cfo_residual.py``).  jcas60's
bistatic sensing rows take one phase per packet from the direct path; what
stays inside a packet is the rotation the receiver did not take out, the
error of its offset estimate.  That estimate is ``rx.cfo.stf_coarse_cfo`` on
this library's SC training field (data/spec: assumed.ay_preamble): a
128-chip Golay sequence sent 16 times, the phase of Σ conj(r[n])·r[n + 128]
over periods 1 … 14 against 2 … 15 (the first period is skipped), at one
sample per chip after the matched filter.  There is no second, finer step:
the L-CEF is not sent, and what the receiver does afterwards (the guards'
phase per block) tracks the data, not the offset.

Nothing here is a shortcut around the link: every reading is
``LinkSim(cfg).packet(snr, rng)`` — transmit, the chain or the behavioural
impairments, the receiver — and the error is the packet's own
``rx.cfo_hat_hz − cfo_true_hz``.  The payload is cut to two blocks
(``ay.units``; the estimate does not see the payload, and one row checks
that against the 64-block packet).

The reading has a first-order formula, printed beside it.  In the sum of
lag products the noise of every sample that is both an ``r[n]`` and an
``r[n + P]`` cancels in the phase to first order (its two terms are complex
conjugates of each other when the field repeats), so only the first and the
last period of the span contribute linearly, and the noise × noise products
add their own term::

    var(phase) = P·σ² / M² + σ⁴ / (2·M)        M = (periods − 2)·P products, σ² = 1 / SNR
    rms(f̂ − f) = fs / (2π·P) · sqrt(var(phase))

The Cramér–Rao bound for a tone of the field's length (unknown amplitude and
phase) is printed too: the lag-P estimate is not the efficient one.
"""
from __future__ import annotations

import copy
import dataclasses as dc
import inspect

import numpy as np

from .. import spec
from ..calcheck import run_cal_ay
from ..config import ChannelConfig, ay_60ghz
from ..frontend import Frontend60
from ..rx import cfo as cfo_est
from ..sim.link import LinkSim

#: in-band SNR points [dB]: per chip, noise bandwidth = the chip rate (``sim.ay_link``)
SNRS_DB = (0.0, 5.0, 10.0, 15.0, 20.0, 30.0)
#: packets per point: the accepted row, and every other row
PACKETS = 4000
PACKETS_ROW = 1000
#: blocks per packet in every row but the one that checks the payload does not matter
UNITS = 2
#: the row whose readings are data/spec: derived.ay_sc_cfo_residual_hz
ACCEPTED_ROW = "ideal chain"
#: the entry's columns: field suffix → the row it is read from (the estimator alone; with the
#: preset's LO phase noise; the preset's whole chain after wifitrx's calibration sequence)
ACCEPTED_COLUMNS = {"": ACCEPTED_ROW, "_phase_noise": "phase noise", "_calibrated_chain": "preset chain, calibrated"}
FLAT = ChannelConfig(model="flat")
SEED = 97


def analytic_rms_hz(snr_db: float, period: int, periods: int, fs_hz: float, skip_periods: int = 1) -> float:
    """First-order rms error [Hz] of the lag-``period`` autocorrelation estimate on a field of
    ``periods`` repeats in white noise (module docstring)."""
    m = (periods - 1 - skip_periods) * period
    s2 = 10.0 ** (-snr_db / 10.0)
    return float(fs_hz / (2 * np.pi * period) * np.sqrt(period * s2 / m ** 2 + s2 ** 2 / (2 * m)))


def crb_rms_hz(snr_db: float, n: int, fs_hz: float) -> float:
    """Cramér–Rao bound [Hz rms] on the frequency of a complex tone of ``n`` samples in white noise
    with amplitude and phase unknown: var(ω) = 6 / (SNR·n·(n² − 1)) rad² per sample²."""
    snr = 10.0 ** (snr_db / 10.0)
    return float(fs_hz / (2 * np.pi) * np.sqrt(6.0 / (snr * n * (n * n - 1.0))))


def errors_hz(sim, snr_db: float | None, packets: int, seed) -> np.ndarray:
    """``rx.cfo_hat_hz − cfo_true_hz`` of ``packets`` packets of ``sim`` from one generator."""
    rng = np.random.default_rng(seed)
    out = np.empty(int(packets))
    for i in range(out.size):
        p = sim.packet(snr_db, rng)
        out[i] = p.rx.cfo_hat_hz - p.cfo_true_hz
    return out


def stats(e: np.ndarray) -> dict:
    """The readings of one point: rms and mean of the error, the 95 % point and the largest of its
    magnitude, and the standard error of the mean (to say whether the mean is a bias)."""
    e = np.asarray(e, dtype=float)
    return {"packets": int(e.size), "rms_hz": float(np.sqrt(np.mean(e ** 2))),
            "p95_abs_hz": float(np.percentile(np.abs(e), 95)), "mean_hz": float(np.mean(e)),
            "mean_se_hz": float(np.std(e) / np.sqrt(e.size)), "max_abs_hz": float(np.max(np.abs(e)))}


def short(cfg, units: int = UNITS):
    return dc.replace(cfg, ay=dc.replace(cfg.ay, units=int(units)))


def cases(cfg) -> dict:
    """The rows: name → (config, how its chains are built, packets per point, what it changes).
    ``cfg`` is the preset (``ay_60ghz("ay_sc", …)``); every row is that config with something
    replaced (iron rule 1)."""
    flat = short(dc.replace(cfg, channel=FLAT))
    ideal = dc.replace(flat.ideal(), xo_ppm_tx=cfg.xo_ppm_tx, xo_ppm_rx=cfg.xo_ppm_rx)
    fe = ideal.frontend
    return {
        ACCEPTED_ROW: (ideal, "fresh", PACKETS, "AWGN; PA, converters, IQ, leakage, DC and phase noise off; the "
                       "preset's crystals"),
        "no offset": (dc.replace(ideal, xo_ppm_tx=0.0, xo_ppm_rx=0.0), "fresh", PACKETS_ROW, "both crystals at 0 ppm"),
        "offset reversed": (dc.replace(ideal, xo_ppm_tx=-cfg.xo_ppm_tx, xo_ppm_rx=-cfg.xo_ppm_rx), "fresh",
                            PACKETS_ROW, "both crystals' signs flipped"),
        "64 blocks": (short(ideal, cfg.ay.units), "fresh", PACKETS_ROW // 4, "the preset's packet length"),
        "behavioural": (dc.replace(ideal, frontend=dc.replace(fe, model="behavioural")), "fresh", PACKETS_ROW,
                        "the same without the chain (no filters, no converters' rate)"),
        "phase noise": (dc.replace(ideal, lo=cfg.lo), "fresh", PACKETS, "the preset's LO phase noise on, nothing else"),
        "CR channel": (dc.replace(ideal, channel=cfg.channel), "fresh", PACKETS_ROW // 2,
                       "the preset's multipath stand-in, one realisation per packet"),
        # each raw front-end term alone on the ideal chain (the isolation reading, not everything-minus-one)
        "PA alone": (dc.replace(ideal, frontend=dc.replace(fe, pa=flat.frontend.pa)), "fresh", PACKETS_ROW,
                     "the preset's PA at its back-off"),
        "converters alone": (dc.replace(ideal, frontend=dc.replace(fe, converters=flat.frontend.converters)), "fresh",
                             PACKETS_ROW, "the preset's DAC and ADC"),
        "IQ mismatch alone (raw)": (dc.replace(ideal, frontend=dc.replace(fe, iq=flat.frontend.iq)), "fresh",
                                    PACKETS_ROW, "uncalibrated"),
        "TX LO leakage alone (raw)": (dc.replace(ideal, frontend=dc.replace(fe, lo_leak_dbc=flat.frontend.lo_leak_dbc)),
                                      "fresh", PACKETS_ROW, "uncalibrated"),
        "RX DC alone (raw)": (dc.replace(ideal, frontend=dc.replace(fe, rx_dc_dbc=flat.frontend.rx_dc_dbc)), "fresh",
                              PACKETS_ROW, "uncalibrated; the lead-in DC removal on, as everywhere"),
        "preset chain, raw": (flat, "fresh", PACKETS_ROW, "everything the preset has, nothing calibrated"),
        "preset chain, calibrated": (flat, "calibrated", PACKETS, "the same after wifitrx's sequence"),
    }


def header(cfg) -> dict:
    """What the estimate is run on, read from the config and the link (no number typed here)."""
    sim = LinkSim(short(dc.replace(cfg.ideal(), channel=FLAT, xo_ppm_tx=cfg.xo_ppm_tx, xo_ppm_rx=cfg.xo_ppm_rx)))
    d = sim.describe()
    period, periods = sim.stf_period, sim.stf_periods
    pre = spec.survey("assumed.ay_preamble")
    pn = cfg.lo.phase_noise
    # the periods the link's estimator skips: its own default (``sim.ay_link`` calls it without one)
    skip = int(inspect.signature(cfo_est.stf_coarse_cfo).parameters["skip_periods"].default)
    return {"waveform": cfg.waveform, "carrier_hz": float(cfg.carrier_hz), "fs_hz": float(sim.phy.native_fs),
            "period": int(period), "periods": int(periods), "skip_periods": skip,
            "products": int((periods - 1 - skip) * period), "field_chips": int(period * periods),
            "range_hz": float(d["cfo_range_hz"]), "cfo_true_hz": float(d["cfo_hz"]),
            "xo_ppm": [float(cfg.xo_ppm_tx), float(cfg.xo_ppm_rx)], "estimator": d["cfo_estimation"],
            "preamble": {"key": pre.key, "source": pre.source},
            "snr_definition": "in band, per chip (noise bandwidth = the chip rate)",
            "phase_noise": {"model": pn.model, "psd0_dbchz": float(pn.psd0_dbchz), "f_pole_hz": float(pn.f_pole_hz),
                            "f_zero_hz": float(pn.f_zero_hz), "apply": pn.apply, "profile_path": pn.profile_path},
            "channel": {"model": cfg.channel.model, "rms_delay_ns": float(cfg.channel.rms_delay_ns)},
            "accepted_rows": list(ACCEPTED_COLUMNS.values()), "accepted_key": "derived.ay_sc_cfo_residual_hz"}


def build(cfg=None, fe: Frontend60 | None = None, quick: bool = False, progress=None, rows=None,
          snrs_db=SNRS_DB) -> dict:
    """The report: ``{"header": …, "rows": [{"row", "what", "cfo_true_hz", "points": [{"snr_db", …}]}]}``,
    JSON-safe.  ``progress(section, value)`` is called as each part is ready (the example's printer);
    ``rows`` picks rows by name; ``quick`` cuts every point to 20 packets (the numbers then mean
    nothing)."""
    cfg = ay_60ghz("ay_sc") if cfg is None else cfg
    if cfg.waveform != "ay_sc":
        raise ValueError("the offset estimate measured here is the single-carrier receiver's")
    say = progress if progress is not None else (lambda section, value: None)
    rep = {"header": header(cfg), "rows": []}
    say("header", rep["header"])
    h = rep["header"]
    table = cases(cfg)
    run = None
    for i, (name, (c, how, packets, what)) in enumerate(table.items()):
        if rows is not None and name not in rows:
            continue
        if how == "calibrated":
            f = fe if fe is not None else Frontend60.from_config(c)
            run = run if run is not None else run_cal_ay(f, c)
            sim = LinkSim(c, frontend=f, chains=copy.deepcopy(run.chains[:2]))
        else:
            sim = LinkSim(c)
        n = 20 if quick else packets
        points = []
        for j, snr in enumerate(snrs_db):
            pt = {"snr_db": float(snr), **stats(errors_hz(sim, float(snr), n, [SEED, i, j]))}
            pt["analytic_rms_hz"] = analytic_rms_hz(snr, h["period"], h["periods"], h["fs_hz"], h["skip_periods"])
            pt["crb_rms_hz"] = crb_rms_hz(snr, h["field_chips"], h["fs_hz"])
            points.append(pt)
        row = {"row": name, "what": what, "cfo_true_hz": float(sim.cfo.cfo_hz), "units": int(c.ay.units),
               "frontend_model": c.frontend.model, "points": points}
        rep["rows"].append(row)
        say("row", row)
    return rep


def accepted(rep: dict) -> dict:
    """A report's accepted rows in the shape of data/spec: derived.ay_sc_cfo_residual_hz — the rms
    and the 95 % point of |error| per SNR, three significant figures, one pair of columns per row of
    ``ACCEPTED_COLUMNS``."""
    rows = {r["row"]: r for r in rep["rows"]}
    first = rows[ACCEPTED_ROW]

    def sig3(v: float) -> float:
        return float(f"{v:.3g}")
    out = {"snr_db": [p["snr_db"] for p in first["points"]]}
    for suffix, name in ACCEPTED_COLUMNS.items():
        out[f"rms{suffix}_hz"] = [sig3(p["rms_hz"]) for p in rows[name]["points"]]
        out[f"p95_abs{suffix}_hz"] = [sig3(p["p95_abs_hz"]) for p in rows[name]["points"]]
    out.update({"packets": first["points"][0]["packets"], "cfo_true_hz": first["cfo_true_hz"]})
    return out


__all__ = ["SNRS_DB", "PACKETS", "PACKETS_ROW", "UNITS", "ACCEPTED_ROW", "ACCEPTED_COLUMNS", "analytic_rms_hz",
           "crb_rms_hz", "errors_hz", "stats", "cases", "header", "build", "accepted"]
