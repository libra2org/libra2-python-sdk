"""ALink market decision reference. All inputs are local integer test units."""

import sys


def decide(profile, role, *fields):
    if profile != "1.0.0-rc.1" or not all(
        x.isascii() and x.isdecimal() and str(int(x)) == x and int(x) <= 100000000
        for x in fields
    ):
        raise ValueError("profile or wire integer")
    kind, *a = map(int, fields)
    if kind > 2:
        raise ValueError("purchase kind")
    if role == "sell":
        floor, margin, fee = a
        if (kind != 2 and fee) or fee > 50000:
            raise ValueError("fee")
        return floor + margin if 220000 <= floor + margin <= 650000 else 0
    if role != "buy" or len(a) not in (3, 6, 9, 12, 15) or a[1] > 100:
        raise ValueError("buyer terms")
    cap, chance, value, *book = a
    offers = {}
    for i in range(0, len(book), 3):
        supplier, price, fee = book[i : i + 3]
        if (
            supplier in offers
            or supplier not in range(4, 8)
            or not 220000 <= price <= 650000
            or fee > 50000
            or (kind != 2 and fee)
        ):
            raise ValueError("offer")
        offers[supplier] = (price, fee)
    return min(
        (
            (p + f, n)
            for n, (p, f) in offers.items()
            if p + f <= cap
            and (kind or chance >= 20)
            and (kind != 2 or chance * (value - p) > 100 * f)
        ),
        default=(0, 0),
    )[1]


if __name__ == "__main__":
    print(decide(*sys.argv[1:]))
