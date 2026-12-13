> Ported from [SteveGilvarry/zm-homeassistant](https://github.com/SteveGilvarry/zm-homeassistant) `card/` at `69e6320` (Apache-2.0, author Steve Gilvarry).

# ZoneMinder card

Source for the dashboard card the integration ships. How to use it is in the
[Usage Guide](../docs/USAGE.md#card).

The card is Lit and TypeScript, bundled by rollup into one file. The integration serves
that file from `custom_components/zoneminder/www/` and loads it on every dashboard, so
users never build anything. The built file is committed for that reason.

## Building

```bash
cd card
npm install
npm run ship   # builds, then copies into ../custom_components/zoneminder/www/
```

Commit the copied `zoneminder-card.js` along with the source change.

The integration adds the URL to dashboards when it is set up, with a hash of the file
in it: after a new build, reload the integration (or restart Home Assistant), then
hard-refresh the browser.

## How it works

The card talks only to Home Assistant. It never connects to ZoneMinder or sees a
ZoneMinder login, so it works away from home too.

- Live video is Home Assistant's own stream for the camera entity: MJPEG on API v2;
  on API v3 zm-api's RTSP (which Home Assistant may play as WebRTC through go2rtc) or
  its HLS.
- The strip comes from the integration's `zoneminder/events` websocket command.
  On API v3, thumbnails and clips go through the integration's media proxy; API v2
  has none.
