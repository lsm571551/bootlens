"""The modelled timeline and the dependency graph."""

from __future__ import annotations

import unittest

from tests.support import BOOT, audit, wrap

from bootlens.analysis import build_plan, simulate
from bootlens.buildfile import BuildfileParser
from bootlens.graph import build_graph, to_dot, to_svg
from bootlens.policy import Policy


class TimelineTests(unittest.TestCase):
    def test_publish_latency_comes_from_the_policy(self):
        policy = Policy(latency={"devc-ser8250": 0.4})
        _, _, timeline, _, _ = audit(
            wrap("[pri=14] devc-ser8250 -u1 0x3f8,4 &", "devc-ser8250"), policy)
        ready = [event for event in timeline.ready if event.path == "/dev/ser1"]
        self.assertEqual(len(ready), 1)
        self.assertAlmostEqual(ready[0].at, 0.41, places=2)

    def test_waitfor_blocks_until_the_driver_answers(self):
        policy = Policy(latency={"devc-ser8250": 0.4})
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1
    [pri=20] demo-app -d /dev/ser1 &"""
        _, _, timeline, _, _ = audit(wrap(script, "devc-ser8250\ndemo-app"), policy)
        waits = [step for step in timeline.steps if "waitfor" in str(step["command"])]
        self.assertEqual(len(waits), 1)
        self.assertAlmostEqual(float(waits[0]["end"]), 0.41, places=2)
        stall = timeline.stalls[0]
        self.assertEqual(stall["reason"], "waiting for publisher")

    def test_foreground_driver_halts_the_timeline(self):
        _, _, timeline, _, _ = audit(wrap("devc-con -n2\nslogger2 &", "devc-con\nslogger2"))
        self.assertTrue(timeline.halted)
        self.assertIn("devc-con", timeline.halted_at["command"])
        # Nothing after the halt is scheduled.
        self.assertEqual(len(timeline.steps), 1)

    def test_orphan_waitfor_is_charged_its_timeout(self):
        _, _, timeline, _, _ = audit(wrap("waitfor /dev/nothing 2", "slogger2"))
        self.assertAlmostEqual(timeline.total, 2.0, places=2)
        self.assertEqual(timeline.stalls[0]["reason"], "never published")

    def test_unverifiable_publisher_is_assumed_ready(self):
        script = """\
    [pri=15] io-pkt-v6-hc -d e1000 &
    waitfor /dev/socket"""
        _, _, timeline, _, _ = audit(wrap(script, "io-pkt-v6-hc"))
        wait_step = [step for step in timeline.steps if "waitfor" in str(step["command"])][0]
        self.assertTrue(wait_step.get("assumed"))
        self.assertLess(timeline.total, 1.0)

    def test_assumption_can_be_switched_off(self):
        policy = Policy(assume_unverifiable_ready=False)
        script = """\
    [pri=15] io-pkt-v6-hc -d e1000 &
    waitfor /dev/socket"""
        _, _, timeline, _, _ = audit(wrap(script, "io-pkt-v6-hc"), policy)
        self.assertAlmostEqual(timeline.total, 5.01, places=2)

    def test_image_files_are_present_at_time_zero(self):
        image = BuildfileParser().parse_text(BOOT + "\n[type=file] /dev/ready = {\n}\n")
        plan = build_plan(image)
        timeline = simulate(plan)
        self.assertEqual(timeline.total, 0.0)

    def test_background_launch_does_not_add_exec_cost(self):
        _, _, timeline, _, _ = audit(wrap("[pri=12] slogger2 &", "slogger2"))
        self.assertAlmostEqual(timeline.total, 0.01, places=2)


class GraphTests(unittest.TestCase):
    def test_waitfor_edge_is_solid_and_consumption_is_dashed(self):
        script = """\
    [pri=14] devc-ser8250 -u1 0x3f8,4 &
    waitfor /dev/ser1
    [pri=20] demo-app -d /dev/ser1 &
    [pri=21] logger -o /dev/ser1 &"""
        _, plan, timeline, _, _ = audit(wrap(script, "devc-ser8250\ndemo-app\nlogger"))
        graph = build_graph(plan, timeline)
        kinds = {(edge.path, edge.kind) for edge in graph.edges}
        self.assertIn(("/dev/ser1", "wait"), kinds)
        self.assertIn(("/dev/ser1", "consume"), kinds)

    def test_dot_contains_nodes_and_labels(self):
        _, plan, timeline, _, _ = audit(
            wrap("[pri=14] devc-ser8250 -u1 0x3f8,4 &", "devc-ser8250"))
        dot = to_dot(build_graph(plan, timeline))
        self.assertIn("digraph bootlens", dot)
        self.assertIn("devc-ser8250", dot)
        self.assertIn("/dev/ser1", dot)

    def test_svg_is_well_formed_enough_to_embed(self):
        _, plan, timeline, _, _ = audit(wrap("[pri=12] slogger2 &", "slogger2"))
        svg = to_svg(build_graph(plan, timeline))
        self.assertTrue(svg.startswith("<svg"))
        self.assertTrue(svg.endswith("</svg>"))
        self.assertIn("viewBox", svg)


if __name__ == "__main__":
    unittest.main()
