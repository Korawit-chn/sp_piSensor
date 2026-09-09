"""C5A weather station (modbus over RS485) sampling loop.

Same tick grid as dht22.py, so the wind station and the DHT22s record at the
same instants. All network work runs on a background thread.

The loop itself lives in pi_common/samplingLoop.py, shared with dht22.py. What
is left here is the modbus frame, the CRC, the serial reopen logic and reading
one sample - the parts that are genuinely about a C5A.
"""

import sys
import time

import serial

from pi_common.samplingLoop import SamplingLoop, retry_fixed
from pi_common.vpd import vpd_kpa

STREAM = "C5A"

# The config file this script reads - see the note in dht22.py. Capitalised to
# match C5A.py itself: the Pi's filesystem is case-sensitive and the two names
# are read by the same person at the same time.
CONFIG_FILE = "config_C5A.txt"

SERIAL_PORT = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"
SERIAL_TIMEOUT = 1.0

# addr 0x01, func 0x03 (read holding registers), start 0x0000, count 5
REQUEST = bytes([0x01, 0x03, 0x00, 0x00, 0x00, 0x05])

# The response is 15 bytes: addr + func + byteCount + 5 registers x 2 + CRC.
# The old code asked for 20, and pyserial returns when it has the requested
# count OR the timeout expires - so every single read blocked for the full
# timeout (2 s) waiting for 5 bytes that were never coming. At 9600 8N1 the
# real exchange is ~35-75 ms.
RESPONSE_LENGTH = 15

READ_RETRIES = 1

# The port is reopened rather than opened once at startup. A USB adapter that
# is slow to enumerate at boot, or that re-enumerates later, used to leave the
# sensor dead until somebody noticed and restarted the service.
SERIAL_RETRY_SECONDS = 30

# A vanished adapter usually reads as short responses rather than raising, so
# repeated protocol failures also trigger a reopen - but not on the first one,
# which is more likely to be ordinary line noise.
REOPEN_AFTER_FAILURES = 3

loop = SamplingLoop(STREAM, config_file=CONFIG_FILE)


def modbus_crc(data: bytes):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc.to_bytes(2, "little")


def temp_convert(data: bytes):
    binary = format(int(data, 16), "016b")
    sign = binary[1]

    if sign == "1":
        value = -((int("".join("1" if x == "0" else "0" for x in binary), 2) + 1))
    else:
        value = int(binary, 2)

    return value


frame = REQUEST + modbus_crc(REQUEST)

ser = None
_next_open_attempt = 0.0
_open_error_logged = False
_consecutive_failures = 0


def open_serial():
    """Return an open port, or None. Retries are rate-limited so a genuinely
    absent adapter does not mean an open attempt on every single tick."""
    global ser, _next_open_attempt, _open_error_logged

    if ser is not None:
        return ser

    now = time.monotonic()

    if now < _next_open_attempt:
        return None

    _next_open_attempt = now + SERIAL_RETRY_SECONDS

    try:
        ser = serial.Serial(
            port=SERIAL_PORT,
            baudrate=9600,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=SERIAL_TIMEOUT,
        )
        print(f"Serial port opened: {SERIAL_PORT}")
        _open_error_logged = False
        return ser

    except Exception as e:
        # Logged once per outage, not once per tick - the old behaviour filled
        # the journal with one identical line every 5 s.
        if not _open_error_logged:
            print(f"Serial open failed: {e}")
            print(f"Retrying every {SERIAL_RETRY_SECONDS}s")
            _open_error_logged = True

        return None


def close_serial():
    """Drop the handle so the next read reopens. A re-enumerated USB adapter
    comes back on a new descriptor; the old one never starts working again."""
    global ser

    if ser is None:
        return

    try:
        ser.close()
    except Exception:
        pass

    ser = None


def read_sensor():
    global _consecutive_failures

    port = open_serial()

    if port is None:
        raise RuntimeError("Serial port not available")

    try:
        # Anything left over from a previous timed-out read would shift the frame.
        port.reset_input_buffer()
        port.write(frame)
        response = port.read(RESPONSE_LENGTH)

    except Exception:
        # The adapter went away mid-exchange. Reopen on the next tick.
        close_serial()
        _consecutive_failures = 0
        raise

    if len(response) < RESPONSE_LENGTH or modbus_crc(response[:-2]) != response[-2:]:
        _consecutive_failures += 1

        if _consecutive_failures >= REOPEN_AFTER_FAILURES:
            print(f"{_consecutive_failures} consecutive bad reads - reopening port")
            close_serial()
            _consecutive_failures = 0

        if len(response) < RESPONSE_LENGTH:
            raise RuntimeError(f"Short modbus response ({len(response)} bytes)")

        raise RuntimeError("Modbus CRC mismatch")

    _consecutive_failures = 0

    data = response[3:11]
    wind_speed = int.from_bytes(data[0:2], "big") * 0.01
    wind_direction = int.from_bytes(data[2:4], "big")
    temperature = temp_convert(data[4:6].hex().upper()) * 0.1
    humidity = int.from_bytes(data[6:8], "big") * 0.1

    return {
        "windspeed": wind_speed,
        "windDirection": wind_direction,
        "temperature": temperature,
        "humidity": humidity,
        "vpd": vpd_kpa(temperature, humidity),
    }


def read_with_retries(budget_seconds):
    return retry_fixed(read_sensor, budget_seconds, loop.stop_event, READ_RETRIES + 1)


def describe(sample):
    return (f"Wind: {sample['windspeed']:.2f}m/s "
            f"Dir: {sample['windDirection']} "
            f"Temp: {sample['temperature']:.1f}C "
            f"Humidity: {sample['humidity']:.1f}% "
            f"VPD: {sample['vpd']:.2f}kPa")


loop.client.start()

# Try once up front so a missing adapter is visible at startup rather than
# only in the first tick's error. Failure is not fatal - the port may still
# appear, and the loop keeps retrying.
open_serial()

print(f"C5A loop started (period {loop.scheduler.period}s, boot {loop.client.boot_id})")
print("Send:", frame.hex(" "))
print("---------------------------------------------------")

loop.run(read_with_retries, describe)

sys.exit(0)
