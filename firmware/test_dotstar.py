"""DotStar (APA102) test for SAMD21: 8 LEDs, data=PA00, clock=PA01.

Uses the official micropython_dotstar.DotStar driver (port of
Adafruit's CircuitPython DotStar library) over a bit-banged SoftSPI.
PA02 is used as a dummy/unused MISO pin -- it must be a *different*
pin than PA00, otherwise SoftSPI reconfigures the data pin as an
input and corrupts the output.

This manual/visual test intentionally keeps SoftSPI (any GPIO works,
no need to find a valid SERCOM pad) since raw throughput doesn't matter
here. photo_toggle.py (the interrupt-driven production script) instead
uses real hardware SPI with a different dummy pin (PA31) because it
needs the speed -- see that file's docstring for why.
"""
import time
import machine
from micropython_dotstar import DotStar

NUM_LEDS = 8

spi = machine.SoftSPI(
    baudrate=2_000_000,
    polarity=0,
    phase=0,
    sck=machine.Pin("PA01"),
    mosi=machine.Pin("PA00"),
    miso=machine.Pin("PA02"),  # unused dummy pin, must differ from mosi
)

dotstar = DotStar(spi, NUM_LEDS, brightness=0.1, auto_write=False)


def chase(color, delay=0.08):
    for i in range(NUM_LEDS):
        dotstar.fill((0, 0, 0))
        dotstar[i] = color
        dotstar.show()
        time.sleep(delay)
    dotstar.fill((0, 0, 0))
    dotstar.show()


def main():
    print("dotstar test: data=PA00 clock=PA01, %d leds" % NUM_LEDS)
    for color, name in [((255, 0, 0), "red"), ((0, 255, 0), "green"), ((0, 0, 255), "blue")]:
        print("chase", name)
        chase(color)
    print("fill white")
    dotstar.fill((255, 255, 255))
    dotstar.show()
    time.sleep(1)
    dotstar.fill((0, 0, 0))
    dotstar.show()
    print("done")


if __name__ == "__main__":
    main()
