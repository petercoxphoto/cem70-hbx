# Controlling an iOptron CEM70 through its hand controller port

*By Peter Cox*

The CEM70's hand controller port (HBX) can do most of what the USB port can, apart from unparking and guiding: read the mount's status and position, change its settings, slew, track, sync, search for zero, park and stop. No PC is involved, and there's nothing to modify inside the mount. That gives an observatory a second way to park a telescope if the imaging PC dies.

This was worked out on one CEM70 with mainboard firmware 210605, using a Raspberry Pi in place of the hand controller. Unless a table says otherwise, every command here has been run on that mount and its effect checked. Other iOptron mounts may differ, so measure yours before you connect anything.

## Before you start

- **Two of the six contacts carry 12 V, right beside a data line.** A short between them can destroy the mainboard. It's happened to another iOptron owner.
- **Don't connect an RS-232 adapter.** RS-232 and this port are both "serial", but the voltages are nothing alike. The data lines here switch between 0 V and 3.3 V, and measure about 3.1 V when idle. RS-232 swings from a negative voltage to a positive one, usually somewhere between 5 V and 12 V each way, and that can destroy the mount's data pins. It's also inverted, so the mount wouldn't understand it even if it survived. Use a 3.3 V serial port, such as the Pi's own pins or a USB adapter sold as 3.3 V TTL. Don't use a 5 V one.
- **Turn the mount off before plugging or unplugging anything here.**
- **Don't trust wire colours.** Some six-way cables are reversed end to end, which swaps 12 V and ground. Check every contact with a meter.
- **Use a real serial port, not one timed in software.** The mount acts on whatever has arrived once the line goes quiet, even if the closing `#` is missing. A message garbled by bad timing can be carried out as a different command. A software-timed port garbled about 1 message in 12. The Pi's own serial port gave 3,000 exact replies out of 3,000.
- These commands move a telescope. Have someone watching, with a way to cut the power.

## Wiring

The socket takes a six-contact RJ12 plug. One end of a six-contact ST-4 guide cable works.

Hold the plug with its end up, the cable hanging down and the gold contacts facing you. Contact 1 is on the left.

| Contact | Carries | Connect to | Raspberry Pi pin |
|---|---|---|---|
| 1 | +12 V | Nothing. Insulate it | |
| 2 | +12 V | Nothing. Insulate it | |
| 3 | Data into the mount | Transmit | 8 (GPIO14) |
| 4 | Data out of the mount | Receive | 10 (GPIO15) |
| 5 | Ground | Nothing. Insulate it | |
| 6 | Ground | Ground | 6 |

**Don't go by the TXD and RXD labels on iOptron's own drawing.** It calls contact 3 "Bus TXD" and contact 4 "Bus RXD", which reads as if the mount talks on 3 and listens on 4. It's the other way round: the mount listens on 3 and talks on 4. I wired it by the labels first and got no reply at all.

Power your device from its own supply, not from the mount. On a Pi, turn off the serial console first, or its start-up text will go to the mount.

## The language

28,800 baud, 8 data bits, no parity, 1 stop bit. Every command is a colon, four letters, any values, and `#`. Send each one in a single burst. It isn't the command set in iOptron's published RS-232 document, but most commands have an equivalent there, shown in the last column.

Angles are in hundredths of an arcsecond unless noted. Divide by 360,000 for degrees. `s` is a plus or minus sign, and each `n` is a digit.

### Reading

