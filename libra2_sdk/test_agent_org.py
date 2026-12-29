import unittest
from unittest.mock import Mock

from .agent_org import sign_institution_transaction
from .transactions import RawTransaction


class InstitutionTest(unittest.TestCase):
    def test_wallet_bounds(self):
        signer = Mock()
        for chain, gas in [(1, 1), (4, 200001)]:
            tx = Mock(
                spec=RawTransaction,
                chain_id=chain,
                max_gas_amount=gas,
                gas_unit_price=100,
            )
            with self.assertRaises(ValueError):
                sign_institution_transaction(tx, signer)
        signer.sign.assert_not_called()
