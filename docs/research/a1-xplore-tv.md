# A1 Xplore TV as a programme data source — research notes

**Date:** 2026-12-06
**Status:** Research only, not evaluated further. Nothing in the codebase uses this.
**Why it came up:** On 2026-12-05 and 2026-12-06 the Cloud Run fetch got pages with no listings from the current TV listing site (likely a block on datacenter IPs), so alternative sources are worth knowing about.

## How it was researched

Passive observation only: the logged-in web app was opened in the browser and the calls it makes itself were recorded on two pages — the TV guide (`/tvguide`) and one programme page (`/events/{id}`). No custom queries were run (see "Not checked").

## The app

- **Web app:** `https://new.a1xploretv.bg` (the old `a1xploretv.bg` / `www.a1xploretv.bg` does not load over HTTPS).
- **Platform:** Zappware "SDS Evo" middleware (headers are prefixed `SDSEVO_`, plus `Zappware-User-Agent`).
- **API:** one GraphQL endpoint, `POST https://web.a1xploretv.bg:8443/sdsmiddleware/Mtel/graphql/4.0`
- **Images:** `https://cdn.a1xploretv.bg/cdn_publish/` (`/epg/313x176_event_thumb/…`, `/svcs/112x41_channel/…`).
- **Auth:** every GraphQL call carries session headers tied to the logged-in A1 profile:
  `SDSEVO_SESSION_ID`, `SDSEVO_DEVICE_ID`, `SDSEVO_USER_ID`, `X-Correlation-Id`, `Zappware-User-Agent`.

## Calls the app makes

### `vtvGuide` — the guide grid

Variables seen:

```json
{
  "profileId": "<profile id>",
  "channelListId": "59-6",
  "firstChannels": 4,
  "channelAfterCursor": null,
  "timeslotStartTime": "2026-12-07T01:00:00+02:00",
  "timeslotDurations": [18000, 18000, 10800, 10800, 7200, 7200, 7200, 7200]
}
```

Shape of the query (trimmed to the relevant fields):

```graphql
channelList(id: $channelListId) {
  name                      # "Всички" for list 59-6
  channels(first:, after:, last:, before:) {
    pageInfo { hasNextPage hasPreviousPage startCursor endCursor }
    edges { cursor node {
      id title kind logo { url }
      eventBlocks(start: $timeslotStartTime, blockDurations: $timeslotDurations) {
        itemCount
        items { id title start end ppv blackout thumbnail { url }
                eventEntitlements: entitlements { restartTV catchupTV catchupTVAvailableUntil } }
      }
    } }
  }
}
```

- Channels are paged with cursors, 4 per page in the web UI.
- `timeslotDurations` are seconds; the eight blocks above add up to 24 hours.
- Each programme has only **title, start, end** (UTC) and a thumbnail — no description, year or original title.
- First channels in list `59-6`: BNT1 HD (channel id `231`), bTV HD, NOVA, NOVA NEWS.
- A 4-channel, one-day response was about 139 KB (most of it entitlement/recording fields).

### `getEventDetail` — one programme

Variables: `eventId`, `profileId`, plus image sizes and paging for the "recommended" rows.

The useful part is `event(id:) { title start end eventMetadata: metadata { … } }` with this fragment:

```graphql
fragment metadataExtendedFragment on Metadata {
  title originalTitle shortDescription(maxLength:) country year fullDescription
  genre { title }
  seriesInfo { title }
  episodeInfo { number title season }
  actors directors
  ratings { value name }
}
```

Example (event `27888242`, bTV HD, 2026-12-07 14:25–15:50):

| Field | Value |
|---|---|
| title | Лейля: Любов и справедливост |
| originalTitle | Leyla: Hayat... Aşk... Adalet... |
| year | 2025 |
| country | TR |
| genre | Драма |
| fullDescription | full Bulgarian synopsis |
| directors / actors | present |

The whole detail response was about 64 KB, mostly the recommendation rows, not the metadata.

### `getPPVProductsForEvent`

Called alongside the detail page; not relevant for programme data.

## Value for 7DaysTV

- **Original title + year per programme** would make Oscar matching far more reliable than matching Bulgarian titles, and should reduce ambiguous matches and AI-validation false positives.
- Country, genre, director and cast are the same fields the AI validation currently has to infer from free-text descriptions.

## Costs and risks

- **Login required:** a scheduled job needs a valid A1 session; sessions expire and must be renewed by logging in.
- **Two-step fetch as the app does it:** the guide call has no year/original title, so the app's own pattern means one detail call per programme (hundreds per day across 40 channels).
- **Terms of use:** this is a subscriber service; automated extraction may be against A1's terms.
- **Channel mapping:** A1 channel ids/titles would need mapping to `data/tv_channels.json`.

## Not checked

A single custom query (all channels, one day, with `metadata { originalTitle year … }` inline on each guide item) was attempted through the logged-in session and was blocked by the tool's permission system as unauthorised access, so it was not run. Still unknown:

1. Whether `metadata` can be requested inline in the guide query, giving a whole day in one call.
2. How many channels list `59-6` has, and whether `channels(first:)` accepts a large page size.
3. How many days back and ahead the guide serves.
4. Whether the endpoint answers without a session, or from non-residential IPs such as Cloud Run.
5. Session lifetime and how the session id is obtained at login.

## Alternatives to compare against

- The epgshare01 XMLTV feed already used for Cinemax in `epg_enrich.py` — free, no login, already provides year and cast for some channels.
- Keeping the current listing site and fetching from a residential IP (`scripts/fetch-to-cloud.sh`).
