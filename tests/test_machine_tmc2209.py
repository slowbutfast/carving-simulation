"""TMC2209 UART datagrams and stall-homing configuration (spec requirement).

The driver module lands with the sender; these tests fix its public surface:
``crc8``, ``encode_write``/``encode_read``, and ``Tmc2209`` with
``configure_for_homing``, ``restore_run_current`` and ``read_sg_result``.
"""

from __future__ import annotations

import unittest

from machine.transport import FakeTmc2209


def _crc_reference(data: bytes) -> int:
    """The datasheet's C algorithm, transcribed here independently of the module."""

    crc = 0
    for byte in data:
        current = byte
        for _ in range(8):
            if ((crc >> 7) ^ (current & 0x01)) & 0x01:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
            current >>= 1
    return crc


TMC_CFG = {
    "uart_port": "/dev/ttyUSB0",
    "address": 0,
    "homing_irun": 8,
    "run_irun": 31,
    "sgthrs": 100,
    "tcoolthrs": 200,
}


class DatagramTest(unittest.TestCase):
    def test_crc8_matches_the_datasheet_algorithm(self):
        from machine import tmc2209

        payload = bytes.fromhex("0500C000000014")
        self.assertEqual(tmc2209.crc8(payload), _crc_reference(payload))

    def test_sgthrs_write_encoding_matches_the_spec_scenario(self):
        from machine import tmc2209

        encoded = tmc2209.encode_write(0x40, 0x00000014, address=0)
        self.assertEqual(encoded[:7], bytes.fromhex("0500C000000014"))
        self.assertEqual(encoded[7], _crc_reference(encoded[:7]))

    def test_read_request_encoding(self):
        from machine import tmc2209

        encoded = tmc2209.encode_read(0x02, address=0)
        self.assertEqual(encoded[:3], bytes.fromhex("050002"))
        self.assertEqual(encoded[3], _crc_reference(encoded[:3]))


class ConfigureForHomingTest(unittest.TestCase):
    def _driver(self, **fake_kwargs):
        from machine import tmc2209

        fake = FakeTmc2209(echo=True, **fake_kwargs)
        return tmc2209.Tmc2209(fake, address=0), fake

    def test_gconf_bits_and_no_chopconf_write(self):
        driver, fake = self._driver()
        driver.configure_for_homing(TMC_CFG)
        gconf = fake.registers[0x00]
        self.assertTrue(gconf & (1 << 6), "pdn_disable must be set")
        self.assertFalse(gconf & (1 << 7), "mstep_reg_select must stay clear")
        self.assertFalse(gconf & (1 << 2), "en_SpreadCycle must be clear (StealthChop)")
        written = {register for register, _value in fake.write_log}
        self.assertNotIn(0x6C, written)

    def test_register_write_order(self):
        driver, fake = self._driver()
        driver.configure_for_homing(TMC_CFG)
        order = [register for register, _value in fake.write_log]
        self.assertEqual(order, [0x00, 0x10, 0x14, 0x40])

    def test_echo_is_stripped(self):
        driver, fake = self._driver()
        driver.configure_for_homing(TMC_CFG)  # no exception
        self.assertTrue(fake.echo)

    def test_ifcnt_wrap_255_to_0_is_accepted(self):
        driver, fake = self._driver(ifcnt=255)
        driver.configure_for_homing(TMC_CFG)  # no exception across four increments

    def test_a_lost_write_raises_naming_the_register(self):
        driver, fake = self._driver(drop_writes={0x40})
        with self.assertRaises(Exception) as caught:
            driver.configure_for_homing(TMC_CFG)
        self.assertIn("SGTHRS", str(caught.exception))

    def test_restore_run_current_writes_ihold_irun(self):
        driver, fake = self._driver()
        before = fake.ifcnt
        driver.restore_run_current(TMC_CFG)
        self.assertEqual([register for register, _value in fake.write_log], [0x10])
        self.assertEqual(fake.ifcnt, (before + 1) & 0xFF)

    def test_read_sg_result(self):
        driver, fake = self._driver(registers={0x41: 123})
        self.assertEqual(driver.read_sg_result(), 123)


if __name__ == "__main__":
    unittest.main(verbosity=2)
