#!/usr/bin/env python3
"""Read printer status over MQTT and atomically expose it to the shell scheduler."""

import json
import math
import os
import ssl
import sys
import time

import paho.mqtt.client as mqtt


ACTIVE = {"PREPARE", "SLICING", "RUNNING", "PAUSE"}
TERMINAL = {"FINISH", "FAILED"}
KNOWN = ACTIVE | TERMINAL | {"IDLE"}


def log(level, event, **fields):
    levels = {"error": 0, "warn": 1, "info": 2, "debug": 3}
    if levels[level] > levels.get(os.environ.get("LOG_LEVEL", "info"), 2):
        return
    details = "".join(f' {key}="{value}"' for key, value in fields.items())
    print(f'{time.strftime("%Y-%m-%dT%H:%M:%S%z")} {level.upper()} {event}{details}',
          file=sys.stderr, flush=True)


class PrinterStatus:
    def __init__(self, path, clock=time.time, logger=log):
        self.path = path
        self.clock = clock
        self.log = logger
        self.data = {"connected": False, "state": None, "event_count": 0,
                     "event_at": 0, "attempt_failed": False}
        self.previous = None
        self.topic = None
        self.established = False
        self.write()

    def write(self):
        temporary = self.path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(self.data, stream, separators=(",", ":"))
        os.replace(temporary, self.path)

    def subscribed(self):
        self.established = True
        self.data.update(connected=True, state=None, attempt_failed=False)
        self.previous = None
        self.write()
        self.log("info", "mqtt_connected")

    def disconnected(self):
        was_connected = self.data["connected"]
        self.previous = None
        self.data.update(connected=False, state=None, attempt_failed=True)
        self.write()
        if was_connected:
            self.log("warn", "mqtt_disconnected", fallback="interval")

    def message(self, topic, payload):
        if not self.data["connected"]:
            return
        try:
            message = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            self.log("warn", "mqtt_message_invalid")
            return
        if not isinstance(message, dict) or not isinstance(message.get("print"), dict):
            return
        state = message["print"].get("gcode_state")
        if state is None:
            return
        if self.topic is not None and topic != self.topic:
            self.log("warn", "mqtt_unexpected_topic")
            return
        if not isinstance(state, str) or state not in KNOWN:
            self.previous = None
            self.data["state"] = None
            self.write()
            self.log("warn", "mqtt_state_unknown", fallback="interval")
            return
        self.topic = topic
        finished = self.previous in ACTIVE and state in TERMINAL
        if finished:
            self.data["event_count"] += 1
            self.data["event_at"] = math.ceil(self.clock())
        self.previous = state
        if self.data["state"] != state or finished:
            self.data["state"] = state
            self.write()
        if finished:
            self.log("info", "print_finished", state=state)


def run(path):
    status = PrinterStatus(path)
    client = mqtt.Client(protocol=mqtt.MQTTv311)
    client.connect_timeout = 10
    client.username_pw_set("bblp", os.environ["BAMBU_ACCESS_CODE"])
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    if os.environ["BAMBU_TLS_INSECURE"] == "true":
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    client.tls_set_context(context)

    def on_connect(client, _userdata, _flags, result):
        if result != 0:
            log("error", "mqtt_error", reason="connection_refused", result=result)
            return
        result, _mid = client.subscribe("device/+/report", qos=0)
        if result != mqtt.MQTT_ERR_SUCCESS:
            log("error", "mqtt_error", reason="subscription_failed")
            client.disconnect()

    def on_subscribe(client, _userdata, _mid, granted):
        if not granted or any(qos >= 128 for qos in granted):
            log("error", "mqtt_error", reason="subscription_failed")
            client.disconnect()
            return
        status.subscribed()

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = lambda _client, _userdata, message: status.message(message.topic, message.payload)

    retry = 5
    while True:
        status.established = False
        try:
            client.connect(os.environ["BAMBU_HOST"], int(os.environ["BAMBU_MQTT_PORT"]), 60)
            deadline = time.monotonic() + 10
            while True:
                result = client.loop(timeout=1)
                if result != mqtt.MQTT_ERR_SUCCESS:
                    break
                if not status.established and time.monotonic() >= deadline:
                    log("error", "mqtt_error", reason="subscription_timeout")
                    break
        except OSError as error:
            log("error", "mqtt_error", reason=type(error).__name__, number=error.errno or 0)
        finally:
            client.disconnect()
            status.disconnected()
        if status.established:
            retry = 5
        time.sleep(retry)
        retry = min(retry * 2, 300)


if __name__ == "__main__":
    try:
        run(sys.argv[1])
    except Exception as error:
        log("error", "mqtt_worker_failed", reason=type(error).__name__)
        sys.exit(1)
