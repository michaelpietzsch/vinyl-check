"""The two kinds of signing keys Vinyl-Mind knows (spec/signing.md of the hub), behind one small interface.

- **ML-DSA-87** (FIPS 204, JOSE name of RFC 9964): what a quantum computer does not break. Every new key.
- **EdDSA** (Ed25519): the keys of stations and hubs from before.

Ed25519 always comes from the package `cryptography`. ML-DSA comes from there as well where it has it (version 48 and
later: every installation with pip, the desktop apps); a Debian or Raspberry Pi OS with an older `python3-cryptography`
has it in its own OpenSSL (3.5 and later), which this module then calls directly. Either way it is tried once against a
known key before it is used, so a library that only looks right counts as missing. Where neither is there,
`available(MLDSA87)` is False, the station goes on with Ed25519 as long as the hub accepts it, and `missing_reason()`
says what is needed.

A private key of ML-DSA is kept as its 32-byte seed (PKCS #8, the form of RFC 9881 with the seed alone), never as the
expanded key. Signatures use the empty context, as JOSE demands; what separates one kind of message from another is in
the message itself.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import logging
import re
import secrets
import sys

try:
    import ctypes
except (ImportError, MemoryError):             # left out of a small Python, or refused by a sandbox: then without OpenSSL
    ctypes = None

from cryptography import __version__ as CRYPTOGRAPHY
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

log = logging.getLogger("vinylcheck.signatures")

EDDSA = "EdDSA"
MLDSA87 = "ML-DSA-87"
ALGORITHMS = (MLDSA87, EDDSA)                   # the strongest first: what a station takes when a hub offers both

SEED_BYTES = 32                                 # of both algorithms
PUBLIC_BYTES = {EDDSA: 32, MLDSA87: 2592}
SIGNATURE_BYTES = {EDDSA: 64, MLDSA87: 4627}

# PKCS #8 of an ML-DSA-87 key as its seed: version 0, id-ml-dsa-87 (2.16.840.1.101.3.4.3.19), OCTET STRING { [0] seed }
_MLDSA87_PKCS8 = bytes.fromhex("3034020100300b0609608648016503040313" "04228020")
# The public key that belongs to the seed 00 01 02 … 1f, as SHA-256: the check every implementation has to pass
_KNOWN_SEED = bytes(range(SEED_BYTES))
_KNOWN_PUBLIC_SHA256 = "91dc389cfaa01470b7f66eee45a4ae9026d154817c754dfe22298b3fa241ffcd"


class Unavailable(RuntimeError):
    """This installation cannot do the algorithm (see missing_reason())."""


# ─── ML-DSA-87, two implementations ────────────────────────────────────────────────────────────────────────────────

class _Package:
    """ML-DSA from the package `cryptography`."""

    name = "cryptography"

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import mldsa
        self._private, self._public = mldsa.MLDSA87PrivateKey, mldsa.MLDSA87PublicKey

    def public(self, seed: bytes) -> bytes:
        return self._private.from_seed_bytes(seed).public_key().public_bytes_raw()

    def sign(self, seed: bytes, message: bytes) -> bytes:
        return self._private.from_seed_bytes(seed).sign(message)

    def verify(self, public: bytes, signature: bytes, message: bytes) -> bool:
        try:
            self._public.from_public_bytes(public).verify(signature, message)
        except (InvalidSignature, ValueError):
            return False
        return True


class _OpenSSL:
    """ML-DSA from the system's OpenSSL (3.5 and later) through its stable C interface. Only on Linux: there the
    library is the distribution's own and kept up to date with it. Nothing of a key outlives a call."""

    name = "OpenSSL"

    def __init__(self):
        if not sys.platform.startswith("linux"):
            raise OSError("only the system library of a Linux distribution is used")
        if ctypes is None:
            raise OSError("no ctypes")
        lib = ctypes.CDLL("libcrypto.so.3")
        ptr, size, integer, chars = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_char_p
        for name, result, arguments in (
                ("d2i_AutoPrivateKey", ptr, (ptr, ctypes.POINTER(chars), ctypes.c_long)),
                ("EVP_PKEY_new_raw_public_key_ex", ptr, (ptr, chars, chars, chars, size)),
                ("EVP_PKEY_get_raw_public_key", integer, (ptr, ptr, ctypes.POINTER(size))),
                ("EVP_PKEY_is_a", integer, (ptr, chars)),
                ("EVP_PKEY_free", None, (ptr,)),
                ("EVP_MD_CTX_new", ptr, ()),
                ("EVP_MD_CTX_free", None, (ptr,)),
                ("EVP_DigestSignInit_ex", integer, (ptr, ptr, chars, ptr, chars, ptr, ptr)),
                ("EVP_DigestSign", integer, (ptr, ptr, ctypes.POINTER(size), chars, size)),
                ("EVP_DigestVerifyInit_ex", integer, (ptr, ptr, chars, ptr, chars, ptr, ptr)),
                ("EVP_DigestVerify", integer, (ptr, chars, size, chars, size)),
                ("ERR_clear_error", None, ())):
            f = getattr(lib, name)                      # AttributeError: an OpenSSL before 3.0
            f.restype, f.argtypes = result, arguments
        self._lib = lib

    def _load(self, seed: bytes):
        der = _MLDSA87_PKCS8 + seed
        pkey = self._lib.d2i_AutoPrivateKey(None, ctypes.byref(ctypes.c_char_p(der)), len(der))
        if not pkey:
            raise ValueError("OpenSSL does not read an ML-DSA-87 key")
        return pkey

    def _done(self, pkey, ctx=None) -> None:
        """Free what a call made, and leave no error behind: Python's own ssl module reads the same queue."""
        if ctx:
            self._lib.EVP_MD_CTX_free(ctx)
        if pkey:
            self._lib.EVP_PKEY_free(pkey)
        self._lib.ERR_clear_error()

    def public(self, seed: bytes) -> bytes:
        pkey = None
        try:
            pkey = self._load(seed)
            n = ctypes.c_size_t(PUBLIC_BYTES[MLDSA87])
            out = ctypes.create_string_buffer(n.value)
            if not self._lib.EVP_PKEY_is_a(pkey, MLDSA87.encode()) \
                    or self._lib.EVP_PKEY_get_raw_public_key(pkey, out, ctypes.byref(n)) != 1 \
                    or n.value != PUBLIC_BYTES[MLDSA87]:
                raise ValueError("OpenSSL gave no ML-DSA-87 public key")
            return out.raw
        finally:
            self._done(pkey)

    def sign(self, seed: bytes, message: bytes) -> bytes:
        pkey = ctx = None
        try:
            pkey, ctx = self._load(seed), self._lib.EVP_MD_CTX_new()
            n = ctypes.c_size_t(SIGNATURE_BYTES[MLDSA87])
            out = ctypes.create_string_buffer(n.value)
            if not ctx or self._lib.EVP_DigestSignInit_ex(ctx, None, None, None, None, pkey, None) != 1 \
                    or self._lib.EVP_DigestSign(ctx, out, ctypes.byref(n), message, len(message)) != 1 \
                    or n.value != SIGNATURE_BYTES[MLDSA87]:
                raise ValueError("OpenSSL did not sign with ML-DSA-87")
            return out.raw
        finally:
            self._done(pkey, ctx)

    def verify(self, public: bytes, signature: bytes, message: bytes) -> bool:
        pkey = ctx = None
        try:
            pkey = self._lib.EVP_PKEY_new_raw_public_key_ex(None, MLDSA87.encode(), None, public, len(public))
            ctx = self._lib.EVP_MD_CTX_new()
            return bool(pkey and ctx
                        and self._lib.EVP_DigestVerifyInit_ex(ctx, None, None, None, None, pkey, None) == 1
                        and self._lib.EVP_DigestVerify(ctx, signature, len(signature), message, len(message)) == 1)
        finally:
            self._done(pkey, ctx)


