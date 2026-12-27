"""Explicit Genesis 0.2.1 signing domains. Provision the deployment pin out of band."""

from hashlib import sha256, sha3_256

from .bcs import Serializer
from .transactions import FeePayerRawTransaction, MultiAgentRawTransaction, RawTransaction


def native_message(transaction) -> bytes:
    """Construct canonical Libra2 bytes for the isolated test chain."""
    if isinstance(transaction, RawTransaction):
        raw = transaction
        family = b"RawTransaction"
    elif isinstance(transaction, (MultiAgentRawTransaction, FeePayerRawTransaction)):
        raw = transaction.raw_transaction
        family = b"RawTransactionWithData"
        roles = [raw.sender, *transaction.secondary_signers]
        if isinstance(transaction, FeePayerRawTransaction):
            if transaction.fee_payer is None:
                raise ValueError("SPONSOR")
            roles.append(transaction.fee_payer)
        if len({x.address for x in roles}) != len(roles):
            raise ValueError("ROLES")
    else:
        raise TypeError("TYPE")
    if raw.chain_id != 4:
        raise ValueError("CHAIN")
    serializer = Serializer()
    transaction.serialize(serializer)
    return sha3_256(b"LIBRA::" + family).digest() + serializer.output()


def deployment_id(anchor) -> bytes:
    """Hash the exact Rust BCS Anchor. Call only with independently trusted input."""
    s = Serializer()
    s.str("LIBRA2::GENESIS::0.2.1::DEPLOY")
    if anchor["chain"] != 4:
        raise ValueError("CHAIN")
    s.u8(4)
    for field in ("genesis", "waypoint", "charter", "unique", "policy"):
        if field == "waypoint":
            value = anchor[field]
            if not value.startswith("0:") or len(value) != 66 or len(bytes.fromhex(value[2:])) != 32:
                raise ValueError("WAYPOINT")
            s.str(value)
        else:
            b = bytes(anchor[field])
            if len(b) != 32 or not any(b):
                raise ValueError("ANCHOR")
            s.fixed_bytes(b)
    return sha256(s.output()).digest()


def intent_message(canonical: bytes, pin: bytes) -> bytes:
    """Check domain and pin before hashing. Role and terms remain signer checks."""
    prefix = b"LIBRA2::GENESIS::0.2.1::INTENT"
    header = bytes([len(prefix)]) + prefix
    if len(pin) != 32 or not any(pin) or not canonical.startswith(header + pin):
        raise ValueError("DEPLOYMENT")
    if not len(header) + 91 <= len(canonical) <= 4096:
        raise ValueError("SIZE")
    return sha256(canonical).digest()
