"""ALink 0.8 chain-4 signer. Local stdin only, never a network signing endpoint."""

import json
import os
import sys
import time
from hashlib import sha3_256
from pathlib import Path
from urllib import request

from nacl.signing import SigningKey

from libra2_sdk import transactions
from libra2_sdk.account_address import AccountAddress
from libra2_sdk.agent_org import sign_institution_transaction
from libra2_sdk.ed25519 import PrivateKey


class LocalOnly(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("redirect forbidden")


urlopen = request.build_opener(request.ProxyHandler({}), LocalOnly()).open


def check(ok):
    if not ok:
        raise ValueError("outside mandate or mismatched receipt")


def run(q):
    c = json.loads(Path("mandate.json").read_bytes())
    addr = c["address"]
    check(c["target"].endswith("::lot") and 0 < c["units"] <= 200000)
    check(q["pin"] == c["pin"] and q["op"] in c["ops"] and len(q["args"]) <= 8)
    base = "http://127.0.0.1:" + str(int(c["port"])) + "/v1"

    def rpc(path, data=None):
        with urlopen(
            request.Request(
                base + path,
                data,
                {"Content-Type": "application/x.libra2.signed_transaction+bcs"},
            ),
            timeout=6,
        ) as r:
            return json.loads(r.read(4_194_304))

    def encode(a):
        if type(a) is int:
            return a.to_bytes(8, "little")
        if isinstance(a, list) and q["op"] == "form":
            check(len(a) == 19)
            return bytes([len(a)]) + b"".join(bytes.fromhex(i[2:]) for i in a)
        check(len(a) == 64)
        return b"\x20" + bytes.fromhex(a)

    account = "/accounts/" + addr
    p = Path("pending.json")
    if p.exists():
        old = json.loads(p.read_bytes())
        check(q == old["q"])
        return old["raw"]
    head = q.get("fixture") if c.get("fixture") else None
    if head:
        seq, expiry = 1, 2000000000
    else:
        node = rpc("")
        check(node["chain_id"] == 4)
        seq = int(rpc(account)["sequence_number"])
        expiry = int(node["ledger_timestamp"]) // 1000000 + 180
        check(
            int(rpc(account + "/balance/0x1::libra2_coin::Libra2Coin"))
            >= 100 * c["units"] + c["floor"]
        )
    key = PrivateKey(SigningKey(Path("secret").read_bytes()))
    sender = AccountAddress.from_key(key.public_key())
    check(str(sender) == addr)
    call = transactions.EntryFunction(
        transactions.ModuleId.from_str(c["target"]),
        q["op"],
        [],
        list(map(encode, q["args"])),
    )
    tx = transactions.RawTransaction(
        sender, seq, transactions.TransactionPayload(call), c["units"], 100, expiry, 4
    )
    raw = sign_institution_transaction(tx, key)
    return raw.hex()


def main():
    q = json.load(sys.stdin)
    c = json.loads(Path("mandate.json").read_bytes())
    raw = bytes.fromhex(run(q))
    if c.get("fixture"):
        print(raw.hex())
        return
    h = (
        "0x"
        + sha3_256(sha3_256(b"LIBRA::Transaction").digest() + b"\0" + raw).hexdigest()
    )
    p = Path("pending.json")
    if not p.exists():
        with Path("intent.tmp").open("w") as f:
            json.dump(dict(q=q, raw=raw.hex()), f)
            f.flush()
            os.fsync(f.fileno())
        Path("intent.tmp").replace(p)
    base = "http://127.0.0.1:" + str(int(c["port"])) + "/v1/transactions"
    try:
        with urlopen(
            request.Request(
                base,
                raw,
                {"Content-Type": "application/x.libra2.signed_transaction+bcs"},
            ),
            timeout=6,
        ) as r:
            if not q.get("lost"):
                check(json.load(r)["hash"] == h)
    except OSError as e:
        print(str(e), file=sys.stderr)
    for _ in range(300):
        try:
            with urlopen(base + "/by_hash/" + h, timeout=4) as r:
                x = json.load(r)
            if "success" in x:
                check(
                    x["hash"] == h
                    and int(x["sender"], 16) == int(c["address"], 16)
                    and int(x["sequence_number"])
                    == int.from_bytes(raw[32:40], "little")
                    and int(x["gas_used"]) <= c["units"]
                )
                print(h)
                return
        except OSError:
            pass
        time.sleep(0.16)
    raise TimeoutError(h)


if __name__ == "__main__":
    main()
