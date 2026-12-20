import random
from collections import Counter, defaultdict

import pytest

import puzzle_ilp
from legacy import backtracking, memoization

FRAGMENT_LENGTH = 6
STEP = FRAGMENT_LENGTH - puzzle_ilp.OVERLAP
EXAMPLE = ["608017", "248460", "962282", "994725", "177092"]


def solve(tmp_path, fragments, newline="\n"):
    """Write the fragments to a file, run the whole pipeline, return (count, answer)."""
    source = tmp_path / "source.txt"
    answer = tmp_path / "answer.txt"
    source.write_text(newline.join(fragments) + newline if fragments else "", newline="")
    count = puzzle_ilp.solve_puzzle(str(source), str(answer))
    return count, answer.read_text()


def assert_valid(answer, fragments, count):
    """Check that the answer is a chain of real fragments, none used more often than given."""
    if count == 0:
        assert answer == ""
        return
    assert (len(answer) - FRAGMENT_LENGTH) % STEP == 0
    assert (len(answer) - FRAGMENT_LENGTH) // STEP + 1 == count
    chunks = [answer[i * STEP:i * STEP + FRAGMENT_LENGTH] for i in range(count)]
    available = Counter(fragments)
    for chunk, times in Counter(chunks).items():
        assert times <= available[chunk], f"{chunk} used {times} times"


def random_fragments(rng, size, cities):
    """Random six-digit fragments over a small set of city names."""
    return [
        rng.choice(cities) + "00" + rng.choice(cities)
        for _ in range(size)
    ]


def test_example_from_the_task(tmp_path):
    count, answer = solve(tmp_path, EXAMPLE)
    assert count == 3
    assert answer == "24846080177092"


def test_empty_file(tmp_path):
    assert solve(tmp_path, []) == (0, "")


def test_single_fragment(tmp_path):
    assert solve(tmp_path, ["123456"]) == (1, "123456")


def test_tolerates_bom_blank_lines_and_crlf(tmp_path):
    source = tmp_path / "source.txt"
    source.write_bytes(b"\xef\xbb\xbf608017\r\n\r\n248460\r\n177092\r\n")
    answer = tmp_path / "answer.txt"
    assert puzzle_ilp.solve_puzzle(str(source), str(answer)) == 3
    assert answer.read_text() == "24846080177092"


@pytest.mark.parametrize("bad", ["12a456", "123", "12 34 56", "-12345"])
def test_rejects_bad_fragments(tmp_path, bad):
    with pytest.raises(ValueError):
        solve(tmp_path, ["123456", bad])


def test_keeps_leading_zeros(tmp_path):
    assert solve(tmp_path, ["007148", "480099"]) == (2, "0071480099")


def test_duplicates_are_separate_fragments(tmp_path):
    fragments = ["112211"] * 3
    count, answer = solve(tmp_path, fragments)
    assert count == 3
    assert_valid(answer, fragments, count)


def test_disconnected_cycle_is_never_added(tmp_path):
    path = ["110022", "220033"]
    cycle = ["550066", "660077", "770055"]
    count, answer = solve(tmp_path, path + cycle)
    assert count == 3
    assert_valid(answer, path + cycle, count)


@pytest.mark.parametrize("seed", range(40))
def test_matches_backtracking_on_small_random_sets(tmp_path, seed):
    rng = random.Random(seed)
    fragments = random_fragments(rng, rng.randint(1, 9), ["11", "12", "21", "22", "31"])
    count, answer = solve(tmp_path, fragments)
    assert count == len(backtracking.find_longest_path(fragments))
    assert count == memoization.find_longest_length(fragments)
    assert_valid(answer, fragments, count)


@pytest.mark.parametrize("seed", range(10))
def test_streams_correctly_with_tiny_buffers(tmp_path, monkeypatch, seed):
    rng = random.Random(100 + seed)
    fragments = random_fragments(rng, 80, ["11", "12", "13", "21", "22", "23"])
    expected_count, _ = solve(tmp_path, fragments)

    monkeypatch.setattr(puzzle_ilp, "WRITE_BUFFER_BYTES", 1)
    monkeypatch.setattr(puzzle_ilp, "READ_CHUNK_BYTES", 1)
    count, answer = solve(tmp_path, fragments)

    assert count == expected_count
    assert_valid(answer, fragments, count)


def test_plan_handles_huge_multiplicities_without_expanding_them():
    big = 10**8
    counts = {("11", "22"): big + 1, ("22", "11"): big, ("22", "33"): 1}
    start, finish = "11", "33"
    assert puzzle_ilp.is_balanced(counts, start, finish)

    main_moves, cycles = puzzle_ilp.decompose_circulation(counts, start, finish)
    attach = puzzle_ilp.attach_cycles(start, main_moves, cycles)
    plan = puzzle_ilp.build_plan(start, main_moves, attach)

    used = defaultdict(int)
    for roads, repeat in plan:
        for road in roads:
            used[road] += repeat
    assert dict(used) == counts
    assert sum(len(roads) for roads, _ in plan) < 20


def test_balance_check_rejects_an_unbalanced_result():
    assert not puzzle_ilp.is_balanced({("11", "22"): 2, ("22", "33"): 1}, "11", "33")
