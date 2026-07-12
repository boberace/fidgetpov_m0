"""Toggle dotstar strip red/blue at 20% brightness on every PA05 edge.

PA05 is a photointerrupter input (toothed-wheel spinner), IRQ on both
rising and falling edges (two toggles per tooth). The IRQ handler runs
in hard-interrupt context, where any Python object-level work --
DotStar.fill()/show() do per-pixel loops + per-byte brightness scaling
+ a bytearray alloc -- is too slow to keep up with a fast-spinning
wheel. So all of that is precomputed ONCE at startup into two static
output buffers (RED_BUF/BLUE_BUF), and the hot path is just a raw
spi.write() of a static buffer -- the cheapest possible operation.

Also uses real hardware SPI (SERCOM1) rather than bit-banged SoftSPI
(see test_dotstar.py, which uses SoftSPI): PA00/PA01 happen to be valid
SERCOM1 PAD0/PAD1 (MOSI/SCK) on this chip, so the existing dotstar
wiring works unchanged. SoftSPI measured ~3.6ms per 8-LED frame
*regardless of requested baudrate* (its bit-bang loop has a fixed
floor) -- that's how long LED 7 lags behind LED 0 lighting up, which is
what smears a spinning straight line into a curve. Hardware SPI at
8MHz does the same frame in ~0.1ms, cutting that lag ~37x. MISO is
wired to PA31 (SWDIO) only because the driver requires *a* valid
SERCOM1-pad pin there -- nothing is actually connected to it, and it's
otherwise unused unless a SWD debug probe is attached.
"""
import machine
import micropython
import time
from micropython_dotstar import DotStar

NUM_LEDS = 8
BRIGHTNESS = 0.2
RED = tuple(int(c * BRIGHTNESS) for c in (255, 0, 0))
BLUE = tuple(int(c * BRIGHTNESS) for c in (0, 0, 255))

spi = machine.SPI(
    1,
    baudrate=8_000_000,
    polarity=0,
    phase=0,
    sck=machine.Pin("PA01"),
    mosi=machine.Pin("PA00"),
    miso=machine.Pin("PA31"),  # unused dummy pin, must be a valid SERCOM1 pad
)
# brightness=1.0 here: baked into RED/BLUE above so show() would take the
# fast (unscaled) path -- but we bypass show()/fill() in the hot path
# entirely and just snapshot the resulting wire buffers below.
dotstar = DotStar(spi, NUM_LEDS, brightness=1.0, auto_write=False)

dotstar.fill(RED)
RED_BUF = bytes(dotstar._buf)
dotstar.fill(BLUE)
BLUE_BUF = bytes(dotstar._buf)

_is_red = True
_last_us = 0
_DEBOUNCE_US = 300  # reject same-edge re-triggers faster than this (elec. noise)


def _apply(_):
    global _is_red
    spi.write(RED_BUF if _is_red else BLUE_BUF)
    _is_red = not _is_red


def _on_change(pin):
    global _last_us
    now = time.ticks_us()
    if time.ticks_diff(now, _last_us) < _DEBOUNCE_US:
        return
    _last_us = now
    try:
        micropython.schedule(_apply, 0)
    except RuntimeError:
        pass  # scheduler queue full; drop this edge rather than crash the ISR


sensor = machine.Pin("PA05", machine.Pin.IN, machine.Pin.PULL_UP)
sensor.irq(trigger=machine.Pin.IRQ_RISING | machine.Pin.IRQ_FALLING, handler=_on_change)

spi.write(RED_BUF)
print("photo_toggle armed (fast path): PA05 edge (rising+falling) -> red/blue @ 20%")
