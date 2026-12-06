"""TMC2209 single-wire UART datagrams and stall-homing setup.

The driver is configured over a half-duplex single wire: the host sends a
datagram, the transceiver echoes those bytes back on RX, and (for a read) the
driver appends an 8-byte reply. :class:`Tmc2209` speaks that protocol over any
:class:`~machine.transport.Transport`-shaped object, so the tests use
``FakeTmc2209`` and production uses ``SerialTransport``.

The register set here is the minimum stall homing needs. Every write is checked
against the 8-bit ``IFCNT`` counter, so a dropped datagram is a named error
rather than a silent no-op. Microstepping is left on the MS1/MS2 pins:
``GCONF.mstep_reg_select`` stays clear and ``CHOPCONF`` is never written.
"""

from __future__ import annotations

from typing import Any, Mapping

__all__ = [
    "crc8",
    "encode_write",
    "encode_read",
    "Tmc2209",
    "TmcError",
    "TmcWriteError",
    "GCONF",
    "IHOLD_IRUN",
    "TCOOLTHRS",
    "SGTHRS",
    "SG_RESULT",
    "IFCNT",
    "CHOPCONF",
]

SYNC = 0x05
MASTER_ADDRESS = 0xFF

#: Register addresses used by this change.
GCONF = 0x00
IHOLD_IRUN = 0x10
TCOOLTHRS = 0x14
SGTHRS = 0x40
SG_RESULT = 0x41
IFCNT = 0x02
CHOPCONF = 0x6C

#: Names used in error messages; the tests assert the register is named.
REGISTER_NAMES = {
    GCONF: "GCONF",
    IFCNT: "IFCNT",
    IHOLD_IRUN: "IHOLD_IRUN",
    TCOOLTHRS: "TCOOLTHRS",
    SGTHRS: "SGTHRS",
    SG_RESULT: "SG_RESULT",
    CHOPCONF: "CHOPCONF",
}

#: GCONF with ``pdn_disable`` (bit 6) set, ``mstep_reg_select`` (bit 7) and
#: ``en_SpreadCycle`` (bit 2) clear (StealthChop is required for StallGuard4).
GCONF_PDN_DISABLE = 1 << 6


class TmcError(RuntimeError):
    """The UART peer returned something the protocol forbids."""


class TmcWriteError(TmcError):
    """A write did not advance ``IFCNT`` (a lost datagram)."""


def crc8(data: bytes) -> int:
    """TMC2209 CRC8-ATM: polynomial ``0x07``, initial 0, LSB first."""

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


def encode_write(register: int, value: int, address: int = 0) -> bytes:
    """A write datagram: sync, address, register | 0x80, 4 bytes MSB, CRC."""

    body = bytes(
        [
            SYNC,
            address & 0xFF,
            (register & 0x7F) | 0x80,
            (value >> 24) & 0xFF,
            (value >> 16) & 0xFF,
            (value >> 8) & 0xFF,
            value & 0xFF,
        ]
    )
    return body + bytes([crc8(body)])


def encode_read(register: int, address: int = 0) -> bytes:
    """A read request: sync, address, register, CRC (the reply is 8 bytes)."""

    body = bytes([SYNC, address & 0xFF, register & 0x7F])
    return body + bytes([crc8(body)])


def _cfg_value(cfg: Mapping[str, Any], key: str) -> Any:
    """Accept either a provenance leaf (``{value, ...}``) or a plain value."""

    leaf = cfg[key]
    if isinstance(leaf, Mapping):
        return leaf["value"]
    return leaf


def _ihold_irun(irun: int, ihold: int, iholddelay: int = 0) -> int:
    return ((ihold & 0x1F) << 0) | ((irun & 0x1F) << 8) | ((iholddelay & 0x0F) << 16)


class Tmc2209:
    """Talk to one TMC2209 addressed on the shared UART bus."""

    def __init__(self, transport: Any, address: int = 0) -> None:
        self.transport = transport
        self.address = int(address) & 0xFF
        # A real single wire echoes every sent byte; FakeTmc2209 can opt out.
        self.echo = bool(getattr(transport, "echo", True))
        self._timeout = None

    # -- datagram IO ---------------------------------------------------------

    def _read_exact(self, size: int) -> bytes:
        if hasattr(self.transport, "read"):
            data = bytearray()
            while len(data) < size:
                chunk = self.transport.read(size - len(data))
                if not chunk:
                    break
                data.extend(chunk)
        else:
            data = bytearray()
            while len(data) < size:
                chunk = self.transport.readline(timeout=self._timeout)
                if not chunk:
                    break
                data.extend(chunk)
        if len(data) < size:
            raise TmcError(
                f"short UART reply: wanted {size} byte(s), got {bytes(data)!r}"
            )
        return bytes(data[:size])

    def read_register(self, register: int) -> int:
        """Send a read request and return the register value."""

        request = encode_read(register, self.address)
        self.transport.write(request)
        if self.echo:
            self._read_exact(len(request))
        reply = self._read_exact(8)
        if reply[0] != SYNC or reply[1] != MASTER_ADDRESS:
            raise TmcError(
                f"bad UART reply header for "
                f"{REGISTER_NAMES.get(register, hex(register))}: {reply!r}"
            )
        if (reply[2] & 0x7F) != (register & 0x7F):
            raise TmcError(
                f"UART reply is for register 0x{reply[2] & 0x7F:02X}, wanted "
                f"{REGISTER_NAMES.get(register, hex(register))}"
            )
        if crc8(reply[:7]) != reply[7]:
            raise TmcError(
                f"bad CRC on the reply for "
                f"{REGISTER_NAMES.get(register, hex(register))}"
            )
        return int.from_bytes(reply[3:7], "big")

    def write_register(self, register: int, value: int) -> None:
        """Write a register and require ``IFCNT`` to advance by exactly one."""

        before = self.read_register(IFCNT)
        datagram = encode_write(register, value, self.address)
        self.transport.write(datagram)
        if self.echo:
            self._read_exact(len(datagram))
        after = self.read_register(IFCNT)
        expected = (before + 1) & 0xFF
        if after != expected:
            name = REGISTER_NAMES.get(register, f"0x{register:02X}")
            raise TmcWriteError(
                f"{name} write was not confirmed: IFCNT {before} -> {after}, "
                f"expected {expected}"
            )

    # -- stall homing --------------------------------------------------------

    def configure_for_homing(self, cfg: Mapping[str, Any]) -> None:
        """Set the registers StallGuard4 homing needs, verifying each write."""

        self.write_register(GCONF, GCONF_PDN_DISABLE)
        homing_irun = int(_cfg_value(cfg, "homing_irun"))
        self.write_register(IHOLD_IRUN, _ihold_irun(homing_irun, homing_irun))
        self.write_register(TCOOLTHRS, int(_cfg_value(cfg, "tcoolthrs")))
        self.write_register(SGTHRS, int(_cfg_value(cfg, "sgthrs")))

    def restore_run_current(self, cfg: Mapping[str, Any]) -> None:
        """Restore ``IHOLD_IRUN`` to the run current after homing."""

        run_irun = int(_cfg_value(cfg, "run_irun"))
        self.write_register(IHOLD_IRUN, _ihold_irun(run_irun, run_irun))

    def set_sgthrs(self, sgthrs: int) -> None:
        """Change the StallGuard threshold (used by calibration)."""

        self.write_register(SGTHRS, int(sgthrs) & 0xFF)

    def read_sg_result(self) -> int:
        """Read ``SG_RESULT`` (0..510); lower means closer to a stall."""

        return self.read_register(SG_RESULT)
