# shellcheck shell=sh
# MQTT status is written atomically by the listener; only this process runs sync cycles.

MQTT_PID=

mqtt_stop_listener() {
  if [ -n "$MQTT_PID" ]; then
    kill "$MQTT_PID" 2>/dev/null || :
    wait "$MQTT_PID" 2>/dev/null || :
    MQTT_PID=
  fi
}

mqtt_start_listener() {
  rm -f "$RUNTIME_DIR/mqtt-status.json"
  BAMBU_HOST="$BAMBU_HOST" BAMBU_ACCESS_CODE="$BAMBU_ACCESS_CODE" \
    BAMBU_MQTT_PORT="$BAMBU_MQTT_PORT" BAMBU_TLS_INSECURE="$BAMBU_TLS_INSECURE" \
    LOG_LEVEL="$LOG_LEVEL" python3 "$APP_DIR/mqtt_listener.py" "$RUNTIME_DIR/mqtt-status.json" &
  MQTT_PID=$!
  MQTT_LAST_EVENT=0
  MQTT_EVENT_COUNT=0
  MQTT_EVENT_AT=0
}

mqtt_read_status() {
  local row
  row=$(jq -er '
    if (.connected | type) == "boolean"
       and (.attempt_failed | type) == "boolean"
       and (.state == null or .state == "IDLE" or .state == "PREPARE"
         or .state == "SLICING" or .state == "RUNNING" or .state == "PAUSE"
         or .state == "FINISH" or .state == "FAILED")
       and (.event_count | type) == "number" and .event_count >= 0 and (.event_count | floor) == .event_count
       and (.event_at | type) == "number" and .event_at >= 0 and (.event_at | floor) == .event_at
    then [.connected, (.state // "UNKNOWN"), .event_count, .event_at, .attempt_failed] | @tsv
    else error("invalid MQTT status") end' "$RUNTIME_DIR/mqtt-status.json" 2>/dev/null) || return 1
  # The fields above are strictly validated booleans, known state names and integers.
  # shellcheck disable=SC2086
  set -- $row
  [ "$#" -eq 5 ] || return 1
  MQTT_CONNECTED=$1
  MQTT_STATE=$2
  MQTT_EVENT_COUNT=$3
  MQTT_EVENT_AT=$4
  MQTT_ATTEMPT_FAILED=$5
}

# Sets MQTT_ACTION to wait or sync. The caller starts no overlapping cycles.
mqtt_schedule_step() {
  local now="$1" due
  MQTT_ACTION=wait
  if [ "$MQTT_EVENT_COUNT" -gt "$MQTT_LAST_EVENT" ]; then
    MQTT_LAST_EVENT=$MQTT_EVENT_COUNT
    MQTT_PENDING_AT=$((MQTT_EVENT_AT + SYNC_DELAY_AFTER_PRINT))
  fi
  if [ "$MQTT_STARTUP_DEADLINE" -ne 0 ]; then
    if { [ "$MQTT_CONNECTED" = true ] && [ "$MQTT_STATE" != UNKNOWN ]; } ||
      [ "$MQTT_ATTEMPT_FAILED" = true ]; then
      MQTT_STARTUP_DEADLINE=0
    elif [ "$now" -lt "$MQTT_STARTUP_DEADLINE" ]; then
      return
    else
      MQTT_STARTUP_DEADLINE=0
      log warn mqtt_state_unavailable "fallback=interval"
    fi
  fi

  case "$MQTT_CONNECTED:$MQTT_STATE" in
    true:PREPARE | true:SLICING | true:RUNNING | true:PAUSE)
      if [ "$MQTT_NEXT_INTERVAL" -le "$now" ]; then
        log info sync_skipped_printing
        MQTT_NEXT_INTERVAL=$((now + SYNC_INTERVAL))
      fi
      return
      ;;
  esac

  due=${MQTT_PENDING_AT:-$MQTT_NEXT_INTERVAL}
  if [ "$now" -ge "$due" ]; then
    MQTT_PENDING_AT=
    MQTT_ACTION=sync
  fi
}

mqtt_run_service() {
  local now restart_at=0 retry=5 status_bad=false
  MQTT_NEXT_INTERVAL=$(date +%s)
  MQTT_STARTUP_DEADLINE=$((MQTT_NEXT_INTERVAL + 10))
  MQTT_PENDING_AT=
  MQTT_LAST_EVENT=0
  MQTT_EVENT_COUNT=0
  MQTT_EVENT_AT=0
  MQTT_CONNECTED=false
  MQTT_STATE=UNKNOWN
  MQTT_ATTEMPT_FAILED=false

  mqtt_start_listener
  while [ "$STOP" = 0 ]; do
    now=$(date +%s)
    if [ -n "$MQTT_PID" ] && ! kill -0 "$MQTT_PID" 2>/dev/null; then
      wait "$MQTT_PID" 2>/dev/null || :
      MQTT_PID=
      rm -f "$RUNTIME_DIR/mqtt-status.json"
      MQTT_CONNECTED=false
      MQTT_STATE=UNKNOWN
      MQTT_ATTEMPT_FAILED=true
      log error mqtt_worker_exited "fallback=interval" "retry_seconds=$retry"
      restart_at=$((now + retry))
      retry=$((retry * 2))
      [ "$retry" -le 300 ] || retry=300
    fi
    if [ -z "$MQTT_PID" ] && [ "$now" -ge "$restart_at" ]; then
      mqtt_start_listener
    fi
    if [ -f "$RUNTIME_DIR/mqtt-status.json" ]; then
      if mqtt_read_status; then
        status_bad=false
        [ "$MQTT_CONNECTED" = false ] || retry=5
      else
        [ "$status_bad" = true ] || log error mqtt_status_invalid "fallback=interval"
        status_bad=true
        MQTT_CONNECTED=false
        MQTT_STATE=UNKNOWN
        MQTT_ATTEMPT_FAILED=true
      fi
    fi
    mqtt_schedule_step "$now"
    if [ "$MQTT_ACTION" = sync ]; then
      run_cycle
      MQTT_NEXT_INTERVAL=$(($(date +%s) + SYNC_INTERVAL))
    fi
    [ "$STOP" != 0 ] || interruptible_sleep 1
  done
  mqtt_stop_listener
}
