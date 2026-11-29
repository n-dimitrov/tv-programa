# Component Registry

| Component | Description | Doc |
|---|---|---|
| FastAPI Server | Central API server — all endpoints, caching, SPA serving | [fastapi-server.md](./fastapi-server.md) |
| Storage Layer | File I/O abstraction — local filesystem and GCS | [storage-layer.md](./storage-layer.md) |
| Oscar Lookup | Title matching, blacklist, TMDB watch providers | [oscar-lookup.md](./oscar-lookup.md) |
| TV Scraper | HTML scraper for Bulgarian TV schedule site | [tv-scraper.md](./tv-scraper.md) |
| EPG Enricher | Best-effort description enrichment from the epgshare01 XMLTV feed (Cinemax channels) | [epg-enricher.md](./epg-enricher.md) |
| Active Channel Fetcher | Orchestrator: fetch all channels + AI validation | [active-channel-fetcher.md](./active-channel-fetcher.md) |
| React Frontend | SPA — program grid, Oscar page, channel manager | [react-frontend.md](./react-frontend.md) |
