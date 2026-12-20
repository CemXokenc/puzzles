"""Second attempt: backtracking with a notebook (memoization).

The answer for "I stand in this city and these roads are already used" does not depend
on the order in which the roads were used, so it is cached under
(city, frozenset of used roads). Correct, and it skips repeated work, but the number of
possible sets of used roads grows like 2**N, so on 142 fragments the notebook fills
memory (millions of entries within a minute) without finishing. Kept as a lesson, not
as a solution: it only returns the length, not the puzzle.
"""

import sys

OVERLAP = 2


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


def search(city, fragments, used, notebook):
    """Return how many more roads can be driven from the city with these roads used."""
    key = (city, frozenset(used))
    if key in notebook:
        return notebook[key]

    best = 0

    for i, fragment in enumerate(fragments):
        if i in used or get_start(fragment) != city:
            continue

        used.add(i)
        ahead = 1 + search(get_end(fragment), fragments, used, notebook)
        used.remove(i)

        best = max(best, ahead)

    notebook[key] = best
    return best


def find_longest_length(fragments):
    """Return the length of the longest trail, trying every starting fragment."""
    used = set()
    notebook = {}
    best = 0

    for fragment in fragments:
        best = max(best, search(get_start(fragment), fragments, used, notebook))

    return best


def main():
    """Command line entry: python -m legacy.memoization <input file>."""
    print(find_longest_length(read_fragments(sys.argv[1])))


if __name__ == "__main__":
    main()
