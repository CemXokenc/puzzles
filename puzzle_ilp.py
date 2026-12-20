"""Longest one-row digit puzzle.

Every fragment is a road from its first OVERLAP digits to its last OVERLAP digits.
The answer is the longest trail that uses every road at most once.

Pipeline:
    1. count roads in one streaming pass (memory does not depend on file size)
    2. solve an ILP with lazy connectivity cuts: how many times to take each road type
    3. split the chosen roads into one path and simple cycles with multiplicities
    4. attach the cycles to the path and build a compact plan of (road list, repeat)
    5. distribute fragment tails into per-road files in a second streaming pass
    6. walk the plan and stream the answer to disk
"""

import os
import shutil
import sys
import tempfile
from collections import defaultdict, deque

import pulp

DEFAULT_INPUT_FILE = "source.txt"
DEFAULT_OUTPUT_FILE = "answer.txt"
OVERLAP = 2
FAKE_CITY = "S"
WRITE_BUFFER_BYTES = 64 * 1024 * 1024
READ_CHUNK_BYTES = 4 * 1024
PRINT_LIMIT = 2000
MAX_CUT_ROUNDS = 200


def iter_fragments(file_name):
    """Yield validated fragments one by one without loading the whole file."""
    with open(file_name, encoding="utf-8-sig") as file:
        for line in file:
            fragment = line.strip()
            if not fragment:
                continue
            if not (fragment.isascii() and fragment.isdigit()) or len(fragment) < 2 * OVERLAP:
                raise ValueError(f"bad fragment: {fragment!r}")
            yield fragment


def road_of(fragment):
    """Return the (start city, end city) pair of a fragment."""
    return fragment[:OVERLAP], fragment[-OVERLAP:]


def count_roads(file_name):
    """Count how many fragments exist for every (start, end) pair."""
    capacity = defaultdict(int)
    for fragment in iter_fragments(file_name):
        capacity[road_of(fragment)] += 1
    return dict(capacity)


def find_stray_components(counts, start):
    """Return groups of cities whose taken roads are not connected to the start city."""
    parent = {}

    def find(city):
        """Return the representative of the city's group, compressing the path."""
        parent.setdefault(city, city)
        while parent[city] != city:
            parent[city] = parent[parent[city]]
            city = parent[city]
        return city

    for src, dst in counts:
        parent[find(src)] = find(dst)

    groups = defaultdict(set)
    for city in list(parent):
        groups[find(city)].add(city)
    main_group = find(start)
    return [group for root, group in groups.items() if root != main_group]


def is_balanced(counts, start, finish):
    """Check with exact integers that the trail leaves start, enters finish and balances elsewhere."""
    balance = defaultdict(int)
    for (src, dst), k in counts.items():
        balance[src] += k
        balance[dst] -= k
    balance[start] -= 1
    balance[finish] += 1
    return not any(balance.values())


def solve_road_counts(capacity):
    """Choose how many times to take each road so that the trail is as long as possible.

    Returns (counts, start city, finish city). A fake city connects the finish back to
    the start, so a single balance rule (in == out) works for every city. Without more
    rules the solver may add disconnected cycles, so after every solve each such group
    of cities gets a cut: if any road inside the group is used, some road must enter it.
    """
    cities = sorted({city for road in capacity for city in road})
    start_doors = {(FAKE_CITY, city): 1 for city in cities}
    finish_doors = {(city, FAKE_CITY): 1 for city in cities}
    limit = {**capacity, **start_doors, **finish_doors}

    problem = pulp.LpProblem("longest_trail", pulp.LpMaximize)
    take = {}
    for road, max_count in limit.items():
        take[road] = pulp.LpVariable(f"take_{road[0]}_{road[1]}", 0, max_count, cat="Integer")

    problem += pulp.lpSum(take[road] for road in capacity)
    problem += pulp.lpSum(take[road] for road in start_doors) == 1

    roads_in = defaultdict(list)
    roads_out = defaultdict(list)
    for road in limit:
        roads_out[road[0]].append(road)
        roads_in[road[1]].append(road)
    for city in cities + [FAKE_CITY]:
        problem += (
            pulp.lpSum(take[r] for r in roads_in[city])
            == pulp.lpSum(take[r] for r in roads_out[city])
        )

    known_groups = set()
    for _ in range(MAX_CUT_ROUNDS):
        problem.solve(pulp.PULP_CBC_CMD(msg=False))
        status = pulp.LpStatus[problem.status]
        if status != "Optimal":
            raise RuntimeError(f"solver failed: {status}")

        counts = {road: round(take[road].value()) for road in capacity}
        counts = {road: k for road, k in counts.items() if k > 0}
        start = next(c for _, c in start_doors if round(take[FAKE_CITY, c].value()) == 1)
        finish = next(c for c, _ in finish_doors if round(take[c, FAKE_CITY].value()) == 1)

        if not is_balanced(counts, start, finish):
            raise RuntimeError(
                "solver result is not balanced: road counts are too large for floating point "
                "(results are exact up to about 1e8 fragments per road type)"
            )

        stray = find_stray_components(counts, start)
        if not stray:
            return counts, start, finish

        for group in stray:
            key = frozenset(group)
            if key in known_groups:
                raise RuntimeError("solver ignored a connectivity cut (numerical trouble)")
            known_groups.add(key)
            inside = [r for r in capacity if r[0] in group and r[1] in group]
            entering = [r for r in limit if r[1] in group and r[0] not in group]
            problem += (
                pulp.lpSum(take[r] for r in inside)
                <= sum(capacity[r] for r in inside) * pulp.lpSum(take[r] for r in entering)
            )
    raise RuntimeError("no connected solution found within the cut limit")