def _works(impl) -> bool:
    """The known key comes out, a signature verifies, and a changed message or signature does not."""
    public = impl.public(_KNOWN_SEED)
    if hashlib.sha256(public).hexdigest() != _KNOWN_PUBLIC_SHA256:
        return False
    signature = impl.sign(_KNOWN_SEED, b"vinyl-check")
    flipped = bytes([signature[0] ^ 1]) + signature[1:]
    return len(signature) == SIGNATURE_BYTES[MLDSA87] and impl.verify(public, signature, b"vinyl-check") \
        and not impl.verify(public, signature, b"vinyl-chock") and not impl.verify(public, flipped, b"vinyl-check")


@functools.lru_cache(maxsize=1)
def _mldsa():
    """The implementation of ML-DSA-87 that works here, or None. Looked for once per process."""
    for candidate in (_Package, _OpenSSL):
        try:
            impl = candidate()
            if _works(impl):
                log.debug("ML-DSA-87 comes from %s", impl.name)
                return impl
            log.warning("ML-DSA-87 from %s gives wrong results and is not used", candidate.name)
        except (ImportError, AttributeError, OSError, MemoryError, ValueError, UnsupportedAlgorithm) as e:
            log.debug("no ML-DSA-87 from %s: %s", candidate.name, e)
    return None


