# Vendored from wifi_trx_cal@fc4cefb8243a242a69442c4f8677827eddec7391: src/wifitrx/cal/residuals.py
# Adapted-copy policy: see src/mmw60/vendor/__init__.py
"""What each delivered residual means, shipped inside the cal-state file.

``irr_min_db: 55.7`` is useless on its own: is larger better, over what
bandwidth is it the worst case, and — the question that actually decides
whether the recipient's link simulation is right — *how is it injected*?
An image-rejection figure applied as a gain imbalance produces a
different constellation than the same dB applied as a quadrature error.
The answer has to travel in the JSON, because the consumer has a file
and a link simulator, not this repository.

Every entry carries:

* ``unit`` / ``meaning`` / ``better`` — what the number is;
* ``apply`` — the formula-level recipe a link simulation uses to consume
  it.  This text is the contract the replay harness
  (:mod:`wifitrx.handoff.replay`) executes literally;
* ``role`` — the machine-readable consumption class, which is what lets
  a replay account for **every** key instead of silently skipping the
  awkward ones:

  - ``impairment``: injectable into a waveform per ``apply``;
  - ``figure``: an accuracy/verification figure about the calibration
    itself — real information, but injecting it would double-count
    something already inside another number;
  - ``condition``: a measured property of the setup (e.g. the loopback
    delay) — not an impairment of the part;
  - ``total``: a measured whole.  Never injected: a total re-applied as
    a term would make any closure check circular by construction.

* ``plane`` — which measurement plane the figure lives on: ``tx`` (PA
  output), ``rx`` (through the receiver), ``loopback`` (the composite
  path).  The replay filters on it, so transmit keys stay out of the
  receive closure and vice versa — v0.4.0 applied the receive image to
  a PA-output target for want of exactly this field.
* ``temp_class`` (impairment entries, schema 1.2) — ``continuous`` for a
  residual left by a continuously re-estimated correction (``dc_pre``,
  ``w2``, ``gain_code_db``): it drifts smoothly when frozen and
  re-estimates to a floor; ``quantized`` for one left by a trim code:
  after a recalibration it is a remainder against the code pitch, a
  sawtooth, never a slope.  ``lsb`` names the pitch for the quantized
  ones.  The optional ``residuals.temperature`` block (built by
  ``link.temp_residual_study.temperature_block``, attached by
  ``attach_temperature``) carries the per-key rule — sampled points,
  the interpolation, the post-recalibration bound — which
  :mod:`wifitrx.temprule` evaluates.

**The spec is the lift list.**  ``extract_residuals`` ships exactly the
keys named here; everything else stays inside its step summary.  The
guard against this table drifting from what the sequence measures is a
test (``tests/test_residual_replay.py``), not a runtime warning on every
file.

``DUPLICATES`` declares pairs that describe one physical quantity
measured two ways, as data rather than prose, so a consumer (and the
replay) can apply at most one *and name the one it dropped*.

``CONTAINED_IN`` declares, the same way, a key whose effect is already
inside another key's reading.  That is not duplication -- the two are
different quantities and both stay in the table -- but summing them
counts the inner one twice.
"""
from __future__ import annotations

from typing import Any

from ..waveform.preamble import DEFAULT_CE_SMOOTH_TONES

#: Pairs (a, b) that are two observations of the same physical quantity;
#: apply at most one — ``b`` is the one to keep (finer instrument).
DUPLICATES: tuple[tuple[str, str], ...] = (
    ("tx_lo_leak_envdet.lo_leak_dbc", "tx_lo_leak_loopback.lo_leak_dbc"),
)