def decompose_circulation(counts, start, finish):
    """Split the chosen roads into one open path and simple cycles with multiplicities.

    The path start -> finish is closed through the fake city, so every city is balanced
    and cycles can be peeled off repeatedly. Each peeled cycle removes its smallest road
    count, which empties at least one road, so there are at most as many cycles as road
    types. Returns (cities visited after the start along the path, [(cycle, multiplicity)]).
    """
    remaining = defaultdict(dict)
    for (src, dst), k in counts.items():
        remaining[src][dst] = k
    remaining[FAKE_CITY][start] = 1
    remaining[finish][FAKE_CITY] = 1

    main_moves = None
    cycles = []
    while True:
        origin = next((city for city, out in remaining.items() if out), None)
        if origin is None:
            break

        walk = [origin]
        position = {origin: 0}
        while True:
            following = next(iter(remaining[walk[-1]]))
            if following in position:
                closed = walk[position[following]:] + [following]
                break
            position[following] = len(walk)
            walk.append(following)

        multiplicity = min(remaining[a][b] for a, b in zip(closed, closed[1:]))
        for a, b in zip(closed, closed[1:]):
            remaining[a][b] -= multiplicity
            if remaining[a][b] == 0:
                del remaining[a][b]

        members = closed[:-1]
        if FAKE_CITY in members:
            shift = members.index(FAKE_CITY)
            rotated = members[shift:] + members[:shift]
            main_moves = rotated[2:]
        else:
            cycles.append((members, multiplicity))

    return main_moves, cycles


def attach_cycles(start, main_moves, cycles):
    """Assign every cycle to one city it shares with the path or with an earlier cycle.

    Returns {city: [(moves, multiplicity)]} where moves are the cities visited when
    the cycle is driven once starting and ending at that city.
    """
    by_city = defaultdict(list)
    for index, (members, _) in enumerate(cycles):
        for city in members:
            by_city[city].append(index)

    attach = defaultdict(list)
    placed = [False] * len(cycles)
    reached = {start, *main_moves}
    queue = deque(reached)
    while queue:
        city = queue.popleft()
        for index in by_city[city]:
            if placed[index]:
                continue
            placed[index] = True
            members, multiplicity = cycles[index]
            shift = members.index(city)
            attach[city].append((members[shift + 1:] + members[:shift + 1], multiplicity))
            for member in members:
                if member not in reached:
                    reached.add(member)
                    queue.append(member)

    if not all(placed):
        raise RuntimeError("selected roads are not connected")
    return attach


def build_plan(start, main_moves, attach):
    """Turn the path and attached cycles into a list of (roads, repeat) segments.

    A cycle is driven once where it is first reached, so cycles hanging on it get
    attached there. Its remaining multiplicity - 1 repeats become one compact segment.
    """
    plan = []
    run = []
    seen = set()
    stack = [(iter(main_moves), None, 1)]
    current = start

    def enter(city):
        """On the first visit of a city, schedule every cycle attached to it."""
        if city in seen:
            return
        seen.add(city)
        for moves, multiplicity in reversed(attach.get(city, ())):
            edges = list(zip([city] + moves, moves))
            stack.append((iter(moves), edges, multiplicity))

    enter(start)
    while stack:
        moves_iter, edges, multiplicity = stack[-1]
        move = next(moves_iter, None)
        if move is None:
            stack.pop()
            if multiplicity > 1:
                if run:
                    plan.append((run, 1))
                    run = []
                plan.append((edges, multiplicity - 1))
            continue
        run.append((current, move))
        current = move
        enter(move)

    if run:
        plan.append((run, 1))
    return plan


