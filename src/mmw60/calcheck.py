"""Run wifitrx's calibration sequence on the upclocked zero-IF chain, step by step,
and say for each step whether it works at that clock (iron rule 4: calibrated
is something you ran, not something you wrote down).

The chains come from the shared ``Frontend60`` at ``fs_eff``; the sequence is
wifitrx's own (``cal/sequence._step_runners`` — the same runner table
``run_full_cal`` and ``run_cal_steps`` use, so every step runs with the
arguments the delivered sequence uses).  Each runner is wrapped so a step
that raises is recorded as *failed* with its exception instead of aborting
the table, and the metric that step's own ``spec`` names is read out.

The scoring waveform.  wifitrx's pilot tables exist for the standard
bandwidths (11ac 20–160 MHz, 11be 20–320 MHz); an effective bandwidth that
is one of them is scored on the standard's waveform at that bandwidth, as
before.  Beyond them (640 MHz, 2.56 GHz) the waveform is the **upclocked**
one: the base bandwidth's standard waveform with the subcarrier spacing × K
— the same tones and the same pilot tones, K times faster — which wifitrx
accepts since 96078aa as a tone plan that carries its own pilots
(``TonePlan.pilots``; wifi_trx_cal#4).  Until then those cells had no
scoring waveform and ``final_loopback_evm`` was skipped.
"""
from __future__ import annotations

import dataclasses
import traceback
from dataclasses import dataclass, field

import numpy as np

from . import spec
from .frontend import Frontend60
from .vendor.wifitrx.cal.deps import planned_steps
from .vendor.wifitrx.cal.sequence import PROFILES, _step_runners, loopback_snapshot, scoring_frame
from .vendor.wifitrx.chain.loopback import LoopbackPath, recommended_loopback_atten_db
from .vendor.wifitrx.units import power_dbm
from .vendor.wifitrx.waveform.ofdm import OFDMConfig
from .vendor.wifitrx.waveform.pilots import pilot_positions
from .vendor.wifitrx.waveform.tone_plan import contiguous

STANDARD_SCS = {312.5e3: (20e6, 40e6, 80e6, 160e6), 78.125e3: (20e6, 40e6, 80e6, 160e6, 320e6)}

#: why a step behaves as it does when the clock is K times faster — written
#: from the step implementations (absolute Hz / ns / sample constants) and
#: checked against the table the examples print
MECHANISM = {
    "tx_lpf_corner": "角频搜索相对 BW（recommended_lpf_corner_hz × BW），随 K 缩放；n = 2^14 样本的扫频分辨率随 fs 变粗",
    "rx_lpf_corner": "同上",
    "rx_dc_offset": "读 DC 箱，与 fs 无关；RX 自混频 DC 本身按 dBc 给定",
    "tx_lo_leak_envdet": "包络检波器 LPF 固定 60 MHz：K 大时带内信号功率落在检波带外，泄漏/信号比的读数失真",
    "tx_lo_leak_loopback": "RX LO 偏置 4.8 MHz，wifitrx 0.7.41 起放到本次捕获的 FFT 网格上（B42，wifi_trx_cal#6；之前在网格外，探测音的频谱泄漏进泄漏箱，2.56 GHz 停在 −40 dBc）；宽带列仍比 20 MHz 差约 9 dB，没有单独查",
    "rx_iip2": "双音固定 17 / 23 MHz（bw ≥ 80 MHz 不再按 BW 缩放）：K 大时音在带内极低频处，IM2 拍频 6 MHz 与 DC 环路重叠",
    "loopback_delay": "6 ns 回环延迟 = 6e-9 × fs 个样本；capture_aligned 的 max_lag = 32 样本，fs ≥ 5.3 GS/s 时越界",
    "tx_iq": "RX LO 偏置固定 5.1 MHz、校正 FIR 7.5·fs/BW 抽头（随 K 不变）；IQ 失配 ps 绝对值在宽带上相位误差 ∝ K，可校正范围由 FIR 频率分辨率决定",
    "group_delay": "容差固定 80 ps；ρ(f) 斜率估计的频率杠杆随 BW 增大，K 大时更准",
    "rx_iq": "同 tx_iq",
    "tx_power": "与 fs 无关",
    "dpd": "GMP ILA 在 fs_eff 上辨识；PA 无记忆时阶数/记忆深度冗余但收敛；观测通路 ADC ENOB 随 fs 下降是辨识噪声",
    "agc_sweep": "探针音 23 MHz 固定（bw ≥ 80 MHz）；AGC 门限按 320 MHz 调",
    "final_loopback_evm": "标准带宽（≤ 320 MHz）用该带宽的标准波形；更宽的用基准波形 × K（同样的音与导频，wifitrx 96078aa 起的 TonePlan.pilots）",
}


