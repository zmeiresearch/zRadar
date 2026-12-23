"""LiteX UARTbone wire protocol (litex/tools/remote/comm_uart.py, LiteX 2026.08) with timeouts.

Frame: command byte, burst length (words), word address (byte address / 4, big endian, 4 bytes), then for writes the data words
(big endian). A read returns length x 4 bytes. LiteX's own CommUART blocks forever if the board does not answer; this one raises.
"""
import struct

CMD_WRITE_INCR = 0x01
CMD_READ_INCR = 0x02
MAX_BURST = 255


def encode_read(addr, length=1):
    assert addr % 4 == 0 and 1 <= length <= MAX_BURST
    return bytes([CMD_READ_INCR, length]) + struct.pack(">I", addr // 4)


def encode_write(addr, words):
    assert addr % 4 == 0 and 1 <= len(words) <= MAX_BURST
    return bytes([CMD_WRITE_INCR, len(words)]) + struct.pack(">I", addr // 4) + b"".join(struct.pack(">I", w & 0xFFFFFFFF) for w in words)


def decode_words(raw):
    assert len(raw) % 4 == 0
    return list(struct.unpack(f">{len(raw) // 4}I", raw))


class UartBone:
    """Transport over a serial port (the carrier's FT2232H channel B, e.g. /dev/tty.usbserial-XXXX1 on macOS)."""

    def __init__(self, port, baudrate=115_200, timeout=0.5, serial_module=None, settle=0.2):
        if serial_module is None:
            import serial as serial_module
        else:
            settle = 0
        self.port = serial_module.serial_for_url(port, baudrate, timeout=timeout)
        # The Colorlight i5 board's DAPLink bridge drops bytes sent within ~0.1 s of opening the port (measured 2026-12-18:
        # 0.05 s fails, 0.1 s works), so wait before the first frame.
        if settle:
            import time
            time.sleep(settle)
            self.port.reset_input_buffer()

    def read(self, addr, length=1):
        # Drain stale bytes instead of reset_input_buffer(): on macOS with the carrier's FT2232H that purge also drops host->board
        # bytes still in the chip's buffer, i.e. the tail of a write sent just before (measured 2026-12-23: write + read back to
        # back timed out every time, fine with a 2 ms gap or without the purge, 256/256).
        stale = self.port.in_waiting
        if stale:
            self.port.read(stale)
        self.port.write(encode_read(addr, length))
        raw = self.port.read(4 * length)
        if len(raw) != 4 * length:
            raise TimeoutError(f"UARTbone read at 0x{addr:08x}: {len(raw)} of {4 * length} bytes (no bitstream, wrong port or baud?)")
        return decode_words(raw)

    def write(self, addr, words):
        for i in range(0, len(words), MAX_BURST):
            self.port.write(encode_write(addr + 4 * i, words[i:i + MAX_BURST]))
        self.port.flush()

    def close(self):
        self.port.close()