class BucketStore:
    """Per-road files with fragment tails: written in big batches, read back in small chunks."""

    def __init__(self, directory):
        """Remember the directory that holds the road files."""
        self.directory = directory
        self.buffers = defaultdict(bytearray)
        self.buffered_bytes = 0
        self.offsets = defaultdict(int)
        self.chunks = defaultdict(bytes)
        self.positions = defaultdict(int)

    def path(self, road):
        """Return the file that stores tails for the given road."""
        return os.path.join(self.directory, f"{road[0]}_{road[1]}.txt")

    def add(self, road, tail):
        """Buffer a tail and flush all buffers to disk when they grow too large."""
        buffer = self.buffers[road]
        buffer += tail.encode("ascii")
        buffer += b"\n"
        self.buffered_bytes += len(tail) + 1
        if self.buffered_bytes >= WRITE_BUFFER_BYTES:
            self.flush()

    def flush(self):
        """Append every buffered tail to its road file, one file open at a time."""
        for road, data in self.buffers.items():
            with open(self.path(road), "ab") as file:
                file.write(data)
        self.buffers.clear()
        self.buffered_bytes = 0

    def next_tail(self, road):
        """Return the next unread tail of the road, refilling a small queue from disk."""
        chunk = self.chunks[road]
        position = self.positions[road]
        if position >= len(chunk):
            with open(self.path(road), "rb") as file:
                file.seek(self.offsets[road])
                chunk = b"".join(file.readlines(READ_CHUNK_BYTES))
                self.offsets[road] += len(chunk)
            if not chunk:
                raise RuntimeError(f"road {road} ran out of fragments")
            self.chunks[road] = chunk
            position = 0
        end = chunk.index(b"\n", position)
        self.positions[road] = end + 1
        return chunk[position:end].decode("ascii")


def distribute_tails(file_name, counts, store):
    """Second pass: store tails of exactly as many fragments per road as the plan needs."""
    quota = dict(counts)
    left = sum(quota.values())
    for fragment in iter_fragments(file_name):
        if left == 0:
            break
        road = road_of(fragment)
        if quota.get(road, 0) > 0:
            quota[road] -= 1
            left -= 1
            store.add(road, fragment[OVERLAP:])
    store.flush()


def write_answer(plan, start, store, output_file):
    """Stream the answer: the start city followed by the tail of every fragment in order."""
    with open(output_file, "w", encoding="ascii") as out:
        out.write(start)
        for roads, repeat in plan:
            for _ in range(repeat):
                for road in roads:
                    out.write(store.next_tail(road))


def solve_puzzle(input_file, output_file):
    """Run the whole pipeline and return how many fragments the answer contains."""
    capacity = count_roads(input_file)
    if not capacity:
        open(output_file, "w").close()
        return 0

    counts, start, finish = solve_road_counts(capacity)
    main_moves, cycles = decompose_circulation(counts, start, finish)
    attach = attach_cycles(start, main_moves, cycles)
    plan = build_plan(start, main_moves, attach)

    total = sum(counts.values())
    if sum(len(roads) * repeat for roads, repeat in plan) != total:
        raise RuntimeError("plan does not cover all selected roads")

    directory = tempfile.mkdtemp(prefix="puzzle_")
    try:
        store = BucketStore(directory)
        distribute_tails(input_file, counts, store)
        write_answer(plan, start, store, output_file)
    finally:
        shutil.rmtree(directory)
    return total


def main():
    """Command line entry: puzzle_ilp.py [input file] [output file]."""
    input_file = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT_FILE
    output_file = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_OUTPUT_FILE
    total = solve_puzzle(input_file, output_file)
    print(f"{total} fragments, answer written to {output_file}")
    if os.path.getsize(output_file) <= PRINT_LIMIT:
        with open(output_file, encoding="ascii") as file:
            print(file.read())


if __name__ == "__main__":
    main()
