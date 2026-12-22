"""One packet through TX → impairments → channel → RX, and the PER sweep.

Two front-end models, both topology B (``upclock_zero_if``):

* ``behavioural`` (milestone 0): the wifitrx frame at the base numerology,
  then at ``fs_eff``: Rapp PA at OBO → TX LO phase noise → channel → CFO
  (ppm × f_c) → RX LO phase noise → AWGN at the in-band per-tone SNR.
* ``zero_if_chain`` (milestone 1): the same frame through wifitrx's
  ``TxChain`` / ``RxChain`` built at ``fs_eff`` from the shared
  ``Frontend60`` (DAC / ADC at ENOB(fs_eff), LPFs at the K-scaled corner,
  IQ mismatch in absolute ps, LO leakage and RX self-mixing DC, the Rapp PA
  at Psat − OBO through the analog VGA, the LO profile on both LOs), the
  channel and the CFO between them at the RF plane, the receiver's input
  level set from the SNR through the LNA state's noise figure; timing by
  cross-correlation with the known frame (the chain's group delay).

Topology A (``if_extender``, ``mmw60.ifext``): the chip's own wifitrx chains
at one of its native channel widths — built and calibrated the way wifitrx
does; waveform ``be`` is its own PHY at K = 1, ``be_upclocked`` the base PHY
at K × its clock on that channel, the digital baseband the only change
(data/spec: assumed.ifext_upclock) — with the 60 GHz stage
(interstage level, IF filter, fixed-LO mixer, the shared front end's PA)
inserted after the transmit chain and before the receive chain; the CFO at
the RF plane is what is left after the multi-link pre-compensation
(``impairments.cfo.MloCfo``); with the waveform upclocked by K ≥ 4 the
chip's own L-STF reaches the raw offset too, and the pre-compensation is
optional (``ifext.mlo_enabled``).  Everything else — frame, channel, SNR
definition, receiver — is the same code path as topology B's chain.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..channel import make_channel
from ..config import Mmw60Config
from ..impairments.cfo import CfoModel, MloCfo
from ..impairments.noise import add_awgn_per_tone, per_sample_snr_offset_db
from ..impairments.phase_noise import lo_phase, make_profile
from ..pa.rapp import ModifiedRappPA, apply_pa_at_obo
from ..phy.eht import build_eht_data_field, eht_mcs
from ..phy.mcs import vht_mcs
from ..phy.ppdu import build_data_field, random_psdu
from ..rx.receiver import RxResult, TxRef, receive
from ..vendor.wifitrx.units import KT_DBM_HZ, db_to_amp, power_dbm
from ..vendor.wifitrx.waveform.ofdm import generate_ofdm
from ..vendor.wifitrx.waveform.pilots import (generate_ofdm_with_pilots, pilot_positions,
                                             pilot_sequence)
from ..vendor.wifitrx.waveform.preamble import build_frame

DIGITAL_DRIVE_RMS = 0.15      # −16.5 dBFS: wifitrx's own snapshot drive, DAC peaks clear
N_WARMUP = 512                # cyclic prefix / guard for the chain's IIR settling and delay
N_GUARD = 64
#: signal-free lead-in the receiver measures its DC on (``RxConfig.dc_removal``):
#: the same measurement wifitrx's rx_dc_offset calibration step makes with
#: the input quiet; the OFDM frame's own mean would carry the data tone the
#: CFO parks next to 0 Hz (cairn/engineering-pitfalls.md)
N_SILENCE = 1024


def envelope_lag(x_ref: np.ndarray, y: np.ndarray, max_lag: int) -> int:
    """Integer delay of ``y`` against ``x_ref`` from the cross-correlation of
    the two power envelopes.  wifitrx's ``align_delay`` correlates the complex
    waveforms, which a 2.94 MHz CFO decorrelates within a microsecond; the
    envelope is CFO-blind, and the fractional part of the chain's group delay
    is a linear phase the LTF channel estimate absorbs."""
    from scipy import signal as sig
    a = np.abs(np.asarray(x_ref)) ** 2
    b = np.abs(np.asarray(y)) ** 2
    a = a - a.mean()
    b = b - b.mean()
    corr = sig.correlate(b, a, mode="full", method="fft")
    lags = np.arange(-(a.size - 1), b.size)
    win = np.where(np.abs(lags) <= max_lag)[0]
    return int(lags[win[np.argmax(corr[win])]])


@dataclass
class PacketResult:
    rx: RxResult
    snr_db: float
    cfo_true_hz: float
    pa_info: dict
    taps: np.ndarray


class LinkSim:
    """Everything that does not change from packet to packet, built once.
    ``frontend`` may be passed in so two topologies share one instance
    (iron rule 2); otherwise it is built from the config.

    ``chains``: a (tx, rx) pair built elsewhere — the chains wifitrx's
    sequence calibrated (``calcheck.run_cal_at``, iron rule 4) — used in place
    of fresh ones on the zero-IF chain (the same entry the 802.11ay link has,
    ``sim.ay_link.AyLinkSim``).  The PA is trimmed to the back-off on this
    waveform either way.  Not given, the link is what it always was:
    ``tests/test_link.py`` holds that passing freshly built chains changes no
    bit.  Topology A builds the chip's own chains (its calibration runs when
    they are built) and the behavioural model has none: both refuse it."""

    def __new__(cls, cfg: Mmw60Config, frontend=None, **kw):
        # the 802.11ay waveforms run on the same plumbing with their own frame and
        # receiver (sim/ay_link.py); every caller keeps writing LinkSim(cfg)
        from ..config import AY_WAVEFORMS
        if cls is LinkSim and cfg.waveform in AY_WAVEFORMS:
            from .ay_link import AyLinkSim
            return super().__new__(AyLinkSim)
        return super().__new__(cls)

    def __init__(self, cfg: Mmw60Config, frontend=None, chains=None):
        from ..config import WAVEFORMS_BUILT
        if cfg.waveform not in WAVEFORMS_BUILT:
            raise NotImplementedError(f"waveform {cfg.waveform!r} is not built")
        self.topology_a = cfg.topology == "if_extender"
        self.cfg = cfg
        self.coded = cfg.coded
        self.ldpc = cfg.phy.standard == "11be"
        if self.coded and self.ldpc:
            self.mcs = eht_mcs(cfg.phy.mcs, cfg.phy.bandwidth_hz)
            self.n_symbols = self.mcs.n_symbols(cfg.phy.packet_bytes)
        elif self.coded:
            self.mcs = vht_mcs(cfg.phy.mcs)
            self.n_symbols = self.mcs.n_symbols(cfg.phy.packet_bytes)
        else:
            self.mcs = None
            self.n_symbols = int(cfg.phy.evm_symbols)
        self.phy = cfg.upclocked(self.n_symbols)
        self.base = self.phy.base
        self.pilot_cols = pilot_positions(self.base)
        self.n_active = self.base.n_active
        self.data_cols = np.setdiff1d(np.arange(self.n_active), self.pilot_cols)
        self.pilots = pilot_sequence(self.n_symbols, self.pilot_cols.size, cfg.phy.pilot_seed)
        if self.topology_a:
            self.cfo = MloCfo(cfg.carrier_hz, cfg.xo_ppm_tx, cfg.xo_ppm_rx, sub7_hz=cfg.ifext.mlo_sub7_hz,
                              sub7_snr_db=cfg.ifext.mlo_sub7_snr_db, enabled=cfg.ifext.mlo_enabled)
        else:
            self.cfo = CfoModel(cfg.carrier_hz, cfg.xo_ppm_tx, cfg.xo_ppm_rx)
        pn = cfg.lo.phase_noise
        self.pn_profile = make_profile(pn, cfg.lo_hz)
        self.pn_sides = pn.apply if pn.enabled else "off"
        self.channel = make_channel(cfg.channel.model, cfg.channel.rms_delay_ns,
                                    cfg.channel.los_k_db, cfg.channel.taps)
        self.snr_offset_db = per_sample_snr_offset_db(self.base.fft_size, self.base.oversampling,
                                                      self.n_active)
        self.model = cfg.frontend.model
        self.pa = None
        self.frontend = None
        self.ifx = None
        #: the chains were handed in calibrated (``chains=``), not built fresh here
        self.calibrated = False
        if chains is not None and (self.topology_a or self.model != "zero_if_chain"):
            raise ValueError("chains= is for the zero-IF chain: topology A builds the chip's own, "
                             "the behavioural model has none")
        if self.topology_a:
            from ..frontend import Frontend60
            from ..ifext import IfExtender
            self.model = "if_extender_chain"
            self.frontend = frontend if frontend is not None else Frontend60.from_config(cfg)
            self.ifx = IfExtender.build(cfg, self.frontend, self.phy.bandwidth_eff, self.phy.fs_eff,
                                        DIGITAL_DRIVE_RMS)
            self.tx, self.rx = self.ifx.tx, self.ifx.rx
            _, frame0 = self.transmit(np.random.default_rng(cfg.seed))
            self.pout_dbm = self.ifx.finish(frame0.x * DIGITAL_DRIVE_RMS, self.frontend.target_pout_dbm(),
                                            self.phy.bandwidth_eff, self.base.oversampling, DIGITAL_DRIVE_RMS)
            self.occupied_bw_hz = self.n_active * self.phy.scs_eff
        elif self.model == "behavioural":
            self.pa = (ModifiedRappPA(ampm=cfg.frontend.pa.ampm, p=cfg.frontend.pa.rapp_p)
                       if cfg.frontend.pa.enabled else None)
        else:
            from ..frontend import Frontend60
            self.frontend = frontend if frontend is not None else Frontend60.from_config(cfg)
            if chains is not None:
                self.tx, self.rx = chains
                if (self.tx.fs, self.tx.params.bandwidth_hz) != (self.phy.fs_eff, self.phy.bandwidth_eff):
                    raise ValueError("the chains were not built for this row's rate and bandwidth")
                self.calibrated = True
            else:
                self.tx, self.rx = self.frontend.build_chains(self.phy.bandwidth_eff, self.phy.fs_eff)
            # the operating point: PA average output at Psat − OBO for this waveform
            _, frame0 = self.transmit(np.random.default_rng(cfg.seed))
            self.pout_dbm = self.frontend.set_vga_for_obo(self.tx, frame0.x * DIGITAL_DRIVE_RMS)
            self.occupied_bw_hz = self.n_active * self.phy.scs_eff

    # --- transmitter ----------------------------------------------------
    def transmit(self, rng: np.random.Generator):
        if self.coded and self.ldpc:
            psdu = random_psdu(self.cfg.phy.packet_bytes, rng)
            ref = build_eht_data_field(self.mcs, psdu, self.n_active, self.pilot_cols, self.pilots,
                                       self.cfg.phy.scrambler_seed)
            wf = generate_ofdm(self.base, symbols=ref.symbols)
        elif self.coded:
            psdu = random_psdu(self.cfg.phy.packet_bytes, rng)
            ref = build_data_field(self.mcs, psdu, self.n_active, self.pilot_cols, self.pilots,
                                   self.cfg.phy.scrambler_seed)
            wf = generate_ofdm(self.base, symbols=ref.symbols)
        else:
            seed = int(rng.integers(0, 2 ** 31))
            from dataclasses import replace
            wf, cols = generate_ofdm_with_pilots(replace(self.base, seed=seed), self.cfg.phy.pilot_seed)
            ref = TxRef(symbols=wf.tx_symbols, data_cols=self.data_cols, pilot_cols=cols,
                        pilots=self.pilots)
        frame = build_frame(self.base, data=wf, stf_periods=self.cfg.phy.stf_periods)
        return ref, frame

    # --- the air: behavioural ---------------------------------------------
    def _impair_behavioural(self, x: np.ndarray, rng: np.random.Generator, snr_db: float | None):
        fs = self.phy.fs_eff
        pa_info = {}
        if self.pa is not None:
            x, pa_info = apply_pa_at_obo(self.pa, x, self.cfg.frontend.pa.obo_db,
                                         self.cfg.frontend.pa.obo_reference)
        if self.pn_sides in ("tx", "both"):
            x = x * np.exp(1j * lo_phase(self.pn_profile, x.size, fs, rng))
        x, taps = self.channel.apply(x, fs, rng)
        x = self.cfo.apply(x, fs)
        if self.pn_sides in ("rx", "both"):
            x = x * np.exp(1j * lo_phase(self.pn_profile, x.size, fs, rng))
        if snr_db is not None:
            x, _ = add_awgn_per_tone(x, snr_db, self.base.fft_size, self.base.oversampling,
                                     self.n_active, rng)
        return x, taps, pa_info

    # --- the air: wifitrx zero-IF chain at fs_eff ----------------------------
    def rx_input_dbm_for_snr(self, snr_tone_db: float) -> float:
        """Receiver input power that gives ``snr_tone_db`` per active tone with
        the LNA state's noise figure (AGC and NF are solved together)."""
        p = -60.0
        for _ in range(3):
            self._agc(p)
            p = snr_tone_db + KT_DBM_HZ + self._rx_nf_db() + 10 * np.log10(self.occupied_bw_hz)
        return float(p)

    def _agc(self, p_in_dbm: float) -> None:
        """The receiver's AGC for an input of ``p_in_dbm`` at the 60 GHz input:
        topology A's chip sees it after the 60 GHz LNA's gain (0 dB without one)."""
        g = self.ifx.rx.front_gain_db() if self.ifx is not None else 0.0
        self.rx.agc(p_in_dbm + g if g else p_in_dbm)

    def _rx_nf_db(self) -> float:
        """The noise figure at the receiver input for the AGC's state; topology A
        cascades the 60 GHz LNA (when there is one) ahead of the chip."""
        if self.ifx is not None:
            return self.ifx.rx.cascade_nf_db()
        return float(self.rx.params.lna_states[self.rx.lna_idx].nf_db)

    def _impair_chain(self, x: np.ndarray, rng: np.random.Generator, snr_db: float | None):
        fs = self.phy.fs_eff
        n = x.size
        n_sil = N_SILENCE if self.cfg.rx.dc_removal else 0
        xp = np.concatenate([np.zeros(n_sil, dtype=complex), x[-N_WARMUP:], x, x[:N_GUARD]]) * DIGITAL_DRIVE_RMS
        start = n_sil + N_WARMUP
        tx, rx = self.tx, self.rx
        if self.ifx is not None:
            tx.stage_rng = rx.stage_rng = rng          # the fixed LO's phase noise, per packet
        phi_tx = tx.lo_phase(xp.size, rng) if tx.params.lo.enabled else None
        y = tx(xp, phi_lo=phi_tx)
        pa_info = {"pout_dbm": power_dbm(y[start:start + n])}
        y, taps = self.channel.apply(y, fs, rng)
        y = self.cfo.apply(y, fs, rng)
        if snr_db is None:
            p_in = -50.0
            rx.noise_enabled = False
        else:
            p_in = self.rx_input_dbm_for_snr(snr_db)
            rx.noise_enabled = True
        y = y * db_to_amp(p_in - power_dbm(y[n_sil:]))
        self._agc(p_in)
        if self.ifx is not None and rx.noise_enabled and rx.stage.image_rejection_db is not None:
            # the image band's noise folded in by the down-conversion (topology A only),
            # referred to the 60 GHz input with the cascaded noise figure
            nf = rx.cascade_nf_db()
            sigma2 = 10 ** ((KT_DBM_HZ + nf - rx.stage.image_rejection_db) / 10) * fs
            y = y + np.sqrt(sigma2 / 2) * (rng.standard_normal(y.size) + 1j * rng.standard_normal(y.size))
        phi_rx = rx.lo_phase(y.size, rng) if rx.params.lo.enabled else None
        z = rx(y, phi_lo=phi_rx, rng=rng)
        dc = 0.0 + 0.0j
        if n_sil:
            # the receiver's DC, measured on the quiet lead-in (self-mixing DC,
            # TX leakage at the same LO, noise) and removed before the estimators
            dc = complex(np.mean(z[:n_sil]))
            z = z - dc
        # timing: the chain's group delay, from the envelopes (CFO-blind)
        lag = envelope_lag(xp, z, N_GUARD // 2)
        z = z[start + lag:start + lag + n]
        pa_info.update({"rx_input_dbm": p_in, "lna_state": rx.lna_idx, "delay_samples": lag,
                        "rx_dc_removed": dc})
        return z, taps, pa_info

    def impair(self, x: np.ndarray, rng: np.random.Generator, snr_db: float | None):
        if self.model == "behavioural":
            return self._impair_behavioural(x, rng, snr_db)
        return self._impair_chain(x, rng, snr_db)

    # --- one packet ----------------------------------------------------
    def packet(self, snr_db: float | None, rng: np.random.Generator,
               keep_symbols: bool = False, kernel: str | None = None) -> PacketResult:
        ref, frame = self.transmit(rng)
        y, taps, pa_info = self.impair(frame.x, rng, snr_db)
        true_h = None
        if self.cfg.rx.genie_csi:
            if self.model != "behavioural":
                raise ValueError("genie_csi is a behavioural-model diagnostic (the chain's response is not known)")
            tones = self.base.active_tone_indices() * self.phy.scs_eff
            delays = np.arange(np.asarray(taps).size) / self.phy.fs_eff
            true_h = np.exp(-2j * np.pi * np.outer(tones, delays)) @ np.asarray(taps)
        res = receive(y, frame, ref, self.phy, self.cfg.rx, keep_symbols, kernel, true_h)
        return PacketResult(rx=res, snr_db=float("nan") if snr_db is None else snr_db,
                            cfo_true_hz=self.cfo.cfo_hz, pa_info=pa_info, taps=taps)

    def describe(self) -> dict:
        d = self.phy.summary()
        d.update({"mcs": self.cfg.phy.mcs if self.coded else None, "coded": self.coded,
                  "fec": ("ldpc" if self.ldpc else "bcc") if self.coded else None,
                  "n_symbols": self.n_symbols,
                  "cfo_hz": self.cfo.cfo_hz, "cfo_subcarriers": self.cfo.in_subcarriers(self.phy.scs_eff),
                  "pn": self.pn_sides, "pa": self.cfg.frontend.pa.model if self.cfg.frontend.pa.enabled else "ideal",
                  "pa_obo_db": self.cfg.frontend.pa.obo_db if self.cfg.frontend.pa.enabled else None,
                  "pa_obo_reference": self.cfg.frontend.pa.obo_reference if self.cfg.frontend.pa.enabled else None,
                  "channel": self.channel.name,
                  "channel_rms_delay_ns": (self.cfg.channel.rms_delay_ns
                                           if self.cfg.channel.model == "tdl_exp" else 0.0),
                  "cfo_estimation": self.cfg.rx.cfo_estimation,
                  "snr_per_sample_offset_db": self.snr_offset_db, "frontend_model": self.model})
        if self.frontend is not None:
            d["frontend"] = self.frontend.describe(self.phy.fs_eff)
            d["frontend"]["pout_dbm_set"] = self.pout_dbm
        if self.ifx is not None:
            d["if_extender"] = self.ifx.describe()
            d["cfo_precompensation"] = "mlo" if self.cfg.ifext.mlo_enabled else "off"
        return d


# ------------------------------------------------------------------ sweep
def per_sweep(cfg: Mmw60Config, snr_db: list[float], max_packets: int = 400,
              min_errors: int = 20, stop_below: float = 1e-3, seed: int | None = None,
              progress=None, refine_errors: int = 0, refine_max_packets: int = 0,
              target: float = 1e-2, packet=None, sim=None, sweep_on: bool = True) -> dict:
    """PER at each SNR (ascending).  Each point stops at ``min_errors`` packet
    errors or ``max_packets``; the sweep stops once a point's PER is below
    ``stop_below`` with zero errors (the curve is past the target).

    ``refine_errors`` > 0 (finding C3): after the sweep, the two points that
    bracket ``target`` are run on — same random stream, so the result is
    still deterministic — until each has that many packet errors or
    ``refine_max_packets`` packets; the bracket is re-read once, since
    better statistics can move it by a grid step.  The crossing then rests
    on tens of errors per point instead of a handful.

    ``packet(sim, snr_db, rng) -> (packet_error, evm_db)`` runs one packet
    of a link whose coding lives outside ``LinkSim`` (the 802.11ay SC
    payload, ``ay.coding.sweep_packet``); left out, the sweep runs
    ``sim.packet``.

    ``sim``: a link built elsewhere for this ``cfg`` — the row on the chains
    wifitrx's sequence calibrated (``compare.calibrated_link``) — in place of
    ``LinkSim(cfg)``; the random stream is still seeded from ``cfg``.

    ``sweep_on`` (2026-12-22): "no error in ``max_packets``" ends the sweep on
    thin evidence — at a true PER of 1.1 % it happens once in nine at 200
    packets.  When the refinement then finds that point back above the
    target, nothing brackets the target although the grid goes on, and the
    crossing would read as never reached.  The sweep is taken up again from
    the next grid point, on the same random stream, until a bracket stands
    or the grid ends.  A sweep whose bracket stood the first time is
    untouched, count for count.  False keeps the old behaviour
    (``tools/measure_ay_thresholds.py`` answers the same fault with a restart
    on a new seed, and its table says so)."""
    sim = LinkSim(cfg) if sim is None else sim
    if packet is None:
        if not sim.coded:
            raise ValueError("per_sweep needs the coded VHT 20 MHz base; use evm_at for other bases")

        def packet(sim, s, rng):
            r = sim.packet(s, rng)
            return r.rx.packet_error, r.rx.evm_db
    rng = np.random.default_rng(cfg.seed if seed is None else seed)
    out = {"snr_db": [], "per": [], "n_packets": [], "n_errors": [], "evm_db": []}
    grid = [float(v) for v in snr_db]
    nxt = 0
    while True:
        while nxt < len(grid):
            s = grid[nxt]
            nxt += 1
            n = err = 0
            evm = []
            while n < max_packets and err < min_errors:
                pe, ev = packet(sim, s, rng)
                n += 1
                err += int(pe)
                evm.append(ev)
            per = err / n
            out["snr_db"].append(float(s))
            out["per"].append(per)
            out["n_packets"].append(n)
            out["n_errors"].append(err)
            out["evm_db"].append(float(np.mean(evm)))
            if progress:
                progress(s, per, n, err)
            if err == 0 and 1.0 / n < stop_below:
                break
            if err == 0 and n >= max_packets:
                break
        if refine_errors > 0:
            cap = int(refine_max_packets) if refine_max_packets else 10 * max_packets
            for _ in range(2):
                idx = _bracket(out["per"], target)
                todo = [i for i in idx if out["n_errors"][i] < refine_errors and out["n_packets"][i] < cap]
                if not todo:
                    break
                for i in todo:
                    n, err = out["n_packets"][i], out["n_errors"][i]
                    while n < cap and err < refine_errors:
                        pe, _ = packet(sim, out["snr_db"][i], rng)
                        n += 1
                        err += int(pe)
                    out["n_packets"][i], out["n_errors"][i], out["per"][i] = n, err, err / n
                    if progress:
                        progress(out["snr_db"][i], err / n, n, err)
        # the point the coarse pass stopped on came back above the target and nothing brackets it:
        # the curve is not past the target yet, go on along the grid
        if not (sweep_on and nxt < len(grid) and out["per"] and out["per"][-1] > target
                and not _bracket(out["per"], target)):
            break
    return out


def _bracket(per: list[float], target: float) -> list[int]:
    """Indices of the two sweep points around the first crossing of ``target``."""
    for i in range(1, len(per)):
        if per[i - 1] > target >= per[i]:
            return [i - 1, i]
    return []


def evm_at(cfg: Mmw60Config, snr_db: float | None, n_packets: int = 3, seed: int | None = None,
           frontend=None, chains=None) -> dict:
    """Mean EVM over a few packets (any base), the grid's time-domain reading.
    ``chains``: calibrated chains to read it on (``LinkSim``)."""
    sim = LinkSim(cfg, frontend=frontend, chains=chains)
    rng = np.random.default_rng(cfg.seed if seed is None else seed)
    rs = [sim.packet(snr_db, rng) for _ in range(n_packets)]
    e = np.array([r.rx.evm_db for r in rs])
    return {"evm_db": float(10 * np.log10(np.mean(10 ** (e / 10)))), "evm_db_packets": e.tolist(),
            "cfo_err_hz": float(np.mean([abs(r.rx.cfo_hat_hz - r.cfo_true_hz) for r in rs])),
            "describe": sim.describe()}


def snr_at_per(sweep: dict, target: float = 1e-2) -> float | None:
    """SNR where the log-PER curve crosses ``target`` (linear interpolation
    in log10 PER between the two bracketing points); None if never reached."""
    s = np.asarray(sweep["snr_db"], dtype=float)
    p = np.asarray(sweep["per"], dtype=float)
    if p.size == 0 or p.min() > target:
        return None
    for i in range(1, p.size):
        if p[i - 1] > target >= p[i]:
            lo = np.log10(max(p[i], 1e-12))
            hi = np.log10(p[i - 1])
            if hi == lo:
                return float(s[i])
            frac = (hi - np.log10(target)) / (hi - lo)
            return float(s[i - 1] + frac * (s[i] - s[i - 1]))
    if p[0] <= target:
        return float(s[0])
    return None


def snr_at_per_ci(sweep: dict, target: float = 1e-2, n_boot: int = 2000, level: float = 0.95,
                  seed: int = 0) -> dict:
    """Confidence interval of ``snr_at_per`` from the sweep's own counts
    (finding C3).  Parametric bootstrap: every point's PER is redrawn from
    its Jeffreys posterior Beta(errors + ½, packets − errors + ½) and the
    crossing re-interpolated; the interval is the central ``level`` of the
    replicates that cross.  ``never_fraction`` is the share that do not
    reach the target at all inside the swept range — when it is not small
    the sweep stopped too early for the interval to mean much.

    The interval covers the counting statistics only, not the 0.5 or 1 dB
    grid the log-linear interpolation runs on."""
    n = np.asarray(sweep["n_packets"], dtype=float)
    e = np.asarray(sweep["n_errors"], dtype=float)
    point = snr_at_per(sweep, target)
    out = {"snr_db": point, "lo_db": None, "hi_db": None, "never_fraction": 1.0, "level": level,
           "errors_at_bracket": None}
    if n.size == 0:
        return out
    idx = _bracket(list(sweep["per"]), target)
    if idx:
        out["errors_at_bracket"] = [int(e[i]) for i in idx]
    rng = np.random.default_rng(seed)
    draws = rng.beta(e + 0.5, n - e + 0.5, size=(int(n_boot), n.size))
    xs = []
    for row in draws:
        v = snr_at_per({"snr_db": sweep["snr_db"], "per": row.tolist()}, target)
        if v is not None:
            xs.append(v)
    out["never_fraction"] = 1.0 - len(xs) / float(n_boot)
    if xs:
        a = (1.0 - level) / 2.0
        lo, hi = (float(v) for v in np.quantile(xs, [a, 1.0 - a]))
        if point is not None:
            # the point estimate reads a zero-error point as PER → 0, the replicates as "at most
            # about 1 / packets": when the lower bracket point has no errors the point sits at the
            # optimistic edge, and the interval is widened to say so rather than exclude it
            lo, hi = min(lo, point), max(hi, point)
        out["lo_db"], out["hi_db"] = lo, hi
    return out
