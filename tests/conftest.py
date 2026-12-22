import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

# ---- which tests run a decoder kernel (ROADMAP C13, 2026-12-22) ---------------------------------
# MMW60_NO_JIT changes two things in the whole library: the BCC Viterbi kernel (phy/bcc.py) and the
# LDPC min-sum kernel (phy/ldpc.py).  A test that runs neither is the same test with the JIT on or
# off, and the CI job with the JIT off need not run it a third time: ``--decoding-only`` leaves out
# the files listed in ``KERNEL_FREE``.
#
# The list is held by measurement, not by trust: every decoder call of the session is counted
# (in this process and in forked workers), and a test of a listed file that makes one fails — in
# every job, JIT on or off.  A listed file may not start another interpreter either, where the
# count cannot follow (``tests/test_ci_split.py``).  To see where the time goes, or to list a new
# file: ``pytest --decoding-report FILE`` writes one line per test (duration, decoder calls).
KERNEL_FREE: tuple[str, ...] = ()

_COUNTER = {"fd": None, "path": None}
_REPORT = []
_SECONDS: dict[str, float] = {}


def _calls() -> int:
    return os.path.getsize(_COUNTER["path"]) if _COUNTER["path"] else 0


def _count(fn):
    def counted(*a, **kw):
        os.write(_COUNTER["fd"], b"x")          # O_APPEND: forked workers write to the same file
        return fn(*a, **kw)
    counted.__wrapped__ = fn
    return counted


def pytest_addoption(parser):
    parser.addoption("--decoding-only", action="store_true",
                     help="leave out the test files that run no decoder kernel (conftest.KERNEL_FREE)")
    parser.addoption("--decoding-report", default=None,
                     help="write one JSON line per test: its duration and its decoder calls")


def pytest_configure(config):
    from mmw60.phy import bcc, ldpc
    fd, path = tempfile.mkstemp(prefix="mmw60-decoder-calls-")
    os.close(fd)
    _COUNTER.update(fd=os.open(path, os.O_WRONLY | os.O_APPEND), path=path)
    # the kernels themselves, looked up at call time by their only callers: a caller that imported
    # ``viterbi_decode`` by name is counted as well
    bcc._viterbi_numpy = _count(bcc._viterbi_numpy)
    if bcc._viterbi_numba is not None:
        bcc._viterbi_numba = _count(bcc._viterbi_numba)
    ldpc.LdpcCode.decode = _count(ldpc.LdpcCode.decode)


def pytest_unconfigure(config):
    report = config.getoption("--decoding-report")
    if report:
        # the whole test: its set-up (a module's fixture is charged to the first test that asks for it),
        # the call and the tear-down
        rows = [dict(r, seconds=round(_SECONDS.get(r["test"], 0.0), 3)) for r in _REPORT]
        Path(report).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    if _COUNTER["path"]:
        os.close(_COUNTER["fd"])
        os.unlink(_COUNTER["path"])
        _COUNTER.update(fd=None, path=None)


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--decoding-only"):
        return
    drop = [it for it in items if Path(str(it.fspath)).name in KERNEL_FREE]
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = [it for it in items if Path(str(it.fspath)).name not in KERNEL_FREE]


def pytest_runtest_logreport(report):
    _SECONDS[report.nodeid] = _SECONDS.get(report.nodeid, 0.0) + report.duration


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    # set-up included: a module's fixture that decodes is a decoder call of the test that asked for it
    before = _calls()
    yield
    _REPORT.append({"file": Path(str(item.fspath)).name, "test": item.nodeid, "decoder_calls": _calls() - before})


_SEEN = {"calls": 0}


@pytest.fixture(autouse=True, scope="module")
def _decoder_calls_module_start():
    # before the module's own fixtures: what they decode is charged to the module's first test
    _SEEN["calls"] = _calls()
    yield


@pytest.fixture(autouse=True)
def _decoder_calls(request):
    yield
    made, _SEEN["calls"] = _calls() - _SEEN["calls"], _calls()
    name = Path(str(request.node.fspath)).name
    if made and name in KERNEL_FREE:
        pytest.fail(f"{request.node.nodeid} ran a decoder kernel {made} time(s), its fixtures included, but "
                    f"{name} is listed in tests/conftest.py::KERNEL_FREE, which the job with the JIT off "
                    "leaves out: take the file off the list")
