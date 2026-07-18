import gc

import test_pov_patterns

gc.collect()  # compact the heap before the next import -- back-to-back
# imports of two sizeable modules fragment the SAMD21's small heap badly
# enough that mario_button's import fails with MemoryError even though
# plenty of bytes are free in total (confirmed by reproducing it without
# this collect()).
import mario_button
