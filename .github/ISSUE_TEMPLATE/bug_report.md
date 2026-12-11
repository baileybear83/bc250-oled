---
name: Bug report
about: Something isn't working
labels: bug
---

**What happened**

**What you expected**

**Setup**
- Board: (BC-250 / other)
- OS and version: (e.g. Bazzite 43)
- Display: (size, controller, I2C address)
- Bus from `sudo python3 tools/find_oled.py`:

**Service log**
```
journalctl -u oled-temps -n 50
```
