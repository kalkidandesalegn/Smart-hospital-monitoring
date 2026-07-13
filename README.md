# Smart Hospital Room Temperature & Humidity Monitoring System

A simulated IoT pipeline that monitors temperature and humidity across hospital
rooms (general wards, ICU, operating theater, pharmacy storage). Sensors publish
over **MQTT**, a **Python** subscriber processes messages in real time, and each
message is routed — by MQTT topic — to the database best suited to it:

| Layer            | Technology | Role                                                              |
|-------------------|-----------|--------------------------------------------------------------------|
| Message transport  | MQTT (Eclipse Mosquitto) | Publish/subscribe backbone between sensors and processors |
| Real-time processing | Python (paho-mqtt) | Classifies readings, times each database write, prints a live performance summary |
| Structured storage | MySQL | Readings, alerts, alert-type catalog, a view, a trigger, and a stored procedure |
| Flexible storage   | MongoDB | Raw device telemetry with variable device metadata (battery, firmware, errors) |
| Topology storage   | Neo4j | Hospital -> Ward -> Room -> Sensor graph, with each room classified by RoomType |
| Visualization      | Streamlit | Live dashboard reading from all three databases |

## Architecture

```
                         ┌───────────────────┐
 room_sensor_publisher → │   MQTT Broker      │ → mqtt_subscriber.py
 (simulated sensors)     │  (Mosquitto)       │      │
                         └───────────────────┘      │  routes by topic
                                                      ▼
                          hospital/readings  ──▶ MySQL   (structured, relational)
                          hospital/telemetry ──▶ MongoDB (raw, schema-flexible)
                          hospital/network   ──▶ Neo4j   (topology graph)
                                                      │
                                                      ▼
                                          Streamlit dashboard (reads all three)
```

## Project layout

```
hospital/
├── docker-compose.yml          # Mosquitto + MySQL + MongoDB + Neo4j
├── requirements.txt            # publisher/subscriber dependencies
├── requirements_dashboard.txt  # dashboard dependencies
├── database/
│   └── mysql_schema.sql        # tables, alert catalog, view, trigger, procedure
├── mosquitto/config/
│   └── mosquitto.conf
├── publisher/
│   └── room_sensor_publisher.py
├── subscriber/
│   └── mqtt_subscriber.py
├── dashboard/
│   └── app.py
└── PRESENTATION_COMMANDS.md    # step-by-step demo script
```

## Quick start

See `PRESENTATION_COMMANDS.md` for the full, copy-pasteable walkthrough:
start the containers, run the subscriber, run the publisher, then inspect
each database and the dashboard.

## Design notes

- **Why three databases?** MySQL enforces structure for the readings that
  drive alerting logic (foreign keys, a trigger, a stored procedure). MongoDB
  absorbs raw telemetry whose shape varies by device/firmware without forcing
  a rigid schema. Neo4j represents the hospital's physical/organizational
  topology (which room belongs to which ward, which sensor serves which room)
  as a graph, which relational joins would make awkward.
- **Topic-based routing**: each MQTT topic maps to exactly one database, so
  the subscriber's routing logic mirrors the pub/sub contract.
- **Alert thresholds** loosely follow common hospital HVAC guidance
  (~18-25°C, 30-60% relative humidity), with wider "critical" bounds for
  DANGER-level alerts. Real deployments would tune these per room type
  (e.g. operating theaters run stricter tolerances).
