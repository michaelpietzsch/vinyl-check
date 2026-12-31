"""The signing keys (vinylcheck/signatures.py) against the hub's test vectors (tests/vinyl_mind_spec), with every
implementation of ML-DSA-87 that this computer has."""

import base64
import hashlib
import json
import threading
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from vinylcheck import signatures, vinylmind

VECTORS = json.loads((Path(__file__).parent / "vinyl_mind_spec" / "signing-vectors.json").read_text())
SERVER = {k["alg"]: k for k in VECTORS["server_keys"]}
EDDSA, MLDSA87 = signatures.EDDSA, signatures.MLDSA87


def _implementations():
    """Every implementation of ML-DSA-87 here, not only the one in use."""
    found = []
    for kind in (signatures._Package, signatures._OpenSSL):
        try:
            impl = kind()
            impl.public(bytes(32))
        except Exception:  # noqa: BLE001 — not on this computer
            continue
        found.append(impl)
    return found


@pytest.fixture(params=["cryptography", "OpenSSL"])
def mldsa(request, monkeypatch):
    impl = next((i for i in _implementations() if i.name == request.param), None)
    if impl is None:
        pytest.skip(f"no ML-DSA-87 from {request.param} on this computer")
    monkeypatch.setattr(signatures, "_mldsa", lambda: impl)
    return impl


def _vector(alg: str) -> dict:
    return next(r for r in VECTORS["requests"] if r["alg"] == alg)


def _check(alg: str) -> None:
    v = _vector(alg)
    key = signatures.PrivateKey(alg, vinylmind.unb64u(v["seed"]))
    assert key.public_raw == vinylmind.unb64u(v["public_key"]) and vinylmind.fingerprint(key.public_raw) == v["fingerprint"]
    message, given = v["message"].encode(), vinylmind.unb64u(v["signature"])
    assert signatures.verify(alg, key.public_raw, given, message)
    assert signatures.verify(alg, key.public_raw, key.sign(message), message)
    # anything else does not verify, and nothing raises
    assert not signatures.verify(alg, key.public_raw, given, message + b" ")
    assert not signatures.verify(alg, key.public_raw, given[:-1] + bytes([given[-1] ^ 1]), message)
    assert not signatures.verify(alg, key.public_raw, given[:-1], message)
    assert not signatures.verify(alg, key.public_raw, b"", message)
    assert not signatures.verify(alg, key.public_raw[:-1], given, message)
    other = signatures.PrivateKey.generate(alg)
    assert not signatures.verify(alg, other.public_raw, given, message)
    # the file: exactly the hub's PKCS #8, and back
    pem = key.pem()
    assert base64.b64decode(b"".join(pem.splitlines()[1:-1])) == vinylmind.unb64u(v["pkcs8"])
    again = signatures.PrivateKey.from_pem(pem)
    assert (again.alg, again.public_raw) == (alg, key.public_raw)
    assert repr(key) == f"PrivateKey({alg})"


def test_ed25519_vectors():
    _check(EDDSA)


def test_mldsa_vectors(mldsa):
    _check(MLDSA87)
    assert signatures.available(MLDSA87) and signatures.implementation() == mldsa.name


def test_the_messages_are_the_hubs(mldsa):
    """The station builds the same eight lines as the hub, for the same input."""
    for v in VECTORS["requests"]:
        prefix, server, method, target, _, ts, nonce, key_fp = v["message"].split("\n")
        message = vinylmind.request_message(v["alg"], server, method, target, v["body"].encode(), ts, nonce, key_fp)
        assert message.decode() == v["message"] and server == SERVER[v["alg"]]["fingerprint"]
    ed, ml = _vector(EDDSA), _vector(MLDSA87)
    change = VECTORS["move_key"]
    _, server_fp, old_fp, new_fp = change["message"].split("\n")
    assert (server_fp, old_fp, new_fp) == (SERVER[MLDSA87]["fingerprint"], ed["fingerprint"], ml["fingerprint"])
    message = vinylmind.key_change_message(server_fp, old_fp, new_fp)
    assert message.decode() == change["message"]
    assert signatures.verify(MLDSA87, vinylmind.unb64u(ml["public_key"]), vinylmind.unb64u(change["proof"]), message)


def test_the_hubs_succession():
    old, new = (vinylmind.unb64u(SERVER[a]["public_key"]) for a in (EDDSA, MLDSA87))
    assert vinylmind.verify_succession(VECTORS["succession"], old, vinylmind.fingerprint(new))
    assert not vinylmind.verify_succession(VECTORS["succession"], old, vinylmind.fingerprint(old))
    assert not vinylmind.verify_succession(VECTORS["succession"], bytes(32), vinylmind.fingerprint(new))


