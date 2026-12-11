# Hardware and wiring

> [!WARNING]
> Power the board off before you connect or move anything on the header, and
> check the pins with a multimeter first. Wiring to the wrong pin of an LPC header
> can damage the board.

## Parts

- AMD BC-250 board
- 128×64 I2C OLED with an SSD1306 or SSD1309 controller, at address `0x3C` or
  `0x3D`. A common 0.96″ module (pin order VCC, GND, SCL, SDA) works fine, and
  so do larger 128×64 modules.
- 2.0 mm-pitch jumper wires or a 2.0 mm connector. Standard 2.54 mm Dupont wires
  fit the header loosely and can short neighbouring pins.

## The TPMS1 header

TPMS1 is an 18-pin LPC header with 2.0 mm pitch that also carries the board's
main SMBus. Pin 1 is marked with a triangle on the silkscreen. Odd-numbered pins
are in one row and even-numbered pins in the other. Pin 13 is missing (it's the
key).

The pinout below is reverse-engineered by the BC-250 community:

```
   PCICLK  -- [  1   2 ] -- GND
   FRAME   -- [  3   4 ] -- SMB_CLK_MAIN
   PCIRST# -- [  5   6 ] -- SMB_DATA_MAIN
   LAD3    -- [  7   8 ] -- LAD2
   3V      -- [  9  10 ] -- LAD1
   LAD0    -- [ 11  12 ] -- GND
              [     14 ] -- S_PWRDWN#
   3VSB    -- [ 15  16 ] -- SERIRQ#
   GND     -- [ 17  18 ] -- GND
```

## Connections

| OLED pin | TPMS1 pin | Signal |
|---|---|---|
| GND | **2** | Ground (12, 17 and 18 are also ground) |
| VCC | **9** | 3.3 V, live only while the board is on |
| SCL | **4** | SMB_CLK_MAIN |
| SDA | **6** | SMB_DATA_MAIN |

Before you connect the screen, with the board on, check that:

- pins 2, 12, 17 and 18 read as ground
- pin 9 reads about 3.3 V

## Don't

- **Don't use pin 15 (3VSB).** It's the always-on standby rail. Use pin 9.
- **Don't use `I2C_HEADER1`.** Despite the name, it carries PMBus to the power
  regulators.

## Finding it in Linux

The SMBus shows up as several `SMBus PIIX4 adapter` buses, typically `i2c-4` to
`i2c-8`. The display is normally on **`i2c-4` (PIIX4 port 0)**. `i2c-0` to
`i2c-3` belong to the GPU's display outputs and can be ignored. To check yours,
run:

```bash
sudo modprobe i2c-dev
sudo python3 tools/find_oled.py
```

If you have `i2c-tools` installed (on Bazzite: `rpm-ostree install i2c-tools`
and reboot), this does the same check:

```bash
for n in 4 5 6 7 8; do echo "== bus $n"; sudo i2cdetect -y $n 0x3c 0x3d; done
```

The bus number can change after a hardware change. If the screen ever goes blank
after one, run the check again.
