"""The plan gate's rules, without a database."""

from perf.plans import Plan, normalize, problems

SEATS = (
    "SELECT * FROM seats WHERE event_id = %(id)s AND status = 'available' AND id IN (%(a)s, %(b)s)"
)


def test_parameters_and_lists_normalize_to_one_key() -> None:
    assert normalize(SEATS) == normalize(SEATS.replace("(%(a)s, %(b)s)", "(%(a)s, %(b)s, %(c)s)"))
    assert normalize("SELECT 1\n  FROM   events LIMIT 20") == "SELECT ? FROM events LIMIT ?"


def plan(cost: float, *scans: tuple[str, str]) -> Plan:
    return Plan("event page", SEATS, cost, list(scans))


def test_a_sequential_scan_fails_only_on_a_big_table() -> None:
    big = {"seats": 100_000}
    assert problems([plan(10, ("events", "Seq Scan"))], {}, big) == []
    [found] = problems([plan(10, ("seats", "Seq Scan"))], {}, big)
    assert "sequential scan on seats (100,000 rows)" in found


def test_cost_may_grow_up_to_twice_the_baseline() -> None:
    p = plan(200, ("seats", "Index Scan"))
    baseline = {p.key: {"cost": 100.0}}
    assert problems([p], baseline, {}) == []
    p.cost = 201
    [found] = problems([p], baseline, {})
    assert "estimated cost 201, was 100" in found


def test_a_statement_with_no_baseline_is_checked_for_scans_only() -> None:
    assert problems([plan(1_000_000, ("seats", "Index Scan"))], {}, {"seats": 100_000}) == []
