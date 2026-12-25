import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

# pyproject's ``filterwarnings`` names a class of this package, so pytest imports the package while it
# reads its settings — before the two lines above.  In a second checkout (a worktree, a snapshot) that
# is the *installed* checkout's source, and the whole run then tests the other tree without a word
# (2026-12-22: a run meant for a scratch worktree read /home/user/mmw60_trx/src).  Say so instead.
_loaded = sys.modules.get("mmw60")
if _loaded is not None and Path(_loaded.__file__).resolve().parent.parent != REPO / "src":
    raise RuntimeError(f"these tests are {REPO}'s, but the package was already imported from "
                       f"{Path(_loaded.__file__).resolve().parent}: run with PYTHONPATH={REPO / 'src'}")

# ---- which test files depend on a decoder kernel (ROADMAP C13, 2026-12-22) -----------------------
# MMW60_NO_JIT changes two things in the whole library: the BCC Viterbi kernel (phy/bcc.py) and the
# LDPC min-sum kernel (phy/ldpc.py); nothing else imports numba.  A test file that reaches neither is
# the same file with the JIT on or off, and the CI job with the JIT off need not run it a third time.
# ``tests/kernel_free.txt`` lists those files; ``--decoding-only`` leaves them out, and
# ``--kernel-free-only`` runs them and nothing else.
#
# The list is held by measurement, not by trust.  Every decoder call of the session is counted (in
# this process and in forked workers), and so is every other interpreter a test starts, where the
# count cannot follow.  A test of a listed file that decodes, starts a process, or uses a fixture
# that did either, fails — with the JIT on or off.  A result an earlier file left in a cache would
# hide a decode from that count, which is why CI runs the listed files in a process of their own
# (``--kernel-free-only``: nothing else has run there).  A file that is not listed runs everywhere.
# ``pytest --decoding-report FILE`` writes one line per test (seconds, decoder calls, processes,
# the fixtures that did either); ``tools/ci_split.py`` turns such a report into the list.
KERNEL_FREE_FILE = REPO / "tests" / "kernel_free.txt"


class _Counter:
    """A count that forked workers add to as well: one byte appended per event (O_APPEND)."""

    def __init__(self, name: str):
        fd, self.path = tempfile.mkstemp(prefix=f"mmw60-{name}-")
        os.close(fd)
        self.fd = os.open(self.path, os.O_WRONLY | os.O_APPEND)

    def hit(self) -> None:
        os.write(self.fd, b"x")

    def read(self) -> int:
        return os.path.getsize(self.path)

    def close(self) -> None:
        os.close(self.fd)
        os.unlink(self.path)


_COUNT: dict[str, _Counter] = {}
_FIXTURES: dict[tuple, set] = {}        # (name, where it is defined) -> {"decodes", "starts a process"}
_REPORT: list[dict] = []
_SECONDS: dict[str, float] = {}
_LISTED: set[str] = set()


def _counted(fn, what: str):
    def counted(*a, **kw):
        _COUNT[what].hit()
        return fn(*a, **kw)
    counted.__wrapped__ = fn
    return counted


def _now() -> tuple[int, int]:
    return _COUNT["decoder"].read(), _COUNT["process"].read()


def assert_exported_at_the_cited_commit(profile: dict, key: str) -> None:
    """A pllsim clock profile in the package was exported at the pll_simulator
    commit its table entry cites: the file's own stamp (``commit <12 hex>`` in
    ``source``, written by ``pllsim export``) is the head of the full SHA in
    the entry's cite.  Re-exporting moves both or neither (mmw60_trx#108)."""
    import re

    from mmw60 import spec

    cited = re.search(r"pll_simulator@([0-9a-f]{40})", spec.survey(key).cite)
    stamp = re.search(r"commit ([0-9a-f]{12})$", profile["source"])
    assert cited and stamp, (key, profile["source"])
    assert cited.group(1).startswith(stamp.group(1)), (key, cited.group(1), stamp.group(1))


