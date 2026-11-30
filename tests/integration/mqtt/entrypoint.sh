#!/bin/sh
set -eu
openssl req -x509 -nodes -newkey rsa:2048 -days 1 -subj "/CN=MOCK-PRINTER" \
  -keyout /tmp/mqtt-key.pem -out /tmp/mqtt-cert.pem >/dev/null 2>&1
chmod 644 /tmp/mqtt-key.pem /tmp/mqtt-cert.pem
rm -f /tmp/mqtt-passwd
mosquitto_passwd -b -c /tmp/mqtt-passwd bblp "$FTP_PASSWORD"
chmod 644 /tmp/mqtt-passwd
cat > /tmp/mosquitto.conf <<'EOF'
listener 8883
allow_anonymous false
password_file /tmp/mqtt-passwd
certfile /tmp/mqtt-cert.pem
keyfile /tmp/mqtt-key.pem
tls_version tlsv1.2
log_dest stdout
log_type all
EOF
exec mosquitto -c /tmp/mosquitto.conf
