# JK BMS Native Linux

A native Linux desktop application to **monitor and configure JK BMS batteries over RS485**, by USB or through the
network: readings, settings, commands, log and firmware. No Wine, no browser, no web server, no account.

![Overview of two batteries in parallel](docs/overview.png)

*All the pictures show the built-in demonstration: these batteries are invented.*

- [What it shows](#what-it-shows)
- [What it can change](#what-it-can-change): [settings](#settings), [commands](#commands),
  [firmware](#firmware-update)
- [What was tried on real batteries](#what-was-tried-on-real-batteries)
- [Install](#install)
- [Which RS485 port?](#which-rs485-port) and [over the network](#over-the-network)

## What it shows

**All the batteries together.** Every BMS on the bus, and their total when they are in parallel: state of charge,
amp-hours remaining and left to charge, current, power, voltage. The state of charge has a decimal, worked out from
the amp-hours, where the BMS only publishes a whole percentage.

**Each battery in detail**, on a tab of its own:

- the voltage of each cell, its distance from the average, the highest and the lowest;
- the resistance of each balancing wire, and which ones are in alarm;
- alarms, in words;
- charge, discharge, balancing, heating, precharge, buzzer, dry contacts, charge phase;
- temperatures of the MOS and of each probe;
- cycles, total amp-hours, state of health, running time;
- model, firmware and hardware versions, serial number;
- the time left before each protection releases, the clock, the correction factors, the protocols offered, and
  every other register JK documents.

![Cells and balancing wires of one battery](docs/battery.png)

**The log of the BMS**, on request: what happened and when, with the voltage, the current, the amp-hours, the
extreme cells and the temperatures at that moment.

**Preferences**: light or dark theme, English or French, and how often the BMS are asked, from every second to every
minute. The version is there too, and in the title of the window. By default the theme and the language are those of
the desktop.

## What it can change

Everything here needs a direct connection to one BMS. **Nothing is ever changed through a bus between BMS**: the
connection must be one you described as leading to a single BMS (*Ask the BMS* on USB, *One BMS, on its own port* on
a converter), where one board answers and no master was heard for 20 seconds. Until then the buttons stay off, and the page says why.
Every change asks for a confirmation and is sent once.

### Settings

Double-click a setting marked ✎. After the change, the setting is read back: what the BMS then holds is what you are
told.

![Settings of one battery](docs/settings.png)

| Group | Settings |
|---|---|
| Battery | cell count, capacity, voltages for 0 % and 100 % |
| Charge | requested charge and float voltages and durations, float mode |
| Protections | cell over- and under-voltage, over-currents and short circuit with their delays, temperatures of charge, discharge and MOS, and the recovery value of each |
| Switches | charge, discharge, balancing, heating, screen, smart sleep, parallel current limiter, emergency start by button, and the others |
| Balancing | start voltage, trigger difference, maximum current, connection resistance of each cell |
| Outputs | what triggers and stops the buzzer and the two dry contacts |
| Names and access | Bluetooth name, user data, Bluetooth and settings passwords |
| Communication | address, UART1, UART2 and CAN protocols |

The settings and their limits are those of JK's own application, and the voltages and temperatures must stay in the
order the BMS itself checks: for the two heating temperatures, it is not the same before and after firmware 15.41. A
BMS may refuse some of them, and then you are told so: on PB models, for instance, the address comes from the switches
on the case. The emergency discharge duration can be set, but not read back.

A BMS hands its passwords to anyone who asks over RS485. The application keeps them hidden until you tick a box, and
never saves them nor sends them anywhere.

### Commands

![Commands and log of one battery](docs/commands.png)

| Command | What it does |
|---|---|
| Set the clock | Gives the BMS the time of the computer. |
| Calibrate the voltage, the current | Corrects its measurements from the value you read on a meter. |
| Emergency discharge | Lets the battery supply for a while in spite of its low voltage protection. Again to stop it. |
| Restart, switch off | Once switched off, the BMS has to be woken up on the spot. |
| Settings for LFP, Li-ion, LTO | Replaces **all** the settings by JK's own for that chemistry, capacity and cell count included. |
| Back to factory state | Every setting goes back to its factory value. |
| Erase everything | Settings, counters, log and calibrations. |

Reading the log also needs this kind of connection, but changes nothing in the BMS.

### Firmware update

It installs a `.jkbms` file from JK; none is included. The file must be for the same model and hardware series. One
that is not newer, or past the expiry date JK gave it, needs an extra tick. You are told beforehand when the update
will make the BMS lose its settings.

**An interrupted update can leave the BMS without a program**, and it then has to be opened to be repaired. Isolate
the battery first: it is not protected meanwhile. A USB adapter is safer than a network converter.

## What was tried on real batteries

On one installation: two PB2A16S20P V15 in parallel, updated from firmware 15.39 to 15.41. Last updated for
version 0.5.2; what the versions 0.5 add was only tried on simulated boards.

| Tried on a real BMS | Result |
|---|---|
| Reading, through a USB adapter and through a network converter | works on both; the values compared with Bluetooth match |
| Set the clock | works on both |
| Read the log | works, on one of them |
| Change a setting: *Screen always on*, off then on again | works, on one of them |
| Update the firmware, from 15.39 to 15.41, through a USB adapter | works on both, but **every setting came back as JK's own for LTO** (40 Ah, 2.7 V per cell): see below |
| *Settings for LFP*, through a network converter | works on both; the board does not answer the command |
| Change 13 of the other settings, through a network converter | works; the 15.41 firmware ignored *Discharge over-current*, levels 2 and 3 |

**From 15.39 to 15.41, the settings are lost**, and going back, not tried, should do the same. 15.39 wants the heating
to start at a higher temperature than it stops, 15.41 the opposite. A BMS that finds one wrong setting when it starts
replaces them all. Write your settings down first, keep the battery isolated and its CAN cable unplugged, and put them
all back before using it again. The names, passwords and protocols were kept.

**Not yet tried on a real BMS**, only on simulated boards: the other settings, the other commands, and a firmware
update through a network converter. That one went through a real Waveshare converter five times, with cuts on purpose,
but towards a simulated BMS: how the loader of a real one bears the short silences it leaves inside a block is unknown.

Other models are untested. Reports are welcome in the
[issues](https://github.com/tlamoureux24/jkbms-native-linux/issues).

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
