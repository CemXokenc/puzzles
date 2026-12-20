"""First working solution: plain backtracking over fragments.

Every fragment is a road from its first OVERLAP digits to its last OVERLAP digits.
The search drives along free roads, remembers the longest trail and steps back.
It is correct but exponential: fine for a dozen fragments, hopeless for 142.
Kept as the reference implementation the tests compare the ILP solution against.
"""

import sys

OVERLAP = 2

best_length = 0
best_path = []


def read_fragments(file_name):
    """Read fragments, one per line."""
    with open(file_name) as file:
        return file.read().splitlines()


def get_start(fragment):
    """Return the first OVERLAP digits."""
    return fragment[:OVERLAP]


def get_end(fragment):
    """Return the last OVERLAP digits."""
    return fragment[-OVERLAP:]


def search(city, length, fragments, used, path):
    """Try every free road leaving the city, remembering the longest trail seen."""
    global best_length, best_path

    if length > best_length:
        best_length = length
        best_path = path.copy()

    for i, fragment in enumerate(fragments):
        if used[i] or get_start(fragment) != city:
            continue

        used[i] = True
        path.append(i)
        search(get_end(fragment), length + 1, fragments, used, path)
        path.pop()
        used[i] = False


def find_longest_path(fragments):
    """Return the fragment indices of the longest trail, trying every starting fragment."""
    global best_length, best_path
    best_length = 0
    best_path = []

    used = [False] * len(fragments)
    for fragment in fragments:
        search(get_start(fragment), 0, fragments, used, [])

    return best_path


def build_puzzle(path, fragments):
    """Glue fragments: the first one whole, the others without the shared digits."""
    if not path:
        return ""

    first, *rest = path
    return fragments[first] + "".join(fragments[i][OVERLAP:] for i in rest)


def main():
    """Command line entry: python -m legacy.backtracking <input file>."""
    fragments = read_fragments(sys.argv[1])
    path = find_longest_path(fragments)
    print(len(path), build_puzzle(path, fragments))


if __name__ == "__main__":
    main()
