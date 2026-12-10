# Vendored from wifi_trx_cal@be9b1297ef1232f224d5c154635bbb7a335c0d88: src/wifitrx/chain/params.py
# Adapted-copy policy: see src/mmw60/vendor/__init__.py
"""Parameter dataclasses for the TX/RX chains.

Every impairment block carries an ``enabled`` switch; ``injected()`` returns
the ground-truth dictionary that calibration tests verify against (pattern
from adc_toolbox app/tiadc_model.py).  ``randomize()`` draws a plausible
process corner for Monte-Carlo calibration tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from ..impairments.agc_dynamics import AgcDynamics
from ..impairments.analog_filter import TunableLPF
from ..impairments.clock import ClockError
from ..impairments.baseband import BasebandStage
from ..impairments.converters import ADCParams, DACParams
from ..impairments.iq_imbalance import FreqDepIQImbalance
from ..impairments.nonlinear import Im2Params, MemorylessNonlin
from ..impairments.phase_noise import LOModel
from .agc import DEFAULT_LNA_STATES, LNAState


def recommended_lpf_corner_hz(bandwidth_hz: float, role: str = "tx") -> float:
    """Channel-select corner, uniform across modes (insights #2 and #5).

    TX needs >= 1.3x BW/2 so the DPD pre-distortion spectrum survives
    (insight #2); RX runs 1.12x for channel selection.  The same ratios
    hold at every bandwidth: the measured single-LPF ISI floor at
    20 MHz (5th order, artifact-free meter) is -55 dB at 1.3x and
    -50 dB at 1.12x — 12+ dB below the ~-42 dB the calibrated chain
    actually reaches, meeting even 4096-QAM's -38 dB with margin.

    Narrow modes must NOT relax the ratio (a briefly-adopted 3x policy
    is documented in insight #5/#6 history): relaxing 20 MHz RX to 3x
    would buy only ~1.5 dB of TX EVM and ~11 dB of loopback-observation
    floor — margin nothing consumes — while collapsing the analog
    adjacent-channel rejection from ~25 dB to ~0 dB and dumping the
    blocker onto ADC dynamic range.  The EVM metric does not price
    blockers; the corner spec must.
    """
    ratio = 1.3 if role == "tx" else 1.12
    return bandwidth_hz / 2 * ratio


@dataclass
class TxParams:
    #: the channel the chain is used for.  The calibration instruments
    #: place their probe tones from it; the chain itself does not read it
    #: and it does NOT set the channel filter -- ``lpf`` below defaults to
    #: the 320 MHz corner whatever this says.  Set
    #: ``lpf.fc_nominal_hz = recommended_lpf_corner_hz(bw, "tx")``.
    bandwidth_hz: float = 320e6
    dac: DACParams = field(default_factory=DACParams)
    lpf: TunableLPF = field(default_factory=lambda: TunableLPF(fc_nominal_hz=170e6))
    vga_gain_db: float = 0.0
    iq: FreqDepIQImbalance = field(default_factory=FreqDepIQImbalance)
    lo_leak_dbm: float | None = None      # absolute leak power at modulator output
    lo_leak_phase_deg: float = 0.0
    # leak power drift with temperature (bias-dependent feedthrough),
    # dB per degC away from the 25 degC calibration point
    lo_leak_tempco_db_per_c: float = 0.0
    # driver/bias gain drift ahead of the PA, dB per degC
    pa_gain_tempco_db_per_c: float = 0.0
    lo: LOModel = field(default_factory=LOModel)
    pa_gain_db: float = 26.0
    psat_dbm: float = 28.0
    pae_max: float = 0.35
    pa_enabled: bool = True
    # "saleh" (memoryless) | "memory" (Wiener-Hammerstein ReferencePA);
    # a custom PAModel instance can be passed to TxChain(pa=...) instead
    pa_model: str = "saleh"
    seed: int = 0

    def randomize(self, rng: np.random.Generator) -> "TxParams":
        return replace(
            self,
            lpf=replace(self.lpf, rc_error=float(rng.uniform(-0.2, 0.2))),
            iq=replace(
                self.iq,
                gain_db=float(rng.uniform(-0.5, 0.5)),
                phase_deg=float(rng.uniform(-3.0, 3.0)),
                gd_mismatch_ps=float(rng.uniform(-300.0, 300.0)),
                rail_ripple_db=float(rng.uniform(0.1, 0.5)),
                rail_gd_ripple_ns=float(rng.uniform(0.05, 0.2)),
                enabled=True,
            ),
            lo_leak_dbm=float(rng.uniform(-32.0, -22.0)),
            lo_leak_phase_deg=float(rng.uniform(0.0, 360.0)),
            seed=int(rng.integers(0, 2 ** 31)),
        )

    def injected(self) -> dict:
        return {
            "lpf": self.lpf.injected(),
            "iq": self.iq.injected(),
            "lo_leak_dbm": self.lo_leak_dbm,
            "lo_leak_phase_deg": self.lo_leak_phase_deg,
            "lo_leak_tempco_db_per_c": self.lo_leak_tempco_db_per_c,
            "pa_gain_tempco_db_per_c": self.pa_gain_tempco_db_per_c,
            "lo": self.lo.injected(),
        }


@dataclass
class RxParams:
    #: as TxParams.bandwidth_hz: read by the calibration instruments, not
    #: by the chain, and it does not set ``lpf`` (use
    #: ``recommended_lpf_corner_hz(bw, "rx")``)
    bandwidth_hz: float = 320e6
    lna_states: tuple[LNAState, ...] = DEFAULT_LNA_STATES
    nonlin_enabled: bool = True
    im2: Im2Params = field(default_factory=lambda: Im2Params(enabled=False))
    iq: FreqDepIQImbalance = field(default_factory=FreqDepIQImbalance)
    # DC offset per LNA state at the baseband node [sqrt(mW) complex]; the
    # dominant physical source (LO self-mixing) changes with front-end gain.
    dc_offset: tuple = ()
    lpf: TunableLPF = field(default_factory=lambda: TunableLPF(fc_nominal_hz=170e6))
    # analog baseband (LPF + VGA + ADC driver) noise and compression,
    # specified in V/sqrt(Hz) and Vpp; off by default, in which case the
    # lna_states table keeps its meaning as the cascade total
    baseband: BasebandStage = field(default_factory=BasebandStage)
    adc: ADCParams = field(default_factory=ADCParams)
    adc_backoff_db: float = 12.0          # AGC target below ADC full scale
    lo: LOModel = field(default_factory=LOModel)
    # RX crystal error vs the transmitter's reference (OTA scenario);
    # disabled by default — in self-loopback both sides share the crystal
    clock: ClockError = field(default_factory=lambda: ClockError(enabled=False))
    # AGC settling: idle state, attack delay, VGA and DC-loop time
    # constants — off by default, in which case the static AGC applies
    # to the whole capture (see impairments/agc_dynamics.py)
    agc_dynamics: AgcDynamics = field(default_factory=AgcDynamics)
    seed: int = 0

    def nonlin_for_state(self, idx: int) -> MemorylessNonlin:
        st = self.lna_states[idx]
        return MemorylessNonlin(iip3_dbm=st.iip3_dbm, enabled=self.nonlin_enabled)

    def dc_for_state(self, idx: int) -> complex:
        if not self.dc_offset:
            return 0.0 + 0.0j
        return complex(self.dc_offset[idx % len(self.dc_offset)])

    def randomize(self, rng: np.random.Generator) -> "RxParams":
        # LO self-mixing DC: larger in high-gain states (8-state ladder;
        # the bypass state's residual is board coupling, not LO-LNA).
        dc = tuple(
            (rng.normal(0.0, s) + 1j * rng.normal(0.0, s))
            for s in (0.02, 0.014, 0.01, 0.007, 0.005, 0.004, 0.003,
                      0.002)[: len(self.lna_states)]
        )
        return replace(
            self,
            im2=replace(
                self.im2,
                trim_best=int(rng.integers(30, 226)),
                phase_deg=float(rng.uniform(0.0, 360.0)),
                enabled=True,
            ),
            iq=replace(
                self.iq,
                gain_db=float(rng.uniform(-0.5, 0.5)),
                phase_deg=float(rng.uniform(-3.0, 3.0)),
                gd_mismatch_ps=float(rng.uniform(-300.0, 300.0)),
                rail_ripple_db=float(rng.uniform(0.1, 0.5)),
                rail_gd_ripple_ns=float(rng.uniform(0.05, 0.2)),
                enabled=True,
            ),
            dc_offset=dc,
            lpf=replace(self.lpf, rc_error=float(rng.uniform(-0.2, 0.2))),
            seed=int(rng.integers(0, 2 ** 31)),
        )

    def injected(self) -> dict:
        return {
            "iq": self.iq.injected(),
            "dc_offset": self.dc_offset,
            "lpf": self.lpf.injected(),
            "baseband": self.baseband.injected(),
            "lo": self.lo.injected(),
            "im2": self.im2.injected(),
            "clock": self.clock.injected(),
            "agc_dynamics": self.agc_dynamics.injected(),
        }