# wifitrx's readings of the last step: the composite loopback and the TX-only /
# RX-only views at the same operating point, each as a standard receiver reads it
FINAL_VIEWS = ("evm_modem_db", "tx_evm_modem_db", "rx_evm_modem_db", "rx_nf_db")


@dataclass
class StepRow:
    k: int
    bw_eff_hz: float
    fs_eff_hz: float
    step: str
    status: str                      # ok | degraded | failed | skipped
    metric: str = ""
    value: float | None = None
    passed: bool | None = None
    detail: str = ""
    mechanism: str = ""


@dataclass
class CalRun:
    k: int
    bw_eff_hz: float
    fs_eff_hz: float
    waveform: str
    rows: list = field(default_factory=list)
    evm_before_db: float | None = None
    evm_after_db: float | None = None
    final_views: dict = field(default_factory=dict)      # FINAL_VIEWS of the last step, when it ran
    n_symbols: int = 0                                    # capture length, OFDM symbols
    capture_samples: int = 0                              # the same in samples at fs_eff
    pout_dbm: float | None = None                         # PA output power at the final EVM check
    passes: int = 1                                       # runs of the sequence it took to land on the asked back-off
    dpd_tap_spacing: int | None = None                    # the DPD step's GMP tap spacing, as the step recorded it
    dpd_kept: int | None = None                           # the DPD step's kept pass (0 = nothing written)
    dpd_before_db: float | None = None                    # PA-output EVM before / after the DPD step (its own readings)
    dpd_after_db: float | None = None
    #: the burst the DPD step trained on, as the step recorded it (wifitrx 0.7.53: at least 6528
    #: Nyquist-rate samples, so it is longer than the capture when the capture is shorter than that;
    #: the other steps and both scorings keep ``n_symbols``).  None without the step.
    dpd_train_symbols: int | None = None
    dpd_train_peak_db: float | None = None                # that burst's peak over its rms
    #: the calibrated chains, the scoring waveform, the loopback and the drive the run ended with
    #: (``loopback_views``); None when the cell had no scoring waveform
    chains: tuple | None = field(default=None, repr=False, compare=False)

    @property
    def label(self) -> str:
        return f"K={self.k} {self.bw_eff_hz / 1e6:g}M"


def scoring_config(bw_eff_hz: float, oversampling: int = 2, n_symbols: int = 8,
                   seed: int = 0) -> tuple[OFDMConfig | None, str]:
    """A wifitrx OFDM config with a real pilot set at this bandwidth, if one
    exists.  ``seed`` is the data's random seed (wifitrx's default 0)."""
    for scs, bws in STANDARD_SCS.items():
        if any(abs(bw_eff_hz - b) < 1 for b in bws):
            cp = 1 / 4 if scs == 312.5e3 else 1 / 16
            return (OFDMConfig(bandwidth_hz=bw_eff_hz, subcarrier_spacing_hz=scs, cp_fraction=cp,
                               qam_order=64, n_symbols=n_symbols, oversampling=oversampling,
                               window_fraction=1 / 32 if scs == 78.125e3 else 1 / 16, seed=int(seed)),
                    f"{'11ac' if scs == 312.5e3 else '11be'} {bw_eff_hz / 1e6:g} MHz (standard pilots)")
    return None, "no standard pilot set at this bandwidth"


