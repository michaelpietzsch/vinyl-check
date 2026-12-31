"""End to end against the real Vinyl-Mind hub: joining with a code and by signing in (both flows), contributing, a
global model built, signed and published by the hub, checked and reported by the station, leaving; and the change
from Ed25519 to ML-DSA-87.

Runs only when VINYL_MIND_BIN names a built hub binary (from the Vinyl-Mind repository:
`go build -o /some/dir/vinyl-mind ./cmd/vinyl-mind`), so the default test run and CI need no Go. VINYL_CHECK_SKIP_HUB=1
skips it even then. VINYL_MIND_BIN_OLD may name a hub from before version 0.2 as well: a station then joins that one
and stays with it over its update. The hub runs on 127.0.0.1 with a data directory of its own; the account service is the fake of
test_vinylmind.py, served over HTTPS (the hub accepts only an https connect_url) with a throwaway certificate that
only this test trusts (SSL_CERT_FILE). Invitations come from the hub's command line, as an account service's pool
would get them."""

import datetime
import ipaddress
import json
import os
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi.testclient import TestClient

from test_vinylmind import FEATURES, LOCAL, FakeAccount, _app, _key_dir, _seed, _set_server
from vinylcheck import signatures, vinylmind

BIN, OLD_BIN = os.environ.get("VINYL_MIND_BIN", ""), os.environ.get("VINYL_MIND_BIN_OLD", "")
pytestmark = pytest.mark.skipif(not BIN or not os.access(BIN, os.X_OK) or os.environ.get("VINYL_CHECK_SKIP_HUB") == "1",
                                reason="VINYL_MIND_BIN does not name a Vinyl-Mind hub binary")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _certificates(d: Path) -> tuple[Path, Path, Path]:
    """A throwaway CA and a server certificate for 127.0.0.1 signed by it: (CA file, certificate, key)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "vinyl-check test CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
          .not_valid_after(now + datetime.timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                       data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                       crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])).issuer_name(ca_name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                           critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    files = (d / "ca.pem", d / "cert.pem", d / "key.pem")
    files[0].write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    files[1].write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    files[2].write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return files


class _TLSServer:
    """The fake account service on https://127.0.0.1."""

    def __init__(self, app, cert: Path, key: Path):
        import uvicorn
        self.port = _free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_config=None, access_log=False,
                                ssl_certfile=str(cert), ssl_keyfile=str(key), lifespan="off")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True, name="fake-account-tls")

    def start(self):
        self.thread.start()
        deadline = time.monotonic() + 20
        while not self.server.started:
            assert self.thread.is_alive() and time.monotonic() < deadline, "the account service did not start"
            time.sleep(0.05)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(10)


