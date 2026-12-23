# Vendored from wifi_trx_cal@fc4cefb8243a242a69442c4f8677827eddec7391: src/wifitrx/handoff/inspector.py
# Adapted-copy policy: see src/mmw60/vendor/__init__.py
"""Standalone cal-state inspector: stdlib-only, checks against embedded spec.

This file deliberately imports NOTHING from wifitrx or third-party
packages (enforced by tests/test_inspector.py): the consumer of a
cal-state JSON is a comm engineer who does not have this library, so the
inspector must be copyable next to the JSON and runnable with bare
Python:  ``python inspector.py cal_state.json``.

Every check runs against the ``spec`` embedded in each result — the spec
in force when the part was calibrated — never against this library's
current tables: checking a six-month-old file against today's table
reports library drift, not file error.

Findings are derived from the data, not hard-coded per step: any result
carrying a spec is re-checked, any step recording ``passed: false`` or a
railed trim is reported, whatever its name.
"""
from __future__ import annotations

import json
import sys

FORMAT = "wifitrx-cal-state-v1"
#: mirrors wifitrx.cal.base.SCHEMA_VERSION (stdlib-only file: no import)
SCHEMA_VERSION = "1.5"

# severity ordering for the exit code: any "error" -> exit 1
SEVERITIES = ("error", "warning", "info")


def _worst(value, sense: str):
    """Scalar metric value to check: for arrays, the worst element."""
    if isinstance(value, list):
        vals = [v for v in value if isinstance(v, (int, float))]
        if not vals:
            return None
        return min(vals) if sense == "min" else max(
            abs(v) for v in vals) if sense == "abs_max" else max(vals)
    return value if isinstance(value, (int, float)) else None


def _spec_ok(value, limit, sense: str) -> bool | None:
    v = _worst(value, sense)
    if v is None:
        return None
    if sense == "min":
        return v >= limit
    if sense == "max":
        return v <= limit
    if sense == "abs_max":
        return abs(v) <= limit
    return None


