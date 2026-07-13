import json
import os
import random
import time
from datetime import datetime

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

load_dotenv()

BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "localhost")
BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", "1886"))

# One topic per database. The topic decides WHICH database stores the message,
# and each topic carries a DIFFERENT KIND of data.
TOPIC_NETWORK = os.getenv("MQTT_TOPIC_NETWORK", "hospital/network")        # -> Neo4j   (topology)
TOPIC_READINGS = os.getenv("MQTT_TOPIC_READINGS", "hospital/readings")     # -> MySQL   (measurements + alerts)
TOPIC_TELEMETRY = os.getenv("MQTT_TOPIC_TELEMETRY", "hospital/telemetry")  # -> MongoDB (raw + metadata)

# Hospital topology. Each room belongs to one ward, has one temperature/humidity
# sensor, and is classified by room type (different rooms need different climate
# control: an operating theater is far stricter than a general ward).
HOSPITAL_NAME = "City General Hospital"

ROOMS = [
    {"room_id": "R101", "room_name": "General Ward 1", "ward_id": "WA", "ward_name": "Ward A",
     "room_type": "General Ward", "sensor_id": "TH101"},
    {"room_id": "R102", "room_name": "ICU 1", "ward_id": "WB", "ward_name": "Ward B",
     "room_type": "ICU", "sensor_id": "TH102"},
    {"room_id": "R103", "room_name": "Operating Theater 1", "ward_id": "WC", "ward_name": "Ward C",
     "room_type": "Operating Theater", "sensor_id": "TH103"},
    {"room_id": "R104", "room_name": "Pharmacy Storage", "ward_id": "WD", "ward_name": "Ward D",
     "room_type": "Pharmacy", "sensor_id": "TH104"},
    {"room_id": "R105", "room_name": "General Ward 2", "ward_id": "WA", "ward_name": "Ward A",
     "room_type": "General Ward", "sensor_id": "TH105"},
]

FIRMWARE_VERSIONS = ["v1.0.4", "v1.3.1", "v2.1.0"]


def publish_network(client) -> None:
    """Send the hospital topology to Neo4j (re-sent periodically; MERGE makes it safe)."""
    for room in ROOMS:
        node = {
            "hospital": HOSPITAL_NAME,
            "ward_id": room["ward_id"],
            "ward_name": room["ward_name"],
            "room_id": room["room_id"],
            "room_name": room["room_name"],
            "room_type": room["room_type"],
            "sensor_id": room["sensor_id"],
            "sensor_type": "Temperature & Humidity Sensor",
        }
        client.publish(TOPIC_NETWORK, json.dumps(node))
    print("Published hospital network (topology) -> Neo4j")


def create_reading() -> dict:
    """One measurement from a room sensor. Goes to MySQL, which auto-generates the reading_id."""
    room = random.choice(ROOMS)
    return {
        "room_id": room["room_id"],
        "sensor_id": room["sensor_id"],
        "temperature": round(random.uniform(14.0, 30.0), 2),
        "humidity": round(random.uniform(20.0, 80.0), 2),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def build_telemetry(reading: dict) -> dict:
    """Raw device message for MongoDB, with flexible metadata that varies per message."""
    document = {
        "room_id": reading["room_id"],
        "sensor_id": reading["sensor_id"],
        "temperature": reading["temperature"],
        "humidity": reading["humidity"],
        "timestamp": reading["timestamp"],
        "device": {
            "battery_level": random.randint(20, 100),
            "firmware_version": random.choice(FIRMWARE_VERSIONS),
        },
    }
    if random.random() < 0.5:
        document["device"]["signal_strength_dbm"] = random.randint(-90, -40)
    if random.random() < 0.25:
        document["device"]["error_code"] = random.choice(
            ["E07_SENSOR_FAULT", "E03_LOW_BATTERY", "E15_COMM_TIMEOUT"]
        )
    if random.random() < 0.15:
        document["maintenance_note"] = "Calibration recommended"
    return document


def main() -> None:
    client = mqtt.Client(client_id="hospital_room_sensor_publisher")
    client.connect(BROKER_HOST, BROKER_PORT)
    client.loop_start()

    print(f"Connected to MQTT broker at {BROKER_HOST}:{BROKER_PORT}")
    print("Publishing to topics:")
    print(f"  - {TOPIC_NETWORK}   (topology      -> Neo4j)")
    print(f"  - {TOPIC_READINGS}  (measurements  -> MySQL)")
    print(f"  - {TOPIC_TELEMETRY} (raw telemetry -> MongoDB)")
    print("Press CTRL+C to stop.\n")

    publish_network(client)

    cycle = 0
    try:
        while True:
            reading = create_reading()
            telemetry = build_telemetry(reading)

            client.publish(TOPIC_READINGS, json.dumps(reading))
            client.publish(TOPIC_TELEMETRY, json.dumps(telemetry))

            print(
                f"Published | Room={reading['room_id']} | "
                f"Temp={reading['temperature']} | Humidity={reading['humidity']} "
                f"-> readings (MySQL) + telemetry (MongoDB)"
            )

            cycle += 1
            if cycle % 20 == 0:
                publish_network(client)

            time.sleep(2)
    except KeyboardInterrupt:
        print("\nPublisher stopped by user.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
