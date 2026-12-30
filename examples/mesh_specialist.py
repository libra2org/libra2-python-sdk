"""AgentMesh 1.0 bounded specialist. All amounts are integer test octas."""

import json
import sys


def quote(available, units, cost, readiness, risk, ceiling, expiry, now):
    """Offer cutting with a per-compatible-pair saving and no signing authority."""
    if not all(
        type(x) is int and 0 <= x <= 2**32 - 1
        for x in (available, units, cost, readiness, risk, ceiling, expiry, now)
    ) or not (1 <= units <= 16 and cost > 0):
        raise ValueError("outside capability")
    total = (units - units // 2) * cost + readiness + risk
    return {
        "version": "0.9.0",
        "capability": "strip.cut",
        "quantity": units,
        "minimum": total,
        "expires": expiry,
        "offer": now < expiry and available >= units and total <= ceiling,
        "requires": "compatible pairs and certified reservation",
    }


if __name__ == "__main__":
    print(json.dumps(quote(*map(int, sys.argv[1:]))))
