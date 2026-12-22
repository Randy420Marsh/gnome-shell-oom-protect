"""Keeps using some memory for a while: fill.py MEGABYTES SECONDS"""
import sys
import time

size = int(sys.argv[1]) * 2**20
memory = bytearray(size)
end = time.time() + float(sys.argv[2])
while time.time() < end:
    for page in range(0, size, 4096):
        memory[page] = (memory[page] + 1) % 256
