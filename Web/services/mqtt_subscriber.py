"""MQTT subscriber that receives real device telemetry via Aliyun IoT Hub.

Uses the Web_App device credentials to subscribe to the downstream topic.
The Aliyun IoT rule engine forwards Member/user/up → Web_App/user/get.

Real member data is cached in memory and merged with simulated members
in the command-center snapshot.
"""

import json
import threading
import time

from config import (
    MQTT_CLIENT_ID,
    MQTT_HOST,
    MQTT_PASSWORD,
    MQTT_PORT,
    MQTT_SUBSCRIBE_TOPIC,
    MQTT_USERNAME,
)

try:
    import paho.mqtt.client as mqtt_client
except Exception:
    mqtt_client = None

# Shared cache for real member data: {member_id: raw_payload}
REAL_MEMBER_CACHE = {}
_CACHE_LOCK = threading.Lock()
_subscriber_thread = None
_logged_connect = False


def _on_connect(client, userdata, flags, rc):
    global _logged_connect
    if rc == 0:
        if not _logged_connect:
            print(f"[MQTT Subscriber] Connected, subscribing to {MQTT_SUBSCRIBE_TOPIC}")
            _logged_connect = True
        client.subscribe(MQTT_SUBSCRIBE_TOPIC, qos=1)
    else:
        print(f"[MQTT Subscriber] Connection failed, rc={rc}")


def _on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        _process_payload(payload)
    except Exception as exc:
        print(f"[MQTT Subscriber] Parse error: {exc}")


def _process_payload(payload):
    """Extract member data from MQTT payload and store in cache.

    Supports both new device format (worker_id, longitude, latitude, ...)
    and legacy format (id, name, lat, lng, vitals, ...).
    """
    global REAL_MEMBER_CACHE
    members = []

    if isinstance(payload, dict):
        # New device format: single worker telemetry
        if "worker_id" in payload:
            members = [payload]
        # Legacy batch format
        elif payload.get("type") == "member_status" and isinstance(payload.get("members"), list):
            members = payload["members"]
        elif "id" in payload:
            members = [payload]

    with _CACHE_LOCK:
        for m in members:
            # New format uses worker_id; legacy uses id
            member_id = str(m.get("worker_id") or m.get("id", ""))
            if member_id:
                REAL_MEMBER_CACHE[member_id] = m

    if members:
        ids = [m.get("worker_id") or m.get("id") for m in members]
        print(f"[MQTT Subscriber] Cached {len(members)} real members: {ids}")


def _subscriber_loop():
    if mqtt_client is None:
        print("[MQTT Subscriber] paho-mqtt not installed")
        return

    client = mqtt_client.Client(client_id=MQTT_CLIENT_ID)
    client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)
    client.on_connect = _on_connect
    client.on_message = _on_message

    while True:
        try:
            client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
            client.loop_forever()
        except Exception as exc:
            print(f"[MQTT Subscriber] Error: {exc}, retrying in 10s...")
            time.sleep(10)


def start_mqtt_subscriber():
    """Start the background subscriber thread (idempotent)."""
    global _subscriber_thread
    if _subscriber_thread is not None and _subscriber_thread.is_alive():
        return

    _subscriber_thread = threading.Thread(target=_subscriber_loop, daemon=True)
    _subscriber_thread.start()
    print("[MQTT Subscriber] Background subscriber started")


def get_real_members():
    """Return a shallow copy of the current real-member cache."""
    with _CACHE_LOCK:
        return dict(REAL_MEMBER_CACHE)


def clear_real_member_cache():
    """Clear the cache (useful for testing)."""
    global REAL_MEMBER_CACHE
    with _CACHE_LOCK:
        REAL_MEMBER_CACHE.clear()
