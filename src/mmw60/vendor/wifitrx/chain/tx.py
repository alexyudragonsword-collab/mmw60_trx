# Vendored from wifi_trx_cal@be9b1297ef1232f224d5c154635bbb7a335c0d88: src/wifitrx/chain/tx.py
# Adapted-copy policy: see src/mmw60/vendor/__init__.py
"""TX chain: digital front-end -> DAC -> analog baseband -> IQ modulator -> PA.

Signal flow (complex baseband equivalent, sqrt(mW) after the DAC):

    x_digital (full-scale units)
      -> digital corrections: widely-linear (w1, w2), DC pre-subtraction, DPD
      -> DAC (quantize/clip, digital -> sqrt(mW))
      -> tunable LPF + VGA
      -> frequency-dependent IQ imbalance + LO leakage (complex DC)
      -> TX LO phase noise  exp(+j phi_tx)
      -> ScaledPA (Psat = 28 dBm)
      -> y [sqrt(mW)]

Correction state (dc_pre, w1/w2, dpd, power backoff) is what the calibration
algorithms program; all of it serializes via ``correction_state()``.
"""
from __future__ import annotations

import numpy as np

from ..dpd import record as dpd_record
from ..dsp import conv_same
from ..pa.reference_pa import ReferencePA
from ..pa.saleh import SalehPA
from ..pa.scaled import ScaledPA
from ..units import db_to_amp, power_dbm
from .params import TxParams


def apply_widely_linear(x: np.ndarray, w1: np.ndarray | None,
                        w2: np.ndarray | None) -> np.ndarray:
    """x_c = w1 * x + w2 * conj(x)  (complex FIR pair; None = passthrough)."""
    x = np.asarray(x, dtype=complex)
    if w1 is None and w2 is None:
        return x
    y = conv_same(x, w1) if w1 is not None else x
    if w2 is not None:
        y = y + conv_same(np.conj(x), w2)
    return y


