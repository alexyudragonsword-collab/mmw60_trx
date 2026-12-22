"""The CI job with the JIT off leaves out the test files that reach no decoder kernel (ROADMAP C13).
What holds that split: the list names real files that do not speak of the JIT; every test still runs
with the JIT on; and a listed file that decodes — itself, through a fixture, or in another
interpreter — fails instead of quietly losing its run with the JIT off.

This file starts other interpreters, so it is never on the list itself."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import ci_split
import conftest

REPO = Path(__file__).resolve().parent.parent
TESTS = REPO / "tests"
LISTED = conftest.kernel_free(conftest.KERNEL_FREE_FILE)
#: the test the job with the JIT off deselects: every example at smoke size (ROADMAP C13, 2026-12-22)
SMOKE = "tests/test_examples.py::test_example_runs_at_smoke_size"


def _pytest(*args: str, no_jit: bool | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ) if no_jit is None else dict(os.environ, MMW60_NO_JIT="1" if no_jit else "")
    return subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", *args],
                          cwd=REPO, capture_output=True, text=True, timeout=600, env=env)


def _collected(*args: str) -> set[str]:
    out = _pytest("--collect-only", *args).stdout
    return {ln.strip() for ln in out.splitlines() if "::" in ln}


def test_the_list_names_test_files_that_exist_and_do_not_speak_of_the_jit():
    assert LISTED, "an empty list: the job with the JIT off would run everything again"
    for name in sorted(LISTED):
        path = TESTS / name
        assert re.fullmatch(r"test_\w+\.py", name) and path.is_file(), name
        assert not ci_split.NAMES_THE_JIT.search(path.read_text(encoding="utf-8")), name
    assert Path(__file__).name not in LISTED and "test_phy.py" not in LISTED and "test_ldpc.py" not in LISTED


def test_the_two_selections_split_the_suite_with_nothing_lost_and_nothing_twice():
    everything, decoding, free = _collected(), _collected("--decoding-only"), _collected("--kernel-free-only")
    assert everything and decoding | free == everything and not decoding & free
    assert {t.split("::")[0] for t in free} == {f"tests/{name}" for name in LISTED}
    both = _pytest("--collect-only", "--decoding-only", "--kernel-free-only")
    assert both.returncode != 0 and "select nothing" in both.stderr + both.stdout


def test_ci_runs_every_test_with_the_jit_on_and_only_the_decoding_ones_with_it_off():
    job = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]["test"]
    assert sorted(m["jit"] for m in job["strategy"]["matrix"]["include"]) == ["0", "1", "1"]
    # the steps that run pytest, by the command each one runs (not by its name)
    runs = {s["run"].strip(): s for s in job["steps"] if "pytest" in s.get("run", "")}
    assert set(runs) == {"pytest -q --decoding-only $NO_SMOKE", "pytest -q --kernel-free-only"}
    decoding, free = runs["pytest -q --decoding-only $NO_SMOKE"], runs["pytest -q --kernel-free-only"]
    # the decoding files: in all three jobs, the JIT off where the matrix says so
    assert "if" not in decoding and decoding["env"]["MMW60_NO_JIT"] == "${{ matrix.jit == '0' && '1' || '' }}"
    # with the JIT off, and only there, the examples' smoke runs are left out
    assert decoding["env"]["NO_SMOKE"] == "${{ matrix.jit == '0' && '--deselect " + SMOKE + "' || '' }}"
    assert set(decoding["env"]) == {"MMW60_NO_JIT", "NO_SMOKE"}
    # the kernel-free files: wherever the JIT is on, and also after a failure of the step before
    assert free["if"] == "${{ !cancelled() && matrix.jit == '1' }}"
    assert "MMW60_NO_JIT" not in free.get("env", {})


def test_what_the_job_with_the_jit_off_leaves_out_is_the_examples_smoke_runs_and_nothing_else():
    """The node id ci.yml deselects: one run per example and not one test more; the examples job
    still runs every example (``tools/run_examples.py --smoke``)."""
    decoding = _collected("--decoding-only")
    kept = _collected("--decoding-only", "--deselect", SMOKE)
    gone = decoding - kept
    n_examples = len(list((REPO / "examples").glob("[0-9][0-9]_*.py")))
    assert kept < decoding and len(gone) == n_examples == 19
    assert all(t.startswith(SMOKE + "[") for t in gone)
    jobs = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    assert any("tools/run_examples.py --smoke" in s.get("run", "") for s in jobs["examples"]["steps"])


def _one_listed(tmp_path, name: str) -> str:
    path = tmp_path / "kernel_free.txt"
    path.write_text(f"# a list for this test only\n{name}\n", encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("node, told, no_jit", [
    # each of the three kernels' counts: the Viterbi kernel in use with the JIT off (numpy) and with it on
    # (numba where it is installed, else numpy again), and the LDPC decoder
    ("tests/test_phy.py::test_data_field_loopback_is_error_free[0]", "decoder calls", True),
    ("tests/test_phy.py::test_data_field_loopback_is_error_free[0]", "decoder calls", False),
    ("tests/test_ldpc.py::test_ldpc_ppdu_encoding_process_picks_length_shortening_and_puncturing", "decoder calls",
     None),
    ("tests/test_spec_sources.py::test_grep_counts_every_tag_in_every_table", "processes started", None),
    ("tests/test_diag_a3.py::test_the_receivers_estimates_cost_the_56_tone_base_more", "fixture pn_only decodes",
     None),
])
def test_a_listed_file_that_decodes_or_starts_a_process_or_leans_on_a_fixture_that_did_fails(tmp_path, node, told,
                                                                                             no_jit):
    name = node.split("/")[1].split("::")[0]
    assert name not in LISTED
    # as the repository has it, the test passes; listed, the same test fails and says why
    assert _pytest(node, no_jit=no_jit).returncode == 0
    listed = _pytest(node, "--kernel-free-file", _one_listed(tmp_path, name), no_jit=no_jit)
    said = listed.stdout + listed.stderr
    assert listed.returncode == 1 and "is listed in tests/kernel_free.txt" in said and told in said, said[-1500:]


def test_the_tool_lists_a_file_only_when_nothing_in_it_decoded_or_left_the_process(tmp_path):
    row = lambda f, t, **kw: dict({"file": f, "test": f"tests/{f}::{t}", "seconds": 1.5, "decoder_calls": 0,   # noqa: E731
                                   "processes": 0, "fixtures": {}}, **kw)
    files = ci_split.by_file([
        row("test_models.py", "a"), row("test_models.py", "b"),
        row("test_link.py", "a"), row("test_link.py", "b", decoder_calls=3),
        row("test_fingerprint.py", "a", processes=1),
        row("test_guistore.py", "a", fixtures={"table": ["decodes"]}),
        row("test_phy.py", "a"),                                   # nothing seen, but its text names the JIT
    ])
    assert [n for n, f in files.items() if not f["why"]] == ["test_models.py"]
    assert files["test_models.py"]["tests"] == 2 and files["test_models.py"]["seconds"] == 3.0
    assert files["test_link.py"]["why"] == ["1 test(s) decode"]
    assert files["test_fingerprint.py"]["why"] == ["1 test(s) start a process"]
    assert files["test_guistore.py"]["why"] == ["fixture table decodes or starts a process"]
    assert files["test_phy.py"]["why"] == ["its text names the JIT"]
    text = ci_split.document(files, "off")
    assert [ln for ln in text.splitlines() if not ln.startswith("#")] == ["test_models.py"]
    # a report that does not cover the suite is not written out
    report, later = tmp_path / "r.jsonl", tmp_path / "later.jsonl"
    line = ('{"file": "test_models.py", "test": "t", "seconds": 1, "decoder_calls": %d, "processes": 0, '
            '"fixtures": {}}\n')
    report.write_text(line % 0, encoding="utf-8")
    later.write_text(line % 2, encoding="utf-8")
    # several reports read as one: the later reading of a test replaces the earlier
    assert [r["decoder_calls"] for r in ci_split.read(report, later)] == [2]
    before = conftest.KERNEL_FREE_FILE.read_text(encoding="utf-8")
    assert ci_split.main([str(report), "--write"]) == 1
    assert conftest.KERNEL_FREE_FILE.read_text(encoding="utf-8") == before
