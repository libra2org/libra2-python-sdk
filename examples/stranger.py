"""ALink workshop buyer and supplier. No key input or network required."""

import hashlib
import json
import re
import sys


def evaluate(fields):
    if len(fields) != 9 or fields[0] != "offer":
        raise ValueError("shape")
    if not all(re.fullmatch("[0-9a-f]{64}", s) for s in fields[1:5]):
        raise ValueError("identity")
    if not all(re.fullmatch("[1-9][0-9]{0,5}", s) for s in fields[5:]):
        raise ValueError("decimal")
    service, a, b, price = map(int, fields[5:])
    if (
        service not in (1, 2)
        or not 10 <= min(a, b) <= max(a, b) <= 89
        or not 120000 <= price <= 650000
        or fields[3] == fields[4]
    ):
        raise ValueError("scope")
    raw = json.dumps(fields, separators=(",", ":")).encode()
    return {
        "terms": hashlib.sha256(raw).hexdigest(),
        "code": 1 if a + b + 2 <= 100 else 2,
        "net": price - 10000,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(sys.argv[1:])))
