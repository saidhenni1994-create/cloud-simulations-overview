# AWS Elemental and CloudFront reference

This design is undeployed. The local lab models HTTP origin, edge cache, manifests and segments with two NGINX containers. It exercises HLS VOD plus a frozen live manifest fixture. It does not emulate AWS service behavior.

## Live and VOD paths

```mermaid
flowchart LR
  Source[Contribution encoder] --> Live[Elemental MediaLive standard channel]
  Live --> Pack[Elemental MediaPackage v2 channel and HLS endpoint]
  Pack --> Edge[CloudFront live distribution]
  Assets[Source media in S3] --> Convert[Elemental MediaConvert VOD job]
  Convert --> Output[Private S3 HLS output]
  Output --> VOD[CloudFront VOD distribution]
  Edge --> Player
  VOD --> Player
  Edge --> Logs[CloudFront metrics and delivery logs]
  Live --> CW[CloudWatch encoder and origin telemetry]
  Pack --> CW
```

- **Live contribution and packaging.** Use dual MediaLive input and pipeline destinations with MediaPackage v2 ingest authorization. Align rendition keyframes, segment durations, audio and captions. Treat redundant feeds and end-to-end failover as integration work.
- **Live origin protection.** Use CloudFront Origin Access Control for the supported MediaPackage v2 endpoint and an endpoint policy scoped to the distribution ARN. Require HTTPS. Scope the manifest cache key to the query parameters that actually change the response. Use an origin-driven short manifest TTL and avoid stale playback beyond the live-window budget.
- **VOD origin protection.** MediaConvert reads and writes scoped prefixes through its service role. CloudFront accesses the private output bucket with S3 Origin Access Control and a distribution-scoped bucket policy. Use versioned output paths so old segments can remain immutable during a release.
- **Cache design.** Keep playlists and segments in separate behaviors. Use short or zero TTL for rapidly changing live playlists, longer immutable-segment TTL, and a low TTL for errors. Verify redirects, content types, byte-range and origin response behavior before rollout.
- **Observability.** Correlate player startup and buffering measurements with CDN error rate, origin latency and cache hit ratio. Check MediaLive input/encoder alarms and MediaPackage endpoint telemetry before attributing a symptom to the edge. Production SLAs, cross-region failover, access logs and end-to-end latency require separately verified AWS testing.
