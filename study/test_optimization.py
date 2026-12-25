"""Fast checks of the randomized design and rejection of corrupted observations."""
import unittest

from optimization import schedule
from pipeline import ARMS, schedule as pipeline_schedule
from targets import schedule as target_schedule
from verify_optimization import verify


def block(design=schedule):
    rows = []
    for index, build, trace, fixture in design(1):
        servers = {}
        for i in range(25):
            s = dict(status="ready", stages="+DIiNLl", observed_ms=2, launches=1)
            if trace:
                s["internal"] = "WIiLlME"
            servers[f"bench{i}"] = s
        sample = dict(codex="0.180.0", servers=servers, thread_ms=1, complete_ms=2)
        settings = dict(fixture=fixture, servers=25, iterations=1, snapshot=True,
                        internal_trace=trace, delay_ms=0, timeout_sec=5, deadline_ms=2000)
        report = dict(schema_version=2, os="linux", settings=settings,
                      samples=[sample], unsuccessful_servers=0)
        rows.append(dict(block=index, build=build, cpu_us=1, max_rss_kib=1, report=report))
    return rows


class OptimizationTest(unittest.TestCase):
    def test_balanced(self):
        cases = set(tuple(case[1:]) for case in schedule(1))
        self.assertEqual(len(cases), 10)
        self.assertFalse(any(name == "stock" and trace for name, trace, _ in cases))
        self.assertEqual(len(verify(block(), 1)), 10)

    def test_pipeline_design(self):
        rows = block(pipeline_schedule)
        groups = verify(rows, 1, design=pipeline_schedule)
        self.assertEqual(len(groups), 12)
        for arm in ARMS:
            for fixture in ("rust", "python"):
                self.assertEqual(len(groups[arm, False, fixture]), 1)
        rows[0]["build"] = "not-a-build"
        with self.assertRaises(AssertionError):
            verify(rows, 1, design=pipeline_schedule)

    def test_target_design(self):
        groups = verify(block(target_schedule), 1, design=target_schedule)
        self.assertEqual(set(groups), {
            (build, False, fixture)
            for build in ("gnu", "musl", "stock")
            for fixture in ("python", "rust")
        })
        with self.assertRaises(AssertionError):
            verify(block(target_schedule), 1)

    def test_target_requires_matching_deadlines(self):
        rows = block(target_schedule)
        rows[3]["report"]["settings"]["deadline_ms"] = 13000
        with self.assertRaises(AssertionError):
            verify(rows, 1, design=target_schedule)

    def test_reject_missing_or_swapped_runs(self):
        rows = block()
        with self.assertRaises(ValueError):
            verify(rows[:-1], 1)
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaises(AssertionError):
            verify(rows, 1)

    def test_reject_false_completion(self):
        rows = block()
        row = rows[0]["report"]
        row["samples"][0]["servers"]["bench0"].update(status="missing", observed_ms=None)
        row["unsuccessful_servers"] = 1
        with self.assertRaises(AssertionError):
            verify(rows, 1)
        row["samples"][0]["complete_ms"] = None
        verify(rows, 1)


if __name__ == "__main__":
    unittest.main()