| Send | Reply | What it gives | Published |
|---|---|---|---|
| `:MGAS#` | `:HRASnnnnnn#` | Status, see below | `:GLS#` |
| `:MGEP#` | `:HREPs` + 8 + 9 + 2 digits + `#` | Dec, RA, side of pier, pointing state | `:GEP#` |
| `:MGEC#` | `:HRECs` + 9 + 9 digits + `#` | Dec, RA | |
| `:MGAC#` | `:HRACs` + 9 + 9 digits + `#` | Altitude, azimuth | `:GAC#` |
| `:MGTE#` | `:HRTEs` + 9 + 9 digits + `#` | Dec and RA of the target | |
| `:MGAP#` | `:HRAPn#` | How many ways the mount can reach the target | `:QAP#` |
| `:MGPC#` | `:HRPC` + 8 + 9 digits + `#` | Stored park altitude, azimuth | `:GPC#` |
| `:MGUT#` | `:HRUTsnnn` + 1 + 10 digits + `#` | Time zone in minutes, summer time, UTC in **seconds** since J2000 | `:GUT#` |
| `:MGLA#` | `:HRLAsnnnnnn#` | Latitude in whole arcseconds | `:GLS#` |
| `:MGLO#` | `:HRLOsnnnnnn#` | Longitude in whole arcseconds, east positive | `:GLS#` |
| `:MGMT#` | `:HRMTnnn#` | At the meridian: 0 stop or 1 flip, then degrees past it | `:GMT#` |
| `:MGAL#` | `:HRALsnn#` | Altitude limit, degrees | `:GAL#` |
| `:MGGR#` | `:HRGRnnnn#` | Guide rates, RA then Dec, 0.nn x sidereal | `:AG#` |
| `:MGGM#` | `:HRGMn#` | Maximum slew speed: 7, 8 or 9 | `:GSR#` |
| `:MGTR#` | `:HRTRnnnnn#` | Custom tracking rate, n.nnnn x sidereal | `:GTR#` |
| `:MGPL#` | `:HRPLn#` | Power light on or off | |
| `:MGPE#` | `:HRPEn#` | Periodic error data complete or not | `:GPE#` |
| `:MGGF#` | `:HRGFn#` | RA guiding filter. Always 1 here, and only meant for encoder mounts | `:GGF#` |
| `:MGVE#` | `:HRVE` + 4 x 6 digits + `#` | Firmware dates. The last is the mainboard, the middle two are the motor boards | `:FW1#`, `:FW2#` |

The status digits, in order:

1. GPS: 0 none, 1 no fix yet, 2 fix
2. **State: 0 stopped, 1 tracking, 2 moving, 5 tracking with periodic error correction, 6 parked, 7 at zero**
3. Tracking rate: 0 sidereal, 1 lunar, 2 solar, 3 King, 4 custom
4. Speed of the direction keys, 1 to 9
5. Time source: 0 not set, 1 set by a computer
6. Hemisphere: 0 south, 1 north

### Moving

| Send | Reply | What it does | Published |
|---|---|---|---|
| `:MSMS0#` | `:HRMS0#` | **Stop both axes** | `:Q#` |
| `:MSPK#` | `:HRPK1#` | Park at the stored position | `:MP1#` |
| `:MSSZ#` | `:HRSZ0#` | Search for the zero position | `:MSH#` |
| `:MSSH#` | `:HRSH0#` | Go to the zero position | `:MH#` |
| `:MSTA` + 9 digits + `#` | `:HRTA0#` | Set the target's RA | `:SRA` |
| `:MSTDs` + 8 digits + `#` | `:HRTD0#` | Set the target's Dec | `:Sd` |
| `:MSTI` + 9 digits + `#` | `:HRTI0#` | Set the target's azimuth | `:Sz` |
| `:MSTH` + 8 digits + `#` | `:HRTH0#` | Set the target's altitude | `:Sa` |
| `:MSSL1#` | `:HRSL1#` | Slew to the target, then track | `:MS1#` |
| `:MSSY#` | `:HRSY0#` | Sync to the target's RA and Dec | `:CM#` |
| `:MSTS1#`, `:MSTS0#` | `:HRTS0#` | Tracking on, off | `:ST1#`, `:ST0#` |
| `:MSST#` | `:HRST0#` | Also stops tracking | |
| `:MSMR0#`, `:MSMR1#` | `:HRRS0#` | Move RA one way, or the other, until told to stop | `:mw#`, `:me#` |
| `:MSMR2#` | `:HRRS0#` | Stop RA | `:qR#` |
| `:MSMD0#`, `:MSMD1#` | `:HRDS0#` | Move Dec one way, or the other, until told to stop | `:mn#`, `:ms#` |
| `:MSMD2#` | `:HRDS0#` | Stop Dec | `:qD#` |

### Settings

