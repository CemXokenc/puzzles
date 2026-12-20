# Longest one-row digit puzzle

Given a text file of digit-only fragments, build the longest sequence in which every
fragment is used at most once and neighbouring fragments overlap: the last two digits of
one fragment are the first two digits of the next.

```
608017, 248460, 962282, 994725, 177092

248460 & 608017 & 177092  ->  2484(60)80(17)7092  ->  24846080177092
```

The solution models the puzzle as a graph, solves it exactly with an integer linear
program, and streams the answer to disk, so memory does not depend on the file size.

## Quick start

Install [Python](https://www.python.org/downloads/) 3.10 or newer, then run the launcher
for your system from the project folder:

```bash
./run.sh examples/example.txt answer.txt        # Linux / macOS
run.bat examples\example.txt answer.txt         # Windows
```

On the first run the launcher creates a `.venv` folder next to the script and installs
the only dependency, [PuLP](https://github.com/coin-or/pulp) (version below 3; it bundles
the CBC solver), from `requirements.txt`. Later runs reuse it. The launcher does not
install Python itself: if Python is missing it prints where to get it. `run.bat` has not
been tested on Windows yet.

Without the launcher:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt       # Windows: .venv\Scripts\pip
.venv/bin/python puzzle_ilp.py examples/example.txt answer.txt
```

## Usage

```
puzzle_ilp.py [input file] [output file]
```

Defaults are `source.txt` and `answer.txt`. The program prints the number of fragments in
the answer and writes the answer string to the output file. If the answer is short
(2000 characters or fewer) it is also printed.

Input rules: one fragment per line, ASCII digits only, at least 4 digits long. Empty
lines, a UTF-8 BOM and `\r\n` line endings are tolerated. Leading zeros are kept
(fragments are strings, never numbers). Duplicate lines are separate fragments.

## How it works

1. **Graph model.** A fragment is a road from its first two digits to its last two.
   There are at most 100 cities (`00`..`99`) and 10 000 road types no matter how many
   fragments there are. The answer is the longest trail (every road at most once,
   cities may repeat).
2. **Counting pass.** One streaming pass counts fragments per `(start, end)` pair.
3. **ILP.** An integer program decides how many times to take each road type:
   - maximise the number of taken roads;
   - a fake city `S` closes the trail into a loop, so "entered a city = left it" holds
     everywhere, and `S` is left exactly once (one trail, one start);
   - the balance rules alone may add cycles disconnected from the trail, so after each
     solve every disconnected group of cities gets a cut: *if a road inside the group
     is used, some road must enter the group*. The solve is repeated until no group is
     disconnected.
4. **Cycles with multiplicities.** The chosen roads are split into one path and simple
   cycles, each with a repeat count (peel a cycle, subtract its smallest road count,
   repeat). There are never more cycles than road types.
5. **Plan.** Cycles are attached to the path (or to an earlier cycle) at a shared city.
   A cycle is driven once where it is first reached, the remaining repeats become one
   compact `(roads, repeat)` segment. The plan size depends on the number of road types,
   not on the number of fragments.
6. **Second streaming pass.** The tails (`fragment[2:]`) of exactly the fragments that
   are needed are written to one file per road type, in large buffered batches.
7. **Output.** The plan is walked and the answer is streamed to disk: the first city,
   then the tail of every fragment in order. Tails are read back from the road files in
   small chunks.

## Project structure

```
puzzle_ilp.py          the solution (single file)
legacy/                earlier attempts, kept as history and as test references
  backtracking.py        plain backtracking: correct, exponential
  memoization.py         backtracking with a cache: still hopeless on 142 fragments
tests/test_puzzle.py   pytest suite
examples/example.txt   the five fragments from the task statement
run.sh, run.bat        launchers: create .venv, install PuLP, run
requirements.txt       runtime dependency
requirements-dev.txt   adds pytest
```

## How the solution evolved

| Step | Idea | Result |
| --- | --- | --- |
| 1 | Backtracking over fragments (`legacy/backtracking.py`) | Correct, but the search tree grows exponentially, so it cannot finish on 142 fragments |
| 2 | Cache results by (city, set of used roads) (`legacy/memoization.py`) | Skips repeated work, but the number of sets is about 2^N: millions of entries in a minute and still running |
| 3 | Integer linear program over road counts | Exact answer for the 142-fragment file in a fraction of a second |
| 4 | Connectivity via lazy cuts instead of a flow formulation | Stays fast when road counts reach billions |
| 5 | Cycles with multiplicities and two streaming passes | Memory independent of file size and answer length |

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite compares the ILP solution with both legacy implementations on random sets,
checks that every answer is a valid chain of real fragments (none used more often than it
appears in the input), covers dirty input, leading zeros, duplicates and a disconnected
cycle that must not be added, and runs the streaming code with one-byte buffers. All 63
tests pass on Python 3.10, 3.11, 3.12 and 3.13; the GitHub Actions workflow runs the same
matrix.

## Memory and large inputs

Memory depends on the number of road types (at most 10 000), the write buffer
(`WRITE_BUFFER_BYTES`, 64 MB) and the read chunk (`READ_CHUNK_BYTES`, 4 KB per road
type), not on the number of fragments or on the answer length. Disk usage is about the
size of the used fragments (temporary road files) plus the size of the answer.

Measured on random 6-digit fragments: 1 million lines used 61 MB and 3 million lines used
74 MB (the difference is the partly filled write buffer). The ILP for 10 000 road types
with about 1.7 million fragments each (roughly a 120 GB file) solved in about a second.
The plan for road counts in the hundreds of billions fit in about 100 000 stored roads. A
real file of that size has not been run.

## Limitations

- **Objective.** The program maximises the *number of fragments*. That equals the longest
  string when all fragments have the same length, as in the task. With mixed lengths the
  objective would need a weight per fragment.
- **Counts above about 1e8 per road type.** The solver works in floating point; above
  roughly 3e8 fragments of one `(start, end)` pair it can return a result that is off by
  a few units. The program checks this with exact integers and stops with an error
  instead of printing a wrong answer.
- **Speed on huge files.** Both passes are plain Python line loops, so a 120 GB file is
  bound by Python I/O speed (hours). The algorithm is not the bottleneck; counting could
  be moved to a faster language or parallelised by file chunks.
- **Numerical trouble in cuts.** Connectivity cuts use a big-M bound. If the solver ever
  ignores a cut because of that, the program raises an error instead of continuing.
- **Several optimal answers.** The answer is one of possibly many longest sequences.
  Compare lengths and validity, not the exact string.

## Sources and acknowledgements

- Longest trail as a graph problem and the Eulerian trail idea: standard graph theory
  (Euler, Hierholzer).
- ILP with a fake depot city for balance and cut-based connectivity: a standard technique
  from routing and network-design problems.
- Solver: CBC through PuLP (both open source).
- The approach was developed in a step-by-step dialogue with Claude (Anthropic's AI
  assistant). The author wrote the first backtracking version with Claude's guidance and
  chose the ILP direction; the ILP version and the streaming pipeline were written by
  Claude and are covered by the tests above.

## License

MIT, see [LICENSE](LICENSE).
