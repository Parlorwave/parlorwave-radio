# ParlorWave Radio

**A radio station built on the music you already play.**

ParlorWave Radio turns a Music Assistant installation into a station: your
albums, your playlists, your queue — with a DJ talking between the tracks.
It tells you the time, mentions the weather, says what is coming next, and
plays a news bulletin once an hour, at the minute you choose, if you give it
a feed. There is a broadcast screen in your Home Assistant sidebar to watch
it on.

ParlorWave Radio itself runs on your own hardware: no account, no
subscription, and no usage data sent to us or to anyone else. Out of the box
it talks only to your own Home Assistant and Music Assistant. What leaves
your network depends on what you choose, and goes only to the service you
chose:

- **The station's voice.** A Home Assistant voice speaks through the
  text-to-speech service you set up in Home Assistant, and that service
  decides where the words go. A local one, such as Piper, keeps them on your
  hardware. An online one sends the words of every break to its provider to
  be spoken: Home Assistant Cloud to Nabu Casa, Google Translate
  text-to-speech to Google, and any other online voice to whoever runs it.
  New Home Assistant installations include the Google Translate voice. Until
  you choose a voice in Booth, the DJ prefers one that runs on your own
  hardware, such as Piper; if Google Translate is the only voice you have,
  that is where the words go.
- **A voice engine** you add in Settings receives the words of each break,
  and any voice recordings you make in Booth.
- **A writing model** you add in Settings receives what a break is written
  from: the song that just played and the one coming up, the time, and the
  weather and calendar details you let the station use.
- **A Newsroom feed** is fetched from the address you gave it, and its
  bulletins from wherever the feed points.

If Music Assistant, a voice engine or a writing model runs on another
machine, these requests go to that machine, and from there wherever that
service sends them.

