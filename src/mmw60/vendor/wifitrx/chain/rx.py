# Vendored from wifi_trx_cal@be9b1297ef1232f224d5c154635bbb7a335c0d88: src/wifitrx/chain/rx.py
# Adapted-copy policy: see src/mmw60/vendor/__init__.py
"""RX chain: LNA -> IQ demodulator -> analog baseband -> ADC -> digital.

Signal flow (input in sqrt(mW) at the antenna/loopback port):

    y_rf
      -> thermal noise injection (cascaded NF of the current AGC state)
      -> memoryless nonlinearity (input-referred IIP3 of the state)
      -> LNA gain
      -> RX LO phase noise  exp(-j phi_rx)
      -> frequency-dependent IQ imbalance
      -> DC offset (gain-state dependent, LO self-mixing)
      -> baseband stage noise (input-referred, before the channel filter
         shapes it — off by default, see impairments/baseband.py)
      -> tunable LPF
      -> VGA (AGC-computed gain to the ADC target level)
      -> baseband stage compression (output-referred: the VGA output /
         ADC driver is what clips, at a fixed output level)
      -> ADC (jitter/quantize/clip, sqrt(mW) -> full-scale digital)
      -> digital corrections: DC subtraction, widely-linear (w1, w2),
         fractional-delay trim
"""
from __future__ import annotations

import warnings

import numpy as np

from ..impairments.noise import thermal_noise
from ..units import db_to_amp, power_dbm
from .agc import select_lna_state, vga_gain_db
from .params import RxParams
from .tx import apply_widely_linear


def fractional_advance(y: np.ndarray, frac: float) -> np.ndarray:
    """FFT phase-ramp fractional delay (positive = advance)."""
    n = y.size
    f = np.fft.fftfreq(n)
    return np.fft.ifft(np.fft.fft(y) * np.exp(2j * np.pi * f * frac))


# Analog DC-trim DAC at the baseband node (pre-LPF/VGA): range and step
# in sqrt(mW) per rail (~6-bit).  The coarse analog stage exists to keep
# the DC out of the VGA/ADC headroom at high gain — a digital-only
# correction cannot prevent the railed VGA from clipping the ADC on DC
# (found via the noiseless RX EVM decomposition, backlog B4).
DC_TRIM_RANGE = 0.064
DC_TRIM_STEP = 2.0e-3


def _snap_trim(v: complex) -> complex:
    """What the trim DAC actually realizes for a programmed value."""
    def rail(x: float) -> float:
        x = min(max(x, -DC_TRIM_RANGE), DC_TRIM_RANGE)
        return round(x / DC_TRIM_STEP) * DC_TRIM_STEP
    return complex(rail(v.real), rail(v.imag))