def upclocked_scoring_config(base_bw_hz: float, k: int, oversampling: int = 2, n_symbols: int = 8,
                             standard: str | None = None, seed: int = 0) -> tuple[OFDMConfig | None, str]:
    """The base bandwidth's standard scoring waveform with the clock × K: the
    same active tones and the same pilot tones at K times the subcarrier
    spacing.  ``standard`` picks the numerology where the base bandwidth has
    both (80 MHz: "11ac" 312.5 kHz or "11be" 78.125 kHz; default the first
    table that has it, as ``scoring_config``)."""
    scs_of = {"11ac": 312.5e3, "11be": 78.125e3}
    base = None
    for scs, bws in STANDARD_SCS.items():
        if standard is not None and scs != scs_of[standard]:
            continue
        if any(abs(base_bw_hz - b) < 1 for b in bws):
            cp = 1 / 4 if scs == 312.5e3 else 1 / 16
            base = OFDMConfig(bandwidth_hz=base_bw_hz, subcarrier_spacing_hz=scs, cp_fraction=cp, qam_order=64,
                              n_symbols=n_symbols, oversampling=oversampling,
                              window_fraction=1 / 32 if scs == 78.125e3 else 1 / 16, seed=int(seed))
            break
    if base is None:
        return None, "no standard pilot set at the base bandwidth"
    tones = base.active_tone_indices()
    plan = contiguous(base.n_active, pilots=tones[pilot_positions(base)])
    if not np.array_equal(plan.indices, tones):
        return None, "the base plan is not a contiguous block"
    cfg = dataclasses.replace(base, bandwidth_hz=base_bw_hz * k, subcarrier_spacing_hz=base.subcarrier_spacing_hz * k,
                              tone_plan=plan)
    name = "11ac" if base.subcarrier_spacing_hz == 312.5e3 else "11be"
    return cfg, (f"{name} {base_bw_hz / 1e6:g} MHz x{k} upclocked ({base.n_active} tones at "
                 f"{base.subcarrier_spacing_hz * k / 1e6:g} MHz, the base's {plan.pilots.size} pilots)")


def plain_config(bw_eff_hz: float, k: int, oversampling: int = 2, n_symbols: int = 8, seed: int = 0) -> OFDMConfig:
    """Plain OFDM (no pilots) at the upclocked numerology: what the tone / OFDM
    stimuli steps can run on when no scoring waveform exists."""
    return OFDMConfig(bandwidth_hz=bw_eff_hz, subcarrier_spacing_hz=312.5e3 * k, cp_fraction=1 / 4,
                      qam_order=64, n_symbols=n_symbols, oversampling=oversampling, window_fraction=1 / 16,
                      seed=int(seed))


def _metric(res) -> tuple[str, float | None]:
    if res.spec and res.spec.get("metric") in res.metrics_after:
        m = res.spec["metric"]
        return m, float(res.metrics_after[m])
    for k, v in res.metrics_after.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return k, float(v)
    return "", None


def _trim_drive(tx, x: np.ndarray, target_dbm: float, tol_db: float = 0.02) -> float:
    """Trim ``tx.params.vga_gain_db`` until the PA's average output for
    ``x`` is ``target_dbm`` (compression makes dPout / dPin < 1, so each
    step is a little more than the error); returns the achieved power."""
    for _ in range(16):
        err = target_dbm - power_dbm(tx(x))
        if abs(err) < tol_db:
            break
        tx.set_gain(vga_gain_db=tx.params.vga_gain_db + err * 1.2)   # dc_pre-safe (wifitrx B43)
    return float(power_dbm(tx(x)))


