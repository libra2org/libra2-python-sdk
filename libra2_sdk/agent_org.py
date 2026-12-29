"""Explicit opt-in test-chain wallet boundary for AgentOrg 1."""

from .authenticator import Authenticator, Ed25519Authenticator
from .genesis import native_message
from .transactions import RawTransaction, SignedTransaction


def sign_institution_transaction(tx: RawTransaction, key) -> bytes:
    """Use only inside an isolated signer, after validating the typed mandate."""
    if tx.chain_id != 4 or tx.max_gas_amount * tx.gas_unit_price > 20_000_000:
        raise ValueError("outside disposable AgentOrg transaction policy")
    sig = key.sign(native_message(tx))
    auth = Authenticator(Ed25519Authenticator(key.public_key(), sig))
    return SignedTransaction(tx, auth).bytes()