def kernel_free(path: Path) -> set[str]:
    """The listed test files of ``path`` (one name a line, as in tests/; ``#`` starts a comment)."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return {ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")}


def pytest_addoption(parser):
    parser.addoption("--decoding-only", action="store_true",
                     help="leave out the test files that depend on no decoder kernel (tests/kernel_free.txt)")
    parser.addoption("--kernel-free-only", action="store_true",
                     help="run the test files of tests/kernel_free.txt and nothing else")
    parser.addoption("--decoding-report", default=None,
                     help="write one JSON line per test: seconds, decoder calls, processes started")
    parser.addoption("--kernel-free-file", default=str(KERNEL_FREE_FILE),
                     help="the list --decoding-only and its guard read (tests/test_ci_split.py passes its own)")


def pytest_configure(config):
    import multiprocessing.util
    import subprocess

    from mmw60.phy import bcc, ldpc
    _COUNT.update(decoder=_Counter("decoder-calls"), process=_Counter("processes"))
    _LISTED.clear()
    _LISTED.update(kernel_free(Path(config.getoption("--kernel-free-file"))))
    # the kernels themselves, looked up at call time by their only callers: a caller that imported
    # ``viterbi_decode`` by name is counted as well
    bcc._viterbi_numpy = _counted(bcc._viterbi_numpy, "decoder")
    if bcc._viterbi_numba is not None:
        bcc._viterbi_numba = _counted(bcc._viterbi_numba, "decoder")
    ldpc.LdpcCode.decode = _counted(ldpc.LdpcCode.decode, "decoder")
    # another interpreter: subprocess, and multiprocessing's spawn (a fork keeps the counters)
    subprocess.Popen.__init__ = _counted(subprocess.Popen.__init__, "process")
    multiprocessing.util.spawnv_passfds = _counted(multiprocessing.util.spawnv_passfds, "process")


def pytest_unconfigure(config):
    report = config.getoption("--decoding-report")
    if report:
        # the whole test: its set-up (a module's fixture is charged to the first test that asks for it),
        # the call and the tear-down
        rows = [dict(r, seconds=round(_SECONDS.get(r["test"], 0.0), 3)) for r in _REPORT]
        Path(report).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    for c in _COUNT.values():
        c.close()
    _COUNT.clear()


def _file(item) -> str:
    return Path(str(item.fspath)).name


def pytest_collection_modifyitems(config, items):
    only, without = config.getoption("--kernel-free-only"), config.getoption("--decoding-only")
    if only and without:
        raise pytest.UsageError("--decoding-only and --kernel-free-only together select nothing")
    if not (only or without):
        return
    keep = [it for it in items if (_file(it) in _LISTED) == bool(only)]
    drop = [it for it in items if (_file(it) in _LISTED) != bool(only)]
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


def pytest_runtest_logreport(report):
    _SECONDS[report.nodeid] = _SECONDS.get(report.nodeid, 0.0) + report.duration


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef, request):
    before = _now()
    yield
    after = _now()
    did = {name for name, a, b in zip(("decodes", "starts a process"), before, after) if b > a}
    if did:
        _FIXTURES.setdefault((fixturedef.argname, fixturedef.baseid), set()).update(did)


@pytest.fixture(autouse=True)
def _kernel_dependence(request):
    # an autouse fixture is set up before the test's other fixtures of its scope: from here to the
    # tear-down is the test's own; fixtures of a wider scope are looked up by what their set-up did
    before = _now()
    yield
    after = _now()
    why = {}
    if after[0] > before[0]:
        why["decoder calls"] = after[0] - before[0]
    if after[1] > before[1]:
        why["processes started"] = after[1] - before[1]
    defs = request.node._fixtureinfo.name2fixturedefs
    used = {name: sorted(_FIXTURES[(d[-1].argname, d[-1].baseid)]) for name, d in defs.items()
            if d and (d[-1].argname, d[-1].baseid) in _FIXTURES and name != "_kernel_dependence"}
    _REPORT.append({"file": _file(request.node), "test": request.node.nodeid,
                    "decoder_calls": why.get("decoder calls", 0), "processes": why.get("processes started", 0),
                    "fixtures": used})
    if (why or used) and _file(request.node) in _LISTED:
        told = ", ".join([f"{v} {k}" for k, v in why.items()]
                         + [f"fixture {n} {' and '.join(d)}" for n, d in used.items()])
        pytest.fail(f"{_file(request.node)} is listed in tests/kernel_free.txt, which the job with the JIT off "
                    f"leaves out, but {request.node.name} is not independent of the decoder kernels: {told}.  "
                    f"Take the file off the list.")