> ### ⚠️ This is an Alpha release
>
> `0.7.0` — a Public Alpha of ParlorWave Radio.
>
> It works end to end, and the whole product is here. But it has been run on
> a small number of installations, the shape of some screens will still
> change, and an update may reset a setting. Install it on a Home Assistant
> you are willing to tinker with. Bug reports are genuinely wanted:
> [open an issue](https://github.com/parlorwave/parlorwave-radio/issues).

---

## What it needs

Four things, and nothing else:

| | |
|---|---|
| **Home Assistant OS**, Home Assistant 2026.9 or newer | hosts the add-on and this integration |
| **[Music Assistant](https://music-assistant.io/)** | **required.** It owns the music: your library, the queue, the players |
| **A Home Assistant text-to-speech voice** | speaks the breaks — [Piper](https://www.home-assistant.io/integrations/piper/) keeps the words local; an online voice (Home Assistant Cloud, Google Translate and others) sends each break's words to its provider |
| **The built-in writer** | writes every break, on this machine, with no model to install |

**Music Assistant is required.** ParlorWave Radio does not play music itself;
it puts a station around the music Music Assistant is already playing.

It does **not** require any of these:

- a local music catalogue
- an external or local language model
- a custom or local voice engine
- a GPU
- a news feed
- an account, a subscription or an internet service

An installation with none of those is a *complete* installation. Each is an
optional capability that adds something, and the product says so plainly
rather than treating its absence as a fault.

---

## The five screens

ParlorWave Radio adds one panel to your Home Assistant sidebar, with five
screens. Every setting belongs to exactly one of them.

| Screen | Answers |
|---|---|
| **On Air** | *What is playing, and what is my station doing?* Live playback and broadcast state, the DJ switch, the current output, lyrics, the queue, break history. |
| **Booth** | *What should my station sound like?* Personality, voice, break length and cadence, and what the DJ is allowed to talk about. With your own voice engine, custom voices recorded in the browser and the saved recordings they were made from. |
| **Newsroom** | *What does it say about the world?* Scheduled bulletins: a news podcast you supply, or a short briefing the DJ reads from written news feeds you choose. |
| **Station** | *Where does my music come from?* Music programming: Dial Stations, the Request Line and a single song played next, all from your Music Assistant library. |
| **Settings** | *Is it ready, and what is connected?* Setup and readiness in one line, and a route to wherever each thing is fixed. |

---

## Install

ParlorWave Radio is two pieces, and they install in this order:

1. the **add-on** — the backend service, from its own add-on repository;
2. the **integration** — this repository, the entities and the sidebar panel.

### 1. Add the add-on repository

Home Assistant → **Settings → Apps → App store → ⋮ → Repositories**,
and add:

```
https://github.com/parlorwave/parlorwave-radio-addon
```

Home Assistant 2026.10 renamed add-ons to *apps* and the Add-on Store to the
*App store*. On an older Home Assistant the same path is **Settings → Add-ons →
Add-on Store → ⋮ → Repositories**, and wherever this README says **Settings →
Apps**, read **Settings → Add-ons**.

### 2. Install and start the ParlorWave Radio add-on

It appears in the store under **ParlorWave Radio**. Install it — a prebuilt
image is downloaded, so nothing is compiled on your machine — then
**Start** it.

### 3. Give it a Music Assistant token

In Music Assistant, open **Settings → Profile** and, under **Long-lived
access tokens**, create a new token. It is a Music Assistant token, not a
Home Assistant one. Paste it into the add-on's **Configuration** tab and
restart the add-on.

The Music Assistant URL there already points at the Music Assistant add-on on
the same machine; change it only if yours is somewhere else.

### 4. Install this integration

**From the Marketplace** (Home Assistant 2026.11 or newer): ParlorWave Radio is
a custom repository, and adding one needs the Marketplace's GitHub connection
(it only reads public information). Connect GitHub when the Marketplace asks,
add `https://github.com/parlorwave/parlorwave-radio` as a custom repository of
type **Integration**, then open **ParlorWave Radio**, download it and restart
Home Assistant.

**With HACS** (Home Assistant 2026.9 and 2026.10):

HACS → **⋮ → Custom repositories** → add
`https://github.com/parlorwave/parlorwave-radio` with type **Integration**.
Then find **ParlorWave Radio** in HACS, download it, and restart Home
Assistant. HACS itself is a separate install that needs a GitHub account;
if you do not have it, use the route below.

**Without HACS:** download the [latest
release](https://github.com/parlorwave/parlorwave-radio/releases), copy the
`custom_components/parlorwave_radio` folder into your Home Assistant
`config/custom_components/` directory, and restart Home Assistant.

On Home Assistant OS the `config` directory is not on your computer. One way
to reach it is the **Terminal & SSH** app from the App store: open its web
terminal and run these lines, which install release `0.7.0`:

```
cd /tmp
wget https://github.com/parlorwave/parlorwave-radio/releases/download/v0.7.0/parlorwave_radio-0.7.0.zip
unzip -o parlorwave_radio-0.7.0.zip -d parlorwave_radio-release
mkdir -p /config/custom_components
rm -rf /config/custom_components/parlorwave_radio
cp -r parlorwave_radio-release/custom_components/parlorwave_radio /config/custom_components/
```

The **Samba share** or **Studio Code Server** apps reach the same directory
if you prefer to copy the folder from your computer. Then restart Home
Assistant (**Settings → System → Restart**).

### 5. Confirm the discovered integration

**Settings → Devices & services** now shows **ParlorWave Radio** as
*Discovered*. Press **Configure** and confirm.

There is no host, port or key to type: the add-on announced its address and
key through the Supervisor.

It does not matter that the add-on announced itself before this integration
existed. Home Assistant asks the Supervisor for every outstanding
announcement each time it starts, and you have just restarted it.

If you installed the integration first and the add-on afterwards, the card
appears as soon as the add-on has started — no restart needed. If pressing
**Submit** says the service could not be reached, the add-on is still
starting: wait until its log says it is answering, and press **Submit**
again. The card stays until you do.

### 6. Choose the DJ-enabled outputs

In the ParlorWave Radio panel, open **Settings → Speakers ParlorWave may DJ on**,
and check the Music Assistant speakers ParlorWave Radio is allowed to adopt
playback on and DJ over. Nothing else is ever controlled.

*(Alternatively, press **Configure** on the ParlorWave Radio card in Home
Assistant **Settings → Devices & services**).*

### 7. Make sure you have a Home Assistant voice

The DJ speaks through Home Assistant's own text-to-speech. If **Settings →
Devices & services → Entities** has no `tts.*` entity, add one — the
[Piper](https://www.home-assistant.io/integrations/piper/) add-on is the
usual local choice, and Home Assistant Cloud works too.

> If no voice integration is installed, Booth displays *No voice yet* and
> Settings flags a setup step for speech. Once a `tts.*` entity is present,
> ParlorWave discovers it automatically.

### 8. Choose a voice in Booth (optional)

The DJ already speaks with one of the voices your Home Assistant offers,
preferring a local one such as Piper over an online one. To use another,
open **ParlorWave Radio** in the sidebar → **Booth** and choose it; it
becomes the DJ once it has spoken a test phrase.

**Custom voices (optional).** With a Chatterbox-compatible voice engine that
you run yourself (none ships), add it under **Settings → Extras → Optional
services** (Extras is closed until you open it).
Booth can then make a DJ voice from a 10–30 second recording of a voice you
have permission to use: read the script on screen into your microphone, or
choose a WAV, MP3 or FLAC file. Recording in the browser needs Home Assistant
opened over https. The recordings are kept under **Saved recordings** in
Booth, in the add-on's data directory.

### 9. Switch the DJ on

**On Air** → the **DJ** switch.

### 10. Start music in Music Assistant

Play an album, a playlist or a station on the **Next station speaker** — the
speaker **On Air** and **Settings** name; with one DJ-enabled speaker, that
one. ParlorWave Radio adopts that playback and starts putting a station
around it. The DJ follows one speaker at a time: music started on another
DJ-enabled speaker is not hosted until that speaker becomes the Next station
speaker (a speaker the DJ is already following keeps it until its music
ends).

**When the first break comes.** The DJ waits for **Minimum minutes between
breaks** (in **Booth**; 12 by default) and then speaks at the next change of
song: the first break comes at the end of the song that is playing about 12
minutes after you switch the DJ on. **On Air** shows *Next break in … min*
meanwhile. To hear one sooner while you try it out, lower that number in
Booth.

**News (optional).** In **Newsroom**, add a news podcast's feed address and
choose the minute of the hour it plays, or add written news feeds (RSS) and a
briefing, which the DJ reads in its own voice, written without a model. No
feed is included. A feed must be on the public internet: an address on your
own network is refused, and **Test** says so.

### 11. Start a ParlorWave station (optional)

Step 10 is all you need: what you play in Music Assistant on that speaker,
the DJ hosts. A **ParlorWave station** is the other way round: ParlorWave
Radio picks the songs from your Music Assistant library and keeps the queue
topped up. Start one from the **Station** screen:

- **The Request Line.** Ask for an artist or a style, such as *play some 90s
  rock*. With nothing playing, the DJ offers to start that station on the
  **Next station speaker**; **Go on air** starts it.
- **A Dial Station.** Add one, test it and save it; then start it there or
  from the Dial. A new installation has no Dial Stations yet, so the Dial has
  nothing to start until you save one.

What a station needs, and what the refusal says when something is missing:

- **One individual speaker** — not a speaker group, and not a speaker grouped
  with another right now. A speaker that belongs to a speaker group (as most
  Google Cast speakers do) takes a station only as the Next station speaker,
  so in a home with speaker groups keep an individual speaker selected there.
  (A group chosen as the Next station speaker is followed when you start
  music on it in Music Assistant, as in step 10.)
- **Flow Mode on the Next station speaker.** On the speaker the DJ follows, a
  station starts only when that speaker uses Music Assistant's Flow Mode. To
  switch it on, in Music Assistant open **Settings → Players**, choose the
  speaker, turn on **Show advanced settings** and switch on **Enable queue
  flow mode**. ParlorWave Radio never changes that setting itself.
- **Enough music to run for hours** — at least 40 songs in your library that
  fit the station, by at least 3 artists.

> At any point, open **Settings** in the panel. It states in one line whether
> the installation is ready and lists exactly what is still missing, with a
> route to where each thing is done.

---

## Updating

**From the Marketplace** (Home Assistant 2026.11 or newer): a new release
appears under **Settings → Updates** and on ParlorWave Radio's page in
**Settings → Marketplace**. Install it and restart Home Assistant. A release
published as a pre-release is offered only if you turn on ParlorWave Radio's
**Pre-release** switch (**Settings → Devices & services → Marketplace →
ParlorWave Radio**; the switch is disabled until you enable it).

**With HACS** (Home Assistant 2026.9 and 2026.10): HACS tells you when a new
version is available; download it and restart Home Assistant.

**Without either:** replace `config/custom_components/parlorwave_radio/` with
the folder from the new release and restart Home Assistant.

**Update the add-on too.** Home Assistant offers the add-on update under
**Settings → Apps → ParlorWave Radio**. The two pieces do not have to be on
the same version — a maintenance release may update only one of them — but
they must be able to work together. If they cannot, **Settings → Repairs**
says which one to update. That check is made when Home Assistant starts
ParlorWave Radio — at a restart, or when you reload it under **Settings →
Devices & services → ParlorWave Radio → ⋮ → Reload**. After updating only the
add-on, the notice appears or clears at the next restart or reload, not at
once.

Updating keeps the same device, the same entities and the same settings.
Some installations may require speaker selection or Music Assistant Flow
Mode configuration.

Your settings live in the add-on's own data directory, not in the
integration, so updating the integration never loses them.

### Updating from 0.1.0-alpha.6

Releases now have plain version numbers. The release after 0.1.0-alpha.6 is
**0.7.0**, and ParlorWave Radio is still a Public Alpha.

- **The integration update may not appear under Settings → Updates.** An
  installation of 0.1.0-alpha.6 from the Marketplace is recorded under a code
  such as `6320543` or `54c2597`. Home Assistant reads that code as a version
  number and decides 0.7.0 is not newer. Open **Settings → Marketplace →
  ParlorWave Radio** instead: it shows the update. From 0.7.0 on, updates
  appear under **Settings → Updates** as usual.
- **Update both pieces**, in either order: the add-on under **Settings → Apps
  → ParlorWave Radio → Update** ("back up before update" on), and the
  integration from its Marketplace page. Then restart Home Assistant and
  reload the ParlorWave Radio page in every open browser tab.
  - Add-on first: until the integration is updated, **Settings → Repairs**
    shows "ParlorWave Radio add-on and integration versions differ". That
    notice comes from 0.1.0-alpha.6 and says to update the integration "in
    HACS"; on Home Assistant 2026.11 or newer, that is the Marketplace.
  - Integration first: **Settings → Repairs** shows "Update the ParlorWave
    Radio add-on" until the add-on is updated and Home Assistant restarted.
- Existing settings are retained. Two new features start switched off: Voice
  control through Assist, and adding artists and albums to Music Assistant.
  Both are in Settings under *Voice control and music knowledge*.
- Breaks, News and announcements now reach Music Assistant as a sound effect,
  and announcement wording is read inside DJ breaks. Both are on by default.

### Updating from 0.1.0-alpha.4

Existing settings are retained when updating. Some installations may require
speaker selection or Music Assistant Flow Mode configuration. Update both
pieces to the same version, the same way as from 0.1.0-alpha.3 below (add-on
first, then the integration and a restart of Home Assistant), then reload
the ParlorWave Radio page in every open browser tab so it runs the new
panel.

What you will notice:

- The **Music stories** switch is removed: Music stories are not offered in
  this release. Three entities are added — the **Station playing on**
  sensor, and the **Announce now** and **Music facts** switches, both off
  until you turn them on. The *Active DJ speaker* select is now called
  **Next station speaker** and keeps its entity id.
- New settings arrive at their defaults. Your voice, personality, cadence,
  speakers, weather, calendars and news sources are kept.
- **Two or more DJ speakers and none followed.** 0.1.0-alpha.4 showed the
  first of them as the active speaker while the DJ followed none. Now one is
  named the **Next station speaker** for you — the speaker a station is
  playing on, else the first of them Music Assistant reports as available —
  so the DJ follows it. A speaker group is never chosen for you: while only a
  group is awake, nobody is chosen, Settings says a speaker is still to be
  picked, and the first individual speaker is chosen once it wakes. Nothing
  is played, and you can pick another on **On Air**.
- An "OpenAI-compatible" writing model saved in 0.1.0-alpha.4 is not used in
  this release: the built-in writer writes every break, and Settings says so.
- On a Music Assistant Endless Mix, Infinite Mix or a provider's radio
  station, the DJ and News now stay off, and On Air says so.
- The Request Line keeps one conversation with the DJ, and with nothing
  playing it offers to start a station (step 11 above).

### Updating from 0.1.0-alpha.3

Existing settings are retained when updating. Some installations may
require speaker selection or Music Assistant Flow Mode configuration.
Update both pieces to the same version:

- **Add-on:** **Settings → Apps → ParlorWave Radio → Update** ("back up
  before update" on). If the store has not noticed the update yet, use
  **Check for updates** in its menu.
- **Integration:** in HACS, open **ParlorWave Radio**, download the update,
  and restart Home Assistant. Then reload the ParlorWave Radio page in your
  browser so it runs the new panel.

Until both are on the same version, **Settings → Repairs** says which one to
update. It compares them when Home Assistant starts ParlorWave Radio, so a
notice left over after you update the add-on clears at the next restart, or
at once with **Reload** under **Settings → Devices & services → ParlorWave
Radio → ⋮**.

### Updating from the 0.1.0-alpha.1 preview

0.1.0-alpha.1 was a development preview. These repositories were started
again with a fresh history at the same addresses, so an installation of the
preview updates in place:

- **Home Assistant 2026.9 or newer is required.** On an older Home
  Assistant, HACS does not offer this release; update Home Assistant first.
- **Add-on:** under **Settings → Apps → ParlorWave Radio**, update it to
  this release ("back up before update" on). It keeps its data and identity,
  so the integration keeps working.
  - If the App store has not noticed the update yet, use **Check for
    updates** in its menu.
  - If **Settings → Repairs** reports a problem with the ParlorWave Radio add-on
    repository, accept the suggested fix: it downloads the repository again.
- **Integration:** in HACS, open **ParlorWave Radio**, use **Update
  information** in its menu, download this release and restart Home
  Assistant. The device and entities stay as they are.

---

## Known limitations

The full list is at the end of this release's entry in the
[CHANGELOG](CHANGELOG.md).

**What plays where.**

| What is playing | DJ breaks and News | A ParlorWave station |
|---|---|---|
| An album, a playlist or your own queue, started in Music Assistant on the speaker the DJ follows (the Next station speaker, or the only DJ-enabled one) | Yes | — |
| The same on another DJ-enabled speaker | No: the DJ follows one speaker at a time; make that one the Next station speaker | — |
| A speaker group chosen as the Next station speaker | Yes: the group is followed | Not started on a group: a station plays on one individual speaker |
| A speaker that belongs to a speaker group | As for any speaker | Only as the Next station speaker |
| A Music Assistant Endless Mix, Infinite Mix or a provider's radio station | Yes on Music Assistant 2.11; on 2.10, off, and On Air says *DJ & News unavailable for this mix* | — |
| The Next station speaker without Music Assistant's Flow Mode | Yes | Refused, with the way to switch Flow Mode on (step 11) |

**A stopped voice is noticed at the next break.** Home Assistant keeps a
local voice such as Piper listed as available after its service stops, so
ParlorWave Radio learns of it when a break cannot be spoken. Settings then
says *The voice could not speak last time*; the music plays on, and the next
thing that is spoken clears it.

**Stopping in Music Assistant.** A station whose queue you stop **and clear**
in Music Assistant ends by itself within about half a minute, as **End
station** would. A queue you only stop (not clear) keeps its station, so
**Play** carries on; for up to about 20 minutes the Request Line then treats
"play some …" as a mix for that silent speaker, until it plays again, its
queue is cleared or **End station** is used.

These are Music Assistant settings worth knowing about before you start:

- **Flow mode and the "smart" sample rate (Music Assistant 2.10.6).** In Flow
  mode, Music Assistant fixes the stream's sample rate from the first item it
  plays, and when a later item needs a higher rate it ends the stream and
  opens a new one. That can be heard as a gap or a restart, between songs or
  around a DJ break. A possible workaround, per speaker: in that player's
  settings in Music Assistant, change the Flow mode sample rate from *Smart*
  to a fixed rate such as *48000*, so Music Assistant resamples instead of
  restarting. Which rates a speaker accepts depends on the player.
  ParlorWave Radio leaves this setting alone.
- **Autoplay.** Music Assistant's Autoplay chooses what to add from the last
  items played, and ParlorWave's breaks and bulletins are among them, so it
  can refill a queue with old breaks instead of music. Settings warns when it
  happens. Set that player's Autoplay mode to your library or a playlist, or
  switch Autoplay off.
- **Endless mixes.** On Music Assistant 2.10, on a queue Music Assistant
  confirms is dynamic (an Endless Mix, an Infinite Mix or a provider's radio
  station), the DJ and News stay off, and On Air says *DJ & News unavailable
  for this mix*: Music Assistant 2.10 would replace your upcoming songs with
  anything inserted there. Music Assistant 2.11 keeps them, and the DJ and
  News play there too.

---

## If something is not working

| What you see | What it means and what to do |
|---|---|
| No *Discovered* card after installing both | Make sure the add-on is **started**. Then restart Home Assistant once: it asks the Supervisor for every outstanding announcement when it starts. |
| The card says the service could not be reached | The add-on is still starting. Wait a moment and press **Submit** again. |
| Settings → Devices & services asks to **re-authenticate** ParlorWave Radio | The service no longer accepts the stored key. **If you reinstalled the add-on**, it is a new installation with a new key: delete the old ParlorWave Radio entry and confirm the newly discovered one. Otherwise, restart the add-on: it sends its key again and the integration reconnects by itself. |
| *A different ParlorWave Radio installation now answers* | Another ParlorWave Radio installation is answering at the old entry's address, for example a service you run yourself that was rebuilt with the same API key. Delete the old entry and add or confirm the new one. |
| The panel says *ParlorWave Radio is not answering* | The add-on is stopped or restarting. Everything reconnects by itself within seconds of it answering again. |
| The DJ is on and music is playing, but nothing has been said yet | The first break waits for **Minimum minutes between breaks** (12 by default) and the next change of song. **On Air** shows *Next break in … min*. See *When the first break comes* above. |
| Music Assistant was restarted and the music stopped | Music Assistant brings its queues back stopped. Press play in Music Assistant; the DJ carries on by itself. |

---

## Removing it

1. **Settings → Devices & services → ParlorWave Radio → ⋮ → Delete.** This
   removes the entities, the device and the sidebar panel.
2. Remove the integration files — in HACS, or by deleting
   `config/custom_components/parlorwave_radio/` — and restart Home Assistant.
3. **Settings → Apps → ParlorWave Radio → Uninstall.** This deletes the
   add-on's data directory, which is where your stations, settings,
   recorded breaks and saved voice recordings live.
4. Optionally remove the add-on repository under **App store → ⋮ →
   Repositories** (**Add-on Store** before Home Assistant 2026.10).

Nothing is left behind in Music Assistant: ParlorWave Radio never rebuilds
or takes ownership of a queue somebody built, and it owns no media. While
it is running it adds finite DJ breaks and bulletins between tracks, and
plays the songs a listener asks for; removing it removes those and leaves
the music exactly as Music Assistant had it.

---

## Support

- **Issues and bug reports:**
  <https://github.com/parlorwave/parlorwave-radio/issues>
- **The add-on** (the backend service):
  <https://github.com/parlorwave/parlorwave-radio-addon>

When reporting a problem, the **Settings** screen in the panel and the
add-on's log between them usually say what is wrong; both are worth quoting.

This integration is **not** in the HACS default store. Install it as a custom
repository, as described above.

---

## Licence

This integration is Apache License 2.0 — see [LICENSE](LICENSE) and
[NOTICE](NOTICE). It has no third-party dependencies of its own.

The add-on's published image is a different artefact and contains software
under other licences, several of them copyleft. Every component, its exact
version, and exact URLs for its corresponding source are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
