# AWS Media Streaming & CDN Troubleshooting Lab

A local HLS lab that encodes an original test pattern with FFmpeg, serves it through an NGINX origin and caching edge, and checks playback dependencies with Python and FFprobe. The AWS design is an undeployed reference. The project uses no AWS resources or paid services.

![Report captured from the six local NGINX and FFmpeg scenarios](screenshot.png)

```mermaid
flowchart LR
  FF[FFmpeg synthetic source] --> Media[HLS playlists and segments]
  Media --> Origin[NGINX origin]
  Origin --> Edge[NGINX edge]
  Probe[Python HTTP and FFprobe] --> Edge
  Edge --> Logs[Structured access and cache logs]
  Probe --> Result[Diagnosis and runbook action]
```

## Run locally

Requires Python 3.12, FFmpeg with libx264 and AAC, FFprobe, and Docker Compose. Run these commands from this directory.

```sh
python fixtures.py media
docker compose up -d
python probe.py > results.json
python dashboard.py results.json media/report.html
STREAMING_LAB_BASE=http://127.0.0.1:8170 python -m unittest discover -s tests -v
docker compose logs edge
docker compose down
```

For a direct FFmpeg playback check, run `ffmpeg -v error -i http://127.0.0.1:8170/healthy/index.m3u8 -f null -`. Use only the loopback listener. The Python probe disables redirects and external proxies, accepts fixed scenarios and local segment paths, and caps response size and time spent decoding.

## Failure drills

| Scenario | Evidence | What to investigate |
| --- | --- | --- |
| Missing segment | Manifest returns 200 but a listed segment returns 404 | Publish segments before referencing them and check the storage key and CDN error cache |
| Wrong MIME type | Manifest returns 200 with `text/plain` | Fix the MIME map and verify origin and edge headers |
| Corrupt segment | Segment returns 200 but FFprobe cannot find valid audio and video tracks | Inspect the encoder/packager output and replace the bad asset |
| Frozen live manifest | Program timestamp exceeds the local threshold | Compare media sequence and timestamps at the edge and origin, then inspect encoder and packager health |
| Origin unavailable | Upstream intentionally returns HTTP 503 | Inspect structured access logs and origin health before clearing cache |

Use two healthy probes to observe a segment cache hit. The edge bypasses manifest caching and caches successful segments for five minutes. The frozen-live fixture intentionally carries a historic timestamp. The single-rendition H.264/AAC fixture omits DRM, subtitles, alternate audio, adaptive bitrate selection, and measured player QoE.

[Undeployed AWS Elemental and CloudFront reference](reference/aws.md)