#: Pairs (inner, outer): ``outer`` was read on the whole calibrated
#: chain, downstream of the mechanism ``inner`` describes and in a view
#: that does not remove it, so ``inner``'s effect is already part of
#: ``outer``'s number.  A consumer building a sum applies ``outer`` and
#: not ``inner`` when a file ships both; ``inner`` on its own (no DPD
#: step) is applied as its recipe says.
#:
#: ``dpd.evm_db`` is the PA-output EVM of the calibrated transmitter
#: after per-tone equalisation and common-phase removal.  Neither takes
#: out the residual IQ image, which lands on the mirror tones as an
#: uncorrelated error: bypassing the imbalance and its pre-correction
#: together moves the figure by 0.07-0.11 dB (five parts, 40 MHz), while
#: injecting ``tx_iq.irr_min_db`` on top -- the worst tone, applied flat
#: -- adds 0.21-0.57 dB, and 0.69 dB at the 50 dB recalibration bound
#: (B56).  The LO leak (the DC bin, not scored) and the filter corner
#: (a linear response the per-tone equaliser removes) are *not* inside
#: an EVM figure in that view and are not listed.
CONTAINED_IN: tuple[tuple[str, str], ...] = (
    ("tx_iq.irr_min_db", "dpd.evm_db"),
)

