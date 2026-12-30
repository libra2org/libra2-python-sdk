"""ALink 0.5, 0.6 and 0.7 loopback mTLS transport. Uses PyNaCl.
The service supervisor owns authorization and the durable request journal.
"""

import hashlib
import json
import re
import secrets
import socket
import ssl
import sys
import time
from pathlib import Path

from nacl.signing import SigningKey, VerifyKey

VERSION = "0.5.0"
BOUND = 65536


def require(ok, reason="invalid ALink frame"):
    if not ok:
        raise ValueError(reason)


def profile(c):
    # Version is a local policy decision. Never retry at a weaker version.
    v = c.get("alink", VERSION)
    require(v in (VERSION, "0.6.0", "0.7.0"), "unsupported ALink profile")
    return v


def encode(obj):
    def check(v, n):
        require(n <= 32)
        if type(v) is dict:
            for k, x in v.items():
                check(k, n + 1)
                check(x, n + 1)
        elif type(v) is list:
            for x in v:
                check(x, n + 1)
        elif type(v) is str:
            require(v.isascii() and v.isprintable())
        else:
            require(type(v) is int and 0 <= v < 2**53)

    check(obj, 0)
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def decode(data):
    require(0 < len(data) < BOUND)
    value = json.loads(data)
    require(data == encode(value), "non-canonical message")
    return value


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def sign(sk, body):
    return dict(body=body, signature=sk.sign(encode(body)).signature.hex())


def verify(packet, pk):
    require(type(packet) is dict and set(packet) == {"body", "signature"})
    require(re.fullmatch("[a-f0-9]{128}", packet["signature"]))
    VerifyKey(bytes.fromhex(pk)).verify(
        encode(packet["body"]), bytes.fromhex(packet["signature"])
    )
    return packet["body"]


def config(d):
    return decode((d / "config.json").read_bytes()), SigningKey(
        (d / "signer").read_bytes()
    )


def context(d, server):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(d / "certificate.pem", d / "tls.pem")
    ctx.load_verify_locations(cadata=(d / "ca.der").read_bytes())
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def request(c, k, peer, method, params):
    return sign(
        k,
        dict(
            version=profile(c),
            domain=c["domain"],
            actor=c["actor"],
            to=peer,
            method=method,
            params=params,
            id=secrets.token_hex(16),
            expires=int(time.time()) + 120,
        ),
    )


def validate(packet, c, cert):
    b = packet["body"]
    p = c["peers"][b["actor"]]
    require(p["cert"] == cert and b["to"] == c["actor"])
    verify(packet, p["key"])
    require(set(b) == set("actor domain expires id method params to version".split()))
    require(
        b["domain"] == c["domain"]
        and b["version"] == profile(c)
        and re.fullmatch("[0-9a-f]{32}", b["id"])
    )
    now = int(time.time())
    require(now < b["expires"] <= now + 120)
    return b


def result(c, k, req, value):
    return sign(
        k,
        dict(
            version=profile(c),
            domain=c["domain"],
            actor=c["actor"],
            request=digest(req),
            expires=req["body"]["expires"],
            result=value,
        ),
    )


def accept(c, peer, req, packet):
    b = verify(packet, c["peers"][peer]["key"])
    require(
        set(b) == set("version domain actor request expires result".split())
        and b["domain"] == c["domain"]
        and b["actor"] == peer
        and b["version"] == profile(c)
    )
    require(
        b["request"] == digest(req)
        and b["expires"] == req["body"]["expires"]
        and time.time() < b["expires"]
    )
    return b["result"]


def read(stream):
    with stream.makefile("rb") as f:
        raw = f.readline(BOUND + 1)
    require(raw.endswith(b"\n") and len(raw) <= BOUND)
    return decode(raw[:-1])


def send(stream, value):
    raw = encode(value)
    require(len(raw) < BOUND)
    stream.sendall(raw + b"\n")


def transmit(d, port, peer, method, params):
    c, k = config(d)
    q = request(c, k, peer, method, params)
    with socket.create_connection(("127.0.0.1", port), timeout=48) as sock:
        with context(d, False).wrap_socket(sock, server_hostname="localhost") as stream:
            require(
                hashlib.sha256(stream.getpeercert(True)).hexdigest()
                == c["peers"][peer]["cert"]
            )
            send(stream, q)
            reply = read(stream)
            accept(c, peer, q, reply)
            return [q, reply]


def listen(d, port, respond):
    c, k = config(d)
    ctx = context(d, True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", port))
        listener.listen(12)
        print("READY", flush=True)
        while True:
            sock, _ = listener.accept()
            try:
                with sock:
                    sock.settimeout(48)
                    with ctx.wrap_socket(sock, server_side=True) as stream:
                        req = read(stream)
                        validate(
                            req, c, hashlib.sha256(stream.getpeercert(True)).hexdigest()
                        )
                        send(stream, result(c, k, req, respond(req)))
            except Exception as e:
                print(type(e).__name__, file=sys.stderr, flush=True)


def stdio(req):
    print(encode(req).decode(), flush=True)
    return decode(sys.stdin.buffer.readline(BOUND).removesuffix(b"\n"))


if __name__ == "__main__":
    d = Path(sys.argv[1])
    port = int(sys.argv[2])
    if len(sys.argv) == 4:
        method, params = decode(sys.stdin.buffer.readline(BOUND).removesuffix(b"\n"))
        print(encode(transmit(d, port, sys.argv[3], method, params)).decode())
    else:
        listen(d, port, stdio)
