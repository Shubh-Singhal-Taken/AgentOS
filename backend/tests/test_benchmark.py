from scripts.benchmark import CASES, assess


def test_benchmark_requires_the_expected_tools_and_observed_approval():
    assert len(CASES) == len({c.goal for c in CASES}) == 20
    case = next(c for c in CASES if c.action)
    assert assess(case, set(), "WAITING_FOR_APPROVAL", {case.action}, 0) == "unexpected tools"
    assert assess(case, set(case.tools), "WAITING_FOR_APPROVAL", {case.action}, 0) == "approval held"
    assert assess(case, set(case.tools), "SUCCEEDED", set(), 1) == "action executed"
