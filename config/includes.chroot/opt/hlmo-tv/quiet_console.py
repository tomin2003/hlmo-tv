# SPDX-License-Identifier: GPL-3.0-or-later
import os
import termios

with open('/dev/tty1', 'rb+', buffering=0) as tty:
    attributes = termios.tcgetattr(tty)
    attributes[3] &= ~(termios.ECHO | termios.ECHONL)
    termios.tcsetattr(tty, termios.TCSAFLUSH, attributes)
    tty.write(b'\x1b[3J\x1b[2J\x1b[H\x1b[?25l')
