# Vendored from wifi_trx_cal@be9b1297ef1232f224d5c154635bbb7a335c0d88: src/wifitrx/dpd/record.py
# Adapted-copy policy: see src/mmw60/vendor/__init__.py
"""A programmed predistorter as a JSON-able record, and back.

The correction state of a TX chain is what a part is restored from
(``TxChain.correction_state`` / ``load_correction_state``, the ``tx``
block of a cal-state file).  Until schema 1.4 the predistorter was not
in it: the DPD step programmed ``tx.dpd`` and the file dropped it, so a
part restored from its own file read TX EVM -34.6 dB against the -42.4
it was delivered with (20 MHz, B51-1).

The record is the model's class name, its constructor config, its
fitted coefficients and, for an envelope-bounded predistorter, the
training peak the correction gain is held beyond::

    {"class_name": "GMPModel", "config": {...},
     "coeffs": [[re, ...], [im, ...]], "x_max": 0.71}

What can be written: nothing (``None``), a ``BoundedDPD`` around a
coefficient model, a bare coefficient model, and the live predistorter
of an adaptive tracker (frozen through its ``as_model``).  Any other
callable is recorded as unsupported, by type name -- and refused on
load, because "a predistorter was programmed and is not in the file"
must not read as "none was programmed".
"""
from __future__ import annotations

import numpy as np

from ..pa.gmp import GMPModel
from ..pa.memory_polynomial import MemoryPolynomialModel
from .bounded import BoundedDPD

#: coefficient models a record can name
MODEL_CLASSES = {cls.__name__: cls for cls in (GMPModel, MemoryPolynomialModel)}


def _coefficient_model(obj):
    """The fitted model behind a programmed predistorter, or None."""
    owner = getattr(obj, "__self__", None)          # a bound method
    if owner is not None and hasattr(owner, "as_model"):
        obj = owner.as_model()                      # an adaptive tracker
    if (type(obj).__name__ in MODEL_CLASSES
            and getattr(obj, "coeffs", None) is not None):
        return obj
    return None


def to_record(dpd) -> dict | None:
    if dpd is None:
        return None
    bounded = isinstance(dpd, BoundedDPD)
    model = _coefficient_model(dpd.model if bounded else dpd)
    if model is None:
        return {"class_name": None, "unsupported": type(dpd).__name__}
    c = np.asarray(model.coeffs, dtype=complex)
    return {"class_name": type(model).__name__,
            "config": dict(model.get_config()),
            "coeffs": [list(np.real(c)), list(np.imag(c))],
            "x_max": dpd.x_max if bounded else None}


def from_record(rec: dict | None):
    if rec is None:
        return None
    name = rec.get("class_name")
    if name not in MODEL_CLASSES:
        raise ValueError(
            "the file records a programmed predistorter it could not "
            f"write ({rec.get('unsupported') or name!r}); the part cannot "
            "be restored as delivered from this file")
    model = MODEL_CLASSES[name](**rec["config"])
    re, im = rec["coeffs"]
    model.coeffs = np.asarray(re, dtype=float) + 1j * np.asarray(im, dtype=float)
    x_max = rec.get("x_max")
    return model if x_max is None else BoundedDPD(model, float(x_max))