def run_cal_at(fe: Frontend60, k: int, base_bw_hz: float = 20e6, oversampling: int = 2,
               profile: str = "poweron", with_dpd: bool = True, seed: int = 0,
               log=None, standard: str | None = None, n_symbols: int | None = None,
               pa=None, dpd_tap_spacing: int = 1, obo_db: float | None = None,
               obo_tol_db: float = 0.1, drive_scale: float = 0.12, waveform_seed: int = 0) -> CalRun:
    """wifitrx's sequence on the front end's own chains at K.  ``pa`` swaps
    the transmit PA for another model in wifitrx's physical domain (the
    memory study: ``pamemory.memory_pa``); ``dpd_tap_spacing`` is the DPD
    step's GMP tap spacing in samples.

    ``obo_db`` puts the final EVM check at that output back-off from Psat
    instead of wherever wifitrx's default drive lands: the VGA is trimmed on
    the scoring waveform before the sequence, and because calibration (the
    predistorter above all) moves the output power, the sequence is run
    again on fresh chains with the trim corrected by what the final check
    read, until that reading is within ``obo_tol_db``.  ``CalRun.passes``
    counts the runs.  ``waveform_seed`` is the random data of the scoring
    waveform every capture uses (the DPD step trains on it)."""
    bw_eff = base_bw_hz * k
    fs_eff = bw_eff * oversampling
    path = LoopbackPath(atten_db=recommended_loopback_atten_db(bw_eff), delay_ns=6.0)
    trim_db, run = None, None
    for n_pass in range(1, 5):
        tx, rx = fe.build_chains(bw_eff, fs_eff)
        if pa is not None:
            tx.pa = pa
        if obo_db is not None:
            if trim_db is None:
                n_sym = int(spec.value("assumed.cal_capture_symbols")) if n_symbols is None else int(n_symbols)
                cfg, _ = scoring_config(bw_eff, oversampling, n_sym, seed=waveform_seed)
                if cfg is None:
                    cfg, _ = upclocked_scoring_config(base_bw_hz, k, oversampling, n_sym, standard=standard,
                                                      seed=waveform_seed)
                if cfg is None:
                    raise ValueError("obo_db needs a scoring waveform at this bandwidth")
                _trim_drive(tx, scoring_frame(cfg)[0].x * drive_scale, fe.psat_dbm - obo_db)
                trim_db = tx.params.vga_gain_db
            else:
                tx.set_gain(vga_gain_db=trim_db)
        run = run_cal_on(tx, rx, path, k, bw_eff, oversampling, profile, with_dpd, seed, log,
                         drive_scale=drive_scale, base_bw_hz=base_bw_hz, standard=standard, n_symbols=n_symbols,
                         dpd_tap_spacing=dpd_tap_spacing, waveform_seed=waveform_seed)
        run.passes = n_pass
        if obo_db is None or run.pout_dbm is None:
            break
        err = (fe.psat_dbm - obo_db) - run.pout_dbm
        if abs(err) <= obo_tol_db:
            break
        trim_db += err * 1.2
    return run


