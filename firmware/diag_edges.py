"""Diagnostic: record PA05 edge-to-edge intervals (no debounce, no LEDs).

Used to figure out why test_pov_patterns.py images "don't stay in
place". First cut of this (a growing Python list in the ISR) hit
MemoryError on this board's tiny heap -- fixed here with a preallocated
array.array so the ISR never allocates. Also tracks pin.value() at each
edge so we can see if rising vs falling edge counts are balanced (an
imbalance would mean we're systematically missing one edge type).
"""
import machine
import time
from array import array

_N = 150
intervals = array("i", [0] * _N)
_count = 0
_last_us = 0
_rising = 0
_falling = 0

sensor = machine.Pin("PA05", machine.Pin.IN, machine.Pin.PULL_UP)


def _on_change(pin):
    global _count, _last_us, _rising, _falling
    now = time.ticks_us()
    if pin.value():
        _rising += 1
    else:
        _falling += 1
    if _last_us and _count < _N:
        intervals[_count] = time.ticks_diff(now, _last_us)
        _count += 1
    _last_us = now


sensor.irq(trigger=machine.Pin.IRQ_RISING | machine.Pin.IRQ_FALLING, handler=_on_change)
print("diag_edges armed: recording up to %d PA05 edge intervals (us), no debounce" % _N)


def report():
    n = min(_count, _N)
    if n == 0:
        print("no edges captured yet")
        return
    vals = list(intervals[:n])
    lo = min(vals)
    hi = max(vals)
    avg = sum(vals) / n
    print("captured", n, "of", _count, "total edges seen")
    print("rising:", _rising, " falling:", _falling)
    print("interval min=%d max=%d avg=%.1f us" % (lo, hi, avg))
    for thresh in (100, 300, 1000, 5000):
        print("  count <", thresh, "us:", sum(1 for x in vals if x < thresh))
    print("first 60:", vals[:60])
