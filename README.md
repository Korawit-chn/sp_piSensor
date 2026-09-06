# Link

The project ships as four repos:

| Part | Repo | Latest release |
| ---- | ---- | -------------- |
| Dashboard + database | [sp_dashboard](https://github.com/Korawit-chn/sp_dashboard) | [v2.4.0](https://github.com/Korawit-chn/sp_dashboard/tree/v2.4.0) |
| Pi sensor node **(this repo)** | [sp_piSensor](https://github.com/Korawit-chn/sp_piSensor) | [v2.2.0](https://github.com/Korawit-chn/sp_piSensor/tree/v2.2.0) |
| Pi actuator node | [sp_piActuator](https://github.com/Korawit-chn/sp_piActuator) | [v1.2.0](https://github.com/Korawit-chn/sp_piActuator/tree/v1.2.0) |
| Shared Pi environment | [sp_piAll](https://github.com/Korawit-chn/sp_piAll) | [v1.0.0](https://github.com/Korawit-chn/sp_piAll/tree/v1.0.0) |

# dht22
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
pip install requests
```

config.txt example 
```
Type: DHT22
Location: Outside Dome 1
GPIO: D17
```

networkList.txt example
```
10.230.146.87
192.168.1.100
192.168.1.130
```