def run_cal_on(tx, rx, path: LoopbackPath, k: int, bw_eff: float, oversampling: int = 2,
               profile: str = "poweron", with_dpd: bool = True, seed: int = 0, log=None,
               drive_scale: float = 0.12, base_bw_hz: float | None = None,
               standard: str | None = None, n_symbols: int | None = None,
               dpd_tap_spacing: int = 1, waveform_seed: int = 0) -> CalRun:
    """The step table on chains built elsewhere (topology A: the chip's own
    chains, observed on its coupler or through the 60 GHz loopback).
    ``n_symbols`` is the length of every capture in OFDM symbols (default
    data/spec: assumed.cal_capture_symbols)."""
    fs_eff = bw_eff * oversampling
    n_sym = int(spec.value("assumed.cal_capture_symbols")) if n_symbols is None else int(n_symbols)
    cfg, waveform = scoring_config(bw_eff, oversampling, n_sym, seed=waveform_seed)
    if cfg is None and base_bw_hz is not None and k > 1:
        cfg, waveform = upclocked_scoring_config(base_bw_hz, k, oversampling, n_sym, standard=standard,
                                                 seed=waveform_seed)
    full = cfg is not None
    if cfg is None:
        cfg = plain_config(bw_eff, k, oversampling, n_sym, seed=waveform_seed)
    prof = PROFILES[profile]
    plan = planned_steps(prof, with_iip2=rx.params.im2.enabled, with_dpd=with_dpd)
    run = CalRun(k=k, bw_eff_hz=bw_eff, fs_eff_hz=fs_eff, waveform=waveform, n_symbols=n_sym,
                 capture_samples=n_sym * (cfg.fft_size + cfg.cp_len) * cfg.oversampling)
    ctx: dict = {"results": []}
    if full:
        try:
            snap = loopback_snapshot(tx, rx, path, cfg, drive_scale=drive_scale, seed=seed)
            ctx.update({"snap_before": snap, "evm_before": snap["evm_db"]})
            run.evm_before_db = float(snap["evm_db"])
        except Exception as e:      # noqa: BLE001
            run.rows.append(StepRow(k, bw_eff, fs_eff, "loopback_snapshot", "failed",
                                    detail=f"{type(e).__name__}: {e}"[:160]))
            full = False
    runners = _step_runners(tx, rx, cfg, path, prof, profile, with_dpd, None, drive_scale, seed, ctx,
                            dpd_tap_spacing=int(dpd_tap_spacing))
    for name in plan:
        if name == "final_loopback_evm" and not full:
            run.rows.append(StepRow(k, bw_eff, fs_eff, name, "skipped", detail=waveform,
                                    mechanism=MECHANISM.get(name, "")))
            continue
        try:
            res = runners[name]()
            ctx["results"].append(res)
            m, v = _metric(res)
            status = "ok" if res.passed in (True, None) else "degraded"
            if res.saturated:
                status = "degraded"
            run.rows.append(StepRow(k, bw_eff, fs_eff, name, status, m, v, res.passed,
                                    (res.notes or "")[:80], MECHANISM.get(name, "")))
            if name == "dpd":                     # what the step itself recorded, not what was asked for
                run.dpd_tap_spacing = int(res.estimated.get("tap_spacing", 1))
                run.dpd_kept = int(res.estimated.get("kept_iteration", 0))
                run.dpd_before_db = float(res.metrics_before.get("evm_db", np.nan))
                run.dpd_after_db = float(res.metrics_after.get("evm_db", np.nan))
                run.dpd_train_symbols = int(res.estimated["train_symbols"])
                run.dpd_train_peak_db = float(res.estimated["train_peak_db"])
            if name == "final_loopback_evm":
                run.evm_after_db = float(res.metrics_after.get("evm_db", np.nan))
                run.final_views = {key: float(res.metrics_after[key]) for key in FINAL_VIEWS
                                   if key in res.metrics_after}
                if "rx_input_dbm" in res.metrics_after:     # the PA output the final check ran at
                    run.pout_dbm = float(res.metrics_after["rx_input_dbm"]) + float(path.atten_db)
        except Exception:      # noqa: BLE001
            tb = traceback.format_exc().splitlines()[-1]
            run.rows.append(StepRow(k, bw_eff, fs_eff, name, "failed", detail=tb[:160],
                                    mechanism=MECHANISM.get(name, "")))
        if log:
            r = run.rows[-1]
            log(f"  K={k:<3} {name:<22} {r.status:<9} {r.metric} {'' if r.value is None else f'{r.value:.2f}'} {r.detail}")
    if full:
        run.chains = (tx, rx, cfg, path, drive_scale)
    return run


