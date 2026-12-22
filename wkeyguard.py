"""W key guard for a failing W switch that sticks after release and chatters.

Usage: python wkeyguard.py [--chatter-ms N] [--unstick-key S] [--no-unstick] [--no-resume] [--log]
Close the window or press Ctrl+C to stop. Nothing changes after it stops.

What it does:
1. Chatter filter: blocks W presses that arrive within N ms of a W release (contact bounce).
   If the switch is still closed HOLD_CHECK_MS later, W is being held and is pressed again.
2. Unstick: if W is down and the unstick key (default S) is pressed, sends a W release at once.
3. Resume (default): when the unstick key is let go and the switch is still closed, sends a W press,
   so movement returns to forward. Holding the unstick key stops it. The real W release ends it.
   With --no-resume, W stays released until the switch really opens.
It only acts on W from the physical keyboard. Synthetic events are W only.
Nothing is written to disk unless --log is given. The log holds W and unstick key events only.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import datetime
import os
import queue
import sys
import threading
import time

from guard_logic import Guard

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "w_events.log")
HOLD_CHECK_MS = 40  # a blocked chatter press that lasts this long is a real hold
LOG_MAX_BYTES = 2_000_000  # then it is moved to w_events.old.log, replacing the previous one

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_SYSKEYDOWN = 0x100, 0x104
LLKHF_INJECTED = 0x10
VK_W = 0x57
SCAN_W = 0x11
SIGNATURE = 0x57475244  # marks our own injected events
KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x2, 0x8


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]

jobs = queue.Queue(maxsize=100)
notes = queue.Queue(maxsize=1000)
logging_on = False  # set by --log
events = queue.Queue(maxsize=5000)  # W and unstick key log lines, written to LOG_PATH off the hook thread


def send_w(release):
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if release else 0)
    inp = INPUT(type=1)
    inp.u.ki = KEYBDINPUT(wVk=0, wScan=SCAN_W, dwFlags=flags, time=0, dwExtraInfo=SIGNATURE)
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        return f"SendInput failed, error {ctypes.get_last_error()}"
    return None


def worker(stop):
    labels = {"release": "W released", "press": "W pressed again"}
    while not stop.is_set():
        try:
            job = jobs.get(timeout=0.5)
        except queue.Empty:
            continue
        if job in labels:
            err = send_w(release=(job == "release"))
            note(err if err else labels[job])


def note(text):
    try:
        notes.put_nowait(f"{datetime.datetime.now():%H:%M:%S}  {text}")
    except queue.Full:
        pass


def log_event(text):
    if not logging_on:
        return
    try:
        events.put_nowait(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S.%f}"[:-3] + f"  {text}")
    except queue.Full:
        pass


def log_writer(stop):
    while not stop.is_set() or not events.empty():
        try:
            lines = [events.get(timeout=1.0)]
        except queue.Empty:
            continue
        while len(lines) < 500:
            try:
                lines.append(events.get_nowait())
            except queue.Empty:
                break
        try:
            if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > LOG_MAX_BYTES:
                os.replace(LOG_PATH, LOG_PATH[:-4] + ".old.log")
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except OSError as e:
            note(f"cannot write {LOG_PATH}: {e}")


def main():
    global logging_on
    ap = argparse.ArgumentParser()
    ap.add_argument("--chatter-ms", type=int, default=30, help="block W presses this soon after a release")
    ap.add_argument("--unstick-key", default="S", help="letter key that releases a stuck W")
    ap.add_argument("--no-unstick", action="store_true", help="only filter chatter")
    ap.add_argument("--no-resume", action="store_true", help="do not press W again when the unstick key is let go")
    ap.add_argument("--log", action="store_true", help="write W and unstick key events to w_events.log")
    a = ap.parse_args()
    if len(a.unstick_key) != 1 or not a.unstick_key.isalpha() or a.unstick_key.upper() == "W":
        raise SystemExit("--unstick-key must be a single letter other than W")
    logging_on = a.log
    key = a.unstick_key.upper()
    unstick_vk = ord(key)
    g = Guard(chatter_ms=a.chatter_ms, unstick=not a.no_unstick, resume=not a.no_resume)
    lock = threading.RLock()  # guards g, and keeps synthetic events queued in the order g decided them
    if not kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x8000):
        print("note: could not raise priority, continuing", file=sys.stderr)

    def queue_action(action):
        if action is None:
            return
        try:
            jobs.put_nowait(action)
        except queue.Full:
            with lock:
                g.injected_seen()  # it will never arrive, so do not wait for it
            note(f"queue full, synthetic W {action} skipped")

    def check_hold(bounce_id):
        with lock:
            action = g.bounce_held(bounce_id)
            queue_action(action)
        if action:
            log_event("W still held after a contact flicker, sent W press")

    hw = {"w_down": False, "repeats": 0, "s_down": None}  # physical key state, hook thread only

    def hook(code, wparam, lparam):
        if code == 0:
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            is_down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
            if k.flags & LLKHF_INJECTED:
                if k.dwExtraInfo == SIGNATURE and (k.vkCode == VK_W or k.scanCode == SCAN_W):
                    with lock:
                        g.injected_seen()
            else:
                now = time.monotonic_ns() // 1_000_000
                if k.vkCode == VK_W:
                    with lock:
                        was_stuck, old_bounce = g.stuck, g.bounce_id
                        block, action = g.guarded(is_down, now)
                        released = not is_down and was_stuck and not g.stuck
                        new_bounce = g.bounce_id
                        queue_action(action)
                    if new_bounce != old_bounce:
                        timer = threading.Timer(HOLD_CHECK_MS / 1000, check_hold, (new_bounce,))
                        timer.daemon = True
                        timer.start()
                    if released:
                        note("stuck W finally released by the switch")
                    if is_down and hw["w_down"]:
                        hw["repeats"] += 1
                    else:
                        tag = " BLOCKED" if block else ""
                        if is_down:
                            log_event(f"keyboard W down{tag}")
                        else:
                            log_event(f"keyboard W up after {hw['repeats']} repeats{tag}")
                        hw["w_down"], hw["repeats"] = is_down, 0
                    if block:
                        return 1
                elif k.vkCode == unstick_vk:
                    with lock:
                        state = f"guard thinks W {'down' if g.down else 'up'}{', stuck' if g.stuck else ''}"
                        _, action = g.unstick_key(is_down)
                        queue_action(action)
                    if is_down != hw["s_down"]:
                        sent = f", sent W {action}" if action else ""
                        log_event(f"{key} {'down' if is_down else 'up'} ({state}){sent}")
                        hw["s_down"] = is_down
        return user32.CallNextHookEx(None, code, wparam, lparam)

    proc = HOOKPROC(hook)
    h = user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, kernel32.GetModuleHandleW(None), 0)
    if not h:
        raise SystemExit(f"SetWindowsHookEx failed, error {ctypes.get_last_error()}")
    stop = threading.Event()
    threading.Thread(target=worker, args=(stop,), daemon=True).start()
    writer = threading.Thread(target=log_writer, args=(stop,), daemon=True)
    if logging_on:
        writer.start()

    def printer():
        with lock:
            last = dict(g.stats)
        while not stop.is_set():
            try:
                print(notes.get(timeout=1.0), flush=True)
            except queue.Empty:
                pass
            with lock:
                now_stats = dict(g.stats)
            if now_stats["chatter_blocked"] != last["chatter_blocked"]:
                print(f"{datetime.datetime.now():%H:%M:%S}  chatter presses blocked so far: {now_stats['chatter_blocked']}", flush=True)
            last = now_stats

    threading.Thread(target=printer, daemon=True).start()
    if a.no_unstick:
        mode = "chatter filter only"
    elif a.no_resume:
        mode = f"chatter filter + tap {key} to unstick W"
    else:
        mode = f"chatter filter + tap {key} to unstick W, letting go of {key} resumes forward"
    print(f"W key guard running: {mode}. Close this window to stop.", flush=True)
    if logging_on:
        print(f"W and {key} events are logged to {LOG_PATH}\n", flush=True)
    log_event(f"guard started: {mode}")
    msg = wt.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
    except KeyboardInterrupt:
        pass
    finally:
        user32.UnhookWindowsHookEx(h)
        stop.set()
        if logging_on:
            writer.join(timeout=3)
        with lock:
            s = dict(g.stats)
        print(f"stopped. chatter blocked {s['chatter_blocked']}, unsticks {s['unsticks']}, resumes {s['resumes']}, stuck repeats blocked {s['stuck_blocked']}, holds restored {s['holds_restored']}")


if __name__ == "__main__":
    main()
