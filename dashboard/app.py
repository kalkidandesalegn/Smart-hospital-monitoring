import os

import pandas as pd
import streamlit as st
import mysql.connector
from dotenv import load_dotenv
from neo4j import GraphDatabase
from pymongo import MongoClient

load_dotenv()

# Offset ports so this dashboard reads the hospital stack.
MYSQL_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.getenv("MYSQL_PORT", "3311")),
    "user": os.getenv("MYSQL_USER", "hospitaluser"),
    "password": os.getenv("MYSQL_PASSWORD", "hospitalpass"),
    "database": os.getenv("MYSQL_DATABASE", "hospital_monitoring"),
}

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://root:rootpass@localhost:27021/")
MONGODB_DB = os.getenv("MONGODB_DB", "hospital_monitoring")
MONGODB_COLLECTION = os.getenv("MONGODB_COLLECTION", "room_messages")

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7690")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password123")


# -------------------- Connections --------------------
@st.cache_resource
def get_mongo_collection():
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=3000)
    return client[MONGODB_DB][MONGODB_COLLECTION]


@st.cache_resource
def get_neo4j_driver():
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def fetch_mysql(query, params=None):
    """Run a query against MySQL and return the rows as a DataFrame."""
    connection = mysql.connector.connect(**MYSQL_CONFIG)
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, params or ())
        rows = cursor.fetchall()
        cursor.close()
    finally:
        connection.close()
    return pd.DataFrame(rows)


# -------------------- Connection status --------------------
def mysql_status():
    try:
        connection = mysql.connector.connect(**MYSQL_CONFIG)
        connection.close()
        return True, "Connected"
    except Exception as error:
        return False, str(error)


def mongo_status():
    try:
        get_mongo_collection().database.client.admin.command("ping")
        return True, "Connected"
    except Exception as error:
        return False, str(error)


def neo4j_status():
    try:
        get_neo4j_driver().verify_connectivity()
        return True, "Connected"
    except Exception as error:
        return False, str(error)


# -------------------- Data loaders --------------------
def load_readings(limit):
    return fetch_mysql(
        "SELECT reading_id, room_id, sensor_id, temperature, humidity, "
        "reading_time, status FROM readings ORDER BY reading_id DESC LIMIT %s",
        (limit,),
    )


def load_status_counts():
    return fetch_mysql(
        "SELECT status, COUNT(*) AS total FROM readings GROUP BY status"
    )


def load_alerts(limit):
    return fetch_mysql(
        "SELECT alert_id, alert_time, room_id, alert_type, message, "
        "reading_id, temperature, humidity, status "
        "FROM v_alert_details ORDER BY alert_id DESC LIMIT %s",
        (limit,),
    )


def load_room_ids():
    df = fetch_mysql("SELECT DISTINCT room_id FROM readings ORDER BY room_id")
    return df["room_id"].tolist() if not df.empty else []


def load_room_series(room_id, limit):
    df = fetch_mysql(
        "SELECT reading_time, temperature, humidity "
        "FROM readings WHERE room_id = %s ORDER BY reading_id DESC LIMIT %s",
        (room_id, limit),
    )
    if df.empty:
        return df
    df["reading_time"] = pd.to_datetime(df["reading_time"])
    return df.sort_values("reading_time").set_index("reading_time")


def load_telemetry(limit):
    collection = get_mongo_collection()
    documents = list(collection.find().sort("_id", -1).limit(limit))
    for document in documents:
        document["_id"] = str(document["_id"])
    return documents


def load_topology():
    driver = get_neo4j_driver()
    with driver.session() as session:
        result = session.run(
            """
            MATCH (room:Room)-[:HAS_SENSOR]->(s:Sensor)
            MATCH (room)-[:CLASSIFIED_AS]->(t:RoomType)
            MATCH (room)-[:PART_OF]->(ward:Ward)-[:PART_OF]->(hospital:Hospital)
            RETURN room.room_id AS room_id, room.name AS room_name,
                   t.name AS room_type, s.sensor_id AS sensor_id,
                   s.sensor_type AS sensor_type, ward.name AS ward,
                   hospital.name AS hospital
            ORDER BY room_id
            """
        )
        return pd.DataFrame([record.data() for record in result])


