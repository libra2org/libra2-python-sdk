"""ALink 0.4 pinned single-order client and gateway. Run in a private mailbox."""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

from nacl.signing import SigningKey, VerifyKey

METHODS = "link.discover agent.authenticate org.describe service.quote intent.prepare intent.submit intent.reconcile receipt.verify".split()
STATUS = "DISCOVERED AUTHENTICATED ACTIVE QUOTED PREPARED RESERVED COMMITTED VERIFIED".split()


def require(value):
    if not value:
        raise ValueError("invalid ALink frame")


def wire(value):
    return json.dumps(value, separators=(",", ":")).encode()


def run(command):
    key = Path("key")
    if command[0] == "init":
        with key.open("xb") as f:
            f.write(bytes(SigningKey.generate()))
            f.flush()
            os.fsync(f.fileno())
    sk = SigningKey(key.read_bytes())
    me = bytes(sk.verify_key).hex()
    if command[0] == "init":
        return me
    mode, req, sig, tx, height, reply = command
    grant = json.loads(Path("grant").read_bytes())
    i = req[6]
    require(type(i) is int and 0 <= i < len(METHODS))
    require(wire(req) == wire(grant[:6] + [i, METHODS[i]] + grant[6:]))
    require(req[0] == "0.4.0" and int(time.time()) < req[8] and req[4] != req[5])
    require(me == req[5 if mode == "serve" else 4])
    if i:
        prefix = "serve" if mode == "serve" else "accept"
        require(len(Path(prefix + str(i - 1)).read_bytes()) == 32)
    if mode == "issue":
        return sk.sign(wire(req)).signature.hex()
    require(len(sig) == 128 and bytes.fromhex(sig).hex() == sig)
    VerifyKey(bytes.fromhex(req[4])).verify(wire(req), bytes.fromhex(sig))
    if i >= 6:
        require(
            type(height) is int
            and 0 < height < 2**53
            and len(tx) == 64
            and bytes.fromhex(tx).hex() == tx
            and int(tx, 16) > 0
        )
    else:
        require(tx == "0" * 64 and height == 0)
    ans = [req, sig, STATUS[i], tx, height]
    if mode == "serve":
        result = sk.sign(wire(ans)).signature.hex()
    else:
        require(
            mode == "accept"
            and len(reply) == 128
            and bytes.fromhex(reply).hex() == reply
        )
        VerifyKey(bytes.fromhex(req[5])).verify(wire(ans), bytes.fromhex(reply))
        result = STATUS[i]
    slot = Path(mode + str(i))
    record = hashlib.sha256(wire(ans)).digest()
    try:
        with slot.open("xb") as f:
            f.write(record)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        require(slot.read_bytes() == record)
    return result


if __name__ == "__main__":
    os.umask(0o077)
    data = sys.stdin.buffer.read(8193)
    require(len(data) <= 8192)
    print(json.dumps(run(json.loads(data))))