RESIDUAL_SPEC: dict[str, dict[str, str]] = {
    "tx_lpf_corner.fc_hz": {
        "plane": "tx",
        "unit": "Hz",
        "meaning": "TX baseband corner as tuned (target 1.3 x BW/2, the "
                   "DPD bandwidth)",
        "better": "n/a — a design target, not a defect",
        "role": "impairment",
        "temp_class": "quantized",
        "lsb": "one RC tuning code: fc x rc_step / (1 + rc_step (code - "
               "mid)), 2 % of the corner at mid-code and 2.2-2.4 % at the "
               "codes this part lands on; a recalibration leaves at most "
               "half of it",
        "apply": "5th-order Butterworth magnitude response at this corner "
                 "on the transmit side. A per-tone-equalized receiver "
                 "removes it entirely; carry it only for unequalized "
                 "consumers or absolute-power work.",
    },
    "tx_lpf_corner.fc_err_pct": {
        "plane": "tx",
        "unit": "%",
        "meaning": "corner tuning error relative to its target",
        "better": "smaller magnitude",
        "role": "figure",
        "apply": "do not inject — the achieved corner fc_hz already "
                 "contains this error.",
    },
    "rx_lpf_corner.fc_hz": {
        "plane": "rx",
        "unit": "Hz",
        "meaning": "RX channel-select corner as tuned (target 1.12 x BW/2)",
        "better": "n/a — a design target, not a defect",
        "role": "impairment",
        "temp_class": "quantized",
        "lsb": "one RC tuning code, as for the TX corner",
        "apply": "5th-order Butterworth magnitude response at this corner "
                 "on the receive side, before the equalizer. Same "
                 "per-tone-EQ caveat as the TX corner.",
    },
    "rx_lpf_corner.fc_err_pct": {
        "plane": "rx",
        "unit": "%",
        "meaning": "corner tuning error relative to its target",
        "better": "smaller magnitude",
        "role": "figure",
        "apply": "do not inject — fc_hz already contains it.",
    },
    "rx_dc_offset.worst_dc_dbfs": {
        "plane": "rx",
        "unit": "dBFS",
        "meaning": "residual DC at the ADC input after analog coarse + "
                   "digital fine correction, worst across the 8 AGC states",
        "better": "more negative",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "add a complex constant at (worst_dc_dbfs + "
                 "adc_backoff_db) dB relative to signal power — the "
                 "conversion from full-scale-relative to signal-relative "
                 "needs the conditions block's adc_backoff_db. The "
                 "constant lands on subcarrier zero, which 802.11be "
                 "leaves unmodulated, so data-tone EVM is structurally "
                 "almost blind to it; it prices receiver dynamic range, "
                 "not constellation error.",
    },
    "rx_dc_offset.worst_dc_dbfs_after_analog": {
        "plane": "rx",
        "unit": "dBFS",
        "meaning": "residual DC after the analog coarse stage alone, "
                   "worst state — the headroom the digital fine stage "
                   "works inside",
        "better": "more negative",
        "role": "figure",
        "apply": "do not inject — superseded by worst_dc_dbfs, which is "
                 "the shipped end state.",
    },
    "tx_lo_leak_envdet.lo_leak_dbc": {
        "plane": "tx",
        "unit": "dBc",
        "meaning": "TX carrier leakage at the PA output relative to "
                   "signal power, measured by the envelope detector",
        "better": "more negative",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "add the complex constant c with |c|^2 = 10^(dBc/10) x "
                 "signal power, before the channel. Same DC-bin caveat "
                 "as the RX DC: near-zero for 11be data-tone EVM, real "
                 "for the spectral mask. Duplicate of the loopback "
                 "measurement — apply at most one of the pair.",
    },
    "tx_lo_leak_loopback.lo_leak_dbc": {
        "plane": "tx",
        "unit": "dBc",
        "meaning": "TX carrier leakage at the PA output relative to "
                   "signal power, measured through the loopback receiver "
                   "(the finer of the two instruments)",
        "better": "more negative",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "same recipe as the envelope-detector entry; this is "
                 "the one to keep when applying.",
    },
    "rx_iip2.iip2_dbm": {
        "plane": "rx",
        "unit": "dBm",
        "meaning": "receive IIP2 after trim (mixer even-order null)",
        "better": "larger",
        "role": "impairment",
        "temp_class": "quantized",
        "lsb": "one IM2 trim code; the IIP2 surface is a parabola in the "
               "code, flat within 0.5 dB at the null, and the model gives "
               "it no temperature path",
        "apply": "matters only with a blocker present: the IM2 pseudo-"
                 "baseband product sits at P_IM2 = 2 x P_blocker - IIP2 "
                 "(all dBm at the same reference plane). Without a "
                 "blocker there is nothing to inject — a clean-channel "
                 "EVM replay must list this key as not consumed, with "
                 "this reason.",
    },
    "loopback_delay.delay_ns": {
        "plane": "loopback",
        "unit": "ns",
        "meaning": "measured loopback path delay, used to align "
                   "calibration captures",
        "better": "n/a — a property of the test path, not of the part",
        "role": "condition",
        "apply": "do not inject — instrument alignment, already "
                 "compensated inside every measurement in this file.",
    },
    "tx_iq.irr_min_db": {
        "plane": "tx",
        "unit": "dB",
        "meaning": "TX image rejection after the frequency-dependent "
                   "correction, worst tone across the occupied band",
        "better": "larger",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "inject the widely-linear response y = u + g*conj(u) "
                 "with |g| = 10^(-irr_min_db/20), before the channel. "
                 "The residual is frequency dependent and this is its "
                 "worst point, so a flat figure is conservative. When the "
                 "file also ships dpd.evm_db, that figure was read at the "
                 "PA output and already holds this image (see "
                 "residuals.contained): apply dpd.evm_db and not this, or "
                 "the image is counted twice.",
    },
    "rx_iq.irr_min_db": {
        "plane": "rx",
        "unit": "dB",
        "meaning": "RX image rejection after the frequency-dependent "
                   "correction, worst tone, at the calibrated AGC state",
        "better": "larger",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "same widely-linear form as the TX entry, applied after "
                 "the channel rather than before it.",
    },
    "group_delay.estimated_ps": {
        "plane": "tx",
        "unit": "ps",
        "meaning": "the I/Q rail group-delay mismatch the estimator "
                   "measured and the wideband w2 FIR absorbed",
        "better": "n/a — an estimate of the part, not a defect left in",
        "role": "figure",
        "apply": "do not inject — the w2 correction already absorbs "
                 "this; what it missed is error_ps, the entry below.",
    },
    "group_delay.error_ps": {
        "plane": "tx",
        "unit": "ps",
        "meaning": "the dedicated group-delay estimator's band-fitted rail "
                   "delay minus the part's static gd_mismatch parameter. "
                   "Not a residual in the signal path: the wideband w2 FIR "
                   "absorbs the mismatch itself (rail skew measured after "
                   "w2: 0.2-3 ps at 80 / 160 MHz and 13-14 ps at 40 MHz, "
                   "where this number read 18-65 ps), and the number also "
                   "carries the rail ripple's in-band delay, which the "
                   "static parameter does not",
        "better": "smaller magnitude",
        "role": "figure",
        "apply": "do not inject — the w2 correction already absorbs the "
                 "mismatch; this verifies the estimator that drives the "
                 "optional fractional-delay trim. Until 0.7.42 it was "
                 "injected as an I-rail delay and over-explained the TX "
                 "view by up to 3.9 dB (B38).",
    },
    "dpd.evm_db": {
        "plane": "tx",
        "unit": "dB",
        "meaning": "PA-output EVM after predistortion at the calibration "
                   "drive level — the in-band distortion the amplifier "
                   "still does, plus the transmit floor and the residual "
                   "IQ image — in the closure "
                   "target's isolation view (per-tone EQ + genie CPE, "
                   "since 0.7.42; before, the TX LO phase noise's common "
                   "phase stayed in it, B38). This is the dominant in-band "
                   "term; a residual list without it reads 10+ dB "
                   "optimistic",
        "better": "more negative",
        "role": "impairment",
        "temp_class": "continuous",
        "tracking": "with the RLS DPD tracking loop enabled the "
                    "coefficients follow the PA at runtime, so the "
                    "temperature rule a file carries for this key is the "
                    "tracking loop's (class 'tracked', conditions."
                    "with_dpd_tracking true), not the frozen one-shot "
                    "coefficients' drift; the two differ in both "
                    "directions and a file carries exactly one of them",
        "apply": "add a complex Gaussian error at this level relative to "
                 "signal power, on the occupied tones (the number is a "
                 "per-tone-equalized in-band measurement: an error white "
                 "over the whole FFT grid must carry fft_size / n_active "
                 "times this in total, or it reads back low by that "
                 "ratio -- 0.90 dB on 52 of 64 tones). Valid at the "
                 "calibration drive and for waveforms inside the "
                 "predistorter's trained envelope; "
                 "predistortion interacts with drive level, so re-derive "
                 "before using it far from that operating point.",
    },
    "dpd.aclr_worst_dbc": {
        "plane": "tx",
        "unit": "dBc",
        "meaning": "worst adjacent-channel leakage ratio after DPD",
        "better": "more negative",
        "role": "figure",
        "apply": "a spectral figure — consumed by coexistence budgets, "
                 "not by an in-band EVM replay.",
    },
    "agc_sweep.worst_landing_err_db": {
        "plane": "rx",
        "unit": "dB",
        "meaning": "worst ADC landing-level error across the AGC ladder "
                   "sweep",
        "better": "smaller magnitude",
        "role": "figure",
        "apply": "do not inject — verification of the servo; its effect "
                 "is already inside every receive-side figure.",
    },
    "agc_sweep.min_snr_db_above_-50dBm": {
        "plane": "rx",
        "unit": "dB",
        "meaning": "minimum post-chain SNR over inputs above -50 dBm "
                   "during the AGC verification sweep",
        "better": "larger",
        "role": "figure",
        "apply": "do not inject — a verification aggregate over the "
                 "sweep, not a single operating point.",
    },
    "final_loopback_evm.evm_db": {
        "plane": "loopback",
        "unit": "dB",
        "meaning": "composite TX+RX loopback EVM, shared LO (phase noise "
                   "cancels in this view)",
        "better": "more negative",
        "role": "total",
        "apply": "never inject a total: re-applying it as a term makes "
                 "any closure check pass by construction.",
    },
    "final_loopback_evm.tx_evm_db": {
        "plane": "tx",
        "unit": "dB",
        "meaning": "PA-output EVM at the 802.11be TX measurement point "
                   "(per-tone EQ + CPE removal) — the closure target the "
                   "replay compares against",
        "better": "more negative",
        "role": "total",
        "apply": "never inject — this is the measured whole the "
                 "impairment entries are supposed to explain.",
    },
    "final_loopback_evm.rx_evm_db": {
        "plane": "rx",
        "unit": "dB",
        "meaning": "ideal waveform through the impaired RX at the "
                   "loopback's coupled level, independent LO (phase "
                   "noise counts in full)",
        "better": "more negative",
        "role": "total",
        "apply": "never inject — measured whole of the receive view.",
    },
    "final_loopback_evm.evm_modem_db": {
        "plane": "loopback",
        "unit": "dB",
        "meaning": "the loopback view read the way a standard receiver "
                   "reads it: LTF CFO acquisition, LTF channel estimate "
                   "smoothed over conditions.ce_smooth_tones tones and "
                   "frozen for the packet, N_p-pilot CPE, data tones "
                   "scored — evm_db plus the receiver's own estimation "
                   "losses",
        "better": "more negative",
        "role": "total",
        "apply": "never inject a total.",
    },
    "final_loopback_evm.tx_evm_modem_db": {
        "plane": "tx",
        "unit": "dB",
        "meaning": "PA-output EVM in the modem form (LTF acquisition + "
                   "smoothed LTF channel estimate + pilot CPE) — the "
                   "figure the MCS13 -38 dB spec verdict is taken on, "
                   "since 0.7.18; tx_evm_db is the same capture in the "
                   "isolation view and stays the replay's closure target "
                   "because a receiver's estimation loss is not a "
                   "residual of the chain",
        "better": "more negative",
        "role": "total",
        "apply": "never inject — a total; the difference to tx_evm_db "
                 "is the receiver's estimator terms, 10 log(1 + rho/2) + "
                 "10 log(1 + 1/(2 N_p)) plus whatever the LTF estimate "
                 "freezes of the residual image and distortion.",
    },
    "final_loopback_evm.rx_evm_modem_db": {
        "plane": "rx",
        "unit": "dB",
        "meaning": "rx_evm_db in the modem form (same receiver chain as "
                   "tx_evm_modem_db), independent LO",
        "better": "more negative",
        "role": "total",
        "apply": "never inject — measured whole of the receive view in "
                 "the receiver's own reading.",
    },
    "final_loopback_evm.rx_input_dbm": {
        "plane": "rx",
        "unit": "dBm",
        "meaning": "the RF input level rx_evm_db (and the two figures "
                   "below) were measured at — the level the loopback "
                   "path actually delivers",
        "better": "n/a — an operating point, not a defect",
        "role": "condition",
        "apply": "not injected itself; the noise recipe below converts "
                 "through it. Receive figures far from this level need "
                 "a re-measurement, not a scaling.",
    },
    "final_loopback_evm.rx_gain_state": {
        "plane": "rx",
        "unit": "index",
        "meaning": "the AGC gain state that level lands on — the "
                   "receive figures are properties of this state, not "
                   "of the die",
        "better": "n/a",
        "role": "condition",
        "apply": "not injected; it names which state the NF and phase "
                 "figures describe.",
    },
    "final_loopback_evm.rx_nf_db": {
        "plane": "rx",
        "unit": "dB",
        "meaning": "effective noise figure at that state, measured "
                   "idle-channel through the whole chain (LNA to "
                   "digital out) — absorbs thermal, quantization and "
                   "correction residue, which is why it is the number "
                   "to replay rather than the ladder's Friis entry",
        "better": "smaller",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "add complex AWGN at SNR = rx_input_dbm - (-174 + "
                 "rx_nf_db + 10log10(BW)) dB relative to signal power.",
    },
    "final_loopback_evm.rx_im3_dbc": {
        "plane": "rx",
        "unit": "dBc",
        "meaning": "two-tone third-order product at that state and "
                   "total level, per tone, worst of 2f1-f2 / 2f2-f1 — "
                   "the receive view's in-band distortion, the term "
                   "whose absence the replay closure exposed",
        "better": "more negative",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "apply the memoryless cubic y + c*y*|y|^2 with "
                 "c = 2 * 10^(rx_im3_dbc/20) on the unit-power "
                 "COMPLEX-ENVELOPE waveform — that constant makes two "
                 "equal tones at the same total power reproduce the "
                 "measured ratio, and the OFDM statistics do the rest. "
                 "State your simulator's convention: a real-passband "
                 "cubic uses the classic 3/4 IM3 factor (c = 8/3 * "
                 "10^(dBc/20)) instead, and mixing the two overstates "
                 "the term by 2.5 dB. Apply oversampled and band-limit "
                 "after (out-of-band products alias in at 1x). Valid "
                 "near rx_input_dbm; distortion scales 2 dB per dB of "
                 "drive, so far from that level re-measure.",
    },
    "final_loopback_evm.rx_phase_err_dbc": {
        "plane": "rx",
        "unit": "dBc",
        "meaning": "integrated post-tracking phase error at that state "
                   "and level: what the angle costs after per-symbol "
                   "common-phase and frequency tracking. Not pure LO "
                   "phase noise — whatever the delivered state puts in "
                   "the angle (residual per-state IQ, spurs) is "
                   "included, deliberately",
        "better": "more negative",
        "role": "impairment",
        "temp_class": "continuous",
        "apply": "multiply by exp(j*phi), phi zero-mean Gaussian with "
                 "variance 10^(dBc/10). The spectral shape is not "
                 "shipped; a consumer needing the profile takes it "
                 "from circuit data, not from this figure.",
    },
}