def ay_probe_config(n_symbols: int | None = None, seed: int = 0) -> tuple[OFDMConfig, str, dict]:
    """The scoring waveform wifitrx's sequence runs on for the ay chain
    (data/spec: assumed.ay_cal_probe): a standard waveform upclocked to a
    bandwidth that is the chain's rate over an integer."""
    from .ay import edmg
    p = spec.value("assumed.ay_cal_probe")
    n_sym = int(spec.value("assumed.cal_capture_symbols")) if n_symbols is None else int(n_symbols)
    cfg, name = upclocked_scoring_config(float(p["base_bandwidth_hz"]), int(p["k"]), int(p["oversampling"]), n_sym,
                                         standard=str(p["standard"]), seed=seed)
    fs = edmg.chain_rate()["fs_hz"]
    if cfg is None or abs(float(p["base_bandwidth_hz"]) * int(p["k"]) * int(p["oversampling"]) - fs) > 1.0:
        raise ValueError("assumed.ay_cal_probe does not land on the ay chain's sample rate")
    return cfg, name, p


def run_cal_ay(fe: Frontend60, cfg, with_dpd: bool = False, profile: str = "poweron", seed: int = 0,
               drive_scale: float = 0.12, log=None) -> CalRun:
    """wifitrx's sequence on the 802.11ay chain (iron rule 4): the shared front
    end's chains at the ay chain's bandwidth and rate (``sim.ay_link.AyPhy``),
    the PA trimmed on the probe to the preset back-off (Psat − OBO, the same
    average output the ay waveforms then run at), and the step table on the
    probe of ``ay_probe_config``.  The calibrated chains are ``run.chains``;
    ``LinkSim(cfg, frontend=fe, chains=run.chains[:2])`` runs an ay waveform
    on them.  No DPD by default: the be rows of the comparison table carry
    no predistorter either (C8 + C10)."""
    from .sim.ay_link import AyPhy
    phy = AyPhy(cfg)
    probe, _, p = ay_probe_config()
    tx, rx = fe.build_chains(phy.bandwidth_eff, phy.fs_eff)
    if fe.pa_enabled:
        _trim_drive(tx, scoring_frame(probe)[0].x * drive_scale, fe.target_pout_dbm())
    path = LoopbackPath(atten_db=recommended_loopback_atten_db(phy.bandwidth_eff), delay_ns=6.0)
    return run_cal_on(tx, rx, path, int(p["k"]), float(p["base_bandwidth_hz"]) * int(p["k"]), int(p["oversampling"]),
                      profile, with_dpd, seed, log, drive_scale=drive_scale,
                      base_bw_hz=float(p["base_bandwidth_hz"]), standard=str(p["standard"]))


def loopback_views(run: CalRun, seed: int = 0) -> dict | None:
    """The final check's loopback read three ways (ROADMAP C7), on the chains
    the run ended with:

    - ``isolation_db``: wifitrx's isolation view as it computes it (since
      0.7.45 the per-tone LS equaliser first, then each symbol's common
      phase against the reference; B46);
    - ``isolation_cpe_first_db``: the order wifitrx used until 0.7.44 (the
      common phase over all tones on the raw symbols, **then** the
      equaliser), the same EVM definition otherwise;
    - ``modem_db``: wifitrx's modem view (LTF channel estimate, pilot CPE).

    ``phase_ramp_rad`` is the linear part of the loopback's channel phase
    across the band (a residual delay of the capture alignment; none since
    wifitrx 0.7.46, whose delay search follows the loopback delay,
    wifi_trx_cal#7) and ``cpe_coherence`` = |mean over tones of
    e^{j phase}|: the CPE-first estimate weights every tone by its |X|^2,
    so with the phase wound round the band (coherence near 0) the 64-QAM
    data's random amplitudes pull its angle off by many degrees per
    symbol."""
    if run.chains is None:
        return None
    from .vendor.wifitrx.cal.sequence import agc_for_loopback, capture_aligned, score_views
    from .vendor.wifitrx.metrics import evm
    from .vendor.wifitrx.metrics.cpe import correct_cpe
    from .vendor.wifitrx.waveform.ofdm import demodulate_ofdm
    tx, rx, cfg, path, drive = run.chains
    frame, cols, pilots = scoring_frame(cfg)
    x = frame.x * drive
    agc_for_loopback(tx, rx, path, x)
    cap = capture_aligned(tx, rx, path, x, seed=seed)
    y = cap / (np.vdot(x, cap) / np.vdot(x, x)) / drive
    v = score_views(y, frame, cols, pilots, cfg.n_symbols)
    n = cfg.n_symbols
    syms = demodulate_ofdm(y[frame.preamble_len:], frame.data)[:n]
    ref = frame.data.tx_symbols[:n]
    data = np.ones(cfg.n_active, dtype=bool)
    data[cols] = False
    h = np.sum(np.conj(ref) * syms, axis=0) / np.sum(np.abs(ref) ** 2, axis=0)
    cpe_first = evm(correct_cpe(syms, ref)[:, data], ref[:, data], equalize="per_tone").db
    ph = np.unwrap(np.angle(h))
    idx = np.arange(ph.size)
    ramp = np.polyval(np.polyfit(idx, ph, 1), idx)
    return {"isolation_db": float(v["evm_db"]), "modem_db": float(v["evm_modem_db"]),
            "isolation_cpe_first_db": float(cpe_first),
            "phase_ramp_rad": float(np.ptp(ramp)), "cpe_coherence": float(np.abs(np.mean(np.exp(1j * ph))))}


