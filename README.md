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
- Button 1 on `PA03`: externally pulled low via a 10k resistor, driven
  to 3.3V when pressed (active-high)
- Speaker on `PA02` through a PAM8301 class-D amp into a 1W speaker;
  the amp's shutdown (SD) pin is on `PA15` and must be driven high to
  enable output

DotStar data/clock run on real hardware SPI (SERCOM1), not bit-banged
`SoftSPI`: `PA00`/`PA01` happen to be valid SERCOM1 MOSI/SCK pads on this
chip. This matters a lot for the POV display -- bit-banged SoftSPI took a
fixed ~3.6ms per 8-LED frame *regardless of requested baudrate*, which is
how long the last LED in the chain lagged behind the first; hardware SPI
at 8MHz does the same frame in ~0.1ms.

## Firmware layout (`firmware/`)

- `main.py` -- boot entry point: `import test_pov_patterns`, then
  `gc.collect()`, then `import mario_button`, in that order.
  `mario_button` must be imported last since its own setup ends in an
  infinite loop (it never returns -- see below); `test_pov_patterns`
  only registers a Pin IRQ and returns, so importing it first doesn't
  block anything. The `gc.collect()` between them is load-bearing, not
  decorative: importing both back-to-back with no collection in between
  reliably raised `MemoryError: memory allocation failed, allocating
  136 bytes` compiling `mario_button.py` -- not from running out of
  heap (`gc.mem_free()` showed 20k+ bytes free), but from
  fragmentation left behind by `test_pov_patterns`' own setup (its
  `CANVAS_BUFS` precomputation churns through a lot of small
  allocations). `gc.collect()` reclaims the garbage from that churn
  before the next compile, which was enough to fix it; reproduced and
  confirmed both ways on-device. The two modules don't share any pins,
  and `test_pov_patterns`'s PA05 edge counting happens in a hard IRQ
  that preempts whatever `mario_button`'s loop is doing (including
  mid-tune), so a POV frame redraw can lag behind the wheel by up to
  one tune's length but never loses sync -- same self-correcting
  behavior described in that file's docstring for dropped/delayed
  `schedule()` calls.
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
- `mario_button.py` -- pressing button 1 (`PA03`, active-high, external
  10k pull-down) plays the first 7 notes of the Super Mario Bros. theme
  (E5 E5 E5 C5 E5 G5 G4 / MIDI pitches 76 76 76 72 76 79 67) through the
  PAM8301 speaker amp on `PA02`. Its docstring is deliberately terse
  (see `main.py`'s entry above for why); the design detail lives here:
  - **`PA15` (amp shutdown/SD) must be driven high.** Left unconfigured
    it floats, which leaves the PAM8301 disabled -- silent no matter
    what `PA02` does. This was the cause of an earlier "no sound at
    all" bug during bring-up.
  - **Square wave is bit-banged (`Pin.value()` + `time.sleep_us`), not
    `machine.PWM`.** `PA02` has no TC/TCC PWM mux on this SAMD21 --
    `machine.PWM(Pin("PA02"))` raises `ValueError: not a PWM Pin`
    (confirmed on-device probing every candidate pin). Plain digital
    output works fine for a bit-banged tone.
  - **"Half amplitude" is a duty cycle of ~1/6, not 1/2 or 1/4.** The
    PAM8301's input is AC-coupled, so it only "sees" the square wave's
    fundamental frequency component, whose amplitude is proportional to
    `sin(pi*d)` for duty cycle `d` (maximized at `d=0.5`, the usual
    "full volume" tone). Solving `sin(pi*d)=0.5` gives `d=1/6`.
  - **Playback runs in the main loop, not the button IRQ or a
    `micropython.schedule` callback.** Each note blocks tens of ms
    doing the bit-bang; parking that long in a hard IRQ or the shared
    schedule queue would stall anything else relying on them returning
    promptly (see `test_pov_patterns.py` / `photo_toggle.py`). The IRQ
    only debounces (200ms) and sets a `_pending` flag for the main loop
    to pick up.
  - **Note timing** (`(freq_hz, duration_ms, gap_ms)` per note in
    `NOTES`) started from a literal MIDI transcription (150/300ms
    note-on lengths, 100/20/200/700ms rests) but that played correctly
    while sounding sluggish; the shipped gaps are half the original
    MIDI rest values (700ms -> 350ms for the worst offender), tuned by
    ear on real hardware.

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
