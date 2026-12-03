"""Independent exact enumeration for two-lane weighted deadline scheduling."""

from itertools import permutations
from pathlib import Path
from random import Random
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

LANES = ("desk-a", "desk-b")


def measure(ordered_lanes, availability):
    total_late = total_finish = 0
    for index, lane in enumerate(ordered_lanes):
        elapsed = availability[LANES[index]]
        for job in lane:
            elapsed += job["duration"]
            total_late += job["weight"] * max(0, elapsed - job["due"])
            total_finish += job["weight"] * elapsed
    return total_late, total_finish, tuple(tuple(job["key"] for job in lane) for lane in ordered_lanes)


def optimal(jobs, availability):
    best = None
    for ordered in permutations(jobs):
        for split in range(len(jobs)+1):
            options = (ordered[:split], ordered[split:])
            if any(job["assignee"] not in (None, LANES[index])
                   for index, lane in enumerate(options) for job in lane):
                continue
            cost = measure(options, availability)
            best = cost if best is None else min(best, cost)
    return best


def earliest_due_greedy(jobs, availability):
    grouped = [[], []]
    clocks = [availability[key] for key in LANES]
    for job in sorted(jobs, key=lambda row: (row["due"], -row["weight"], row["key"])):
        compatible = [index for index, lane in enumerate(LANES) if job["assignee"] in (None, lane)]
        index = min(compatible, key=lambda k: (clocks[k], LANES[k]))
        grouped[index].append(job)
        clocks[index] += job["duration"]
    return measure(grouped, availability)


def cases(seed=12677, count=240):
    rng = Random(seed)
    yield [], {"desk-a":0,"desk-b":0}
    yield [{"key":"t","duration":20,"due":20,"weight":9,"assignee":None}], {"desk-a":0,"desk-b":0}
    for _ in range(count):
        jobs = [
            {"key":f"T-{index:02}","duration":rng.randint(1,22),"due":rng.randint(-20,95),
             "weight":rng.choice((1,3,9,12)),"assignee":rng.choice((None,None,None,*LANES))}
            for index in rng.sample(range(20), rng.randrange(1,7))
        ]
        yield jobs, dict(zip(LANES,(rng.randrange(0,15),rng.randrange(0,15))))
    yields = [
        {"key":'T-01',"duration":8,"due":4,"weight":1,"assignee":"desk-a"},
        {"key":'T-02',"duration":5,"due":5,"weight":11,"assignee":"desk-a"},
        {"key":'T-03',"duration":5,"due":5,"weight":9,"assignee":"desk-b"},
    ]
    yield yields,{"desk-a":0,"desk-b":0}


def verify_solver(jobs, availability, expected):
    from taskdesk import schedule

    report = schedule(jobs,availability)
    assert report["exact"] and report["count"] == len(jobs)
    by_key = {job["key"]:job for job in jobs}
    ordered = []
    found = []
    for offered in report["lanes"]:
        lane = offered["lane"]
        assert offered["occupied_minutes"] == availability[lane]
        start = availability[lane]
        route = []
        for row in offered["work"]:
            job = by_key[row["key"]]
            assert job["assignee"] in (None,lane)
            assert row["start"] == start
            start += job["duration"]
            assert row["finish"] == start and row["tardy"] == max(0,start-job["due"])
            route.append(job)
            found.append(job["key"])
        ordered.append(route)
    assert sorted(found) == sorted(by_key)
    assert measure(ordered, availability) == expected
    objective = report["objective"]
    assert (objective["weighted_tardiness"], objective["weighted_completion"]) == expected[:2]
    assert report == schedule(list(reversed(jobs)), availability)


if __name__ == "__main__":
    all_cases = list(cases())
    objectives = [(jobs, availability, optimal(jobs, availability)) for jobs, availability in all_cases]
    for jobs, availability, expected in objectives:
        verify_solver(jobs, availability, expected)
    improved = sum(answer[:2] < earliest_due_greedy(jobs,availability)[:2]
                   for jobs,availability,answer in objectives)
    jobs, available, answer = objectives[-1]
    print(f"Oracle feasibility: {len(objectives)} instances, {improved} exact solutions beat earliest-deadline greedy in the first two objectives.")
    print("Fixed adversarial example", answer, earliest_due_greedy(jobs,available))