class TxChain:
    def __init__(self, params: TxParams, fs: float, pa=None):
        self.params = params
        self.fs = float(fs)
        if pa is not None:
            self.pa = pa  # prebuilt ScaledPA/DriftingScaledPA
        else:
            inner = (ReferencePA() if params.pa_model == "memory"
                     else SalehPA())
            self.pa = ScaledPA(inner, gain_db=params.pa_gain_db,
                               psat_dbm=params.psat_dbm,
                               pae_max=params.pae_max)
        # ---- calibration state (programmed by cal algorithms) ----
        self.dc_pre: complex = 0.0 + 0.0j       # digital DC pre-subtraction
        self.w1: np.ndarray | None = None       # widely-linear correction
        self.w2: np.ndarray | None = None
        self.dpd = None                          # callable x -> x
        self.gain_code_db: float = 0.0           # TX power control (digital+VGA)
        # inter-chain alignment (MIMO): digital pre-rotation and delay trim
        self.phase_corr_deg: float = 0.0
        self.delay_corr_samples: float = 0.0
        self.temperature_c: float = 25.0

    # ------------------------------------------------------------ pieces
    def set_temperature(self, temp_c: float) -> None:
        """Move the die to ``temp_c``; tempco-carrying impairments drift.

        Corrections stay programmed — that is the point: the hold study
        measures how far a 25 degC calibration survives.
        """
        self.temperature_c = float(temp_c)
        self.params.lpf.temperature_c = float(temp_c)
        self.params.iq.temperature_c = float(temp_c)

    def _lo_leak(self) -> complex:
        p = self.params.lo_leak_dbm
        if p is None:
            return 0.0 + 0.0j
        p = p + self.params.lo_leak_tempco_db_per_c * (self.temperature_c - 25.0)
        amp = np.sqrt(10.0 ** (p / 10.0))
        return amp * np.exp(1j * np.deg2rad(self.params.lo_leak_phase_deg))

    def lo_phase(self, n: int, rng: np.random.Generator | None = None) -> np.ndarray:
        if rng is None:
            rng = np.random.default_rng(self.params.seed)
        return self.params.lo.phase(n, self.fs, rng)

    # ------------------------------------------------------------ main
    def __call__(self, x_digital: np.ndarray, phi_lo: np.ndarray | None = None,
                 nodes: dict | None = None) -> np.ndarray:
        """Run the chain.  Pass ``phi_lo`` explicitly for loopback scenarios
        (shared/independent LO control); ``nodes`` (a dict) collects per-node
        mean powers in dBm when provided."""
        p = self.params
        x = np.asarray(x_digital, dtype=complex)

        # digital front-end
        if self.dpd is not None:
            x = self.dpd(x)
        x = apply_widely_linear(x, self.w1, self.w2)
        x = x + self.dc_pre
        x = x * db_to_amp(self.gain_code_db)
        if self.phase_corr_deg:
            x = x * np.exp(-1j * np.deg2rad(self.phase_corr_deg))
        if self.delay_corr_samples:
            f = np.fft.fftfreq(x.size)
            x = np.fft.ifft(np.fft.fft(x)
                            * np.exp(2j * np.pi * f * self.delay_corr_samples))

        y = p.dac.apply(x, self.fs)
        if nodes is not None:
            nodes["dac_out_dbm"] = power_dbm(y)

        y = p.lpf.apply(y, self.fs)
        y = y * db_to_amp(p.vga_gain_db)
        if nodes is not None:
            nodes["bb_out_dbm"] = power_dbm(y)

        y = p.iq.apply(y, self.fs)
        y = y + self._lo_leak()

        if phi_lo is None and p.lo.enabled:
            phi_lo = self.lo_phase(y.size)
        if phi_lo is not None and p.lo.enabled:
            y = y * np.exp(1j * phi_lo)
        if nodes is not None:
            nodes["mixer_out_dbm"] = power_dbm(y)

        if p.pa_enabled:
            # driver/bias gain tempco: the PA sees a drifted drive level
            drift_db = p.pa_gain_tempco_db_per_c * (self.temperature_c - 25.0)
            if drift_db:
                y = y * db_to_amp(drift_db)
            y = self.pa(y)
            if nodes is not None:
                nodes["pa_out_dbm"] = power_dbm(y)
                nodes["pa_avg_pae"] = self.pa.average_pae(y)
        return y

    # ------------------------------------------------------------ state
    def set_gain(self, gain_code_db: float | None = None,
                 vga_gain_db: float | None = None) -> None:
        """Change the TX gain without un-nulling the LO leak (B43).

        ``dc_pre`` is applied in the digital domain, before the gain code
        and the baseband VGA; the LO leak it cancels is born at the
        modulator, after both.  Changing either gain therefore scales the
        correction and not the leak: one dB of gain after the leak step
        took a -63.6 dBc null back to about -40 dBc, six dB to -20 dBc.
        This rescales ``dc_pre`` by the inverse of the gain change, so the
        DC reaching the modulator -- the quantity the leak step nulled --
        stays where it was.  Exact for the digital code; for the VGA it is
        as exact as the VGA's gain step is known.  Use it (not a bare
        assignment) for any gain change after the leak step.
        """
        step_db = 0.0
        if gain_code_db is not None:
            step_db += float(gain_code_db) - self.gain_code_db
            self.gain_code_db = float(gain_code_db)
        if vga_gain_db is not None:
            step_db += float(vga_gain_db) - self.params.vga_gain_db
            self.params.vga_gain_db = float(vga_gain_db)
        if step_db:
            self.dc_pre = self.dc_pre * db_to_amp(-step_db)

    def correction_state(self) -> dict:
        return {
            "dc_pre": [self.dc_pre.real, self.dc_pre.imag],
            "w1": None if self.w1 is None else
                 [list(np.real(self.w1)), list(np.imag(self.w1))],
            "w2": None if self.w2 is None else
                 [list(np.real(self.w2)), list(np.imag(self.w2))],
            "gain_code_db": self.gain_code_db,
            "phase_corr_deg": self.phase_corr_deg,
            "delay_corr_samples": self.delay_corr_samples,
            # analog tuning codes are corrections too: a chip restored from
            # JSON alone must not come up with an uncalibrated LPF corner
            "lpf_rc_code": self.params.lpf.rc_code,
            # the programmed predistorter (schema 1.4): without it a part
            # restored from its file is not the part that was delivered
            "dpd": dpd_record.to_record(self.dpd),
        }

    def load_correction_state(self, state: dict) -> None:
        self.dc_pre = complex(state["dc_pre"][0], state["dc_pre"][1])
        for name in ("w1", "w2"):
            v = state.get(name)
            setattr(self, name, None if v is None else
                    np.asarray(v[0]) + 1j * np.asarray(v[1]))
        self.gain_code_db = float(state.get("gain_code_db", 0.0))
        self.phase_corr_deg = float(state.get("phase_corr_deg", 0.0))
        self.delay_corr_samples = float(state.get("delay_corr_samples", 0.0))
        if "lpf_rc_code" in state:
            self.params.lpf.rc_code = int(state["lpf_rc_code"])
        # a state from before schema 1.4 says nothing about the
        # predistorter and leaves the programmed one alone
        if "dpd" in state:
            self.dpd = dpd_record.from_record(state["dpd"])
