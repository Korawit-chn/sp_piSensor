"""DHT22 sampling loop.

Sampling is driven by the shared tick grid (see pi_common/scheduler.py), not by
a free-running sleep, so every Pi records at the same instants. All network
work runs on a background thread (pi_common/client.py) - the tick path never
blocks on it.

The loop itself lives in pi_common/samplingLoop.py, shared with C5A.py. What is
left here is the only thing that is actually about a DHT22: opening it, reading
one sample, and printing one.
"""

import sys

import board
import adafruit_dht

from pi_common.samplingLoop import SamplingLoop, retry_within_budget
from pi_common.vpd import vpd_kpa

STREAM = "DHT"

# The config file this script reads. One per sensor script, so a Pi running
# both dht22.py and C5A.py keeps them apart, and so a bench run picks up the
# same file the service does instead of falling back to the mist maker's
# config.txt.
#
# Change the NAME here if you rename the file - nothing else needs editing.
# $SENSOR_CONFIG still overrides it for a one-off run.
CONFIG_FILE = "config_dht22.txt"

# DHT22 fails often. Retries are given a slice of the period rather than a
# fixed count, so a shorter period cannot push the read past its own tick.
RETRY_SPACING_SECONDS = 2.0   # datasheet minimum between reads

loop = SamplingLoop(STREAM, config_file=CONFIG_FILE)

gpio = loop.config.get("gpio")
sensor_type = loop.config.get("sensorType")

dht = None

if gpio:
    try:
        dht = adafruit_dht.DHT22(getattr(board, gpio))
    except Exception as e:
        print("Sensor initialization failed:", e)
else:
    if sensor_type == "DHT22":
        print("Warning: DHT22 requires GPIO configuration. "
              "Sensor reads will be disabled until GPIO is configured.")


def read_sensor():
    if dht is None:
        raise RuntimeError("No sensor configured")

    temperature = dht.temperature
    humidity = dht.humidity

    if temperature is None or humidity is None:
        raise RuntimeError("Sensor returned invalid values")

    return {
        "temperature": temperature,
        "humidity": humidity,
        "vpd": vpd_kpa(temperature, humidity),
    }


def read_with_retries(budget_seconds):
    return retry_within_budget(
        read_sensor, budget_seconds, loop.stop_event, RETRY_SPACING_SECONDS
    )


def describe(sample):
    return (f"Temp: {sample['temperature']:.1f}C "
            f"Humidity: {sample['humidity']:.1f}% "
            f"VPD: {sample['vpd']:.2f}kPa")


loop.client.start()
print(f"DHT22 loop started (period {loop.scheduler.period}s, "
      f"gpio {gpio}, boot {loop.client.boot_id})")

loop.run(read_with_retries, describe, label=gpio)

sys.exit(0)
