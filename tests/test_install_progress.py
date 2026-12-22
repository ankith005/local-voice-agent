"""scripts/pip_progress.py: the installer's package step (Batch 1, 23 Dec)."""
import importlib.util
import io

from agent.settings import ROOT

spec = importlib.util.spec_from_file_location("pip_progress", ROOT / "scripts" / "pip_progress.py")
pip_progress = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pip_progress)

# what pip printed on JarvisTest with Wi-Fi off (test 1.10)
OFFLINE_LOG = """WARNING: Retrying (Retry(total=0, connect=None, read=None, redirect=None, status=None)) after connection \
broken by 'NewConnectionError('<pip._vendor.urllib3.connection.HTTPSConnection object at 0x0000023877>: Failed to \
establish a new connection: [Errno 11001] getaddrinfo failed')': /simple/annotated-types/
ERROR: Could not find a version that satisfies the requirement annotated-types==0.8.0 (from versions: none)
ERROR: No matching distribution found for annotated-types==0.8.0
"""
HASH_LOG = """ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE. If you have updated the package \
versions, please update the hashes. Otherwise, examine the package contents carefully; someone may have tampered with them.
"""


def test_no_internet_is_told_apart_from_a_tampered_package():
    assert pip_progress.outcome(1, OFFLINE_LOG) == 2
    assert pip_progress.outcome(1, HASH_LOG) == 3
    assert pip_progress.outcome(1, "ERROR: something else broke") == 1
    assert pip_progress.outcome(0, OFFLINE_LOG) == 0
    # offline mode (--no-index): a package that isn't installed yet means "needs the internet"
    assert pip_progress.outcome(1, "ERROR: No matching distribution found for six", offline_mode=True) == 2


def test_progress_counts_packages_as_pip_reaches_them():
    out = io.StringIO()
    progress = pip_progress.Progress(3, out=out)
    for line in ("Collecting a==1 (from -r requirements.lock (line 7))\n", "  Downloading a-1.whl (13 kB)\n",
                 "Requirement already satisfied: b==2 in c:\\x\n", "Installing collected packages: a\n"):
        progress.read(line)
    assert progress.line().startswith("      2 of 3 packages, unpacking  (0:0")
    progress.show()
    assert out.getvalue().startswith("\r")
