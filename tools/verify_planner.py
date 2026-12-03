"""Independently replay and enumerate the synthetic correction planner's candidate space."""
from copy import deepcopy
from itertools import combinations
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from engine import CASES, analyze_case, value_at
from planner import MAX_CANDIDATES, optimize, sourced_candidates
from training_cases import SCENARIOS, training_case


def replay(original, baseline_ids, edits):
    revised = deepcopy(original)
    targets = {e["target"]["path"] for e in edits}
    if len(edits) != len(targets):
        return None
    for edit in edits:
        if not any(source["path"] not in targets and
                   not targets.intersection(guard["path"] for guard in source["guards"]) for source in edit["sources"]):
            return None
        document, field = edit["target"]["path"].split(".")
        revised["docs"][document][field] = edit["after"]
    result = analyze_case(revised)
    summary = result["summary"]
    new_ids = {finding["rule_id"] for finding in result["findings"]} - baseline_ids
    return summary["high"], summary["total"], len(new_ids), len(edits)


def verify_case(c, budget, locked):
    original = deepcopy(c)
    baseline = analyze_case(c)
    findings = {row["rule_id"]: row for row in baseline["findings"]}
    ids = set(findings)
    options = [q for q in sourced_candidates(c, findings) if q["target"]["path"] not in locked][:MAX_CANDIDATES]
    exact = min(value for size in range(min(budget, len(options)) + 1)
                for edits in combinations(options, size) if (value := replay(c, ids, edits)) is not None)
    result = optimize(c, budget, locked)
    assert c == original
    greedy = result["greedy"]
    assert replay(c, ids, greedy["edits"]) == (greedy["summary"]["high"], greedy["summary"]["total"],
                                              len(greedy["impact"]["introduced"]), len(greedy["edits"]))
    for plan in result["plans"]:
        assert len(plan["edits"]) <= budget
        for edit in plan["edits"]:
            assert edit["target"]["path"] not in locked
            assert edit["after"] and all(value_at(c, src["path"]) == edit["after"] for src in edit["sources"])
        assert replay(c, ids, plan["edits"]) == (plan["summary"]["high"], plan["summary"]["total"],
                                                  len(plan["impact"]["introduced"]), len(plan["edits"]))
    first = result["plans"][0] if result["plans"] else greedy
    assert exact == replay(c, ids, first["edits"])
    assert result["joint"]["strict_gain"] == (exact < replay(c, ids, greedy["edits"]))
    return bool(result["joint"]["strict_gain"])


def main():
    cases = [training_case(key) for key in sorted(set(CASES) | set(SCENARIOS))]
    checked = wins = 0
    for c in cases:
        initial = analyze_case(c)
        initial_options = sourced_candidates(c, {row["rule_id"]: row for row in initial["findings"]})
        locks = [(initial_options[0]["target"]["path"],)] if initial_options else []
        for budget in range(1, 5):
            for locked in [(), *locks]:
                wins += verify_case(c, budget, locked)
                checked += 1
    print(f"{checked} case/budget/lock configurations matched independent replay oracle, {wins} strict joint vs greedy gains.")


if __name__ == "__main__":
    main()
