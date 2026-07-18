""" Button PA03 -> 7 Mario notes on speaker PA02 via PAM8301 (SD=PA15).
Full design rationale (pin choices, duty-cycle amplitude math, why
playback runs in the main loop not the IRQ) is in README.md -- kept out
of this docstring because compiling it alongside test_pov_patterns.py's
own docstring fragments the SAMD21's small heap enough to MemoryError
on import (reproduced/confirmed on-device; see git history for details).
"""
import machine
import math
import time

BUTTON_PIN = "PA03"
SPEAKER_PIN = "PA02"
AMP_SD_PIN = "PA15"
DEBOUNCE_US = 200_000

HALF_DUTY = math.asin(0.5) / math.pi  # ~1/6 duty cycle for ~half amplitude

# E5 E5 E5 C5 E5 G5 G4; (freq_hz, duration_ms, gap_ms) -- see README.md.
NOTES = [
    (659, 150, 50),   # E5
    (659, 150, 50),   # E5
    (659, 150, 50),   # E5
    (523, 150, 10),   # C5
    (659, 300, 100),  # E5 (quarter note)
    (784, 300, 350),  # G5 (quarter note)
    (392, 300, 0),    # G4 (quarter note)
]

button = machine.Pin(BUTTON_PIN, machine.Pin.IN)
speaker = machine.Pin(SPEAKER_PIN, machine.Pin.OUT)
speaker.value(0)
amp_sd = machine.Pin(AMP_SD_PIN, machine.Pin.OUT)
amp_sd.value(1)  # take PAM8301 out of shutdown

_last_press_us = 0
_pending = False


def _on_press(pin):
    global _last_press_us, _pending
    now = time.ticks_us()
    if time.ticks_diff(now, _last_press_us) < DEBOUNCE_US:
        return
    _last_press_us = now
    _pending = True


def _tone(freq, dur_ms):
    period_us = 1_000_000 // freq
    high_us = int(period_us * HALF_DUTY)
    low_us = period_us - high_us
    end = time.ticks_add(time.ticks_ms(), dur_ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        speaker.value(1)
        time.sleep_us(high_us)
        speaker.value(0)
        time.sleep_us(low_us)


def _play_song():
    for freq, dur_ms, gap_ms in NOTES:
        _tone(freq, dur_ms)
        if gap_ms:
            time.sleep_ms(gap_ms)


button.irq(trigger=machine.Pin.IRQ_RISING, handler=_on_press)

print("mario_button armed: PA03 press -> first 7 notes of the Mario theme on PA02 @ ~half amplitude")

while True:
    if _pending:
        _pending = False
        _play_song()
    time.sleep_ms(10)
