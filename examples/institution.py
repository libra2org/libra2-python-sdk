"""ALink 0.7. Private, bounded economic proposals, signed by a channel key only."""

from agent_exchange import Path, SigningKey, decode, encode, require, sign, sys


def plan(op, x):
    if op == "bid":
        count, stock, rate, need, digital = x
        return count * rate if stock >= count * 21 and need <= digital else 0
    if op == "buy":
        require(len(x) == 3)
        return (
            min((price, i + 1) for i, price in enumerate(x) if price)[1]
            if any(x)
            else 0
        )
    if op == "quote":
        cost, budget, available = x
        return (
            budget - (budget - cost) // 5 if cost <= available and cost < budget else 0
        )
    if op in ("produce", "inspect"):
        count, durations, actual = x
        a, b, c = sorted([durations // 10000, durations // 100 % 100, durations % 100])
        expected = 10000 * a + 100 * b + c if durations else count * 20
        return expected if op == "produce" else int(actual == expected)
    if op == "operate":
        value, cost, free = x
        return (
            4 if value <= cost else 3 if cost > free else 2 if value >= 2 * cost else 1
        )
    if op == "recover":
        authorized, available, liability = x
        return int(authorized == 1 and available >= 0 and liability > 0)
    if op == "reviewer":
        require(len(x) == 3)
        return (
            min((price, i + 1) for i, price in enumerate(x) if price)[1]
            if any(x)
            else 0
        )
    require(op == "publish" and len(x) == 1)
    return x[0]


def decide(q):
    require(
        set(q) == set("actor method profile pin id reference args".split())
        and q["profile"] == "0.7.0"
    )
    require(
        all(
            isinstance(q[k], str)
            and 0 < len(q[k]) <= 96
            and q[k].isascii()
            and q[k].isprintable()
            for k in q
            if k != "args"
        )
    )
    require(
        all(
            len(q[k]) == 64 and all(c in "0123456789abcdef" for c in q[k])
            for k in ("pin", "reference")
        )
    )
    x = q["args"]
    require(
        type(x) == list
        and 1 <= len(x) <= 5
        and all(type(n) is int and 0 <= n <= 100000000 for n in x)
    )
    return dict(q, value=plan(q["method"], x))


if __name__ == "__main__":
    request = decode(sys.stdin.buffer.read(65537).rstrip(b"\n"))
    print(
        encode(sign(SigningKey(Path("channel").read_bytes()), decide(request))).decode()
    )
