#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["unicorn>=2.1.4"]
# ///
"""Check the emulator against replies a real CEM70 gave. Downloads the firmware."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hbx_emulator as emulator

FIRMWARE = emulator.load_firmware()

# Command, and what a real mount answered.
REAL_REPLIES = {
    ":MSSZ#": b":HRSZ0#",
    ":MSSH#": b":HRSH0#",
    ":MSPK#": b":HRPK1#",
    ":MSMS0#": b":HRMS0#",
    ":MSTS1#": b":HRTS0#",
    ":MSMR2#": b":HRRS0#",
    ":MSMD2#": b":HRDS0#",
    ":MSSL1#": b":HRSL1#",
    ":MSGM7#": b":HRGM0#",
}


def run_tool(*commands):
    arguments = [sys.executable, emulator.__file__, *commands]
    return subprocess.run(arguments, capture_output=True, text=True)


class EmulatorTest(unittest.TestCase):
    def test_replies_match_a_real_mount(self):
        for command, reply in REAL_REPLIES.items():
            with self.subTest(command=command):
                self.assertEqual(emulator.Mount(FIRMWARE).send(command).replies, [reply])

    def test_parked_mount_replies_but_does_not_move(self):
        result = emulator.Mount(FIRMWARE, parked=True).send(":MSSZ#")
        self.assertEqual(result.replies, [b":HRSZ0#"])
        self.assertEqual(result.motor, [])

    def test_stop_reaches_both_motor_boards(self):
        motor = emulator.Mount(FIRMWARE).send(":MSMS0#").motor
        self.assertEqual(motor, [b":MRSSL0+000000000#", b":MDSSL0+000000000#"])

    def test_park_shows_where_the_axes_are_sent(self):
        motor = emulator.Mount(FIRMWARE).send(":MSPK#").motor
        self.assertTrue(any(m.startswith(b":MRSSLA") for m in motor), motor)
        self.assertTrue(any(m.startswith(b":MDSSL9") for m in motor), motor)

    def test_unknown_command_gets_no_reply(self):
        result = emulator.Mount(FIRMWARE).send(":MZZZ#")
        self.assertEqual((result.replies, result.motor, result.saved), ([], [], []))

    def test_wrong_firmware_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "firmware.bin")
            path.write_bytes(FIRMWARE[:-1] + bytes([FIRMWARE[-1] ^ 1]))
            with self.assertRaisesRegex(emulator.EmulatorError, "won't be run"):
                emulator.load_firmware(path)

    def test_scan(self):
        found = emulator.scan(emulator.Mount(FIRMWARE))
        self.assertEqual(len(found), 63)
        self.assertTrue({"MGAS", "MSPK", "MSSZ"} <= set(found))

    def test_dangerous_commands_are_warned_about(self):
        for name in ("MSZP", "MSZC", "MSRA", "MSUC", "MSUH", "MSTE"):
            with self.subTest(command=name):
                self.assertIn("WARNING:        don't send", run_tool(name).stdout)

    def test_harmless_commands_are_not_warned_about(self):
        for command in ("MSUT0852012924", "MSSZ"):
            with self.subTest(command=command):
                self.assertNotIn("WARNING", run_tool(command).stdout)

    def test_unprintable_reply_bytes_are_escaped(self):
        output = run_tool("MGVE").stdout
        self.assertIn("\\x00", output)
        self.assertTrue(output.replace("\n", "").isprintable(), repr(output))


if __name__ == "__main__":
    unittest.main()
