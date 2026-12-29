# Starter Workspace — `browser-float-layout-clear-22793`

Deterministic Python 3.12 CSS 2.1 block & paragraph layout engine (`engine.py`) passing 8 baseline non-float smoke tests (`test_base.py`), where left/right float exclusion intervals, line-by-line paragraph wrapping around staggered dual-side floats (reporting `start`, `end`, `text`, `baseline`, `available_interval`), `clear: left | right | both | none`, nearest-release-boundary advancement, oversized character/word/float zero-drop/zero-loop fallback, and BFC float avoidance & enclosure remain to be implemented.

```bash
python3 -m unittest test_base.py -v
python3 engine.py sample.json
```

See `../task.md` for full specification. Use Python 3.12 standard library only.
