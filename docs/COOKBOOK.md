# OPAL Look Cookbook

Practical workflows for OPAL Look's
[v0.7.0 REST contract](../openapi/opal_look_v0.7.0.yaml).

Install Look as described in the [README quickstart](../README.md#quickstart).
The shell examples use Bash. `opal look` and `opal-look` are the same
REST client; the recipes use `look` as a shortcut.

## Before You Start

Start the service in one terminal:

```bash
opal serve            # or: python -m opal_look
```

In another terminal with the same environment activated, set the service URL
and define these helpers:

```bash
export LOOK=http://127.0.0.1:8002
look() { opal-look --url "$LOOK" "$@"; }
look_curl() {
  if [ -n "${OPAL_LOOK_TOKEN:-}" ]; then
    curl -H "Authorization: Bearer $OPAL_LOOK_TOKEN" "$@"
  else
    curl "$@"
  fi
}
```

The bundled `synthetic` engine produces deterministic, detection-shaped test
output — useful for exercising workflows, **not** for real-world decisions.
RTSP decoding uses PyAV, which is installed with Look by default. Without a
capture backend, stream admission returns `503`.

If the server requires `OPAL_LOOK_TOKEN`, set it in the client shell or the
CLI's `.env`. The `look_curl` helper reads only an exported token. In the
browser console at `$LOOK/app/`, use the **bearer token** field. Non-loopback
binds require authentication.

## Things OPAL Look Can Do On Its Own

### 1. Check the service end to end

```bash
curl -fsS "$LOOK/health"      # public liveness; returns {"status":"ok"}
look config setting list    # effective settings prove REST + storage
```

For service identity, use `curl -fsS "$LOOK/"`. Both endpoints are outside
`/api/v1`; the browser console is at `$LOOK/app/`.

### 2. Inventory the inference engine catalog

Engines are adapters: `synthetic` is built in, remote adapters register
from env (`OPAL_LOOK_ENGINE_YOLO_BASE_URL` → `yolo`; see recipe 11), and
third-party plugins register via the `opal_look.engines` entry-point
group.

```bash
look engine list
look engine show synthetic
look engine capabilities synthetic
look engine discover   # re-scan entry points -> {engines, errors}
```

Each row shows `enabled` (your flag) and `state` (live probe) — an
enabled-but-`unavailable` engine fails inference calls with `503`; the
`engine show` `message` says why.

### 3. Load a model and run detection on a photo

Models belong to their engines. Load the model before predicting. Local
image paths are resolved by the **server**, not the CLI, and are denied by
default. Copy `sample.jpg` into a dedicated image directory on the server
and replace `/srv/look-images` below with its absolute path (for example
`D:/look-images` on Windows). The setting replaces the existing list, so
keep any other roots you still need.

```bash
look config setting set source_local_roots '["/srv/look-images"]'
look model list
look model load synthetic-det --engine synthetic
look predict image --engine synthetic --model synthetic-det \
  --source /srv/look-images/sample.jpg --confidence 0.5
```

An HTTP(S) image URL is also accepted if the destination and its redirects
pass the service's source policy.

### 4. Select a device for inference

Model loading uses the engine's default placement. Select a device
advertised by the engine on `predict image` or an inference `stream start`.

```bash
look hardware list --engine synthetic
look hardware show cpu --engine synthetic
look predict image --engine synthetic --model synthetic-det \
  --device cpu --source /srv/look-images/sample.jpg
```

### 5. Start a plain video stream

No `--engine` means video-only mode. Admission returns `202` with a
`Location` header before the camera connection is ready. Check that the
stream reaches `running` and starts receiving frames.

Replace the example address with your camera's. Resolved private
destinations are blocked by default; add the specific camera to
`source_allowed_hosts` before starting. This sets the entire list, so
include any existing entries you want to keep. For an authenticated camera,
add `--credential REF` as shown in recipe 20.

```bash
RTSP_URL=rtsp://192.168.1.220:554/stream1
look config setting set source_allowed_hosts '["192.168.1.220:554"]'
look stream start "$RTSP_URL"
look stream list       # copy the generated stream_id
look stream show STREAM_ID
look stream stop STREAM_ID
```

### 6. Name the stream so the URLs are yours

`--name` pins the stream ID used in paths and status records. A live name
conflict returns `409`; a stopped or failed name is free to reuse. The
recipes below use `front` for snapshots, events, and metrics.

```bash
look stream start "$RTSP_URL" --name front
look stream show front
look_curl -fsS "$LOOK/api/v1/stream/front"
```

### 7. Watch and record the live feed end to end

Use the running `front` stream from recipe 6. Look shares one camera
connection across viewers. Run the live player and recorder in separate
terminals if you want to use both at once.

```bash
# Live playback without bearer authentication:
ffplay -fflags nobuffer -f mpjpeg "$LOOK/api/v1/stream/front/video"

# Save the multipart response (use --max-bytes 0 to record until stopped):
look stream watch-video front --out front.mjpeg --max-bytes 50000000

# Play the recording or convert it to MP4:
ffplay -f mpjpeg front.mjpeg
ffmpeg -f mpjpeg -i front.mjpeg -c:v libx264 front.mp4
```

For bearer-protected playback, use **streams → video** in the browser
console, or pass an HTTP header to ffplay:

```bash
ffplay -headers "Authorization: Bearer $OPAL_LOOK_TOKEN"$'\r\n' \
  -fflags nobuffer -f mpjpeg "$LOOK/api/v1/stream/front/video"
```

Closing the player or recorder does not stop capture. Run
`look stream stop front` when no longer needed.

### 8. Grab a single frame

```bash
look stream snapshot front --out front-snap.jpg
look_curl -fsS -o snap.jpg "$LOOK/api/v1/stream/front/snapshot"
```

Snapshots return the latest JPEG. If the stream is still waiting for its
first frame, the endpoint returns `404`. The browser console's
**streams → snapshot** opens the JPEG in a separate tab.

### 9. Follow stream events over SSE

Look sends `frame`, `detection` (inference streams), `status`, and
`terminal` events. Heartbeats arrive as SSE comments. To resume, send the
last `id:` you received from the same run in `Last-Event-ID`; if it falls
outside the retained buffer, the endpoint returns `409`.

```bash
look stream watch front                       # Ctrl-C to detach
look_curl -NsS "$LOOK/api/v1/stream/front/events"
# Replace 42 with the actual last event ID:
look_curl -NsS -H 'Last-Event-ID: 42' "$LOOK/api/v1/stream/front/events"
```

### 10. Read live performance metrics

```bash
look stream metrics front
# uptime, input/output fps, queue depth, dropped frames, inference latency
```

### 11. Wire a real detector — the remote YOLO engine

`synthetic` proves the workflow; `yolo` gives real detections. It runs as
a separate service ([opal-look-yolo](https://github.com/PatMartin/opal-look-yolo),
typically on `:8086` — see that repo for setup); look
proxies to it over HTTP. Add the adapter URL to the server's `.env`:

```dotenv
OPAL_LOOK_ENGINE_YOLO_BASE_URL=http://127.0.0.1:8086
```

For a protected engine, also provision `OPAL_LOOK_ENGINE_YOLO_TOKEN` on
the Look server. Restart Look to register the adapter (`look service start`
restarts a reachable managed service; for a foreground service, stop and
rerun `opal serve`), then check the catalog:

```bash
look engine show yolo
look model list --engine yolo          # real models from the service
look model load yolo26n --engine yolo  # or another ID from the catalog
```

Each inference call makes an HTTP round trip. Actual throughput depends
on the model, compute device, and network; use `look stream metrics` to
inspect `inference_latency_ms` and output FPS. See the YOLO service's class
list for what its model can identify.

### 12. Run an inference stream with annotated overlays

Requires an enabled, available engine and a loaded model. `--annotate`
enables annotated output alongside the original frames. Use one of these
paths with the allowlisted `RTSP_URL` from recipe 5:

```bash
# Bundled test engine (synthetic detections):
look model load synthetic-det --engine synthetic
look stream start "$RTSP_URL" \
  --name front-test --engine synthetic --model synthetic-det --annotate
```

```bash
# Real detections: remote YOLO (recipe 11).
# Omit --credential front if the camera does not require credentials.
look model load yolo26n --engine yolo
look stream start "$RTSP_URL" \
  --name front-ai --credential front \
  --engine yolo --model yolo26n --annotate \
  --options '{"classes": [0]}'     # only if class 0 is the desired class
```

Use `front-test` instead of `front-ai` below if following the synthetic path.
`stream watch` stays attached until you interrupt it or the stream ends.

```bash
look stream watch front-ai
look stream snapshot front-ai --annotated --out front-boxes.jpg
look stream watch-video front-ai --annotated --out front-boxes.mjpeg
```

For live annotated MJPEG, use
`$LOOK/api/v1/stream/front-ai/video?annotated=true` with the player in recipe 7.
Omit `annotated=true` for the original feed.

### 13. Retry-safe admission with Idempotency-Key

Retry with the same key and body to get the original run's `202` response
while that run is still known to the service. A different body under the
same unexpired key returns `409`. Keys expire after 24 hours; a restart can
lose the associated stream, so a matching retry can then start a new run.
Use a new key for a new intentional admission.

```bash
look_curl -sSi -X POST "$LOOK/api/v1/stream/" \
  -H 'Idempotency-Key: admit-front-retry-001' \
  -H 'Content-Type: application/json' \
  -d '{"source":"rtsp://192.168.1.220:554/stream1","name":"front-retry"}'
```

Use your allowlisted camera URI. Add `"credential_ref":"front"` to the
body if the camera requires it.

### 14. Stop a stream and free its name

```bash
look stream stop front
look stream stop front      # -> 409, already stopped
look stream start "$RTSP_URL" --name front
```

### 15. Tune global settings

Mutations send `If-Match` automatically; a stale revision → `412`.

```bash
look config setting list
look config setting show max_concurrent_streams
look config setting set max_concurrent_streams 8
look config setting set sse_buffer_events 512
look config setting remove sse_buffer_events    # clear the persisted override
```

Set one key at a time; values are JSON. For REST mutations, read the current
`ETag` from `GET /api/v1/config/setting/` and send it as `If-Match`. On
`412`, re-read the configuration before retrying.

`OPAL_LOOK_<SETTING_KEY>` values, such as
`OPAL_LOOK_MAX_CONCURRENT_STREAMS=8`, override stored values without
changing them. Exported server variables take precedence over `.env`, then
persisted overrides, then defaults. `config setting show` reports `source`,
`value`, and `configured_value` to help diagnose precedence.

A REST-driven restart inherits the running server's environment, not the
CLI's. If changing a value already loaded by the current process, stop
Look and launch it again from a fresh shell with the desired configuration.

### 16. Record deployment posture with profiles

Profiles are portable namespaced documents (kernel `OpalProfile`): a
`shared` compartment plus per-module `modules` compartments. Look allows
at most one locally active profile. Activation changes `is_active`; it
does not apply settings or start streams. `shared` and `modules.opal-look`
accept only empty objects today. Foreign compartments can be included on
create or snapshot import and are preserved, but cannot be patched through
Look.

```bash
look profile add --body '{"id":"night-watch","name":"Night watch"}'
look profile list
look profile activate night-watch
look profile show night-watch
```

### 17. Save, validate, and restore configuration

`config save --out` writes a portable `OpalConfigSnapshot` as YAML to a
local file (atomically) without modifying the server's managed snapshot.
It captures persistent configuration, not live streams, environment-only
credentials, or loaded model state. Validate before importing; inspect
`valid`, `errors`, and `warnings`.

```bash
look config save --out look-config.yaml
# If moving between services, change LOOK and use the destination's token.
look config validate --in look-config.yaml   # legacy .json also accepted
# Apply only after reviewing the validation result:
look config load --in look-config.yaml
```

A deployment can also hand the service a snapshot file at boot:
`OPAL_LOOK_CONFIG=/etc/opal/look.yaml` applies the file to stored
configuration at startup whenever its contents change.

A load replaces persistent configuration atomically; it is not a merge and does not
perform runtime actions such as starting streams or loading models.
Provision credentials and environment overrides separately on the target.

### 18. Managed snapshot

The single managed snapshot lives in the service store.

```bash
look config save        # write/replace the managed snapshot
look config load        # atomically restore it (If-Match required)
```

In the browser console, **config → load managed** restores the managed
snapshot; **config → load** prompts for the contents of an exported file.

### 19. Operate the service lifecycle

Service commands try REST first. If Look cannot be reached, they fall back
to the **local** pidfile and log. Run lifecycle commands on the service
host when relying on that fallback.

```bash
look service log --lines 20
look service stop            # service schedules shutdown
# After the old process has stopped:
look service start           # starts locally; restarts if still reachable
```

For an interactive foreground service, use `opal serve` and Ctrl-C instead.

### 20. Provision RTSP credentials without leaking them

Put the `user:pass` pair in the **server's environment** or private `.env`
and restart Look. The service injects the pair when it connects to the
camera and strips userinfo from `source_redacted`. Use the reference so
secrets don't end up in command history or copied URLs.

```dotenv
OPAL_LOOK_CRED_DRIVEWAY=<user>:<password>
```

```bash
look stream start "$RTSP_URL" --name driveway --credential driveway
```

An unprovisioned or malformed (`user:pass` required) ref is rejected at
admission with `422`. The error names the expected environment variable.
For the `--credential front` example in recipe 12, use `OPAL_LOOK_CRED_FRONT`.

### 21. Gate conformance before shipping

```bash
opal-look-audit --strict     # or: python -m opal_look.contract_audit --strict
# Expect: 36/36 contract operations implemented; RESULT: CONFORMANT
```

## Cross-Module OPAL Workflows

**opal-look-yolo** supplies real detections through the remote engine
configured in recipe 11.

**OPAL Bus (formerly OPAL Event)** can receive detections through the
opt-in `stream bridge` command. The target must support the EventInput
endpoint `POST /api/v1/events/`. Start a real inference stream first,
then point the CLI at a compatible event service:

```bash
look stream bridge front-ai --event-url http://127.0.0.1:9000 \
  --min-confidence 0.6 --classes person --cooldown 10
```

Replace the example URL and class name for your deployment. The CLI
retains the `OPAL_EVENT_URL` and `OPAL_EVENT_TOKEN` environment variable
names. By default, the bridge publishes to `look.detection.front-ai` for
this stream. It reconnects using bounded SSE replay; do not assume
exactly-once delivery. Ctrl-C stops the bridge, not the camera stream.
Do not wire synthetic detections to real-world actions.

## Operational Notes

- Put global `--url` and `--json` flags before the command group, e.g.
  `look --json stream list`.
- `stream watch`/SSE runs until `Ctrl-C`; viewers never stop the stream.
- Streams are ephemeral: a service restart clears them. `stream start`
  again under the same `--name`.
- Secure every OPAL service independently in production, and require human
  authorization for actions with safety, privacy, or access-control impact.
