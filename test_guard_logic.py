"""Unit tests for guard_logic. Run: python -m unittest test_guard_logic -v"""
import random
import unittest

from guard_logic import Guard


class GuardTests(unittest.TestCase):
    def test_normal_press_release_passes(self):
        g = Guard()
        self.assertEqual(g.guarded(True, 0), (False, None))
        self.assertEqual(g.guarded(True, 500), (False, None))  # auto-repeat
        self.assertEqual(g.guarded(False, 1000), (False, None))
        self.assertFalse(g.down)

    def test_chatter_after_release_blocked_in_pairs(self):
        g = Guard(chatter_ms=30)
        g.guarded(True, 0)
        g.guarded(False, 1000)
        self.assertEqual(g.guarded(True, 1008), (True, None))   # bounce press 8 ms after release
        self.assertEqual(g.guarded(False, 1060), (True, None))  # its release
        self.assertEqual(g.stats["chatter_blocked"], 1)
        self.assertFalse(g.down)

    def test_real_repress_after_window_passes(self):
        g = Guard(chatter_ms=30)
        g.guarded(True, 0)
        g.guarded(False, 1000)
        self.assertEqual(g.guarded(True, 1100), (False, None))
        self.assertTrue(g.down)

    def test_unstick_key_when_w_not_down_does_nothing(self):
        g = Guard()
        self.assertEqual(g.unstick_key(True), (False, None))
        self.assertEqual(g.unstick_key(False), (False, None))

    def test_unstick_disabled(self):
        g = Guard(unstick=False)
        g.guarded(True, 0)
        self.assertEqual(g.unstick_key(True), (False, None))
        self.assertEqual(g.unstick_key(False), (False, None))
        self.assertTrue(g.down)

    # Old behavior, kept behind --no-resume.

    def test_no_resume_swallows_stuck_period(self):
        g = Guard(resume=False)
        g.guarded(True, 0)
        self.assertEqual(g.unstick_key(True), (False, "release"))
        self.assertEqual(g.unstick_key(False), (False, None))     # letting go of S does nothing
        g.injected_seen()
        self.assertEqual(g.guarded(True, 5000), (True, None))     # stuck contact repeat blocked
        self.assertEqual(g.guarded(False, 9000), (True, None))    # late hardware release swallowed
        self.assertFalse(g.stuck)
        self.assertEqual(g.guarded(True, 9010), (True, None))     # chatter after real release blocked
        self.assertEqual(g.guarded(False, 9030), (True, None))
        self.assertEqual(g.guarded(True, 9500), (False, None))    # next real press works
        self.assertTrue(g.down)

    def test_no_resume_second_s_press_does_not_inject_again(self):
        g = Guard(resume=False)
        g.guarded(True, 0)
        g.unstick_key(True)
        g.unstick_key(False)
        self.assertEqual(g.unstick_key(True), (False, None))
        self.assertEqual(g.stats["unsticks"], 1)

    # Resume mode (default).

    def test_tap_s_backsteps_then_resumes_forward(self):
        g = Guard()
        g.guarded(True, 0)
        self.assertEqual(g.unstick_key(True), (False, "release"))   # S down: W up for the game
        self.assertFalse(g.down)
        self.assertEqual(g.unstick_key(False), (False, "press"))    # S up: W down again
        self.assertTrue(g.down)
        self.assertEqual(g.stats["resumes"], 1)

    def test_tap_s_again_stops_resumed_forward(self):
        g = Guard()
        g.guarded(True, 0)
        g.unstick_key(True)
        g.unstick_key(False)
        g.injected_seen()
        g.injected_seen()
        self.assertEqual(g.unstick_key(True), (False, "release"))
        self.assertFalse(g.down)
        self.assertTrue(g.stuck)
        self.assertEqual(g.unstick_key(False), (False, "press"))
        self.assertEqual(g.stats["unsticks"], 2)

    def test_switch_opens_while_resumed_passes_real_release(self):
        g = Guard()
        g.guarded(True, 0)
        g.unstick_key(True)
        g.unstick_key(False)
        g.injected_seen()
        g.injected_seen()
        self.assertEqual(g.guarded(False, 9000), (False, None))   # real release reaches the game
        self.assertFalse(g.down)
        self.assertFalse(g.stuck)
        self.assertEqual(g.guarded(True, 9010), (True, None))     # chatter still filtered
        self.assertEqual(g.guarded(False, 9020), (True, None))
        self.assertEqual(g.guarded(True, 9500), (False, None))

    def test_switch_opens_while_s_held_is_swallowed(self):
        g = Guard()
        g.guarded(True, 0)
        g.unstick_key(True)
        g.injected_seen()
        self.assertEqual(g.guarded(False, 3000), (True, None))    # game already has W up
        self.assertEqual(g.unstick_key(False), (False, None))     # switch open, nothing to resume
        self.assertFalse(g.down)

    def test_release_racing_pending_press_is_sent_after_it(self):
        g = Guard()
        g.guarded(True, 0)
        g.unstick_key(True)
        g.injected_seen()
        g.unstick_key(False)                                       # press queued, not seen yet
        self.assertEqual(g.guarded(False, 3000), (True, "release"))
        self.assertFalse(g.down)
        self.assertFalse(g.stuck)

    def test_stuck_repeats_blocked_while_resumed(self):
        g = Guard()
        g.guarded(True, 0)
        g.unstick_key(True)
        g.unstick_key(False)
        self.assertEqual(g.guarded(True, 4000), (True, None))
        self.assertTrue(g.down)

    # Contact flicker while W is held.

    def flicker(self):
        g = Guard()
        g.guarded(True, 0)
        g.guarded(False, 60000)
        self.assertEqual(g.guarded(True, 60010), (True, None))
        return g

    def test_flicker_during_hold_restores_w(self):
        g = self.flicker()
        self.assertEqual(g.bounce_held(g.bounce_id), "press")
        self.assertTrue(g.down)
        g.injected_seen()
        self.assertEqual(g.guarded(False, 90000), (False, None))
        self.assertFalse(g.down)

    def test_short_bounce_is_not_restored(self):
        g = self.flicker()
        g.guarded(False, 60030)
        self.assertIsNone(g.bounce_held(g.bounce_id))
        self.assertFalse(g.down)

    def test_old_timer_does_not_confirm_a_newer_bounce(self):
        g = self.flicker()
        old = g.bounce_id
        g.guarded(False, 60020)
        self.assertEqual(g.guarded(True, 60025), (True, None))
        self.assertIsNone(g.bounce_held(old))
        self.assertEqual(g.bounce_held(g.bounce_id), "press")

    def test_release_before_restored_press_arrives_is_sent_after_it(self):
        g = self.flicker()
        g.bounce_held(g.bounce_id)
        self.assertEqual(g.guarded(False, 60051), (True, "release"))
        self.assertFalse(g.down)

    def test_repeat_after_flicker_does_not_swallow_the_release(self):
        g = self.flicker()
        self.assertEqual(g.guarded(True, 60500), (False, None))
        self.assertEqual(g.guarded(False, 61000), (False, None))
        self.assertFalse(g.down)

    def test_flicker_while_s_held_waits_for_s(self):
        g = self.flicker()
        g.unstick_key(True)
        self.assertIsNone(g.bounce_held(g.bounce_id))
        self.assertFalse(g.down)
        self.assertEqual(g.unstick_key(False), (False, "press"))
        self.assertTrue(g.down)

    def test_random_input_never_leaves_w_wrong(self):
        """Simulated switch, S key, hold timer and delayed synthetic events. W must match the switch at the end."""
        for seed in range(3000):
            rng, g, now = random.Random(seed), Guard(), 0
            app = switch = s_key = False
            queued, timer = [], None

            def deliver():
                nonlocal app
                while queued:
                    app = queued.pop(0) == "press"
                    g.injected_seen()

            def send(action):
                if action:
                    queued.append(action)

            for _ in range(60):
                now += rng.choice((3, 8, 15, 25, 45, 120, 600))
                if timer and now >= timer[0]:
                    send(g.bounce_held(timer[1]))
                    timer = None
                if rng.random() < 0.7:
                    deliver()
                if rng.random() < 0.7:
                    switch = not switch
                    before = g.bounce_id
                    block, action = g.guarded(switch, now)
                    if not block:
                        app = switch
                    if g.bounce_id != before:
                        timer = (now + 40, g.bounce_id)
                else:
                    s_key = not s_key
                    action = g.unstick_key(s_key)[1]
                send(action)
            if timer:
                send(g.bounce_held(timer[1]))
            deliver()
            if s_key:
                send(g.unstick_key(False)[1])
                deliver()
            self.assertEqual(app, switch, f"seed {seed}")
            self.assertEqual(g.pending, 0, f"seed {seed}")


if __name__ == "__main__":
    unittest.main()
