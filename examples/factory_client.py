"""One-shot, test-only factory signer. Receives a typed proposal, never unsigned transaction bytes."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

from nacl.signing import SigningKey, VerifyKey
from libra2_sdk import ed25519
from libra2_sdk.account_address import AccountAddress
from libra2_sdk.authenticator import Authenticator, Ed25519Authenticator
from libra2_sdk.bcs import Serializer
from libra2_sdk.genesis import native_message
from libra2_sdk.transactions import (
    EntryFunction,
    RawTransaction,
    SignedTransaction,
    TransactionPayload,
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def wire(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


def digest(tag, value):
    return hashlib.sha256(
        b"LIBRA2/030/" + tag.encode() + bytes(1) + wire(value)
    ).digest()


def main(root):
    def get(name):
        return json.loads((root / name).read_text())

    def watch():
        lines = subprocess.check_output(
            [Path(os.environ["BIN"]) / "factory", "watch", root]
        )
        return json.loads(lines.splitlines()[-1])

    conf = get("deployment.json")
    pin = get("pin.json")
    require(digest("deployment", conf["anchor"]).hex() == pin, "PIN")
    require(
        conf["api"].startswith("127.0.0.1:")
        and conf["api"][10:].isdigit()
        and conf["anchor"]["chain"] == 4,
        "CHAIN",
    )
    book, now, _ = watch()
    proposal = get("proposal.json")
    actor, payer = proposal["actor"], proposal["payer"]
    action, deadline = proposal["action"], proposal["until"]
    require(payer == get("role.json")["id"] and book["deployment"] == pin, "ROLE")
    require(
        type(actor) is int
        and 0 <= actor < len(book["members"])
        and type(payer) is int
        and 0 <= payer < 3,
        "INDEX",
    )
    member = book["members"][actor]
    family = [x for x in book["members"] if x["root"] == member["root"]]
    require(
        book["rev"] < 512
        and member["calls"] < 500
        and sum(x["calls"] for x in family) < 700,
        "QUOTA",
    )
    revision = book["rev"] + 1
    require(
        member["status"] == "active"
        and member["until"] >= revision
        and now < deadline <= now + 30000000,
        "STALE",
    )
    keys = (root / "keys").read_bytes()
    command = [pin, revision, actor, member["generation"], payer, deadline, action]
    require(len(action) == 1, "ACTION")
    if "Open" in action:
        q, signature, task, base = action["Open"]
        require(
            len(q) == 12 and type(q[4]) is int and 0 <= q[4] < len(book["members"]),
            "PROVIDER",
        )
        provider = book["members"][q[4]]
        require(
            provider["root"] != member["root"]
            and provider["status"] == "active"
            and provider["until"] >= revision
            and provider["sales"] < 150,
            "ELIGIBILITY",
        )
        require(
            q[11] in (0, 1, 2)
            and 0 < q[8] < q[7]
            and q[6] not in book["paid"]
            and len(book["consumed"]) < 32,
            "GOAL",
        )
        verified = subprocess.check_output(
            [Path(os.environ["BIN"]) / "factory", "check", root],
            input=wire([task, base]),
        )
        require(int(verified) == q[7], "BASELINE")
        require(
            q[9] + member["spent"] <= 1350
            and q[9] + sum(x["spent"] for x in family) <= 1800,
            "LINEAGE",
        )
        require(
            not book["active"]
            and q[0] == pin
            and q[1] == "sheet.layout.v1"
            and q[3] == actor,
            "QUOTE",
        )
        require(
            q[5] == provider["generation"]
            and q[6] == digest("task", task).hex()
            and q[10] == deadline,
            "TERMS",
        )
        VerifyKey(bytes.fromhex(provider["work"])).verify(
            digest("quote", q), bytes.fromhex(signature)
        )
        price = q[9]
        require(
            0 < price <= min(12, book["cash"][actor], 8 * (q[7] - q[8]))
            and q[2] not in book["consumed"],
            "CAP",
        )
        earned = min(price, book["retained"][actor])
        book["cash"][actor] -= price
        book["retained"][actor] -= earned
        book.update(income=earned, escrow=price, active=q)
        book["consumed"].append(q[2])
        member["spent"] += price
        member["buys"] += 1
        role = "buy"
    elif "Deliver" in action:
        q = book["active"]
        op, task, plan = action["Deliver"]
        require(
            actor == q[4] and op == digest("quote", q).hex() and q[10] == deadline,
            "CLAIM",
        )
        require(
            q[6] == digest("task", task).hex() and 0 < len(plan) == len(task[2]) <= 48,
            "TASK",
        )
        n = subprocess.check_output(
            [Path(os.environ["BIN"]) / "factory", "check", root],
            input=wire([task, plan]),
        )
        require(0 < int(n) <= q[8], "TARGET")
        for key in ["cash", "retained"]:
            book[key][actor] += book["escrow"]
        member["sales"] += 1
        book["paid"].append(q[6])
        book.update(escrow=0, income=0, active=None)
        role = "work"
    else:
        raise ValueError("SCOPE")
    message = digest("intent", command)
    if actor == payer:
        offset = 64 if role == "work" else 0
        signature = SigningKey(keys[offset : offset + 32]).sign(message).signature
    else:
        require(role == "buy" and len(proposal["endorsements"]) == 1, "SPONSOR")
        signature = bytes.fromhex(proposal["endorsements"][0])
    VerifyKey(bytes.fromhex(member[role])).verify(message, signature)
    packet = wire([command, [signature.hex()]])
    seq = book["sequence"][payer]
    book["sequence"][payer] += 1
    book["rev"] = revision
    member["calls"] += 1
    entry = EntryFunction.natural("0x1::genesis_v2", "step", [], [])
    for arg in [
        revision,
        packet,
        b"L2-FACTORY-030" + wire(book),
        book["cash"],
        book["retained"],
        book["escrow"],
    ]:
        s = Serializer()
        if isinstance(arg, bytes):
            s.to_bytes(arg)
        elif isinstance(arg, int):
            s.u64(arg)
        else:
            s.sequence(arg, Serializer.u64)
        entry.args.append(s.output())
    gas = ed25519.PrivateKey(SigningKey(keys[128:]))
    sender = AccountAddress.from_key(gas.public_key())
    require(sender.address.hex() == book["gas"][payer], "PAYER")
    tx = RawTransaction(
        sender, seq, TransactionPayload(entry), 200000, 100, now // 1000000 + 120, 4
    )
    auth = Authenticator(
        Ed25519Authenticator(gas.public_key(), gas.sign(native_message(tx)))
    )
    data = SignedTransaction(tx, auth).bytes()
    h = hashlib.sha3_256
    txid = "0x" + h(h(b"LIBRA::Transaction").digest() + bytes(1) + data).hexdigest()
    with (root / f"signed-{revision}.bcs").open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    (root.parent / f"public/tx-{revision}.json").write_bytes(wire([payer, txid]))

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError("REDIRECT")

    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    url = "http://" + conf["api"] + "/v1/transactions"
    request = urllib.request.Request(
        url, data, {"Content-Type": "application/x.libra2.signed_transaction+bcs"}
    )
    with client.open(request, timeout=6) as response:
        require(response.status in (200, 202), "SUBMIT")
    # Intentionally discard the HTTP body. Only a pinned ledger proof can close this call.
    for _ in range(80):
        time.sleep(0.12)
        state, _, version = watch()
        if state["rev"] == revision:
            require(state == book, "RECEIPT")
            print(txid, version)
            return
    raise TimeoutError("indeterminate submission")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