| Send | Reply | What it sets | Published |
|---|---|---|---|
| `:MSPA` + 9 digits + `#` | `:HRPA0#` | Park azimuth | `:SPA` |
| `:MSPH` + 8 digits + `#` | `:HRPH0#` | Park altitude | `:SPH` |
| `:MSMTnnn#` | `:HRMT0#` | Behaviour at the meridian | `:SMT` |
| `:MSALsnn#` | `:HRAL0#` | Altitude limit | `:SAL` |
| `:MSGRnnnn#` | `:HRGR0#` | Guide rates | `:RG` |
| `:MSGMn#` | `:HRGM0#` | Maximum slew speed: 7, 8 or 9 | `:MSR` |
| `:MSMSn#` | `:HRMS0#` | Speed of the direction keys, 1 to 9. **0 is the stop command** | `:SR` |
| `:MSTRn#` | `:HRTR0#` | Tracking rate, 0 to 3 | `:RT` |
| `:MSTR4nnnnn#` | `:HRTR0#` | Custom tracking rate, set and selected | `:RR`, `:RT4#` |
| `:MSUT` + 10 digits + `#` | `:HRUT0#` | UTC in seconds since J2000 | `:SUT` |
| `:MSTZsnnn#` | `:HRTZ0#` | Time zone in minutes | `:SG` |
| `:MSDSn#` | `:HRDS0#` | Summer time | `:SDS` |
| `:MSLAsnnnnnn#` | `:HRLA0#` | Latitude in whole arcseconds | `:SLA` |
| `:MSLOsnnnnnn#` | `:HRLO0#` | Longitude in whole arcseconds | `:SLO` |
| `:MSHEn#` | `:HRHE0#` | Hemisphere | `:SHE` |
| `:MSPLn#` | `:HRPL0#` | Power light | |
| `:MSPP1#`, `:MSPP0#` | `:HRPP10#`, `:HRPP00#` | Periodic error correction on, off. **On also starts tracking** | `:SPP` |
| `:MSPR1#`, `:MSPR0#` | `:HRPR10#`, `:HRPR00#` | Periodic error recording on, off. **On also starts tracking** | `:SPR` |

### Found in the firmware, not tested

| Command | What the firmware suggests |
|---|---|
| `:MSZP#` | **Don't send.** Makes the current position the zero position |
| `:MSZC#` | **Don't send.** A zero position function that isn't the zero search |
| `:MSRA#` | **Don't send.** Resets every setting to its default |
| `:MSUC#`, `:MSUH#` | **Don't send.** Firmware update |
| `:MSTE#` | **Don't send.** Some kind of motor test |
| `:MSWA#`, `:MSWR#` | Wi-Fi settings |
| `:MSSL2#` | Slew to the target with the counterweight up |
| `:MGMM#` + 2 digits, `:MGWA#`, `:MGWB#`, `:MGWC#`, `:MGWI#`, `:MGWS#` | Safe to read, and they do reply. The first looks like stored sync data and the rest Wi-Fi details, but all but the last were empty on this mount |
| `:MSCR#`, `:MSGF#`, `:MSVE#`, `:MSIF#` | They reply, with no visible effect. The last two seem to tell the mount which hand controller is attached |

### What this port can't do

**Unpark.** There's no command for it. After a park, unpark over USB or turn the mount off and on. The way round it is not to use the park command: set the park position as an altitude and azimuth target, slew there with `:MSSL1#`, then stop tracking with `:MSTS0#`. The mount stops about 0.1 degrees from the park position and isn't locked, so it'll move again without an unpark.

**Guide properly.** There's no timed guide pulse like `:ZS#` on USB. You can start a nudge at speed 1 and stop it yourself, but however quickly you stop it, the mount moves about 1.2 arcseconds. That's too coarse for the small corrections most guiding needs.

## Things that would catch you out

