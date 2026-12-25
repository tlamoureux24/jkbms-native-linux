# JK BMS Native Linux

A native Linux desktop monitor for JK BMS batteries, over RS485, by USB or through the network. No Wine, no browser, no web server.

![Two invented batteries](docs/overview.png)

> **Status: 0.4.** On a real BMS, one setting was changed and put back, the screen switch, the clock was set, and
> the log was read. The other settings, the other commands and the firmware update have only been tried on
> simulated boards. Reading was tried on one real installation so far: two PB2A16S20P V15 in parallel, through an
> FTDI USB-RS485 adapter, with readings that match those taken over Bluetooth, then through a network converter.
> Other models are untested.

## What it shows

- Every battery on the bus, and their total when they are in parallel
- State of charge with a decimal, worked out from the amp-hours (the BMS only publishes a whole percentage)
- What is left to charge, current, power and voltage
- Each cell, its distance from the average, and the resistance of its balancing wire
- Temperatures, balancing, alarms, identity, settings, and every other register JK documents

English and French, light and dark.

## Changing a setting

Double-click a setting marked ✎. The application asks for the new value, then for a confirmation, sends it
once, and reads it back: what the BMS then holds is what you are told.

**Nothing is ever changed through a bus.** Changes are only possible on a connection you described as leading to
one BMS (*Ask the BMS* on USB, *One BMS, on its own port* on a converter), where a single board answers and no
master was heard for 20 seconds. Listening sends nothing at all.

The settings and their limits are those of JK's own application, passwords, names and protocols included. The
voltages must stay in the order the BMS itself checks. A BMS may refuse some settings, and then you are told so:
on PB models, for instance, the address comes from the switches on the case. The emergency discharge duration can be
set, but not read back.

## Commands, log and firmware

On the same kind of connection, each after a confirmation:

- set the clock, calibrate the voltage and the current, start or stop the emergency discharge;
- restart or switch off the BMS, load JK's settings for LFP, Li-ion or LTO, go back to the factory state, erase
  everything;
- read the log of the BMS;
- install a `.jkbms` firmware file. It must be for the same model and hardware series; an older or expired file
  needs an extra tick. **An interrupted update can leave the BMS without a program**, and it then has to be opened.
  Through a network converter this has never been tried on a real BMS.

On a direct connection it also reads the Bluetooth and settings passwords, which a BMS hands to anyone who asks.
They stay hidden until you tick a box, and are never saved nor sent anywhere.

## Which RS485 port?

A BMS set to **address 0 is a bus master on its UART2 port**: it polls the others itself, about every
15 seconds. Two masters on one RS485 pair talk over each other.

| Mode | What it does |
|---|---|
| Automatic | Listens for 20 seconds. If a master is talking, keeps listening and sends nothing. If the bus is silent, asks the BMS. |
| Listen only | Never sends anything. |
| Ask the BMS | Asks straight away. For the UART1 port, or a bus with no master. |

While listening, identity (model, serial number, firmware) is not available: a master does not ask for it.

## Over the network

Instead of a USB adapter, an RS485 to Ethernet converter can sit next to the batteries. Choose *Network
converter…* in the port list and add one line per channel, saying what it is wired to:

| Wired to | What the application does |
|---|---|
| One BMS, on its own port (UART1) | Asks it for everything, every 2 seconds. |
| The bus between the BMS (UART2) | Only listens. Fewer details, about every 15 seconds. |
| I do not know | Listens for 20 seconds, then asks if nobody is talking. |

All channels are read at once. A battery reached through several of them is shown once, from the channel that
knows the most; if that one goes quiet, the bus takes over.

Each channel must be:

- a TCP server, at 115200 baud, 8N1;
- transparent: the bytes pass through unchanged. Turn off every Modbus, polling, heartbeat and registration
  function, since some of them send on the bus by themselves.

The connection is not encrypted and has no password: anything on your network can talk to the BMS through it.
Never open it to the Internet.

Tried with one converter so far, a Waveshare 4-CH RS485 TO ETH (B): one channel on the bus and one on each
BMS's own port. On that one every channel is a device of its own, with its own IP address, and a reset puts
all four on 192.168.1.254. Give them different addresses one at a time.

## Install

From the [releases page](https://github.com/tlamoureux24/jkbms-native-linux/releases):

- **Any distribution**: the `.AppImage`. One file, nothing to install. Make it executable and start it. It needs
  an x86-64 computer and glibc 2.35 or later (Ubuntu 22.04, Debian 12, Fedora 36 and everything since).
- **Arch**: `sudo pacman -U jkbms-native-linux-*.pkg.tar.zst`, which adds it to the application menu. Or
  build it yourself: `cd packaging/arch && makepkg -si`.

Or run it from the source tree, with Python 3.10 or later, PyQt6 and pyserial:

```sh
./jkbms-native          # from the source tree
./jkbms-native --demo   # two invented batteries, no hardware
```

If the port is refused, add your user to the group that owns it (`uucp` on Arch, `dialout` on Debian).

## Tests

```sh
python -m pytest
```

## Credits and licence

EUPL-1.2, see [LICENSE](LICENSE). The AppImage also contains PyQt6, so that file as a whole is distributed
under the GPL v3, which the EUPL allows.

The protocol was learned from the work of others:
[jkctl](https://github.com/pbasista/jkctl) by Peter Bašista (EUPL-1.2), and
[Multiple-JK-BMS-by-Modbus-RS485](https://github.com/phinix-org/Multiple-JK-BMS-by-Modbus-RS485) (Apache-2.0).
No JK file is included. Not affiliated with JIKONG.