class RealHub:
    """A running `vinyl-mind serve`, its command line, and what FakeAccount needs of a hub."""

    def __init__(self, d: Path, connect_url: str, binding_key: str, binary: str = BIN):
        self.dir, self.port = d, _free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        (d / "data").mkdir(parents=True)
        (d / "config.toml").write_text(f"""
listen = "127.0.0.1:{self.port}"
join_mode = "invitation"
joins_per_hour = 100
joins_per_day = 100
station_requests_per_min = 600
address_requests_per_min = 1200

[aggregation]
min_profiles = 1
min_stations = 1
min_class_profiles = 1

[publication]
auto = false
combine_interval_s = 0
min_reports = 1
min_report_stations = 1
min_vote_age_days = 0

[clients]
allowed = ["vinyl-check/{vinylmind.__version__.rsplit('.', 1)[0]}.*"]
detector_versions = ["1"]

[accounts]
connect_url = "{connect_url}"
binding_keys = ["{binding_key}"]
""")
        self.env = dict(os.environ, VINYL_MIND_DATA_DIR=str(d / "data"), VINYL_MIND_CONFIG=str(d / "config.toml"))
        self.start(binary)

    def start(self, binary: str):
        self.bin = binary
        with open(self.dir / "hub.log", "ab") as log:
            self.proc = subprocess.Popen([binary, "serve"], env=self.env, stdout=subprocess.DEVNULL, stderr=log)
        deadline = time.monotonic() + 30
        while True:
            try:
                with urllib.request.urlopen(self.url + "/healthz", timeout=1) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            assert self.proc.poll() is None and time.monotonic() < deadline, (self.dir / "hub.log").read_text()
            time.sleep(0.1)
        first, *more = self.cli("fingerprint").splitlines()              # a hub before 0.2 prints one line
        self.fps = {"EdDSA": first} | dict(line.split(" ", 1) for line in more)
        self.alg = "ML-DSA-87" if "ML-DSA-87" in self.fps and signatures.available("ML-DSA-87") else "EdDSA"
        self.fp = self.fps[self.alg]

    def setting(self, table: str, line: str):
        """Add a table with one setting to the configuration; `start` reads it."""
        with open(self.dir / "config.toml", "a") as f:
            f.write(f"\n[{table}]\n{line}\n")

    def cli(self, *args) -> str:
        r = subprocess.run([self.bin, *args], env=self.env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def invite(self, bound: bool = False) -> tuple[int, str]:
        line = json.loads(self.cli("invite", "-json", "-uses", "1", "-days", "1", *(["-bound"] if bound else [])))
        assert line["bound"] is bound
        return line["id"], line["code"]

    def stations(self) -> list[dict]:
        return [json.loads(x) for x in self.cli("stations", "-json").splitlines() if x.strip()]

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture(params=["ML-DSA-87", "EdDSA"])
def real(tmp_path, monkeypatch, request):
    """The hub and an account service, which signs its bindings with a key of either algorithm."""
    if not signatures.available(request.param):
        pytest.skip(f"no {request.param} on this computer")
    ca, cert, key = _certificates(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(ca))                 # trusted in this test only
    account = FakeAccount(type("NotYet", (), {"url": "", "alg": request.param})(), invite=lambda bound=False: (0, ""))
    tls = _TLSServer(account.app, cert, key)
    account.url = f"https://127.0.0.1:{tls.port}"
    tls.start()
    hub = RealHub(tmp_path / "hub", account.connect_url, account.public_b64u)
    account.hub, account.invite = hub, hub.invite
    yield hub, account
    hub.stop()
    tls.stop()


def _station(tmp_path, name: str, seed: int):
    app = _app(tmp_path, name)
    _seed(app.state.db, f"Deck {name}", "hw:CARD=Interface,DEV=0", "MC low output", seed=seed)
    _seed(app.state.db, f"USB {name}", "Core Audio: USB Audio CODEC", "Moving magnet", seed=seed + 1)
    return app


def test_station_against_the_real_hub(tmp_path, real):
    hub, account = real

    # flow A: sign in in the browser, come back to the station's loopback address, join with the binding
    app = _station(tmp_path, "a", 1)
    with TestClient(app, **LOCAL) as c:
        info = _set_server(c, hub)
        assert info["fingerprint"] == hub.fp and info["connect"] == {"site": "127.0.0.1"} and info["client_accepted"]
        r = c.post("/api/vinylmind/connect", json={"flow": "browser"}).json()
        page = c.get(account.browse(r["url"]))
        assert page.status_code == 200 and "Connected" in page.text, page.text
        st = c.get("/api/vinylmind").json()
        assert st["state"] == "active" and st["joined"]["via"] == "account"
        station_a = st["station_fingerprint"]
        by_fp = {s["fingerprint"]: s for s in hub.stations()}
        assert by_fp[station_a]["account"] == account.account and by_fp[station_a]["status"] == "active"

        # contribute; the hub combines, signs a candidate; the station verifies, checks and reports it. Without a
        # second opinion gc and gc_missing never vary (gc_missing is always 1, the specification's centre): the
        # contributions say so in `informative`, and the hub accepts and combines them
        docs = [row["payload"] for row in c.get("/api/vinylmind/preview").json()["profiles"]]
        names = [f["name"] for f in FEATURES["features"]]
        for doc in docs:
            inf = doc["kinds"]["click"]["informative"]
            assert not inf[names.index("gc")] and not inf[names.index("gc_missing")] and inf[names.index("amp_rel")]
        c.put("/api/vinylmind", json={"contribute": True, "use_model": True})
        r = c.post("/api/vinylmind/sync")
        assert r.status_code == 200, r.text
        assert r.json()["result"]["contributions"]["sent"] == 2
        hub.cli("trust", station_a, "1")                          # the reference without which a hub combines nothing
        out = hub.cli("combine")
        assert "new candidate" in out, out
        r = c.post("/api/vinylmind/sync").json()
        assert r["result"]["model"] == "new" and r["status"]["model"]["status"] == "candidate"
        assert r["status"]["prior"] is None                                       # a candidate is not adopted
        version = r["status"]["model"]["version"]
        assert str(version) in hub.cli("models")
        # the operator publishes it; the station checks it again and adopts it where it is not worse
        hub.cli("publish", str(version))
        r = c.post("/api/vinylmind/sync").json()
        assert r["result"]["model"] == "new" and r["status"]["model"]["status"] == "published"
        if r["status"]["model"]["adopted"]:
            assert r["status"]["prior"]["source"] == "server" and r["status"]["prior"]["ref"] == version
        # a withdrawn model is dropped
        hub.cli("withdraw", str(version), "-reason", "end-to-end test")
        r = c.post("/api/vinylmind/sync").json()
        assert r["status"]["prior"] is None
        # the operator revokes the station: refused from then on (leaving too), so it is disconnected here as well
        hub.cli("revoke", station_a)
        assert c.post("/api/vinylmind/sync").status_code == 502
        st = c.get("/api/vinylmind").json()
        assert st["state"] == "not_joined" and st["notice"]["code"] == "revoked" and st["station_fingerprint"] is None
        assert {s["fingerprint"]: s for s in hub.stations()}[station_a]["status"] == "revoked"

    # flow B: a device code, confirmed on another device
    app_b = _station(tmp_path, "b", 5)
    with TestClient(app_b) as remote:
        _set_server(remote, hub)
        r = remote.post("/api/vinylmind/connect", json={"flow": "device"})
        assert r.status_code == 200, r.text
        assert r.json()["status"]["connect"]["user_code"]
        deadline = time.time() + 20
        while time.time() < deadline and remote.get("/api/vinylmind").json()["state"] != "active":
            time.sleep(0.3)
        st = remote.get("/api/vinylmind").json()
        assert st["state"] == "active", st
        assert {s["fingerprint"]: s for s in hub.stations()}[st["station_fingerprint"]]["account"] == account.account

    # an invitation code of a hub operator, without an account
    app_c = _station(tmp_path, "c", 9)
    with TestClient(app_c, **LOCAL) as c:
        info = _set_server(c, hub)
        r = c.post("/api/vinylmind/join", json={"invitation": hub.invite()[1], "fingerprint": info["fingerprint"]})
        assert r.status_code == 200 and r.json()["state"] == "active", r.text
        st = r.json()
        assert {s["fingerprint"]: s for s in hub.stations()}[st["station_fingerprint"]]["account"] in (None, "")
        # leaving deletes the station on the hub
        assert c.post("/api/vinylmind/leave").json()["state"] == "not_joined"
        assert st["station_fingerprint"] not in {s["fingerprint"] for s in hub.stations()}


@pytest.mark.parametrize("case", ["no_binding", "other_station", "fingerprint"])
def test_sign_in_refused_by_the_real_hub(tmp_path, real, case):
    hub, account = real
    before = {s["fingerprint"] for s in hub.stations()}
    app = _station(tmp_path, case, 3)
    if case == "no_binding":
        account.omit_binding = True
    elif case == "other_station":
        account.bind_station = vinylmind.StationKey.generate(hub.alg).fingerprint
    else:
        account.server_fp = "SHA256:" + "A" * 43
    with TestClient(app, **LOCAL) as c:
        _set_server(c, hub)
        r = c.post("/api/vinylmind/connect", json={"flow": "browser"}).json()
        page = c.get(account.browse(r["url"]))
        assert page.status_code == 400
        expect = {"no_binding": "needs the confirmation", "other_station": "does not match",
                  "fingerprint": "another server"}[case]
        assert expect in page.text, page.text
        assert c.get("/api/vinylmind").json()["state"] == "not_joined"
    assert {s["fingerprint"] for s in hub.stations()} == before
    if case == "other_station":
        # the refused join did not use up the code: the station it is bound to can still join with it
        grant = account.issued[-1]
        key = vinylmind.StationKey.generate(hub.alg)
        good = account.binding(grant["invitation_id"], key.fingerprint)
        joined = vinylmind.Client(hub.url, key, hub.fp).join(grant["invitation"], good)
        assert joined["status"] == "active"


def _joined(c, hub) -> dict:
    info = _set_server(c, hub)
    r = c.post("/api/vinylmind/join", json={"invitation": hub.invite()[1], "fingerprint": info["fingerprint"]})
    assert r.status_code == 200 and r.json()["state"] == "active", r.text
    assert r.json()["joined"]["alg"] == hub.alg
    c.put("/api/vinylmind", json={"contribute": True, "use_model": True})
    r = c.post("/api/vinylmind/sync")
    assert r.status_code == 200 and r.json()["result"]["contributions"]["sent"] == 2, r.text
    hub.cli("trust", r.json()["status"]["station_fingerprint"], "1")
    return r.json()["status"]


def _moved(c, hub, before: dict) -> dict:
    """The next round of a station with an Ed25519 key: the same station with a new key, and nothing sent again."""
    r = c.post("/api/vinylmind/sync")
    assert r.status_code == 200, r.text
    st = r.json()["status"]
    assert r.json()["result"]["contributions"] == {"sent": 0, "withdrawn": 0, "waiting": False}
    assert st["state"] == "active" and st["joined"]["alg"] == "ML-DSA-87" and st["last_error"] is None
    assert st["joined"]["fingerprint"] == hub.fps["ML-DSA-87"]
    assert {k["alg"]: k["fingerprint"] for k in st["joined"]["fingerprints"]} == hub.fps
    [s] = hub.stations()
    assert s["fingerprint"] == before["station_fingerprint"] and s["key_fingerprint"] == st["station_fingerprint"]
    assert s["alg"] == "ML-DSA-87" and s["profiles"] == 2 and s["status"] == "active"
    assert [f.name.split(".", 1)[1] for f in _key_dir(c.app_).iterdir()] == ["mldsa.key"]
    return st


def _goes_on(c, hub):
    """Everything after the change is signed with the new keys: a model, a report, a withdrawal, leaving."""
    assert "new candidate" in hub.cli("combine")
    r = c.post("/api/vinylmind/sync").json()
    assert r["result"]["model"] == "new" and r["status"]["model"]["status"] == "candidate"
    hub.cli("publish", str(r["status"]["model"]["version"]))
    assert c.post("/api/vinylmind/sync").json()["status"]["model"]["status"] == "published"
    hub.cli("withdraw", str(r["status"]["model"]["version"]), "-reason", "test")
    assert c.post("/api/vinylmind/sync").json()["status"]["prior"] is None
    assert c.post("/api/vinylmind/leave").json()["state"] == "not_joined"
    assert hub.stations() == []


@pytest.mark.parametrize("real", ["ML-DSA-87"], indirect=True)
def test_station_without_mldsa_gets_it(tmp_path, real, monkeypatch):
    """A station joins with Ed25519, because its installation has nothing else, and moves once it has."""
    hub, _ = real
    app = _station(tmp_path, "late", 1)
    with TestClient(app, **LOCAL) as c:
        c.app_ = app
        monkeypatch.setattr(signatures, "available", lambda alg: alg == "EdDSA")
        monkeypatch.setattr(hub, "alg", "EdDSA")
        monkeypatch.setattr(hub, "fp", hub.fps["EdDSA"])
        before = _joined(c, hub)
        assert before["signature_note"]
        # the operator admits only stations with the new keys: this one stays
        hub.stop()
        hub.setting("signatures", 'ed25519 = "existing"')
        hub.start(BIN)
        assert c.post("/api/vinylmind/sync").status_code == 200
        monkeypatch.undo()
        _moved(c, hub, before)
        _goes_on(c, hub)


@pytest.mark.parametrize("mode", ["existing", "off"])
def test_sign_in_while_ed25519_ends(tmp_path, real, mode):
    """An account service with a key of either algorithm, and a hub that admits no Ed25519 stations any more."""
    hub, account = real
    hub.stop()
    hub.setting("signatures", f'ed25519 = "{mode}"')
    hub.start(BIN)
    app = _station(tmp_path, mode, 1)
    with TestClient(app, **LOCAL) as c:
        _set_server(c, hub)
        r = c.post("/api/vinylmind/connect", json={"flow": "browser"}).json()
        page = c.get(account.browse(r["url"]))
        assert page.status_code == 200, page.text
        st = c.get("/api/vinylmind").json()
        assert st["state"] == "active" and st["joined"]["alg"] == "ML-DSA-87"
        assert account.issued[-1]["server_fingerprint"] == hub.fps["EdDSA"]
        c.put("/api/vinylmind", json={"contribute": True})
        assert c.post("/api/vinylmind/sync").json()["result"]["contributions"]["sent"] == 2
        assert {s["alg"] for s in hub.stations()} == {"ML-DSA-87"}


@pytest.mark.skipif(not OLD_BIN, reason="VINYL_MIND_BIN_OLD does not name a hub from before version 0.2")
def test_update_of_the_real_hub(tmp_path):
    """The station joins a hub that knows only Ed25519 and uses its model; the hub is updated on the same data."""
    if not signatures.available("ML-DSA-87"):
        pytest.skip("no ML-DSA-87 on this computer")
    hub = RealHub(tmp_path / "hub", "https://127.0.0.1/connect/", vinylmind.b64u(
        signatures.PrivateKey.generate("EdDSA").public_raw), OLD_BIN)
    try:
        assert hub.alg == "EdDSA"
        app = _station(tmp_path, "update", 1)
        with TestClient(app, **LOCAL) as c:
            c.app_ = app
            before = _joined(c, hub)
            hub.cli("combine")
            version = c.post("/api/vinylmind/sync").json()["status"]["model"]["version"]
            hub.cli("publish", str(version))
            before = c.post("/api/vinylmind/sync").json()["status"]
            assert before["model"]["status"] == "published" and before["signature_note"] is None
            old = hub.fps["EdDSA"]
            hub.stop()
            hub.start(BIN)
            assert hub.fps["EdDSA"] == old and hub.alg == "ML-DSA-87"
            st = _moved(c, hub, before)
            # the model from before the update, signed anew by the hub, is the same one here
            assert st["model"] == before["model"] and st["prior"] == before["prior"]
            hub.cli("withdraw", str(version), "-reason", "test")
            assert c.post("/api/vinylmind/sync").json()["status"]["prior"] is None
            assert c.post("/api/vinylmind/leave").json()["state"] == "not_joined"
    finally:
        hub.stop()
