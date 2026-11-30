FROM alpine:3.24
RUN apk add --no-cache mosquitto mosquitto-clients openssl
COPY entrypoint.sh /entrypoint.sh
ENTRYPOINT ["sh", "/entrypoint.sh"]
