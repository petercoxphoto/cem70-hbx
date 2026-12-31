#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["unicorn>=2.1.4"]
# ///
"""See what an iOptron CEM70 would do with a command, without a telescope.

Runs the command handlers in the mount's own firmware (build 210605) in the
Unicorn CPU emulator. It opens no serial port and cannot reach a real mount.
The firmware is iOptron's and is not included: it is downloaded on first use.

    hbx_emulator.py MSSZ MGAS        commands for the hand controller port
    hbx_emulator.py --parked MSSZ    the same, with the mount parked
    hbx_emulator.py usb:MSH          a published USB/RS-232 command
    hbx_emulator.py scan             list the commands the firmware accepts
"""

import argparse
import hashlib
import itertools
import re
import string
import struct
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

try:
    import unicorn
    from unicorn import arm_const
except ImportError:
    sys.exit("This needs Unicorn: run it with 'uv run', or 'pip install unicorn'.")

FIRMWARE_URL = "https://www.ioptron.com/v/firmware/CEM70_FW210605.bin"
FIRMWARE_SHA256 = "784afb7c4ca345fd02cb5c5cff2ac1fe4d29b87ada065f3ce2d4a45cdb90c413"
FIRMWARE_PATH = Path(__file__).with_name("CEM70_FW210605.bin")

# Memory layout. All addresses below are for build 210605 only.
FLASH = 0x08000000
IMAGE = 0x0801FC00  # where the start of the firmware file sits
IMAGE_LENGTH = 0x15000  # the part of the file that holds the program
RAM = 0x20000000
RAM_LENGTH = 0x20000
STACK_TOP = RAM + 0x1F000
RETURN = 0x08010000  # a handler returning here has finished

# Entry points, as offsets into the firmware file.
HANDLERS = {
    "usb": 0x9F40,  # published USB/RS-232 commands
    "hbx": 0x6C84,  # hand controller port commands
    "axes": 0x6994,  # reacts to the axis status sent by the motor boards
}
# Functions replaced because they talk to hardware.
SEND_REPLY = (0xBAB0, 0x8978)  # (port, data, length)
SEND_MOTOR = 0xCB64  # (port, data, length)
SAVE_SETTING = 0x1148A  # (setting number, pointer to value)
READ_PACKET = 0xE16E  # (port, buffer, pointer to length)
# Checks whether a slew target can be reached, and from which side of the pier.
# With no location or clock it would refuse targets, so it always says yes (0).
CHECK_TARGET = 0x48CC
# Single instructions that call the real-time operating system. Skipped.
OS_CALLS = (0x916C, 0x919C, 0x91CC, 0x920A, 0x6A02, 0x6B26, 0x6B32, 0x52C0, 0xA6AE)

# Variables in RAM, as offsets from RAM.
AXIS_STATUS = 0x8C  # two characters, one per axis: '0' still, '2' moving
STATE = 0x330  # '0' stopped, '2' parking, '3' parked (among others)
RECEIVE_BUFFER = 0x3D7
SEND_BUFFER = 0x448
# RAM that changes with any packet, so says nothing about whether it was accepted.
SCRATCH = {0x9, *range(0x44, 0x48), *range(RECEIVE_BUFFER, 0x4B0)}
WATCHED_RAM = 0x700

# Accepted by the firmware, but `scan` sees no effect when they have no value.
SCAN_MISSES = ("MSPP", "MSPR", "MSTE", "MSUC")

# Never to be sent to a real mount, and why.
DANGEROUS = {
    "MSZP": "makes the current position the zero position",
    "MSZC": "a zero position function that isn't the zero search",
    "MSRA": "resets every setting",
    "MSUC": "firmware update",
    "MSUH": "firmware update",
    "MSTE": "some kind of motor test",
}


class EmulatorError(Exception):
    pass


@dataclass
class Result:
    replies: list = field(default_factory=list)  # bytes
    motor: list = field(default_factory=list)  # bytes
    saved: list = field(default_factory=list)  # (setting number, value)