def load_graph_counts():
    driver = get_neo4j_driver()
    with driver.session() as session:
        nodes = session.run(
            "MATCH (n) UNWIND labels(n) AS label "
            "RETURN label, count(*) AS count ORDER BY count DESC"
        )
        node_df = pd.DataFrame([record.data() for record in nodes])
        relationships = session.run(
            "MATCH ()-[r]->() RETURN type(r) AS relationship, count(*) AS count "
            "ORDER BY count DESC"
        )
        rel_df = pd.DataFrame([record.data() for record in relationships])
    return node_df, rel_df


# -------------------- Page --------------------
st.set_page_config(page_title="Smart Hospital Room Monitoring Dashboard", layout="wide")

st.sidebar.title("Smart Hospital")
st.sidebar.caption("Room temperature & humidity IoT dashboard")
row_limit = st.sidebar.slider("Rows to load", min_value=10, max_value=500, value=50, step=10)
if st.sidebar.button("Refresh"):
    st.rerun()

st.title("Smart Hospital Room Temperature & Humidity Monitoring")

# Connection status
col1, col2, col3 = st.columns(3)
for column, name, checker in (
    (col1, "MySQL", mysql_status),
    (col2, "MongoDB", mongo_status),
    (col3, "Neo4j", neo4j_status),
):
    ok, message = checker()
    with column:
        if ok:
            st.success(f"{name}: {message}")
        else:
            st.error(f"{name}: not connected")

st.divider()

# Overview metrics
try:
    status_counts = load_status_counts()
    counts = {row["status"]: int(row["total"]) for _, row in status_counts.iterrows()}
    total = sum(counts.values())
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total readings", total)
    m2.metric("Normal", counts.get("NORMAL", 0))
    m3.metric("Warning", counts.get("WARNING", 0))
    m4.metric("Danger", counts.get("DANGER", 0))
except Exception as error:
    st.warning(f"Could not load overview from MySQL: {error}")

st.divider()

# MySQL readings and measurement charts
st.header("Structured measurements (MySQL)")
try:
    readings = load_readings(row_limit)
    st.dataframe(readings, use_container_width=True)

    room_ids = load_room_ids()
    if room_ids:
        selected_room = st.selectbox("Measurements over time for room", room_ids)
        series = load_room_series(selected_room, row_limit)
        if not series.empty:
            st.caption("Temperature (C)")
            st.line_chart(series[["temperature"]])
            st.caption("Humidity (%)")
            st.line_chart(series[["humidity"]])
        else:
            st.info("No readings yet for this room.")
except Exception as error:
    st.warning(f"Could not load readings from MySQL: {error}")

st.divider()

# Alerts
st.header("Alerts")
try:
    alerts = load_alerts(row_limit)
    if alerts.empty:
        st.info("No alerts recorded yet.")
    else:
        st.dataframe(alerts, use_container_width=True)
except Exception as error:
    st.warning(f"Could not load alerts from MySQL: {error}")

st.divider()

# MongoDB raw telemetry
st.header("Raw telemetry (MongoDB)")
try:
    telemetry = load_telemetry(row_limit)
    if not telemetry:
        st.info("No telemetry documents yet.")
    else:
        st.caption(f"Showing latest {len(telemetry)} raw documents")
        st.json(telemetry, expanded=False)
except Exception as error:
    st.warning(f"Could not load telemetry from MongoDB: {error}")

st.divider()

# Neo4j topology
st.header("Topology (Neo4j)")
try:
    node_df, rel_df = load_graph_counts()
    left, right = st.columns(2)
    with left:
        st.subheader("Nodes")
        st.dataframe(node_df, use_container_width=True)
    with right:
        st.subheader("Relationships")
        st.dataframe(rel_df, use_container_width=True)

    st.subheader("Hospital -> Ward -> Room -> Sensor / RoomType")
    topology = load_topology()
    st.dataframe(topology, use_container_width=True)
except Exception as error:
    st.warning(f"Could not load topology from Neo4j: {error}")