def available(alg: str) -> bool:
    """Can this installation sign and verify with the algorithm?"""
    return alg == EDDSA or (alg == MLDSA87 and _mldsa() is not None)


def implementation() -> str | None:
    """Where ML-DSA-87 comes from ("cryptography" or "OpenSSL"), or None."""
    impl = _mldsa()
    return impl.name if impl else None


def missing_reason() -> str:
    """What an installation without ML-DSA needs, for a log line (English)."""
    return f"ML-DSA-87 needs cryptography 48 or later (here: {CRYPTOGRAPHY}), or on Linux OpenSSL 3.5 or later"


def _need_mldsa():
    impl = _mldsa()
    if impl is None:
        raise Unavailable(missing_reason())
    return impl


# ─── Keys ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def check_public(alg: str, raw: bytes) -> None:
    """Raise ValueError unless `raw` can be a public key of the algorithm. For ML-DSA-87 every string of the right
    length is one."""
    if alg not in PUBLIC_BYTES or len(raw) != PUBLIC_BYTES[alg]:
        raise ValueError(f"not a public key for {alg}")
    if alg == EDDSA:
        Ed25519PublicKey.from_public_bytes(raw)


def verify(alg: str, public: bytes, signature: bytes, message: bytes) -> bool:
    """Is this the key's signature of the message? `alg` is the algorithm recorded with the key, never one that the
    message names. Raises Unavailable if this installation cannot tell."""
    if len(public) != PUBLIC_BYTES.get(alg) or len(signature) != SIGNATURE_BYTES[alg]:
        return False
    if alg == MLDSA87:
        return _need_mldsa().verify(public, signature, message)
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True


class PrivateKey:
    """A signing key of either algorithm, from its seed. repr shows nothing of it."""

    def __init__(self, alg: str, seed: bytes):
        if len(seed) != SEED_BYTES:
            raise ValueError("a seed has 32 bytes")
        self.alg, self._seed = alg, bytes(seed)
        if alg == EDDSA:
            self._ed = Ed25519PrivateKey.from_private_bytes(self._seed)
            self.public_raw = self._ed.public_key().public_bytes(serialization.Encoding.Raw,
                                                                 serialization.PublicFormat.Raw)
        elif alg == MLDSA87:
            self.public_raw = _need_mldsa().public(self._seed)
        else:
            raise ValueError(f"unknown algorithm {alg}")

    def __repr__(self) -> str:
        return f"PrivateKey({self.alg})"

    @classmethod
    def generate(cls, alg: str) -> PrivateKey:
        return cls(alg, secrets.token_bytes(SEED_BYTES))

    def sign(self, message: bytes) -> bytes:
        if self.alg == EDDSA:
            return self._ed.sign(message)
        return _need_mldsa().sign(self._seed, message)

    def pem(self) -> bytes:
        """PKCS #8 in PEM, not encrypted: what goes into the key file."""
        if self.alg == EDDSA:
            return self._ed.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption())
        text = base64.b64encode(_MLDSA87_PKCS8 + self._seed).decode("ascii")
        lines = [text[i:i + 64] for i in range(0, len(text), 64)]
        return "\n".join(("-----BEGIN PRIVATE KEY-----", *lines, "-----END PRIVATE KEY-----", "")).encode("ascii")

    @classmethod
    def from_pem(cls, pem: bytes) -> PrivateKey:
        """The key of a PKCS #8 file. ValueError if it holds anything but an Ed25519 key or the seed of an ML-DSA-87
        key; Unavailable if it holds the latter and this installation cannot use it."""
        m = re.fullmatch(rb"\s*-----BEGIN PRIVATE KEY-----([A-Za-z0-9+/=\s]+)-----END PRIVATE KEY-----\s*", pem)
        if m:
            try:
                der = base64.b64decode(b"".join(m.group(1).split()), validate=True)
            except ValueError:
                raise ValueError("not a PEM key") from None
            if der.startswith(_MLDSA87_PKCS8) and len(der) == len(_MLDSA87_PKCS8) + SEED_BYTES:
                return cls(MLDSA87, der[len(_MLDSA87_PKCS8):])
        try:
            key = serialization.load_pem_private_key(pem, password=None)
        except (TypeError, UnsupportedAlgorithm) as e:  # encrypted, or a kind of key this version does not know
            raise ValueError(str(e)) from None
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("neither an Ed25519 key nor the seed of an ML-DSA-87 key")
        return cls(EDDSA, key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                            serialization.NoEncryption()))
