"""State machine for the W key guard. Pure logic, no Windows calls, so it can be unit tested.

Inputs are hardware key events. Each call returns (block, action):
block: True if the event must not reach applications.
action: None, "release" or "press", a synthetic W event that must be sent now.

Stuck means the switch is still closed after the unstick key released W for applications.
While stuck, the keyboard sends nothing for W, not even a new press, until the switch opens.
With resume on, letting go of the unstick key presses W again for applications, so a quick
backstep returns to forward movement like a working keyboard. Holding the unstick key stops it.

A press right after a release is blocked as chatter, but it can also be a finger still holding W while
the contact flickers. The caller must call bounce_held a moment later. If the switch is still closed
then, W is pressed for applications. Without that the rest of the hold would be lost.
"""


class Guard:
    def __init__(self, chatter_ms=30, unstick=True, resume=True):
        self.chatter_ms = chatter_ms
        self.unstick = unstick
        self.resume = resume
        self.down = False          # W is down as far as applications know
        self.stuck = False         # switch still closed after an unstick, real release not seen yet
        self.last_up_ms = None     # time of the last hardware release
        self.bounce_open = False   # a chatter press was blocked, so its release must be blocked too
        self.bounce_id = 0         # changes with every blocked chatter press
        self.unstick_down = False  # unstick key is held
        self.pending = 0           # synthetic events queued but not yet seen by the hook
        self.stats = {"chatter_blocked": 0, "unsticks": 0, "resumes": 0, "stuck_blocked": 0, "holds_restored": 0}

    def _send(self, action):
        self.pending += 1
        return action

    def injected_seen(self):
        """Called when one of our own synthetic W events passes through the hook."""
        if self.pending > 0:
            self.pending -= 1

    def guarded(self, is_down, now_ms):
        if is_down:
            if self.stuck:
                self.stats["stuck_blocked"] += 1
                return True, None
            if not self.down and self.last_up_ms is not None and now_ms - self.last_up_ms < self.chatter_ms:
                self.bounce_open = True
                self.bounce_id += 1
                self.stats["chatter_blocked"] += 1
                return True, None
            self.bounce_open = False       # a repeat after a blocked press means W is held
            was_down, self.down = self.down, True
            if self.pending and not was_down:
                return True, self._send("press")    # keep it ordered after a release still in flight
            return False, None
        if self.stuck:
            # Real release finally arrived.
            self.stuck = False
            self.last_up_ms = now_ms
            if not self.down:
                return True, None          # applications already saw W go up
            self.down = False
            if self.pending:
                # A synthetic press is still in flight; a release sent now is ordered after it.
                return True, self._send("release")
            return False, None             # let the real release through
        if self.bounce_open:
            self.bounce_open = False
            return True, None
        self.down = False
        self.last_up_ms = now_ms
        if self.pending:
            return True, self._send("release")  # keep it ordered after a press still in flight
        return False, None

    def bounce_held(self, bounce_id):
        """Called shortly after a chatter press was blocked. Returns "press" if W is really being held."""
        if not self.bounce_open or bounce_id != self.bounce_id:
            return None
        self.bounce_open = False
        if self.unstick and self.unstick_down:
            self.stuck = True              # letting go of the unstick key presses W
            return None
        self.down = True
        self.stats["holds_restored"] += 1
        return self._send("press")

    def unstick_key(self, is_down):
        """Called for the unstick key. Never blocks the unstick key itself."""
        self.unstick_down = is_down
        if not self.unstick:
            return False, None
        if is_down:
            if self.down:
                self.down = False
                self.stuck = True
                self.stats["unsticks"] += 1
                return False, self._send("release")
            return False, None
        if self.resume and self.stuck and not self.down:
            self.down = True
            self.stats["resumes"] += 1
            return False, self._send("press")
        return False, None
