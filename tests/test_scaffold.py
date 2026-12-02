"""`python -m scaffold`: a new app is made in one command, and its own tests and gates pass at once."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def make(tmp_path, *args):
    return subprocess.run([sys.executable, "-m", "scaffold", *args, "--root", str(tmp_path)], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("args", [
    ["hr", "--title", "HR Helper", "--roles", "employee,manager,hr_partner", "--approver-role", "hr_partner"],
    ["legal", "--roles", "staff,counsel"],  # approver defaults to the last role
])
def test_new_app_passes_its_own_tests_and_gates(tmp_path, args):
    r = make(tmp_path, *args)
    assert r.returncode == 0, r.stderr
    app = tmp_path / f"app-{args[0]}"
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(app), str(ROOT)])}
    gates = subprocess.run([sys.executable, "evals/run_evals.py"], cwd=app, capture_output=True, text=True, env=env, timeout=120)
    assert gates.returncode == 0 and "ALL GATES MET" in gates.stdout, gates.stdout + gates.stderr
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=app, capture_output=True,
                           text=True, env=env, timeout=180)
    assert tests.returncode == 0, tests.stdout[-2000:]


@pytest.mark.parametrize("args,msg", [
    (["X"], "name"), (["hr", "--roles", "solo"], "roles"), (["hr", "--roles", "a_b,c_d", "--approver-role", "boss"], "approver"),
])
def test_bad_arguments_are_refused(tmp_path, args, msg):
    r = make(tmp_path, *args)
    assert r.returncode != 0 and msg in r.stderr


def test_never_overwrites(tmp_path):
    assert make(tmp_path, "hr").returncode == 0
    again = make(tmp_path, "hr")
    assert again.returncode != 0 and "already exists" in again.stderr