#: the columns of example 03's main table, (K, base bandwidth): the 11ac 20 MHz base up to 640 MHz
#: and the 11be 80 MHz base at 2.56 GHz.  The comparison table's calibrated column reads the IRR
#: these runs measure (``irr_after_cal``; accepted as ``derived.irr_after_cal_measured_db``)
DEFAULT_PLAN = ((1, 20e6), (4, 20e6), (8, 20e6), (16, 20e6), (32, 20e6), (32, 80e6))
QUICK_PLAN = ((1, 20e6), (8, 20e6))


def irr_after_cal(runs: list[CalRun]) -> dict[float, float]:
    """The calibrated image rejection per side each run measured, by its
    effective bandwidth in Hz: the smaller ``irr_min_db`` of the ``tx_iq``
    and ``rx_iq`` steps (how ``derived.irr_after_cal_measured_db`` is read
    off example 03).  Runs where neither step produced a value are left out."""
    out = {}
    for run in runs:
        v = [r.value for r in run.rows if r.step in ("tx_iq", "rx_iq") and r.metric == "irr_min_db" and r.value is not None]
        if v:
            out[float(run.bw_eff_hz)] = float(min(v))
    return out


def compare_runs(runs: list[CalRun], degrade_db: float = 3.0) -> list[dict]:
    """Per step, the metric of each run (keyed by its label: K and effective
    bandwidth) next to the first run's reading; a passed step whose dB metric
    is worse than the reference by more than ``degrade_db`` is marked degraded.

    That makes two verdicts per cell, and they are kept apart: ``by_k`` has
    this summary's status (wifitrx's, or *degraded* by the rule above — this
    library's rule), ``wifitrx_by_k`` the status wifitrx's own step gave."""
    ref = {r.step: r for r in runs[0].rows} if runs else {}
    out = []
    steps = [r.step for r in runs[0].rows] if runs else []
    for step in steps:
        row = {"step": step, "mechanism": MECHANISM.get(step, ""), "by_k": {}, "wifitrx_by_k": {}}
        for run in runs:
            r = next((x for x in run.rows if x.step == step), None)
            if r is None:
                continue
            status = r.status
            if (status == "ok" and ref.get(step) and r.value is not None and ref[step].value is not None
                    and r.metric and ("db" in r.metric.lower())):
                sense = -1 if any(t in r.metric for t in ("irr", "snr", "rejection")) else 1
                if sense * (r.value - ref[step].value) > degrade_db:
                    status = "degraded"
            row["by_k"][run.label] = (status, r.metric, r.value, r.detail)
            row["wifitrx_by_k"][run.label] = r.status
        out.append(row)
    return out