class RxChain:
    def __init__(self, params: RxParams, fs: float):
        self.params = params
        self.fs = float(fs)
        self.lna_idx: int = 0
        self.vga_db: float = 20.0
        # ---- calibration state ----
        self.dc_ana: dict[int, complex] = {}    # per-state analog trim (DAC)
        # per-state digital fine trim, stored NODE-referred (sqrt(mW) at
        # the baseband node) and scaled by the live VGA gain when
        # subtracted — a digital-domain table would only be correct at
        # the VGA the calibration happened to use
        self.dc_post: dict[int, complex] = {}
        self.w1: np.ndarray | None = None
        self.w2: np.ndarray | None = None
        self.w2_by_state: dict[int, np.ndarray] = {}  # overrides w2 per state
        self.frac_delay_iq: float = 0.0         # residual I/Q delay trim [samples]
        self.im2_trim_code: int = 1 << (params.im2.trim_bits - 1)  # analog trim
        self.noise_enabled: bool = True
        self.temperature_c: float = 25.0

    def set_temperature(self, temp_c: float) -> None:
        """Move the die to ``temp_c`` (see TxChain.set_temperature)."""
        self.temperature_c = float(temp_c)
        self.params.lpf.temperature_c = float(temp_c)
        self.params.iq.temperature_c = float(temp_c)

    # ------------------------------------------------------------ AGC
    def agc(self, p_in_dbm: float) -> None:
        """Select LNA state and VGA gain for an expected input power."""
        p = self.params
        self.lna_idx = select_lna_state(p.lna_states, p_in_dbm)
        ceiling = p.lna_states[-1].max_input_dbm
        if p_in_dbm > ceiling:
            # the ladder has no state for it: the last one is used and
            # the ADC clips (+10 dB over reads 88 % of samples clipped)
            warnings.warn(
                f"input {p_in_dbm:g} dBm is above the last gain state's "
                f"ceiling of {ceiling:g} dBm; the ADC will clip",
                RuntimeWarning, stacklevel=2)
        target = p.adc.fullscale_dbm - p.adc_backoff_db
        self.vga_db = vga_gain_db(p_in_dbm, p.lna_states[self.lna_idx].gain_db,
                                  target)

    def agc_pinned(self, p_in_dbm: float, state_idx: int) -> None:
        """Calibration-mode AGC: force a gain state and set the VGA for
        the actual input level.  Loopback observation captures use this
        (real cal firmware pins the gain state the same way) — the
        normal ladder optimizes the RX for reception, not for
        observation quality at the cal coupler's level."""
        p = self.params
        self.lna_idx = int(state_idx)
        target = p.adc.fullscale_dbm - p.adc_backoff_db
        self.vga_db = vga_gain_db(p_in_dbm, p.lna_states[self.lna_idx].gain_db,
                                  target)

    def lo_phase(self, n: int, rng: np.random.Generator | None = None) -> np.ndarray:
        if rng is None:
            rng = np.random.default_rng(self.params.seed + 1)
        return self.params.lo.phase(n, self.fs, rng)

    # ------------------------------------------------------------ main
    def __call__(self, y_rf: np.ndarray, phi_lo: np.ndarray | None = None,
                 rng: np.random.Generator | None = None,
                 nodes: dict | None = None) -> np.ndarray:
        p = self.params
        st = p.lna_states[self.lna_idx]
        y = np.asarray(y_rf, dtype=complex)
        if rng is None:
            rng = np.random.default_rng(p.seed + 2)

        dyn = p.agc_dynamics
        if dyn.enabled:
            # the packet's first samples see the idle state: its NF and
            # IIP3 (memoryless, so exact per segment), its gain, and the
            # VGA / DC trajectories built below
            st0 = p.lna_states[dyn.start_state]
            n_att, gain_env, vga_env, dc_env = dyn.envelopes(
                y.size, self.fs, db_to_amp(st0.gain_db), db_to_amp(st.gain_db),
                dyn.start_vga_db, self.vga_db,
                p.dc_for_state(dyn.start_state), p.dc_for_state(self.lna_idx))
            if self.noise_enabled:
                noise = thermal_noise(y.size, self.fs, st.nf_db, rng)
                noise[:n_att] = thermal_noise(n_att, self.fs, st0.nf_db, rng)
                y = y + noise
            y_head = p.nonlin_for_state(dyn.start_state).apply(y[:n_att])
            y = p.nonlin_for_state(self.lna_idx).apply(y)
            y[:n_att] = y_head
            y = y * gain_env
        else:
            if self.noise_enabled:
                y = y + thermal_noise(y.size, self.fs, st.nf_db, rng)
            y = p.nonlin_for_state(self.lna_idx).apply(y)
            y = y * db_to_amp(st.gain_db)
        if p.im2.enabled:
            y = p.im2.apply(y, self.im2_trim_code)  # mixer IM2 at this node
        if nodes is not None:
            nodes["lna_out_dbm"] = power_dbm(y)

        if phi_lo is None and p.lo.enabled:
            phi_lo = self.lo_phase(y.size)
        if phi_lo is not None and p.lo.enabled:
            y = y * np.exp(-1j * phi_lo)
        if p.clock.enabled:
            y = p.clock.apply_cfo(y, self.fs, p.lo.freq_hz)

        if p.iq.state_phase_step_deg and self.lna_idx:
            from dataclasses import replace as _replace
            iq_eff = _replace(p.iq, phase_deg=p.iq.phase_deg
                              + p.iq.state_phase_step_deg * self.lna_idx)
            y = iq_eff.apply(y, self.fs)
        else:
            y = p.iq.apply(y, self.fs)
        y = y + (dc_env if dyn.enabled else p.dc_for_state(self.lna_idx))
        if self.dc_ana:
            y = y - _snap_trim(self.dc_ana.get(self.lna_idx, 0.0 + 0.0j))
        # the baseband stage's own noise enters ahead of the channel
        # filter, so the LPF shapes it exactly as it does in hardware
        if self.noise_enabled and p.baseband.enabled:
            y = y + p.baseband.noise(y.size, self.fs, rng)
        y = p.lpf.apply(y, self.fs)
        y = y * (db_to_amp(vga_env) if dyn.enabled else db_to_amp(self.vga_db))
        # …and its compression after the VGA, because the ceiling is an
        # output level: raising the VGA drives the signal into it.  It
        # follows the same global nonlinearity switch as the per-state
        # IM3 so that "nonlinearity off" means all of it.
        y = p.baseband.nonlin(p.nonlin_enabled).apply(y)
        if nodes is not None:
            nodes["adc_in_dbm"] = power_dbm(y)

        if p.clock.enabled:
            y = p.clock.apply_sco(y, self.fs)
        x = p.adc.apply(y, self.fs)

        # digital back-end corrections (fine DC is node-referred: scale
        # by the live VGA gain and the ADC full-scale)
        x = x - (self.dc_post.get(self.lna_idx, 0.0 + 0.0j)
                 * db_to_amp(self.vga_db) / p.adc.a_fs)
        w2 = self.w2_by_state.get(self.lna_idx, self.w2)
        x = apply_widely_linear(x, self.w1, w2)
        if self.frac_delay_iq != 0.0:
            # trim residual I/Q delay: advance Q rail relative to I
            q = fractional_advance(x.imag.astype(complex), self.frac_delay_iq)
            x = x.real + 1j * q.real
        return x

    # ------------------------------------------------------------ state
    def correction_state(self) -> dict:
        return {
            "dc_ana": {str(k): [v.real, v.imag] for k, v in self.dc_ana.items()},
            "dc_post": {str(k): [v.real, v.imag] for k, v in self.dc_post.items()},
            "w1": None if self.w1 is None else
                 [list(np.real(self.w1)), list(np.imag(self.w1))],
            "w2": None if self.w2 is None else
                 [list(np.real(self.w2)), list(np.imag(self.w2))],
            # the per-gain-state image table (schema 1.4), which overrides
            # w2 in the states it names
            "w2_by_state": {str(k): [list(np.real(v)), list(np.imag(v))]
                            for k, v in self.w2_by_state.items()},
            "frac_delay_iq": self.frac_delay_iq,
            # analog tuning codes are corrections too (see TxChain)
            "lpf_rc_code": self.params.lpf.rc_code,
            "im2_trim_code": self.im2_trim_code,
        }

    def load_correction_state(self, state: dict) -> None:
        self.dc_ana = {int(k): complex(v[0], v[1])
                       for k, v in state.get("dc_ana", {}).items()}
        self.dc_post = {int(k): complex(v[0], v[1])
                        for k, v in state.get("dc_post", {}).items()}
        for name in ("w1", "w2"):
            v = state.get(name)
            setattr(self, name, None if v is None else
                    np.asarray(v[0]) + 1j * np.asarray(v[1]))
        self.w2_by_state = {
            int(k): np.asarray(v[0]) + 1j * np.asarray(v[1])
            for k, v in state.get("w2_by_state", {}).items()}
        self.frac_delay_iq = float(state.get("frac_delay_iq", 0.0))
        if "lpf_rc_code" in state:
            self.params.lpf.rc_code = int(state["lpf_rc_code"])
        if "im2_trim_code" in state:
            self.im2_trim_code = int(state["im2_trim_code"])
