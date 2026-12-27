# Setup - Last.fm

Scrobbling adds what you play to your Last.fm profile. It needs
[Track Identification](SETUP-TRACK-ID.md) to be on, because that is what names the tracks.
Until then its row in Setup is greyed out.

## Connecting

Open **Setup**, then **Last.fm**, and press **Connect**. If the card asks for an API key instead, see
[The API key](#the-api-key). Last.fm asks whether to allow access. Say
yes, and it returns you to the card.

The card shows your picture and number of scrobbles, and opens your Last.fm profile. The toggle stops
scrobbling and keeps the account. **Disconnect** forgets the account. To withdraw
access on Last.fm's side as well, remove the application in your Last.fm settings.

## What counts as a play

A track is scrobbled once it has been heard for half its length or for four minutes, whichever
comes first. Tracks of 30 seconds or less never count. These are Last.fm's own rules.

A track is only scrobbled after a second identification names it again at the position it should
have reached, so a single wrong match is not recorded. autostream checks again when a play is due,
which can mean more checks than the **Re-identify period** alone.

The track length comes from Apple's public catalogue. When it is unknown, four minutes are needed.

The Home page says **Scrobbling** while a track is on its way to counting and **Scrobbled** once Last.fm
has taken it. **Not scrobbled** means Last.fm refused it or could not be reached; it is not sent again.

The heart beside the track loves it on Last.fm, or takes that back.

## What leaves the device

The artist, title, album, length and start time of each play are sent to Last.fm. The Apple Music
number of an identified track is sent to Apple to look up its length, whether or not Last.fm is
connected.

## The API key

Last.fm knows autostream by the API key and shared secret of a Last.fm application. They can come
from either of two places:

- *Supplied with autostream*, for an appliance that is ready to use. Put them in
  `/etc/autostream/lastfm.env`, readable by root only, and restart autostream. The card then goes
  straight to **Connect**.

  ```
  AUTOSTREAM_LASTFM_API_KEY=...
  AUTOSTREAM_LASTFM_SHARED_SECRET=...
  ```
- *Entered by the user*, when none was supplied. The card asks for them first. Create the
  application at <https://www.last.fm/api/account/create>; the callback URL can stay empty. They are
  checked with Last.fm and kept in `/var/lib/autostream/lastfm.json`, readable by the autostream
  service only. **Remove API key** forgets them.
