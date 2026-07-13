# Smart Hospital Room Temperature & Humidity Monitoring — Commands

Topic-based routing:

```text
hospital/network    -> Neo4j    -> hospital/ward/room/sensor topology
hospital/readings   -> MySQL    -> structured measurements and alerts
hospital/telemetry  -> MongoDB  -> raw telemetry with flexible device metadata
```

Ports are offset (MQTT 1886, MySQL 3311, MongoDB 27021, Neo4j 7690/7477) so this
stack can run alongside other projects on the same machine.

---

# 1. Start Docker containers

```powershell
docker compose up -d
docker compose ps -a
```

Expected containers:

```text
hospital_mqtt_broker
hospital_mysql_db
hospital_mongodb_db
hospital_neo4j_db
```

Stop (keep data) / full reset:

```powershell
docker compose down
docker compose down -v
```

---

# 2. Virtual environment and requirements

```powershell
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

---

# 3. Run the subscriber (Terminal 1)

```powershell
source .venv/bin/activate
python subscriber/mqtt_subscriber.py
```

Expected:

```text
Subscriber is running. Press CTRL+C to stop.
Connected to MQTT broker at localhost:1886
Subscribed to topic: hospital/network
Subscribed to topic: hospital/readings
Subscribed to topic: hospital/telemetry
```

---

# 4. Run the publisher (Terminal 2)

```powershell
source .venv/bin/activate
python publisher/room_sensor_publisher.py
```

---

# 5. Check MySQL (Terminal 3)

```powershell
docker exec -it hospital_mysql_db mysql -u hospitaluser -phospitalpass hospital_monitoring
```

```sql
SHOW TABLES;

SELECT * FROM readings ORDER BY reading_id DESC LIMIT 10;

SELECT status, COUNT(*) AS total FROM readings GROUP BY status;

SELECT room_id, COUNT(*) AS total_readings FROM readings GROUP BY room_id;

SELECT a.alert_id, a.reading_id, a.room_id, a.alert_type,
       t.default_message AS message, a.alert_time
FROM alerts a
JOIN alert_types t ON a.alert_type = t.alert_type
ORDER BY a.alert_id DESC LIMIT 10;
```

Advanced objects (view, trigger, stored procedure):

```sql
SHOW FULL TABLES WHERE table_type = 'VIEW';
SHOW TRIGGERS;
SHOW PROCEDURE STATUS WHERE db = 'hospital_monitoring';

SELECT * FROM v_alert_details ORDER BY alert_id DESC LIMIT 5;
SELECT * FROM critical_events ORDER BY event_id DESC LIMIT 5;
CALL sp_room_report('R101');

exit;
```

---

# 6. Check MongoDB

```powershell
docker exec -it hospital_mongodb_db mongosh -u root -p rootpass --authenticationDatabase admin
```

```javascript
use hospital_monitoring
show collections
db.room_messages.countDocuments()
db.room_messages.find().sort({_id: -1}).limit(5).pretty()
db.room_messages.find({"device.error_code": {$exists: true}}).pretty()
db.room_messages.aggregate([
  { $group: { _id: "$device.firmware_version", total_messages: { $sum: 1 } } },
  { $sort: { total_messages: -1 } }
])
exit
```

---

# 7. Check Neo4j

Open http://localhost:7477 (user `neo4j`, password `password123`).

```cypher
MATCH (hospital:Hospital)<-[r1:PART_OF]-
      (ward:Ward)<-[r2:PART_OF]-
      (room:Room {room_id: "R101"})

OPTIONAL MATCH (room)-[r3:HAS_SENSOR]->
               (sensor:Sensor)

OPTIONAL MATCH (room)-[r4:CLASSIFIED_AS]->
               (roomType:RoomType)

RETURN hospital, r1, ward, r2, room,
       r3, sensor, r4, roomType;

MATCH (n)
UNWIND labels(n) AS label
RETURN label, count(*) AS count
ORDER BY count DESC;

MATCH ()-[r]->()
RETURN type(r) AS relationship, count(*) AS count
ORDER BY count DESC;

MATCH (sensor:Sensor)<-[hasSensor:HAS_SENSOR]-
      (room:Room)-[classifiedAs:CLASSIFIED_AS]->
      (roomType:RoomType)

RETURN sensor,
       hasSensor,
       room,
       classifiedAs,
       roomType
LIMIT 1;
```

---

# 8. Run the Streamlit dashboard (Terminal 4)

```powershell
source .venv/bin/activate
python -m pip install -r requirements_dashboard.txt
streamlit run dashboard\app.py
```

Open http://localhost:8501

The dashboard shows:

- MySQL, MongoDB, and Neo4j connection status
- reading totals by status (Normal / Warning / Danger)
- latest structured measurements from MySQL
- temperature and humidity over time per room
- alerts joined with their messages through the v_alert_details view
- raw telemetry documents from MongoDB
- the hospital/ward/room/sensor/room-type topology from Neo4j
