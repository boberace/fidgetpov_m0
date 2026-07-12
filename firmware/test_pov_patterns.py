"""8x48 'Atari-sprite' POV canvas test for the toothed-wheel spinner.

Distinct from photo_toggle.py (red/blue toggle -- see that file's
docstring for the hardware-SPI / precomputed-buffer / hard-IRQ
rationale, which is reused here unchanged).

The wheel has 24 teeth, and both edges are used (24 * 2 = 48 events per
revolution), so persistence of vision resolves one full revolution into
a single fixed 8 (LED rows) x 48 (angular column) canvas -- the whole
circumference is one static image, not a repeating/switching pattern.
Column index is just edge_count % 48: purely a function of angular
position, not how many revolutions have happened, so it can't drift out
of sync with the wheel and self-corrects immediately after any dropped
edge (a previous revolution-counting version of this test drifted and
never showed a stable image).

CANVAS lays out 5 fixed 8x8 sprites around the circle with dead
(all-off) columns between each -- including the wrap from the last
sprite back to the first -- so they read as separate images instead of
bleeding together.

The image kept visibly shifting through two earlier designs of this
handler, which is why _on_change below is unusually strict about doing
*nothing* except incrementing an integer:

  1st attempt: deferred spi.write() out of the hard IRQ via
  micropython.schedule() (guarded by a time-based debounce). schedule()
  has a shallow queue -- if edges arrived faster than it drained,
  schedule() raised RuntimeError and that edge's column advance was
  silently dropped, permanently shifting _edge_count out of phase.

  2nd attempt: called spi.write() (~100us) directly in the hard IRQ,
  reasoning that hardware SPI is fast enough now. This was worse, not
  better: for that ~100us on *every single edge*, the interrupt line is
  "busy" servicing it, and the SAMD21's EIC can only latch one pending
  edge per source -- any second real edge arriving inside that window
  is silently coalesced (lost) at the hardware level, before software
  ever sees it. Drift got worse, not better, especially at speed.

Both failure modes share a root cause: something slow (a schedule call
or an SPI transfer) sat between "a real edge happened" and "the
position counter is updated". The fix is to never let that be true.
_on_change does the absolute minimum a CPU instruction can do -- bump
an int -- so the interrupt line is essentially never busy and can't
miss a subsequent edge. The (deferred, can-be-dropped) display update
in _apply always reads the *current* _edge_count rather than snapshot
data from the edge that triggered it, so even if some scheduled display
updates are skipped, the counter itself never loses count and the
display self-corrects to the true current position instead of
accumulating permanent drift. Also no debounce: photointerrupters don't
bounce like a mechanical switch, and a time-based filter can only ever
drop a real edge, never help.
"""
import machine
import micropython
from micropython_dotstar import DotStar

NUM_LEDS = 8
BRIGHTNESS = 0.2
TEETH_PER_REV = 24
CANVAS_COLUMNS = TEETH_PER_REV * 2  # both edges -> 48
IMAGE_WIDTH = 8

OFF = (0, 0, 0)


def _scale(color):
    return tuple(int(c * BRIGHTNESS) for c in color)


# Each sprite: (name, color, 8 rows). Row i is one LED-chain snapshot;
# bit j (LSB = LED0) is lit if set. Aesthetic reference only -- these
# are simple recognizable 8x8 sprites, not pixel-exact reproductions.
SPRITES = [
    ("checker", _scale((255, 255, 255)), [0b10101010, 0b01010101] * 4),
    ("heart", _scale((255, 0, 0)), [
        0b00000000, 0b01100110, 0b11111111, 0b11111111,
        0b11111111, 0b01111110, 0b00111100, 0b00011000,
    ]),
    ("smiley", _scale((255, 255, 0)), [
        0b00111100, 0b01000010, 0b10100101, 0b10000001,
        0b10100101, 0b10011001, 0b01000010, 0b00111100,
    ]),
    ("invader", _scale((0, 255, 0)), [
        0b00111100, 0b01111110, 0b11011011, 0b11111111,
        0b10111101, 0b00100100, 0b01011010, 0b10100101,
    ]),
    ("diamond", _scale((0, 0, 255)), [
        0b00011000, 0b00111100, 0b01111110, 0b11111111,
        0b11111111, 0b01111110, 0b00111100, 0b00011000,
    ]),
]

# Gap (dead columns) placed after each sprite, in order, including the
# wrap-around gap after the last sprite back to the first. Sized so
# 5 * IMAGE_WIDTH + sum(GAPS) == CANVAS_COLUMNS exactly.
GAPS = [1, 1, 1, 1, 4]
assert len(GAPS) == len(SPRITES)
assert len(SPRITES) * IMAGE_WIDTH + sum(GAPS) == CANVAS_COLUMNS

spi = machine.SPI(
    1,
    baudrate=8_000_000,
    polarity=0,
    phase=0,
    sck=machine.Pin("PA01"),
    mosi=machine.Pin("PA00"),
    miso=machine.Pin("PA31"),  # unused dummy pin, must be a valid SERCOM1 pad
)
dotstar = DotStar(spi, NUM_LEDS, brightness=1.0, auto_write=False)


def _build_column_buf(color, row_byte):
    for led in range(NUM_LEDS):
        dotstar[led] = color if (row_byte >> led) & 1 else OFF
    return bytes(dotstar._buf)


# CANVAS[col] -> (color, row_byte) for the whole 48-column circumference.
CANVAS = []
for (_name, color, rows), gap in zip(SPRITES, GAPS):
    for row_byte in rows:
        CANVAS.append((color, row_byte))
    for _ in range(gap):
        CANVAS.append((OFF, 0))
assert len(CANVAS) == CANVAS_COLUMNS

# Precomputed once at startup so the hard-IRQ hot path is just a raw
# spi.write() -- CANVAS_BUFS[column_i] is the exact wire buffer to send.
CANVAS_BUFS = [_build_column_buf(color, row_byte) for color, row_byte in CANVAS]

_edge_count = 0
_displayed_col = -1


def _apply(_):
    # Always reads the LATEST _edge_count, not a value captured at
    # schedule-time -- if some scheduled calls get skipped (queue full),
    # the next one that runs still lands on the true current position.
    global _displayed_col
    col = _edge_count % CANVAS_COLUMNS
    if col != _displayed_col:
        spi.write(CANVAS_BUFS[col])
        _displayed_col = col


def _on_change(pin):
    # Do as close to nothing as a CPU instruction allows: the interrupt
    # line must be free again immediately so a fast-following real edge
    # is never coalesced away by the EIC while this handler is busy.
    global _edge_count
    _edge_count += 1
    try:
        micropython.schedule(_apply, 0)
    except RuntimeError:
        pass  # queue full; _apply will still catch up next time it runs


sensor = machine.Pin("PA05", machine.Pin.IN, machine.Pin.PULL_UP)
sensor.irq(trigger=machine.Pin.IRQ_RISING | machine.Pin.IRQ_FALLING, handler=_on_change)

spi.write(CANVAS_BUFS[0])
_displayed_col = 0
print(
    "test_pov_patterns armed: PA05 edge steps a fixed %dx%d canvas (%d sprites) @ %d teeth/rev"
    % (NUM_LEDS, CANVAS_COLUMNS, len(SPRITES), TEETH_PER_REV)
)
