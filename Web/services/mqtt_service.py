"""MQTT publishing layer with status caching and alert deduplication."""

import json
import socket
import time

from config import (
    MQTT_ALERT_TOPIC,
    MQTT_CLIENT_ID,
    MQTT_COMMAND_TARGET_PREFIX,
    MQTT_COMMAND_TOPIC,
    MQTT_HOST,
    MQTT_PASSWORD,
    MQTT_PORT,
    MQTT_PUBLISH_TOPIC,
    MQTT_STATUS,
    MQTT_USERNAME,
)

try:
    from paho.mqtt import publish as mqtt_publish
except Exception:
    mqtt_publish = None

MQTT_ALERT_CACHE = {}


def mqtt_probe_status(force=False):
    now = time.time()
    if not force and now - MQTT_STATUS.get("lastCheckedAt", 0.0) < 20.0:
        return MQTT_STATUS

    connected = False
    error = ""
    try:
        with socket.create_connection((MQTT_HOST, MQTT_PORT), timeout=1.2):
            connected = True
    except Exception as exc:
        error = str(exc)

    MQTT_STATUS["connected"] = connected
    MQTT_STATUS["lastCheckedAt"] = now
    MQTT_STATUS["lastError"] = error
    return MQTT_STATUS


def mqtt_publish_json(topic, payload):
    status = mqtt_probe_status(force=True)
    if mqtt_publish is None:
        MQTT_STATUS["lastError"] = "paho-mqtt 未安装"
        return False
    if not status.get("connected"):
        return False

    try:
        mqtt_publish.single(
            topic,
            payload=json.dumps(payload, ensure_ascii=False),
            hostname=MQTT_HOST,
            port=MQTT_PORT,
            client_id=MQTT_CLIENT_ID,
            auth={"username": MQTT_USERNAME, "password": MQTT_PASSWORD},
            qos=1,
        )
        MQTT_STATUS["connected"] = True
        MQTT_STATUS["lastPublishedAt"] = time.time()
        MQTT_STATUS["lastError"] = ""
        return True
    except Exception as exc:
        MQTT_STATUS["connected"] = False
        MQTT_STATUS["lastError"] = str(exc)
        return False


def publish_platform_command(command):
    payload = {
        "kind": "command",
        "topic": MQTT_COMMAND_TOPIC,
        "sentAt": iso_timestamp(time.time()),
        "command": command,
    }
    mqtt_publish_json(MQTT_COMMAND_TOPIC, payload)
    target_id = str(command.get("targetId") or "ALL")
    if target_id and target_id != "ALL":
        mqtt_publish_json(f"{MQTT_COMMAND_TARGET_PREFIX}/{target_id}", payload)


def publish_platform_alert(alert):
    fingerprint = "|".join(
        [
            str(alert.get("type") or ""),
            str(alert.get("memberName") or ""),
            str(alert.get("message") or ""),
        ]
    )
    now = time.time()
    if now - MQTT_ALERT_CACHE.get(fingerprint, 0.0) < 120.0:
        return
    MQTT_ALERT_CACHE[fingerprint] = now
    for key, published_at in list(MQTT_ALERT_CACHE.items()):
        if now - published_at > 900.0:
            del MQTT_ALERT_CACHE[key]

    # Distinguish 4 alert kinds by type
    alert_type = str(alert.get("type") or "")
    if "电子围栏" in alert_type:
        kind = "alert"
    elif "体征危险" in alert_type:
        kind = "danger"
    elif "体征预警" in alert_type:
        kind = "warn"
    else:
        # 疲劳预警 / 协同风险
        kind = "fatigue"

    payload = {
        "kind": kind,
        "topic": MQTT_ALERT_TOPIC,
        "sentAt": iso_timestamp(now),
        "alert": alert,
    }
    mqtt_publish_json(MQTT_ALERT_TOPIC, payload)


def iso_timestamp(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))