def run_conditions(cfg, tx=None, rx=None, *, with_dpd: bool | None = None,
                   profile: str | None = None,
                   ce_smooth_tones: int | None = None,
                   with_dpd_tracking: bool | None = None) -> dict:
    """The measurement context a consumer needs, from the run's objects.

    One implementation shared by every writer, because the failure mode
    of per-caller dicts is a file that records the recipe it did not
    use.  The waveform fields are what lets a recipient *regenerate the
    stimulus* — without them the captures and residuals in the file
    cannot be checked from outside; ``adc_backoff_db`` is the constant
    the DC recipes convert through; the filter orders are what the
    corner recipes mean by "Butterworth at this corner".
    """
    cond = {
        "bandwidth_hz": float(cfg.bandwidth_hz),
        "qam_order": int(cfg.qam_order),
        "n_symbols": int(cfg.n_symbols),
        "subcarrier_spacing_hz": float(cfg.subcarrier_spacing_hz),
        # the rest of the stimulus recipe: before schema 1.3 the replay
        # rebuilt a different waveform whenever these were not the
        # defaults (the 11ac/n option's CP was rebuilt at 8 samples
        # instead of 32), because they were never written down
        "cp_fraction": float(cfg.cp_fraction),
        "window_fraction": float(cfg.window_fraction),
        "pilot_set": str(getattr(cfg, "pilot_set", "standard")),
        "waveform_seed": cfg.seed,
        "oversampling": int(cfg.oversampling),
        # the loopback shares one LO between TX and RX, so the composite
        # evm_db is blind to phase noise; the rx_evm_db view is not
        "shared_lo_loopback": True,
        # the modem-form EVM views (*_evm_modem_db) smooth the LTF
        # channel estimate over this many adjacent tones; the isolation
        # views (*_evm_db) do not use a channel estimate at all
        "ce_smooth_tones": int(DEFAULT_CE_SMOOTH_TONES if ce_smooth_tones is None
                               else ce_smooth_tones),
    }
    from ..waveform.tone_plan import to_record
    # null = the default contiguous block, "standard" = the numerology's
    # real plan, otherwise the index runs and the plan's own pilots —
    # each enough to rebuild the plan exactly
    cond["tone_plan"] = to_record(getattr(cfg, "tone_plan", None))
    if tx is not None:
        cond["tx_lpf_order"] = int(tx.params.lpf.order)
        cond["tx_lpf_family"] = str(tx.params.lpf.family)
    if rx is not None:
        cond["rx_lpf_order"] = int(rx.params.lpf.order)
        cond["rx_lpf_family"] = str(rx.params.lpf.family)
        cond["adc_backoff_db"] = float(rx.params.adc_backoff_db)
        # the explicit baseband stage changes every receive figure, so a
        # file measured with it on must say so — and with which numbers
        if rx.params.baseband.enabled:
            cond["bb_noise_v_sqrthz"] = float(
                rx.params.baseband.noise_v_sqrthz)
            cond["bb_out_swing_vpp"] = float(
                rx.params.baseband.out_swing_vpp)
    if with_dpd is not None:
        cond["with_dpd"] = bool(with_dpd)
    if with_dpd_tracking is not None:
        # which of the two DPD temperature rules the file carries (see
        # RESIDUAL_SPEC["dpd.evm_db"]["tracking"]); the writer refuses a
        # temperature block that disagrees
        cond["with_dpd_tracking"] = bool(with_dpd_tracking)
    if profile is not None:
        cond["profile"] = str(profile)
    return cond


