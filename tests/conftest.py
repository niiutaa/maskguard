import sys
import os
import pytest

from maskguard.config import Config
from maskguard.masker import Masker
from maskguard.vault import Vault


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MASKGUARD_HOME", str(tmp_path / "home"))


@pytest.fixture
def cfg():
    return Config()


@pytest.fixture
def masker(cfg):
    return Masker(cfg, Vault())


def types(masker, text):
    return [(text[s.start:s.end], s.type) for s in masker.engine.detect(text)]


@pytest.fixture
def det(masker):
    return lambda text: types(masker, text)


TEST_KEYCHAIN_SERVICE = "maskguard-test-session"
os.environ["MASKGUARD_KEYCHAIN_SERVICE"] = TEST_KEYCHAIN_SERVICE  # tests never touch real maskguard items


@pytest.fixture(autouse=True, scope="session")
def _stop_inapp_processes():
    """Tests start maskguard.inapp processes via the hooks; stop the ones they started."""
    import subprocess

    def pids():
        r = subprocess.run(["pgrep", "-f", "maskguard.inapp"], capture_output=True, text=True)
        return set(r.stdout.split())

    before = pids()
    yield
    new = pids() - before
    if new:
        subprocess.run(["kill", *new], capture_output=True)
    if sys.platform == "darwin":  # remove every item the tests stored
        for _ in range(500):
            r = subprocess.run(["security", "delete-generic-password", "-s", TEST_KEYCHAIN_SERVICE],
                               capture_output=True)
            if r.returncode != 0:
                break
