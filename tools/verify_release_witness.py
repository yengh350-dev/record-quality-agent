"""Independently enumerate the smallest declared synthetic regression witnesses."""

from collections import Counter
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from random import Random
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from engine import CASES, analyze_case, evaluate
from release_gate import PRESETS, checked_config, checked_oracle, compare, witness_set
from rules import RULES


def brute_force(support):
    declared = set().union(*support.values()) if support else set()
    if not declared:
        return (), declared
    for cardinality in range(1, len(support) + 1):
        for cases in combinations(sorted(support), cardinality):
            if set().union(*(support[case] for case in cases)) == declared:
                return cases, declared
    raise AssertionError("An observed union always has a cover")


def compare_small():
    rng = Random(174012)
    traps = 0
    sets = {"A": {1, 2, 3, 4}, "B": {1, 2, 5}, "C": {3, 4, 6}}
    exact = witness_set(sets)
    truncated = witness_set(sets, work_limit=1)
    assert exact["exact"] and [x["id"] for x in exact["cases"]] == ["B", "C"]
    assert not truncated["exact"] and [x["id"] for x in truncated["cases"]] == ["A", "B", "C"]
    for _ in range(600):
        num_cases, num_signatures = rng.randrange(10), rng.randrange(11)
        graph = {f"case_{i}":{f"sig_{j}" for j in range(num_signatures) if rng.random() < 0.3}
                 for i in range(num_cases)}
        expected, universe = brute_force(graph)
        observed = witness_set(graph)
        assert observed["exact"]
        assert tuple(row["id"] for row in observed["cases"]) == expected
        assert set(observed["obligations"]) == universe
        assert all(set(row["obligations"]) == graph[row["id"]] for row in observed["cases"])
        assert observed == witness_set(dict(reversed(list(graph.items()))))
        fallback = witness_set(graph, obligation_limit=1)
        covered = set().union(*(set(row["obligations"]) for row in fallback["cases"]))
        assert covered == universe
        traps += len(fallback["cases"]) > len(expected)
    return traps


def actual_report():
    original = deepcopy((CASES, RULES))
    legacy = {case_id: [finding["rule_id"] for finding in analyze_case(case)["findings"]]
              for case_id, case in CASES.items()}
    configuration = {key: PRESETS[key]["config"] for key in ("baseline", "pressure")}
    assert set(checked_oracle()) == {"cases.json", "golden.json", "release-gate-boundaries.json"}
    stable = compare(configuration["baseline"])
    assert stable["verdict"] == "passed" and stable["metrics"]["baseline"] == stable["metrics"]["candidate"]
    assert not stable["changes"] and stable["witnesses"]["exact"]
    altered = compare(configuration["pressure"])
    assert altered == compare(configuration["pressure"])
    assert altered["verdict"] == "blocked"
    assert altered["candidate_pack_digest"] != altered["base_pack_digest"] == stable["base_pack_digest"]
    assert altered["gate"]["false_negative"] > 0
    assert altered["gate"]["false_positive"] > 0
    changes = {(finding["case_id"], finding["rule_id"]):finding for finding in altered["changes"]}
    boundary = changes["B-02","F-CRS-DEADLINE"]
    assert boundary["expected"] == "triggered" and boundary["before"]["state"] == "triggered"
    assert boundary["after"]["state"] == "pass" and boundary["issue"] == "false_negative"
    label = changes["B-06","C-LAB-RESULT_VALUE"]
    assert label["before"]["state"] == "not_applicable" and label["after"]["state"] == "triggered"
    assert {field["path"] for field in label["before"]["fields"] if field["role"] == "guard"} == {"course.test","lab.test"}
    assert not {field["path"] for field in label["after"]["fields"] if field["role"] == "guard"}
    support = {}
    for change in altered["changes"]:
        support.setdefault(change["case_id"],set()).add(change["signature"])
    ranked, universe = brute_force(support)
    actual = tuple(row["id"] for row in altered["witnesses"]["cases"])
    assert ranked == actual and universe == set(altered["witnesses"]["obligations"])
    keys = [key for truth in configuration.values() for key in truth]
    assert all(isinstance(key, str) for key in keys)
    for invalid in ({"course_hours":True},{"admission_hours":72.0},{"trace_check":1},{"same_lab_test":"false"},{"extra":True}):
        try:
            checked_config({**configuration["pressure"], **invalid})
        except ValueError:
            continue
        raise AssertionError(f"Invalid configuration accepted: {invalid}")
    assert (CASES, RULES) == original
    assert sum(len(ids) for ids in legacy.values()) == 54
    assert legacy == {case_id: [finding["rule_id"] for finding in analyze_case(case)["findings"]]
                      for case_id, case in CASES.items()}
    return altered["gate"], ranked, len(universe), len(altered["changes"])


if __name__ == "__main__":
    traps = compare_small()
    gate, witnesses, obligations, changed = actual_report()
    print(f"600 minimum-cover matrices match brute force; {traps} losing greedy fallbacks; explicit greedy trap 3→2.")
    print(f"Reference experiments preserve 54 legacy findings; stress gate {gate}; {changed} changed case/rule cells.")
    print(f"Independent case subset {witnesses} covers {obligations} declared signatures.")
