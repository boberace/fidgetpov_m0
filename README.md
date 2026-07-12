# fidgetpov_m0

A SAMD21 MicroPython board driving 8 DotStar (APA102) LEDs, used as a
persistence-of-vision (POV) display on a hand-spun toothed wheel with a
photointerrupter for angular sync.

## Hardware

- Board: Generic SAMD21J18 running MicroPython 1.28.0
- 8x DotStar (APA102) LEDs: data on `PA00`, clock on `PA01`
- Photointerrupter on `PA05`, reading a 24-tooth reflector on the spinner
- `PA31` (normally SWDIO) is wired as a dummy/unused MISO pin -- see
  `firmware/test_pov_patterns.py` docstring for why hardware SPI needs it

DotStar data/clock run on real hardware SPI (SERCOM1), not bit-banged
`SoftSPI`: `PA00`/`PA01` happen to be valid SERCOM1 MOSI/SCK pads on this
chip. This matters a lot for the POV display -- bit-banged SoftSPI took a
fixed ~3.6ms per 8-LED frame *regardless of requested baudrate*, which is
how long the last LED in the chain lagged behind the first; hardware SPI
at 8MHz does the same frame in ~0.1ms.

## Firmware layout (`firmware/`)

- `main.py` -- boot entry point, just `import test_pov_patterns`
- `test_pov_patterns.py` -- the main POV display: a fixed 8 (LED rows) x
  48 (angular column) canvas, addressed by `edge_count % 48` so it can
  never drift out of phase with the wheel. Holds 5 sprites (checker,
  heart, smiley, invader, diamond) separated by dead columns. See its
  docstring for the interrupt-handler design history -- two earlier
  versions caused visible image drift by letting something slow
  (a deferred SPI write, or the write done directly in the ISR) sit
  between "a real edge happened" and "the position counter updated".
  The current version bumps the counter first, unconditionally, and
  lets the (droppable) display update self-correct after.
- `photo_toggle.py` -- simpler demo: toggles the strip red/blue at 20%
  brightness on every PA05 edge. Good smoke test for wiring/interrupts
  before touching the POV canvas.
- `test_dotstar.py` -- manual visual test (no photointerrupter): chases
  red/green/blue across the strip, then a white fill. Intentionally
  uses bit-banged `SoftSPI` since raw throughput doesn't matter for a
  one-off visual check.
- `micropython_dotstar.py` -- vendored, comment-stripped copy of
  [mattytrentini/micropython-dotstar](https://github.com/mattytrentini/micropython-dotstar)
  (a MicroPython port of Adafruit's CircuitPython DotStar library).
  Comments/docstrings are stripped because compiling the full commented
  file on-device exhausts the SAMD21's small heap; logic is unchanged
  from upstream.
- `diag_edges.py` -- standalone diagnostic that records raw PA05
  edge-to-edge intervals (no debounce, no LED writes) for debugging
  photointerrupter timing/sync issues.

## Deploying to the board

There's no `mpremote`/`ampy`/`rshell` in this environment, so
`tools/raw_repl.py` is a minimal from-scratch MicroPython raw-REPL
client (pyserial only) used to push files and run code over USB:

```sh
python3 tools/raw_repl.py put firmware/main.py main.py
python3 tools/raw_repl.py put firmware/test_pov_patterns.py test_pov_patterns.py
python3 tools/raw_repl.py "import machine; machine.reset()"
```

It assumes the board is at `/dev/ttyACM0` -- edit the `PORT` constant at
the top of the file if yours differs.
