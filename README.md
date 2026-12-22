# W Key Guard

A small Windows program that keeps a keyboard with a broken W switch usable in games.

My W key started sticking: I let go and my character kept walking. Cleaning it did not help, and I did not want to
rebind movement to another key. So I wrote something that sits between the keyboard and the game and corrects it.

## What it fixes

| Problem | What the guard does |
|---|---|
| Chatter: one press arrives as several | The first release gets through, then any W press within 30 ms is blocked, so a burst becomes one short gap. If the key is still held 40 ms later, W is pressed again |
| Stuck: W stays pressed after you let go | Pressing S releases W at once, and it stays released while you hold S |
| Stuck, and you let go of S | W is pressed again, so a quick step back returns to walking. Use `--no-resume` to stay stopped instead |

## Use

Needs Windows and Python 3. No packages to install.

```
python wkeyguard.py
```

Or double-click `Start WKeyGuard.bat`. Close the window to stop. Nothing stays installed.

| Option | Effect |
|---|---|
| `--chatter-ms 30` | How soon after a release a press counts as chatter |
| `--unstick-key S` | Use a different letter to release W |
| `--no-unstick` | Only filter chatter |
| `--no-resume` | Do not press W again when the unstick key is let go |
| `--log` | Write W and unstick key events to `w_events.log`. Off by default |

## Read this first

- It uses a low-level keyboard hook, so Windows shows it every key press. It acts only on W and the unstick key.
  Without `--log` it writes nothing to disk, and it never uses the network.
- It sends synthetic W presses and releases. **No anti-cheat has reviewed or approved it.** Some games forbid
  software that sends input. Check the rules of your game. You use it at your own risk.
- It cannot see a new press while the switch is physically stuck, because the keyboard sends nothing. Replacing the
  switch is still the real fix.
- W is matched by its key code and scan code on a QWERTY layout. Other layouts are untested.

## How it works

`guard_logic.py` is a state machine with no Windows calls, so it can be tested without a keyboard. `wkeyguard.py` is
the hook around it. The guard marks its own events and counts them, so a real release never overtakes a synthetic press.

```
python -m unittest test_guard_logic
```

The tests include 3,000 random key sequences.

Built with Claude Code. I found the fault, reproduced it, tested each version in real matches and chose the behaviour.
