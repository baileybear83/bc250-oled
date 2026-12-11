#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""
Find which I2C bus the OLED is on. Lists every I2C adapter and checks for a
display at 0x3C / 0x3D. Needs root (or access to /dev/i2c-*) and the i2c-dev
module:

    sudo modprobe i2c-dev
    sudo python3 tools/find_oled.py

Uses only the standard library, so it works before anything else is installed.
"""
import fcntl
import glob
import os
import sys

I2C_SLAVE = 0x0703
CANDIDATES = (0x3C, 0x3D)


def probe(bus, addr):
    """True if a device answers a 1-byte read at addr."""
    try:
        fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
    except OSError:
        return None
    try:
        fcntl.ioctl(fd, I2C_SLAVE, addr)
        os.read(fd, 1)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def main():
    adapters = sorted(glob.glob("/sys/class/i2c-dev/i2c-*"),
                      key=lambda p: int(p.rsplit("-", 1)[1]))
    if not adapters:
        sys.exit("No /dev/i2c-* devices. Run 'sudo modprobe i2c-dev' first.")
    found = []
    print(f"{'bus':>4}  {'adapter':<38} display")
    for path in adapters:
        bus = int(path.rsplit("-", 1)[1])
        try:
            with open(os.path.join(path, "name")) as f:
                name = f.read().strip()
        except OSError:
            name = "?"
        hits = []
        for addr in CANDIDATES:
            r = probe(bus, addr)
            if r is None:
                hits = ["(no permission, run with sudo)"]
                break
            if r:
                hits.append(hex(addr))
                found.append((bus, addr))
        print(f"{bus:>4}  {name[:38]:<38} {' '.join(hits) or '-'}")
    print()
    if found:
        bus, addr = found[0]
        print(f"Display found. Install with:  OLED_BUS={bus} OLED_ADDR={addr:#x} ./install.sh")
    else:
        print("No display answered. Check the wiring (SDA/SCL swapped is the usual cause).")


if __name__ == "__main__":
    main()