def extract_residuals(results: list[dict]) -> dict[str, Any]:
    """The flat residual surface of a run: exactly the specced keys.

    Returns ``{"values", "specification", "duplicates", "contained"}``
    ready for embedding.  ``specification`` carries only entries for
    keys that are actually present, so a file never describes numbers it
    does not ship; ``duplicates`` and ``contained`` carry only pairs
    shipped in full.
    """
    values: dict[str, Any] = {}
    for r in results:
        step = r.get("name") if isinstance(r, dict) else r.name
        after = (r.get("metrics_after") if isinstance(r, dict)
                 else r.metrics_after) or {}
        for metric, value in after.items():
            key = f"{step}.{metric}"
            if key in RESIDUAL_SPEC:
                values[key] = value
    return {
        "values": values,
        "specification": {k: RESIDUAL_SPEC[k] for k in values},
        "duplicates": [list(pair) for pair in DUPLICATES
                       if all(k in values for k in pair)],
        "contained": [list(pair) for pair in CONTAINED_IN
                      if all(k in values for k in pair)],
    }


#: the record fields a temperature entry must carry per key, so a file
#: never ships a rule a consumer cannot evaluate
_TEMP_KEY_FIELDS = ("class", "interp", "points")


def attach_temperature(residuals: dict, temperature: dict) -> dict:
    """``residuals`` with the schema-1.2 ``temperature`` block attached,
    after checking it against the surface it describes: every ruled key
    is a shipped ``role="impairment"`` key, every rule carries its
    class, interpolation and points, and the class agrees with the
    specification's ``temp_class``.  A rule for a total or a figure, or
    for a key the file does not ship, is refused here rather than
    discovered by the replay.
    """
    from ..temprule import INTERP_KINDS
    values = residuals.get("values") or {}
    spec = residuals.get("specification") or {}
    keys = temperature.get("keys") or {}
    for key, rec in keys.items():
        if key not in values:
            raise ValueError(f"temperature rule for {key!r}, which the file "
                             "does not ship")
        entry = spec.get(key) or RESIDUAL_SPEC.get(key) or {}
        if entry.get("role") != "impairment":
            raise ValueError(f"temperature rule for {key!r} "
                             f"(role={entry.get('role')!r}): rules attach "
                             "to impairment keys only")
        for f in _TEMP_KEY_FIELDS:
            if f not in rec:
                raise ValueError(f"temperature rule for {key!r} lacks {f!r}")
        tracked = bool(temperature.get("dpd_tracking"))
        if rec["class"] == "tracked":
            if not entry.get("tracking"):
                raise ValueError(f"{key!r}: class 'tracked' on a key no "
                                 "tracking loop follows")
            if not tracked:
                raise ValueError(f"{key!r}: class 'tracked' in a block "
                                 "whose dpd_tracking is false")
        elif rec["class"] != entry.get("temp_class"):
            raise ValueError(f"{key!r}: rule class {rec['class']!r} != "
                             f"specification temp_class "
                             f"{entry.get('temp_class')!r}")
        elif tracked and entry.get("tracking"):
            raise ValueError(f"{key!r}: the block says DPD tracking was on, "
                             "so this key's rule must be the tracked one")
        if rec["interp"] not in INTERP_KINDS:
            raise ValueError(f"{key!r}: unknown interp {rec['interp']!r}")
    for need in ("calibrated_at_c", "targets"):
        if need not in temperature:
            raise ValueError(f"temperature block lacks {need!r}")
    out = dict(residuals)
    out["temperature"] = temperature
    return out