- **No reply to anything? Check whether the two data wires are swapped.** Turn the mount off first, then compare them with the wiring table.
- **A reply means the command was received, not that it was carried out.** A parked mount answers a zero search or a tracking command normally and doesn't move. Always check the status afterwards.
- **Read the stored park position before every park.** The mount can lose its settings, and a lost park position reads as all zeros. Check the meridian setting too: the default is to stop there.
- **Status 6 can appear just before the mount has finished moving.** Give it a few seconds, then check the position.
- **After a stop, wait until the position has stopped changing before you send anything else.** The status goes to 0 while the axes are still slowing down. A park sent in that moment makes the mount think it has arrived: it reports parked wherever it happens to be, and then ignores every move until you unpark it over USB or turn it off and on.
- **Never trust status 6 on its own.** Check that the position matches the stored park position too.
- **The clock is lost when the power goes.** Set it before you slew to an RA and Dec.
- **A slew to an altitude and azimuth ends with the mount tracking.** The published USB equivalent says it stops.
- **A PC on the USB port can still interrupt.** A stop sent from the PC cancels a park sent through this port. If this is your safety net, make sure the PC can't talk over it.

## The emulator

`emulator/hbx_emulator.py` shows what a command does before you send it to a telescope. It runs the mount's own command handlers on your computer and prints the reply, what the mainboard sends to the motor boards and which settings it saves. It never opens a serial port, so it can't move anything. It also warns you about the commands that shouldn't be sent to a real mount.

The firmware is iOptron's, so it isn't included here. The first run downloads it from iOptron's website and checks it's exactly the file expected. If you already have `CEM70_FW210605.bin`, point to it with `--firmware PATH`.

With [uv](https://docs.astral.sh/uv/), there's nothing to install:

```
uv run emulator/hbx_emulator.py MSSZ MGAS
```

Without it, `pip install unicorn` and run the same file with `python`. Commands go in order to one emulated mount, which starts stopped, or parked with `--parked`. The colon and `#` are added for you. Put `usb:` in front to send a published USB command instead, and use `scan` to list the commands the firmware accepts.

Stop, sent to this port and then over USB. Both tell the motor boards the same thing:

```
$ uv run emulator/hbx_emulator.py MSMS0 usb:Q
:MSMS0#
  reply:          :HRMS0#
  to the motors:  :MRSSL0+000000000#  :MDSSL0+000000000#
  settings saved: nothing
usb :Q#
  reply:          1
  to the motors:  :MRSSL0+000000000#  :MDSSL0+000000000#
  settings saved: nothing
```

A zero search sent to a parked mount. It replies as usual, sends nothing to the motors and is still in state 6, parked:

```
$ uv run emulator/hbx_emulator.py --parked MSSZ MGAS
:MSSZ#
  reply:          :HRSZ0#
  to the motors:  nothing
  settings saved: nothing
:MGAS#
  reply:          :HRAS060501#
  to the motors:  nothing
  settings saved: nothing
```

Tracking on, then the status, which now shows state 1:

```
$ uv run emulator/hbx_emulator.py MSTS1 MGAS
:MSTS1#
  reply:          :HRTS0#
  to the motors:  :MRSTC1#
  settings saved: nothing
:MGAS#
  reply:          :HRAS010501#
  to the motors:  nothing
  settings saved: nothing
```

### What it can't tell you

- It only knows firmware 210605.
- The motor boards, sensors and timing aren't simulated. It shows what the mainboard tells the motors, not where the telescope ends up.
- The emulated mount has no location, clock or real position, and it assumes every slew target can be reached. Don't rely on the numbers in slew messages.
- When a mount has to stop before it can do the next thing, you may only see the stop.
- `scan` sends each command with no value, so it doesn't see `MSPP`, `MSPR`, `MSTE` or `MSUC`, though the firmware accepts them.
- Some commands go wrong in the emulator, `MSRA` for one, and you get an error instead of an answer.
- It's a guide, not proof. On the real mount, `:MSPP1#` (periodic error correction on) also started tracking, and the emulator doesn't show that.

Try any new command on a real mount with someone watching and a way to cut the power.

## How the commands were found

They came from reading iOptron's published firmware files and running the mount's command handler in an [emulator](#the-emulator), then trying each one on a real mount. The emulator was a guide, not proof: it missed that periodic error correction starts tracking. The connection speed matched what SkyGuider Pro owners BoulderLou and SebastianG had already reported on [Stargazers Lounge](https://stargazerslounge.com/topic/356836-is-there-a-way-to-control-the-ra-on-the-skyguider-pro-with-a-laptop/). Their work is what made this look possible.

iOptron don't document or support any of this. You use it at your own risk.