def inspect_cal_state(doc: dict) -> list[dict]:
    """Derive findings from a loaded cal-state document.

    Returns [{"severity": "error"|"warning"|"info", "step": str,
    "message": str}, ...]; empty list means nothing to report.
    """
    findings = []

    def add(severity, step, message):
        findings.append({"severity": severity, "step": step,
                         "message": message})

    if doc.get("format") != FORMAT:
        add("error", "-", f"format tag {doc.get('format')!r} != {FORMAT!r}; "
            "this inspector may not understand the file")
    schema = str(doc.get("schema_version") or "1.0")
    if schema.split(".", 1)[0] != SCHEMA_VERSION.split(".", 1)[0]:
        add("error", "-", f"schema {schema} is not a 1.x file; this "
            f"inspector reads {SCHEMA_VERSION}")
    elif schema != SCHEMA_VERSION:
        add("info", "-", f"schema {schema} file read by a {SCHEMA_VERSION} "
            "inspector: keys added in between are simply absent (or, for "
            "a newer file, unknown to the checks below)")
    for key in ("tx", "rx"):
        if not isinstance(doc.get(key), dict):
            add("error", "-", f"missing correction state {key!r}: the file "
                "cannot program a chip")

    prov = doc.get("provenance")
    if not prov:
        add("info", "-", "no provenance record: cannot tell which code "
            "version produced these numbers")
    elif prov.get("git_dirty"):
        add("warning", "-", "produced from a dirty working tree "
            f"(commit {prov.get('git_commit', '?')}): numbers may not be "
            "reproducible from the commit alone")

    expiry = doc.get("expiry")
    if expiry and "hold_min_c" in expiry:
        msg = ("corrections valid for "
               f"{expiry.get('hold_min_c')}..{expiry.get('hold_max_c')} degC "
               f"(calibrated at {expiry.get('calibrated_at_c')} degC); "
               "outside this range recalibrate or rely on tracking loops")
        plan = expiry.get("recal_plan") or {}
        if plan.get("steps"):
            msg += ("; recal plan: " + ", ".join(plan["steps"])
                    + f" (~{plan.get('capture_ms', 0):.2f} ms captures)")
        add("info", "-", msg)
    elif expiry is None:
        add("info", "-", "no expiry metadata: the file does not state the "
            "conditions under which these corrections stay valid")

    # The residual surface is checked against ITSELF — values against
    # their own specification block, pairs against the file's own
    # duplicates list — never against this library's current table, for
    # the same reason the spec checks below use the embedded spec.
    residuals = doc.get("residuals") or {}
    values = residuals.get("values") or {}
    spec_block = residuals.get("specification") or {}
    for key in sorted(set(values) - set(spec_block)):
        add("error", key, "residual shipped with no specification entry: "
            "the consumer has no statement of what it means or how to "
            "apply it")
    for key in sorted(set(spec_block) - set(values)):
        add("warning", key, "described in the specification but not "
            "shipped; a consumer reading the spec will look for it")
    for pair in residuals.get("duplicates") or []:
        if all(k in values for k in pair):
            add("info", " + ".join(pair), "two observations of one "
                "physical quantity; apply at most one (the second is "
                "the finer instrument)")
    for pair in residuals.get("contained") or []:
        if len(pair) == 2 and all(k in values for k in pair):
            add("info", " in ".join(pair), "the first key's effect is "
                "already inside the second key's reading; in a sum "
                "apply the second only")
    if doc.get("results") and not values:
        add("info", "-", "no residuals block: the file predates the "
            "embedded residual spec, so the replay cross-check "
            "(python -m wifitrx.handoff replay) is unavailable")

    # The temperature rules (schema 1.2) are reported, not judged: which
    # keys carry one, how each interpolates, and whether it says what a
    # recalibration guarantees.  A rule for a key the file does not ship
    # is the one thing that is wrong on its face.
    temp = residuals.get("temperature") or {}
    rules = temp.get("keys") or {}
    if values and not rules:
        add("info", "-", "no temperature rules: the residuals describe "
            f"{(doc.get('expiry') or {}).get('calibrated_at_c', 'the calibrated')}"
            " degC only; a replay at another temperature "
            "(--temp-c) is unavailable")
    elif rules:
        for key in sorted(rules):
            rec = rules[key] or {}
            if key not in values:
                add("error", key, "temperature rule for a residual the file "
                    "does not ship")
                continue
            ar = rec.get("after_recal") or {}
            after = (f"after recalibration: {ar.get('sense', '?')} "
                     f"{ar.get('value')} {ar.get('unit', '')}".rstrip()
                     if ar else "after recalibration: not stated")
            add("info", key, f"temperature rule: {rec.get('class', '?')}, "
                f"interp={rec.get('interp', '?')} through "
                f"{len(rec.get('points') or [])} points; {after}")
        src = temp.get("tempco_source")
        if src:
            add("info", "-", f"temperature rules computed from tempcos of "
                f"source '{src}'"
                + ("; these are stand-in values pending part data, so the "
                   "rules give the shape of the drift, not this part's "
                   "size of it" if src == "placeholder" else ""))
        tracked = bool(temp.get("dpd_tracking"))
        said = (doc.get("conditions") or {}).get("with_dpd_tracking")
        if said is not None and bool(said) != tracked:
            add("error", "-", f"conditions.with_dpd_tracking={bool(said)} "
                f"but the temperature rules carry dpd_tracking={tracked}: "
                "the file gives the consumer the wrong DPD rule")
        elif tracked:
            add("info", "-", "DPD rule is the tracking loop's (class "
                "'tracked'): valid for a part running DPD tracking; with "
                "tracking off the frozen-coefficient rule applies, which "
                "this file does not carry")
        targets = temp.get("targets") or []
        if targets:
            add("info", "-", "closure targets measured at "
                + ", ".join(f"{t.get('t_c')}" for t in targets)
                + " degC (replay --temp-c closes against these)")
        ruled_impairments = sum(
            1 for k, e in spec_block.items()
            if e.get("role") == "impairment" and k in values)
        missing = [k for k, e in spec_block.items()
                   if e.get("role") == "impairment" and k in values
                   and k not in rules]
        if missing:
            add("warning", ", ".join(sorted(missing)),
                f"injectable residual(s) without a temperature rule while "
                f"{len(rules)} of {ruled_impairments} carry one: these hold "
                "their calibrated value at every temperature")
    if doc.get("results") and not doc.get("conditions"):
        add("info", "-", "no conditions block: the measurement context "
            "(waveform recipe, ADC backoff) is not recorded, so the "
            "stimulus cannot be regenerated from the file alone")

    results = doc.get("results") or []
    if not results:
        add("info", "-", "no per-step results recorded: corrections can be "
            "loaded but nothing here says they were verified")

    for r in results:
        name = r.get("name", "?")
        spec = r.get("spec") or {}
        passed = r.get("passed")
        if passed is False:
            add("error", name, "recorded as failed at calibration time")
        if r.get("saturated"):
            add("warning", name, "met spec with a railed trim code: no "
                "margin left for temperature or ageing")
        if spec:
            metric = spec.get("metric")
            value = (r.get("metrics_after") or {}).get(metric)
            ok = _spec_ok(value, spec.get("limit"), spec.get("sense", ""))
            if ok is None:
                add("warning", name, f"spec names metric {metric!r} but "
                    "metrics_after has no checkable value for it")
            elif not ok:
                add("error", name, f"{metric}={value} violates the embedded "
                    f"spec ({spec.get('sense')} {spec.get('limit')})")
            elif passed is False:
                add("warning", name, f"{metric} meets the embedded spec but "
                    "the step recorded passed=false: the step's own pass "
                    "criterion is stricter than the embedded spec")
        elif passed is not None:
            add("info", name, "no embedded spec: pass/fail cannot be "
                "re-derived from the file alone")
    return findings


def format_findings(findings: list[dict]) -> str:
    if not findings:
        return "OK: no findings."
    order = {s: i for i, s in enumerate(SEVERITIES)}
    lines = []
    for f in sorted(findings, key=lambda f: order.get(f["severity"], 9)):
        lines.append(f"[{f['severity'].upper():7s}] {f['step']}: "
                     f"{f['message']}")
    n_err = sum(f["severity"] == "error" for f in findings)
    lines.append(f"-- {len(findings)} finding(s), {n_err} error(s)")
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python inspector.py cal_state.json", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        doc = json.load(fh)
    findings = inspect_cal_state(doc)
    print(format_findings(findings))
    return 1 if any(f["severity"] == "error" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
