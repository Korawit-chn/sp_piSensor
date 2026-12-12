# Link

The project ships as four repos:

| Part | Repo | Latest release |
| ---- | ---- | -------------- |
| Dashboard + database | [sp_dashboard](https://github.com/Korawit-chn/sp_dashboard) | [v2.4.0](https://github.com/Korawit-chn/sp_dashboard/tree/v2.4.0) |
| Pi sensor node **(this repo)** | [sp_piSensor](https://github.com/Korawit-chn/sp_piSensor) | [v2.2.0](https://github.com/Korawit-chn/sp_piSensor/tree/v2.2.0) |
| Pi actuator node | [sp_piActuator](https://github.com/Korawit-chn/sp_piActuator) | [v1.2.0](https://github.com/Korawit-chn/sp_piActuator/tree/v1.2.0) |
| Shared Pi environment | [sp_piAll](https://github.com/Korawit-chn/sp_piAll) | [v1.0.0](https://github.com/Korawit-chn/sp_piAll/tree/v1.0.0) |

# Install

```
sudo apt update
sudo apt install python3-pip python3-venv
```
```
python3 -m venv ~/venv
source ~/venv/bin/activate
```

Inside venv
```
pip3 install adafruit-circuitpython-dht
pip install requests pyserial
```

# Timezone — do this on every Pi

Timestamps are stored in **local time**, matching the existing data and the
dashboard. The PC sends unambiguous epoch milliseconds and the Pi formats it
locally, so every Pi must be in the same zone as the backend PC:

```
sudo timedatectl set-timezone Asia/Bangkok
```

# Clock sync — no internet involved

The Pis have no RTC and no internet, so `fake-hwclock` restores whatever time
was saved at shutdown. The backend PC is the time source, over the same LAN
link that already carries sensor data.

`systemd-timesyncd` must be off. It is currently failing in the background
trying to reach public NTP servers, and it can refuse or overwrite the clock
setting:

```
sudo timedatectl set-ntp false
```

`sync_clock.py` also does this before stepping the clock.

# Config files

`config.txt` is one per sensor, written as `key: value` lines:

```
Type: DHT22
Location: Outside Dome 1
GPIO: D17
description: outside north wall
Period: 5
```

Blank lines and `#` comments are ignored. Only the first colon on a line
separates the key from the value, so a location like `Dome 1: north bay` works.

JSON is also accepted, so existing files keep working:

```json
{ "Type": "DHT22", "Location": "Outside Dome 1", "GPIO": "D17" }
```

`Type` and `Location` are required — together with the device UUID they are
what identifies a sensor to the backend, and a missing one raises at startup
rather than failing later as a rejected registration.

`description` is optional. `Period` is optional too, and only a local fallback
— the sampling interval comes from the PC (`POST /api/schedule`) once the
backend is reachable. Minimum is 2 s, the DHT22 datasheet limit.

For the C5A there is no GPIO key; the serial port is used instead.

`networkList.txt` — candidate backend addresses, tried in order:

```
10.230.146.87
192.168.1.100
192.168.1.130
```

## File locations

`sensor_cache.db`, `device_uuid.txt`, `networkList.txt` and `config.txt` are
resolved relative to this `PI Env` folder, not the current working directory,
so it does not matter where a script is launched from.

`device_uuid.txt` is deliberately shared between `dht22.py` and `C5A.py`: it
identifies the **Pi**. Each **sensor** is identified by the `UID` line in its own
config file. The script adds that line on its first start. Same UID, same
`sensorID`, whatever happens to the location, the pin or the Pi.

- **Keep the `UID` line.** Deleting it, or copying a template over the file,
  makes this a new sensor with a new ID.
- **Copying a config for another sensor? Delete the line in the copy**, and it
  gets its own. A second script with the same UID waits and says so.
- **Replacing a Pi?** Copy the config with its UID, and the sensor continues.

The cache is shared too, and separated internally by a `stream` column — that
is what stops `dht22.py` from flushing C5A rows to `/api/getDataDHT`.

The config is **not** shared, and each script already names its own — the
`CONFIG_FILE` line at the top of it:

| Script | Reads |
|---|---|
| `dht22.py` | `config_dht22.txt` |
| `C5A.py` | `config_C5A.txt` |

So both sensors run on one Pi with nothing to configure, and a bench run reads
the same file the service does. Rename a config file and you change that one
line in the script.

`SENSOR_CONFIG` overrides it for a single run, which is what it is now for:

```
SENSOR_CONFIG=config_test.txt python3 dht22.py
```

Other overrides: `SENSOR_CACHE_DB`, `SENSOR_UUID_FILE`.

# Running as a service

`deploy/` holds the unit files. `sensor-timesync.service` is a root oneshot
that steps the system clock from the PC and is ordered **before** the sampling
service, so Pi logs and file mtimes are correct from boot.

`sensor@.service` is templated: `%i` is the script name, so one unit file
covers every sensor and there is nothing to hand-edit per sensor.

```
sudo cp deploy/sensor-timesync.service /etc/systemd/system/
sudo cp deploy/sensor@.service /etc/systemd/system/

sudo systemctl daemon-reload
sudo systemctl enable --now sensor-timesync.service
sudo systemctl enable --now sensor@dht22
sudo systemctl enable --now sensor@C5A          # only if this Pi has one
```

Check it:

```
systemctl status sensor@dht22
journalctl -u sensor@dht22 -f
timedatectl                    # "NTP service: inactive" is what we want
```

## More than one DHT22 on a Pi

They can be at the same location. The first stays `sensor@dht22` with
`config_dht22.txt`. Each extra one has its own config and `dht22@<name>`:

```
grep -v '^UID:' config_dht22.txt > config_dht22_right.txt
nano config_dht22_right.txt                     # its own GPIO

sudo cp deploy/dht22@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now dht22@right         # reads config_dht22_right.txt
```

Updating a Pi from before the UID: restart `sensor@dht22` first and see it
register, then add the second one. The first to register keeps the old ID.

Two C5As on one Pi do not work: `C5A.py` has one fixed serial port.

`deploy/010-timesync-sudoers` is optional — only needed to run
`sync_clock.py` by hand as the `pi` user.

# How sampling stays aligned

Each Pi computes its own sampling instants from the Unix epoch:

```
next_tick = floor(now / P) * P + P
```

Given a shared clock, every Pi derives identical instants with no per-sample
message from the PC, so a network outage cannot break alignment. Readings are
stamped with the **tick**, not with read completion — the C5A serial exchange
and the DHT22 read take different amounts of time, and stamping at completion
would bake a permanent bias between sensor types into the data.

Readings taken before the clock is synced are marked `ESTIMATED` and carry a
monotonic timestamp; once the PC is reachable they are rewritten as
`CORRECTED` with their true times. Collection never waits for the network.
