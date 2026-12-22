# W Key Guard

Filters input from a faulty W key on Windows.

## What it does

- Blocks W presses that arrive within 30 ms of a release (chatter).
- Releases a stuck W while S is held. When S is let go, W is pressed again if the switch is still stuck.

## Requirements

- Windows
- Python 3, no packages

## Usage

```
python wkeyguard.py
```

Or run `Start WKeyGuard.bat`. Close the window to stop.

| Option | Effect |
|---|---|
| `--chatter-ms N` | Chatter window in milliseconds. Default 30 |
| `--unstick-key S` | Key that releases a stuck W. Default S |
| `--no-unstick` | Only filter chatter |
| `--no-resume` | Do not press W again when the unstick key is let go |
| `--log` | Log W and unstick key events to `w_events.log`. Off by default |

## Notes

- Uses a low-level keyboard hook and sends synthetic W events. Not approved by any anti-cheat. Check the rules of your game before use.
- No network access. Nothing is written to disk without `--log`.
- Cannot detect a new press while the switch is physically stuck.
- QWERTY layout only. Other layouts are untested.

## Tests

```
python -m unittest test_guard_logic
```

## License

MIT
