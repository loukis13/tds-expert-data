#!/usr/bin/env python3
"""
TDS Expert data lock in plain Python (standard library only, no packages to install).

The same format as tds-expert-app/shared/tdscrypto.mjs, which the app uses to open the data:
an ephemeral X25519 key pair per file, HKDF-SHA256 over the shared secret (salt = ephemeral public key + app public
key, info "tds-expert data v1"), AES-256-GCM over the gzipped JSON, with "tds-expert|v|kind|version" as associated
data. Sealing needs only the app's PUBLIC key (tools/public-key.txt): it can lock data but never open it.

  python tools/tdsseal.py --selftest     checks the building blocks against their published test vectors
"""
import base64
import gzip
import hashlib
import hmac
import json
import os
import unicodedata

# ---------------------------------------------------------------- X25519 (RFC 7748)
_P = 2 ** 255 - 19
_A24 = 121665


def x25519(k: bytes, u: bytes) -> bytes:
    k = bytearray(k)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    kn = int.from_bytes(k, "little")
    x1 = int.from_bytes(u, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        kt = (kn >> t) & 1
        swap ^= kt
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = kt
        a = (x2 + z2) % _P
        aa = a * a % _P
        b = (x2 - z2) % _P
        bb = b * b % _P
        e = (aa - bb) % _P
        c = (x3 + z3) % _P
        d = (x3 - z3) % _P
        da = d * a % _P
        cb = c * b % _P
        x3 = (da + cb) ** 2 % _P
        z3 = x1 * (da - cb) ** 2 % _P
        x2 = aa * bb % _P
        z2 = e * (aa + _A24 * e) % _P
    if swap:
        x2, x3, z2, z3 = x3, x2, z3, z2
    return (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, "little")


BASE_POINT = (9).to_bytes(32, "little")


def public_key(sk: bytes) -> bytes:
    return x25519(sk, BASE_POINT)


# ---------------------------------------------------------------- HKDF-SHA256 (RFC 5869)
def hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int = 32) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    okm, t, i = b"", b"", 1
    while len(okm) < length:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        okm += t
        i += 1
    return okm[:length]


# ---------------------------------------------------------------- AES (FIPS-197), encryption direction only
def _rotl8(x, s):
    return ((x << s) | (x >> (8 - s))) & 0xFF