def load_firmware(path=None):
    """Return the firmware image, downloading it first if no path was given."""
    if path is None:
        path = FIRMWARE_PATH
        if not path.exists():
            print(f"Downloading the firmware from {FIRMWARE_URL}", file=sys.stderr)
            request = urllib.request.Request(FIRMWARE_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
            check_firmware(data, "the download")
            path.write_bytes(data)
    data = Path(path).read_bytes()
    check_firmware(data, path)
    return data


def check_firmware(data, source):
    digest = hashlib.sha256(data).hexdigest()
    if digest != FIRMWARE_SHA256:
        raise EmulatorError(
            f"{source} is not CEM70 firmware 210605, so it won't be run.\n"
            f"  expected sha256 {FIRMWARE_SHA256}\n  got      sha256 {digest}"
        )


class Mount:
    """One emulated mount. It starts stopped, or parked if asked."""

    def __init__(self, firmware, parked=False):
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
        self.cpu.mem_map(FLASH, 0x100000, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        self.cpu.mem_write(IMAGE, firmware[:IMAGE_LENGTH])
        self.cpu.mem_map(RAM, RAM_LENGTH)
        for offset in (*SEND_REPLY, SEND_MOTOR, SAVE_SETTING, READ_PACKET, CHECK_TARGET, *OS_CALLS):
            address = IMAGE + offset
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self._hook, begin=address, end=address)
        # Any other operating system call returns 0.
        self.cpu.hook_add(unicorn.UC_HOOK_INTR, lambda cpu, *_: cpu.reg_write(arm_const.UC_ARM_REG_R0, 0))
        self.packet = b""
        self.result = Result()
        self.reset()
        if parked:
            self._park()

    def reset(self):
        """Put RAM back to a stopped mount."""
        self.cpu.mem_write(RAM, bytes(RAM_LENGTH))
        self._write(0x9, b"\x01")
        self._write(0x40, struct.pack("<II", RAM + RECEIVE_BUFFER, RAM + SEND_BUFFER))
        self._write(0xE4, b"0")
        self._write(0xF4, struct.pack("<II", 65955622, 356903))  # park azimuth, altitude
        self._write(0x11C, b"01")
        self._write(0x125, b"01")
        self._write(0x328, b"0000010000005000")  # status digits, STATE among them
        self._write(0x3B0, struct.pack("<H", 1))  # flags
        self._write(AXIS_STATUS, b"00")

    def send(self, command, port="hbx"):
        """Give one command, such as ':MSSZ#', to the mount."""
        self.packet = command.encode("ascii")
        return self._run(port)

    @property
    def state(self):
        return bytes(self.cpu.mem_read(RAM + STATE, 1))

    def ram(self):
        ram = self.cpu.mem_read(RAM, WATCHED_RAM)
        for offset in SCRATCH:
            ram[offset] = 0
        return bytes(ram)

    def _park(self):
        """Park the way the firmware does: command, axes move, axes stop."""
        self._write(0xC0, struct.pack("<II", 111111, 222222))  # away from the park position
        self.send(":MSPK#")
        for axes in (b"22", b"00"):
            self._write(AXIS_STATUS, axes)
            self._run("axes")
        if self.state != b"3":
            raise EmulatorError("the emulated mount did not park")

    def _write(self, offset, data):
        self.cpu.mem_write(RAM + offset, data)

    def _run(self, handler):
        cpu = self.cpu
        self.result = Result()
        for register in range(arm_const.UC_ARM_REG_R0, arm_const.UC_ARM_REG_R12 + 1):
            cpu.reg_write(register, 0)
        cpu.reg_write(arm_const.UC_ARM_REG_SP, STACK_TOP)
        cpu.reg_write(arm_const.UC_ARM_REG_LR, RETURN | 1)
        try:
            cpu.emu_start((IMAGE + HANDLERS[handler]) | 1, RETURN, count=300_000)
        except unicorn.UcError as error:
            raise EmulatorError(f"the emulator could not finish this command ({error})") from error
        if cpu.reg_read(arm_const.UC_ARM_REG_PC) != RETURN:
            raise EmulatorError("the emulator could not finish this command (it never returned)")
        return self.result

    def _hook(self, cpu, address, size, _):
        offset = address - IMAGE
        if offset in OS_CALLS:
            cpu.reg_write(arm_const.UC_ARM_REG_R0, 0)
            cpu.reg_write(arm_const.UC_ARM_REG_PC, (address + size) | 1)
            return
        r0, r1, r2 = (cpu.reg_read(r) for r in (arm_const.UC_ARM_REG_R0, arm_const.UC_ARM_REG_R1, arm_const.UC_ARM_REG_R2))
        value = 0
        if offset in SEND_REPLY:
            self.result.replies.append(bytes(cpu.mem_read(r1, r2)))
        elif offset == SEND_MOTOR:
            self.result.motor.append(bytes(cpu.mem_read(r1, r2)))
        elif offset == SAVE_SETTING:
            width = 1 if r0 < 0x14 else 2 if r0 < 0x28 else 4
            self.result.saved.append((r0, int.from_bytes(cpu.mem_read(r1, width), "little")))
        elif offset == READ_PACKET:
            cpu.mem_write(r1, self.packet)
            cpu.mem_write(r2, struct.pack("<I", len(self.packet)))
            value = 1
        # Return from the function without running it.
        cpu.reg_write(arm_const.UC_ARM_REG_R0, value)
        cpu.reg_write(arm_const.UC_ARM_REG_PC, cpu.reg_read(arm_const.UC_ARM_REG_LR))


def scan(mount):
    """Try every M___ command with no value; return those that have any effect."""
    mount.reset()
    mount.send(":MZZZ#")
    ignored = mount.ram()
    letters_digits = string.ascii_uppercase + string.digits
    found = []
    for second, third, fourth in itertools.product(string.ascii_uppercase, letters_digits, letters_digits):
        name = f"M{second}{third}{fourth}"
        mount.reset()
        try:
            result = mount.send(f":{name}#")
        except EmulatorError:
            found.append(name)  # it got far enough into a handler to go wrong
            continue
        if result.replies or result.motor or result.saved or mount.ram() != ignored:
            found.append(name)
    return found


def parse(text):
    """Turn 'MSSZ' or 'usb:MSH' into (port, ':MSSZ#')."""
    port, body = ("usb", text[4:]) if text.startswith("usb:") else ("hbx", text)
    body = body.removeprefix(":").removesuffix("#")
    if not re.fullmatch(r"[A-Za-z0-9+-]{1,30}", body):
        raise EmulatorError(f"not a command: {text!r} (try MSSZ, or usb:MSH)")
    return port, f":{body}#"


def show(messages):
    return "  ".join("".join(chr(b) if 32 <= b < 127 else f"\\x{b:02x}" for b in m) for m in messages) or "nothing"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("commands", nargs="+", help="commands to send in order, or 'scan'")
    parser.add_argument("--parked", action="store_true", help="start with the mount parked")
    parser.add_argument("--firmware", metavar="PATH", help="use your own copy of CEM70_FW210605.bin")
    args = parser.parse_args()
    try:
        scanning = args.commands == ["scan"]
        if scanning and args.parked:
            raise EmulatorError("scan always starts from a stopped mount; leave out --parked")
        commands = [] if scanning else [parse(c) for c in args.commands]
        mount = Mount(load_firmware(args.firmware), parked=args.parked)
        if scanning:
            found = scan(mount)
            print("\n".join(" ".join(found[i : i + 10]) for i in range(0, len(found), 10)))
            print(f"\n{len(found)} commands had an effect with no value after them.")
            print(f"The firmware also accepts {', '.join(SCAN_MISSES)}, which this scan can't see.")
            print(f"Don't send these to a real mount: {', '.join(DANGEROUS)}.")
        for port, command in commands:
            print(f"{'usb ' if port == 'usb' else ''}{command}")
            reason = DANGEROUS.get(command[1:5]) if port == "hbx" else None
            if reason:
                # Flushed so that it comes before any error.
                print(f"  WARNING:        don't send this to a real mount: {reason}", flush=True)
            result = mount.send(command, port)
            saved = [f"#{number} = {value}" for number, value in result.saved]
            print(f"  reply:          {show(result.replies)}")
            print(f"  to the motors:  {show(result.motor)}")
            print(f"  settings saved: {', '.join(saved) or 'nothing'}")
    except (EmulatorError, OSError) as error:
        sys.exit(f"Error: {error}")


if __name__ == "__main__":
    main()