def test_implementations_agree(monkeypatch):
    impls = _implementations()
    if len(impls) < 2:
        pytest.skip("only one implementation of ML-DSA-87 on this computer")
    a, b = impls
    seed = bytes(range(100, 132))
    assert a.public(seed) == b.public(seed)
    assert b.verify(a.public(seed), a.sign(seed, b"m"), b"m") and a.verify(b.public(seed), b.sign(seed, b"m"), b"m")


def test_threads(mldsa):
    """The web server's threads and the background round sign at the same time."""
    key, bad = signatures.PrivateKey.generate(MLDSA87), []

    def work(n: int) -> None:
        for i in range(20):
            m = b"%d/%d" % (n, i)
            if not signatures.verify(MLDSA87, key.public_raw, key.sign(m), m) \
                    or signatures.verify(MLDSA87, key.public_raw, key.sign(m), b"x"):
                bad.append(m)
    ts = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not bad


def test_key_files_that_are_none_of_ours():
    p256 = ec.generate_private_key(ec.SECP256R1())
    encrypted = Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                           serialization.BestAvailableEncryption(b"x"))
    cases = [b"", b"nothing", encrypted, b"-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n",
             b"-----BEGIN PRIVATE KEY-----\n!!\n-----END PRIVATE KEY-----\n",
             p256.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())]
    for pem in cases:
        with pytest.raises(ValueError):
            signatures.PrivateKey.from_pem(pem)
    with pytest.raises(ValueError):
        signatures.PrivateKey(EDDSA, bytes(31))
    with pytest.raises(ValueError):
        signatures.PrivateKey("RS256", bytes(32))
    for alg, raw in ((EDDSA, bytes(31)), (MLDSA87, bytes(2591)), ("RS256", bytes(32))):
        with pytest.raises(ValueError):
            signatures.check_public(alg, raw)


def test_without_mldsa(monkeypatch):
    """Ed25519 goes on, everything about ML-DSA says what is missing, and its key file counts as unusable, not as
    broken."""
    monkeypatch.setattr(signatures, "_mldsa", lambda: None)
    assert signatures.available(EDDSA) and not signatures.available(MLDSA87) and signatures.implementation() is None
    _check(EDDSA)
    v = _vector(MLDSA87)
    der = base64.b64encode(vinylmind.unb64u(v["pkcs8"]))
    with pytest.raises(signatures.Unavailable, match="cryptography 48"):
        signatures.PrivateKey.from_pem(b"-----BEGIN PRIVATE KEY-----\n" + der + b"\n-----END PRIVATE KEY-----\n")
    with pytest.raises(signatures.Unavailable):
        signatures.verify(MLDSA87, vinylmind.unb64u(v["public_key"]), vinylmind.unb64u(v["signature"]), b"")


def test_without_ctypes(monkeypatch):
    """A sandbox may refuse it; that is no reason not to start."""
    monkeypatch.setattr(signatures, "ctypes", None)
    monkeypatch.setattr(signatures.sys, "platform", "linux")
    with pytest.raises(OSError, match="no ctypes"):
        signatures._OpenSSL()


def test_a_library_that_only_looks_right_is_not_used(monkeypatch):
    class Wrong:
        name = "wrong"

        def public(self, seed):
            return bytes(2592)

        def sign(self, seed, message):
            return bytes(4627)

        def verify(self, public, signature, message):
            return True

    class Yes(Wrong):
        """The right key, but every signature is fine."""
        def public(self, seed):
            return vinylmind.unb64u(_vector(MLDSA87)["public_key"]) if seed != signatures._KNOWN_SEED else known

    known = b""
    impls = _implementations()
    if impls:
        known = impls[0].public(signatures._KNOWN_SEED)
        assert hashlib.sha256(known).hexdigest() == signatures._KNOWN_PUBLIC_SHA256 and signatures._works(impls[0])
        assert not signatures._works(Yes())
    assert not signatures._works(Wrong())
    signatures._mldsa.cache_clear()
    monkeypatch.setattr(signatures, "_Package", Wrong)
    monkeypatch.setattr(signatures, "_OpenSSL", Wrong)
    try:
        assert not signatures.available(MLDSA87)
    finally:
        signatures._mldsa.cache_clear()
