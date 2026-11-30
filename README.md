# Bambu Nextcloud Sync

Copies the `.3mf` project files from a Bambu Lab printer into a folder of your Nextcloud, automatically and in one direction only: **printer → Nextcloud**.

The container connects to the printer's local storage (implicit FTPS, port 990), checks that files are stable, and uploads them to Nextcloud through WebDAV using [rclone](https://rclone.org/). The printer is only ever listed and read. Nothing on it is changed, moved or deleted.

> **Status:** early release. Every change is tested automatically against a stand-in for the printer and a real Nextcloud server (see [Validation status](#validation-status)). The interval-based sync has also been tested with a physical P2S. This is an independent community project, not affiliated with Bambu Lab or Nextcloud.

## What it does

- Uploads new `.3mf` files, and updates files whose content changed on the printer.
- Ignores everything else: timelapse videos, thumbnails, G-code, temporary files.
- Checks file size and modification time to avoid uploading files still being written.
- Avoids uploading unchanged content, including after restarts or a lost state file.
- Never deletes anything, neither on the printer nor in Nextcloud.

## Quick start

You need Docker with Compose, network access to the printer and Nextcloud, the printer's IP address or host name and **LAN access code**, and a Nextcloud **app password** (Nextcloud → Personal settings → Security → Devices & sessions). Use these commands on Linux or macOS:

Use a new directory: these download commands overwrite an existing `.env`.

```sh
mkdir bambu-nextcloud-sync && cd bambu-nextcloud-sync
curl -fsSLO https://raw.githubusercontent.com/stefanwendelmann/bambu-nextcloud-sync/main/compose.yaml
curl -fsSL https://raw.githubusercontent.com/stefanwendelmann/bambu-nextcloud-sync/main/.env.example -o .env
```

Edit `.env` and replace the five `REPLACE_ME` values. For a real printer also set `BAMBU_TLS_INSECURE=true`, see [Printer certificate](#printer-certificate). Never share or commit your `.env`.

```dotenv
BAMBU_HOST=192.168.1.50
BAMBU_ACCESS_CODE=12345678
NEXTCLOUD_WEBDAV_URL=https://nextcloud.example.com/remote.php/dav/files/alice/
NEXTCLOUD_USERNAME=alice
NEXTCLOUD_APP_PASSWORD=xxxxx-xxxxx-xxxxx-xxxxx-xxxxx
NEXTCLOUD_FOLDER=Documents/Bambu
BAMBU_TLS_INSECURE=true
```

`NEXTCLOUD_FOLDER` is relative to your Nextcloud files, not a browser URL. Create or choose a separate folder for synced projects.

Preview first, without changing files on the printer or in Nextcloud:

```sh
docker compose run --rm -e DRY_RUN=true -e RUN_ONCE=true bambu-nextcloud-sync
```

Then pull the Docker Hub image, start the service and watch it:

```sh
docker compose pull
docker compose up -d
docker compose logs -f
```

A successful cycle ends with a line like `cycle_complete result="ok" scanned="12" uploaded="12" …`. Press `Ctrl+C` to stop viewing logs; the service keeps running.

On Windows, download the same files in PowerShell instead:

```powershell
New-Item -ItemType Directory -Force bambu-nextcloud-sync | Out-Null
Set-Location bambu-nextcloud-sync
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/stefanwendelmann/bambu-nextcloud-sync/main/compose.yaml" -OutFile "compose.yaml"
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/stefanwendelmann/bambu-nextcloud-sync/main/.env.example" -OutFile ".env"
notepad .env
```

After saving `.env`, use the same `docker compose` commands above.

### The WebDAV URL

`NEXTCLOUD_WEBDAV_URL` is not the address you open in the browser. In Nextcloud, open **Files → Files settings (bottom left) → WebDAV** and copy the address shown there. It ends in `/remote.php/dav/files/<your user>/`. Sub folders belong into `NEXTCLOUD_FOLDER`.

## Configuration

All settings are environment variables, normally set in `.env`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `BAMBU_HOST` | required | Printer host name or IP address |
| `BAMBU_PORT` | `990` | Implicit FTPS port, `1`–`65535` |
| `BAMBU_USERNAME` | `bblp` | FTP user |
| `BAMBU_ACCESS_CODE` | required | The printer's LAN access code |
| `BAMBU_SOURCE_PATH` | `/` | Absolute directory on the printer; no `.` or `..` segments |
| `BAMBU_TLS_INSECURE` | `false` | `true` accepts the printer's unverifiable certificate; `false` verifies it, for FTPS and MQTT |
| `NEXTCLOUD_WEBDAV_URL` | required | `https://…/remote.php/dav/files/USERNAME/` |
| `NEXTCLOUD_USERNAME` | required | Nextcloud login name |
| `NEXTCLOUD_APP_PASSWORD` | required | Nextcloud app password |
| `NEXTCLOUD_FOLDER` | `3D Druck/Bambu P2S/Projekte` | Non-empty target folder inside your files; no account root, empty segments, `.` or `..` |
| `NEXTCLOUD_CA_CERT_FILE` | empty | Optional readable PEM file with a private Nextcloud CA, mounted inside the container |
| `SCAN_MODE` | `root` | `root`: files directly in the source directory. `recursive`: sub folders too, keeping the folder structure |
| `CONFLICT_MODE` | `version` | What happens when the target file exists with different content, see below |
| `SYNC_INTERVAL` | `300` | Seconds between sync runs, integer `1`–`999999999` |
| `STABILITY_CHECK_INTERVAL` | `30` | Seconds between source listings, integer `1`–`3600` |
| `SYNC_TRIGGER` | `interval` | `interval`: regular runs only; `mqtt`: also run after a print finishes |
| `BAMBU_MQTT_PORT` | `8883` | Printer MQTT TLS port, `1`–`65535` |
| `SYNC_DELAY_AFTER_PRINT` | `60` | Seconds to wait after a print ends, integer `0`–`86400` |
| `DRY_RUN` | `false` | `true`: report transfers without changes; `false`: normal sync |
| `RUN_ONCE` | `false` | `true`: one immediate cycle and exit; `false`: continuous. Exit code `0` means no errors |
| `LOG_LEVEL` | `info` | `error`, `warn`, `info` or `debug` |
| `TZ` | `UTC` | Time zone of the log timestamps |
| `DATA_DIR` | `/data` | Writable absolute state and staging directory inside the container, other than `/`. If changed, update the Compose volume mount |

Reserved settings for features that are **not implemented yet**:

| Variable | Default | Accepted values and behavior |
| --- | --- | --- |
| `SYNC_MODE` | `archive` | `archive` works; `mirror` is rejected |
| `MIRROR_MODE` | `managed` | `managed` or `exact`; no effect in archive mode |
| `EXTRACT_METADATA` | `false` | `false` works; `true` is rejected |
| `MAX_DELETE_COUNT` | `10` | Integer `0`–`999999999`; no effect in archive mode |
| `MAX_DELETE_PERCENT` | `20` | Integer `0`–`100`; no effect in archive mode |
| `ALLOW_EMPTY_SOURCE_MIRROR` | `false` | `true` or `false`; no effect in archive mode |

Check a configuration without connecting anywhere:

```sh
docker compose run --rm bambu-nextcloud-sync --check-config
```

### Optional: sync after a print finishes

For example, set these values in `.env`:

```dotenv
SYNC_TRIGGER=mqtt
SYNC_INTERVAL=21600
SYNC_DELAY_AFTER_PRINT=60
STABILITY_CHECK_INTERVAL=30
```

The service subscribes directly to the printer's MQTT status using TLS 1.2 and the LAN access code. No separate MQTT broker or serial number is required, and no printer commands are sent. A transition from an active print state to `FINISH` or `FAILED` starts a normal sync after `SYNC_DELAY_AFTER_PRINT`. The first status after startup or reconnection does not itself trigger a sync.

The interval remains a fallback. Scheduled runs are skipped while a known print is active or paused; a sync already in progress is not interrupted. At startup the service waits up to ten seconds for a printer state. When MQTT is unavailable or the state is unknown, it logs the fallback and continues on the interval. Reconnection attempts use increasing delays. An event received during a sync is coalesced into one subsequent run. `RUN_ONCE=true` still runs exactly one immediate cycle without MQTT.

`STABILITY_CHECK_INTERVAL` still controls the second source listing within each cycle. Stability checks cannot detect a change that keeps the same size and timestamp. Reducing FTPS requests may help limit connections, but it is not proven to fix a printer's unresponsive FTP service.

## Updating and migrating from GHCR

The provided Compose file now uses `stefanwendelmann/bambu-nextcloud-sync:latest` on Docker Hub. Existing installations with a local `compose.yaml` still pointing at GHCR must edit its `image:` line:

```yaml
image: stefanwendelmann/bambu-nextcloud-sync:latest
```

Keep your existing `.env` and `data` directory. Then pull and recreate the container:

```sh
docker compose pull
docker compose up -d
docker compose logs -f
```

Use the same commands to update later. `docker compose down` stops and removes the container without deleting the `data` directory.

### When the file already exists in Nextcloud

If the existing file has exactly the same content, nothing is uploaded in any mode. Otherwise `CONFLICT_MODE` decides:

| Mode | Behaviour |
| --- | --- |
| `version` | Updates the file under the same name, **only** if Nextcloud confirms that its Versions app is active, so the previous content stays available as a version. If the app is off or cannot be checked, the file is left untouched and the cycle reports an error. |
| `overwrite` | Updates the file under the same name without that check. |
| `skip` | Leaves the existing file as it is and logs a warning. |

How long Nextcloud keeps old versions is decided by the server's own retention rules and your storage quota, not by this service.

## How it works

1. **List.** The complete source directory is listed. If the listing fails, the cycle ends without touching anything.
2. **Wait.** Files that are new or changed are listed a second time after `STABILITY_CHECK_INTERVAL`. Only files with identical size and time in both listings continue.
3. **Stage.** The file is downloaded into `data/staging`. Its size is compared, the printer is listed once more to make sure the file did not change meanwhile, and a SHA-256 checksum is computed.
4. **Compare.** The destination is checked. Identical content is recognised by checksum; if Nextcloud has none, the destination file is hashed.
5. **Upload and verify.** The file is uploaded, then its size and checksum are read back from Nextcloud.
6. **Record.** Only now the file is written to `data/state/manifest.json`, and the staged copy is removed.

If anything fails, the staged copy is kept and the next cycle continues where it stopped. If the state file is lost or damaged, existing Nextcloud files are recognised by their content and not uploaded again.

## Printer certificate

Bambu Lab printers encrypt the connection with a self-signed certificate that does not match their address, so it cannot be verified the usual way. By default the service therefore refuses to connect and tells you so. Setting `BAMBU_TLS_INSECURE=true` accepts the printer's certificate without verification.

This applies to the printer's FTPS and MQTT connections only. The connection to Nextcloud is always verified. Use it on a network you trust, and never expose the printer's FTPS or MQTT ports to the internet. Pinning the printer certificate is not available yet.

## Known limitations

- **No mirror mode and no metadata extraction.** Nothing is ever deleted in Nextcloud.
- **Change detection uses the size and time reported by the printer.** A file that changes while keeping both is not noticed.
- **Files you delete in Nextcloud stay deleted** until the file changes on the printer. To have everything re-examined, stop the container and remove `data/state/manifest.json`.
- **A file that cannot be uploaded is retried every cycle**, for example a name Nextcloud does not allow. There is no growing delay.
- **Run one container per data directory.** A second one refuses to start.
- **No container health check yet.** Use the logs, or `RUN_ONCE=true` with its exit code.
- `http://` WebDAV URLs are accepted with a warning; the app password then travels unencrypted.

## Troubleshooting

| Log event | What to do |
| --- | --- |
| `config_invalid` | The message names the variable and the problem. Fix `.env`, then `docker compose up -d`. |
| `printer_certificate_untrusted` | Set `BAMBU_TLS_INSECURE=true`, see [Printer certificate](#printer-certificate). |
| `source_listing_failed` | Printer off or unreachable, wrong address, or wrong access code. The details follow in the same line. Nothing was changed; the next cycle retries. |
| `mqtt_error`, `mqtt_disconnected`, `mqtt_state_unavailable`, `mqtt_state_unknown` | Check port `8883`, the access code and printer TLS setting. The interval fallback remains active. A missed state transition is not replayed. |
| `destination_check_failed`, `upload_failed` | Nextcloud unreachable, wrong URL, user or app password, or no write permission for the folder. |
| `version_guard_blocked` | Enable the **Versions** app in Nextcloud, or choose `CONFLICT_MODE=overwrite` or `skip`. |
| `source_file_not_stable` | Normal while a file is being written. It is picked up once it stops changing. |
| `already_running` | Another container uses the same `data` directory. |

`LOG_LEVEL=debug` adds the rclone error output for failed steps. Credentials are removed from log lines.

## Validation status

Run on every change, on amd64 (unit tests also on arm64):

- Unit tests of configuration validation, logging, state handling and file selection.
- End-to-end tests against **vsftpd** configured like the printer (implicit FTPS on port 990, self-signed certificate, mandatory TLS session reuse, read-only), a TLS-enabled Mosquitto MQTT broker and a **real Nextcloud 35** server: first sync, unchanged repeat, lost and damaged state, a file that is still growing, all three conflict modes including Nextcloud versions for small and chunked uploads, recursive scan, printer or Nextcloud unavailable, MQTT print-finished trigger, stop signal, and a check that no modifying FTP command is ever sent.

Not covered by automated tests: MQTT-triggered sync with a physical printer, `NEXTCLOUD_CA_CERT_FILE`, and Nextcloud versions other than the one in `tests/integration/compose.yaml`.

Before you rely on it, do one dry run and one real run against a test folder.

## Development

```sh
docker build --target test .                       # unit tests
docker build -t bambu-nextcloud-sync:test .
bash tests/integration/run.sh                      # end-to-end tests, needs Docker Compose
```

Images are published by GitHub Actions only after all tests pass, to [Docker Hub](https://hub.docker.com/r/stefanwendelmann/bambu-nextcloud-sync): `latest` follows the `main` branch, version tags such as `1.2.3` mark releases. Publishing requires the `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` GitHub Actions secrets. See the [changelog](https://github.com/stefanwendelmann/bambu-nextcloud-sync/blob/main/CHANGELOG.md) and [security policy](https://github.com/stefanwendelmann/bambu-nextcloud-sync/blob/main/SECURITY.md).

## License

[MIT](https://github.com/stefanwendelmann/bambu-nextcloud-sync/blob/main/LICENSE)