def _make_sbox():
    s = [0] * 256
    p = q = 1
    while True:
        p = (p ^ (p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF        # p * 3
        q = (q ^ (q << 1)) & 0xFF                                    # q / 3
        q = (q ^ (q << 2)) & 0xFF
        q = (q ^ (q << 4)) & 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ _rotl8(q, 1) ^ _rotl8(q, 2) ^ _rotl8(q, 3) ^ _rotl8(q, 4)
        s[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    s[0] = 0x63
    return s


_SBOX = _make_sbox()


def _xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1)


def _expand_key(key: bytes):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [_SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xtime(rcon)
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([a ^ b for a, b in zip(w[i - nk], t)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(nr + 1)]


def _encrypt_block(rk, block: bytes) -> bytes:
    s = [b ^ k for b, k in zip(block, rk[0])]
    nr = len(rk) - 1
    for rnd in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [s[(i % 4) + 4 * (((i // 4) + (i % 4)) % 4)] for i in range(16)]   # rows shifted, state by columns
        if rnd != nr:
            t = []
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                b = [_xtime(x) for x in a]
                t += [b[0] ^ a[1] ^ b[1] ^ a[2] ^ a[3],
                      a[0] ^ b[1] ^ a[2] ^ b[2] ^ a[3],
                      a[0] ^ a[1] ^ b[2] ^ a[3] ^ b[3],
                      a[0] ^ b[0] ^ a[1] ^ a[2] ^ b[3]]
            s = t
        s = [b ^ k for b, k in zip(s, rk[rnd])]
    return bytes(s)


# ---------------------------------------------------------------- AES-GCM (NIST SP 800-38D), 96-bit nonces, 128-bit tags
_R = 0xE1 << 120


def _gmul(x: int, y: int) -> int:
    z, v = 0, y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        v = (v >> 1) ^ _R if v & 1 else v >> 1
    return z


def _ghash(h: int, aad: bytes, ct: bytes) -> int:
    y = 0
    for data in (aad, ct):
        for i in range(0, len(data), 16):
            y = _gmul(y ^ int.from_bytes(data[i:i + 16].ljust(16, b"\0"), "big"), h)
    return _gmul(y ^ (((len(aad) * 8) << 64) | (len(ct) * 8)), h)


def _gcm_ctr(rk, nonce: bytes, data: bytes) -> bytes:
    out = bytearray()
    ctr = 1
    for i in range(0, len(data), 16):
        ctr = (ctr + 1) & 0xFFFFFFFF
        ks = _encrypt_block(rk, nonce + ctr.to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
    return bytes(out)


def gcm_encrypt(key: bytes, nonce: bytes, aad: bytes, plain: bytes) -> bytes:
    assert len(nonce) == 12
    rk = _expand_key(key)
    h = int.from_bytes(_encrypt_block(rk, bytes(16)), "big")
    ct = _gcm_ctr(rk, nonce, plain)
    tag = int.from_bytes(_encrypt_block(rk, nonce + b"\0\0\0\1"), "big") ^ _ghash(h, aad, ct)
    return ct + tag.to_bytes(16, "big")


def gcm_decrypt(key: bytes, nonce: bytes, aad: bytes, sealed: bytes) -> bytes:
    rk = _expand_key(key)
    ct, tag = sealed[:-16], sealed[-16:]
    h = int.from_bytes(_encrypt_block(rk, bytes(16)), "big")
    want = int.from_bytes(_encrypt_block(rk, nonce + b"\0\0\0\1"), "big") ^ _ghash(h, aad, ct)
    if not hmac.compare_digest(want.to_bytes(16, "big"), tag):
        raise ValueError("authentication failed")
    return _gcm_ctr(rk, nonce, ct)


# ---------------------------------------------------------------- the TDS Expert format
INFO = b"tds-expert data v1"
ALG = "x25519-hkdf-sha256-aes256gcm"


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _aad(env) -> bytes:
    return f"tds-expert|{env['v']}|{env['kind']}|{env['version']}".encode("utf-8")


def seal(public_key_b64: str, kind: str, version: str, obj) -> dict:
    pk = base64.b64decode(public_key_b64)
    esk = os.urandom(32)
    epk = public_key(esk)
    key = hkdf_sha256(x25519(esk, pk), epk + pk, INFO, 32)
    nonce = os.urandom(12)
    env = {"v": 1, "kind": kind, "version": version, "alg": ALG, "epk": b64(epk), "nonce": b64(nonce)}
    plain = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    env["ct"] = b64(gcm_encrypt(key, nonce, _aad(env), plain))
    return env


def unseal(secret_key: bytes, env: dict):
    """only for tests: the app opens the data with its own key"""
    pk = public_key(secret_key)
    epk = base64.b64decode(env["epk"])
    key = hkdf_sha256(x25519(secret_key, epk), epk + pk, INFO, 32)
    plain = gcm_decrypt(key, base64.b64decode(env["nonce"]), _aad(env), base64.b64decode(env["ct"]))
    return json.loads(gzip.decompress(plain).decode("utf-8"))


def make_keybox(password: str, secret_key: bytes, n=32768, r=8, p=1) -> dict:
    """only for test builds: the real keybox was made once with the real password"""
    salt, nonce = os.urandom(16), os.urandom(12)
    kek = hashlib.scrypt(unicodedata.normalize("NFKC", password).encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=2 ** 27)
    ct = gcm_encrypt(kek, nonce, b"tds-expert keybox v1", secret_key)
    return {"v": 1, "kdf": "scrypt", "N": n, "r": r, "p": p, "salt": b64(salt), "nonce": b64(nonce), "ct": b64(ct)}


def _selftest():
    h = bytes.fromhex
    # FIPS-197 C.3: AES-256
    rk = _expand_key(bytes(range(32)))
    assert _encrypt_block(rk, h("00112233445566778899aabbccddeeff")) == h("8ea2b7ca516745bfeafc49904b496089"), "AES-256"
    # GCM spec test cases 13 and 14: AES-256, zero key and nonce
    assert gcm_encrypt(bytes(32), bytes(12), b"", b"") == h("530f8afbc74536b9a963b4f1c4cb738b"), "GCM 13"
    assert gcm_encrypt(bytes(32), bytes(12), b"", bytes(16)) == h("cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919"), "GCM 14"
    # RFC 7748 5.2 (first vector) and 6.1 (Alice's public key)
    assert x25519(h("a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4"),
                  h("e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c")) == h("c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552"), "X25519"
    assert public_key(h("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")) == h("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"), "X25519 public key"
    # RFC 5869 A.1
    assert hkdf_sha256(bytes([0x0b]) * 22, bytes(range(13)), bytes(range(0xf0, 0xfa)), 42) == h(
        "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"), "HKDF"
    # round trip
    sk = os.urandom(32)
    obj = {"x": "Ιωάννινα ± 0.3", "n": [1, 2, 3]}
    assert unseal(sk, seal(b64(public_key(sk)), "changes", "2026-01-01T00:00:00Z", obj)) == obj, "round trip"
    print("self-test passed: AES-256, AES-GCM, X25519, HKDF and a sealed round trip")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print(__doc__)
