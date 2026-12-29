# Changelog


## 0.7.0

ParlorWave Radio 0.7.0 is the first release with a plain version number. It follows 0.1.0-alpha.6 and is still a
Public Alpha. Upgrading from Alpha 6? Open Settings → Marketplace → ParlorWave Radio to find this update. Once
you're running 0.7.0, future stable releases should appear under Settings → Updates. Install the add-on 0.7.0
with it; see "Updating from 0.1.0-alpha.6" in the README. Your settings, stations and voices are kept.

**New**

- **Voice control through Assist (off until you turn it on).** In ParlorWave's Settings, under *Voice control and
  music knowledge*, or in the integration's options. When it is on, say "play …", "skip", "turn it up", "what's
  playing", "I love this song", "stop the DJ for an hour" or "announce …" to any Assist voice device. Phrases that
  are not for ParlorWave go on to Home Assistant as usual, and Assist's AI conversation agents are offered a
  ParlorWave tool. Turning it off removes all of this at once.
- **Ratings.** Thumbs up and down on Now Playing: one rating per song, whichever service it came from.
- **What's planned.** A card on Station lists the announcements waiting to air and any question the Request Line
  is waiting on, and says when things aired. A waiting announcement can be edited or cancelled there.
- **Listen Again.** Play an aired DJ break again on this device, from Air Check and History.
- **Pandora through Music Assistant.** Start a saved Pandora station from the Request Line ("play my Night Drive
  station"), and see which service is choosing the music on Now Playing.
- **Announcements by conversation.** Ask the Request Line to announce something at a time ("announce at 6 PM
  that dinner is ready"), and change or cancel one that has not aired. They are written to one calendar,
  chosen in Settings under *Announcements calendar*; every other calendar is only read.
- **Add artists and albums to Music Assistant (off until you turn it on).** Lets the DJ learn about streamed
  artists by adding them to your Music Assistant library; see the add-on's notes.
- **A compatibility check.** If this integration and the add-on cannot work together, **Settings → Repairs** says
  which one to update.

**Improved**

- The Request Line looks for a requested song on your music services too, asks which artist when a title has
  more than one, keeps a request through a break or the news, and lets you take it back ("cancel that"). "Again",
  "please" and "on Pandora" are understood.
- Settings explains the announcements calendar, the music services Music Assistant connects, and Music
  Assistant's announcement volume cap.

**Fixed**

- Only one preview player plays at a time.
- Asking to play the song that is already playing no longer restarts it.
- "Rest of the day" ends at midnight.
- Answering "yes" to "which speaker?" asks again instead of guessing.
- Station says when a speaker is playing a Music Assistant mix, such as an Endless Mix, that a station cannot
  start on, instead of the start never finishing.
- Announce Now (from the Request Line, the Home Assistant action or voice) names no speaker: it goes to the
  speaker the DJ is on, and it is now never sent to a speaker you have stopped listening on. If the DJ's speaker
  is paused or no longer one of its speakers, nothing goes out and you are told why.
- When the Home Assistant action *Announce now* is refused, Home Assistant now shows it as something you can
  correct, such as a paused speaker or a switched-off setting, instead of as an internal error.
- Pressing Start on a speaker that is grouped with others in Music Assistant says it is grouped right now,
  instead of calling it a speaker group.

**Known limitations**

- Near the end of the 30 minutes the DJ stays with a paused speaker, the *Station playing on* sensor can still
  name the paused speaker for a few minutes after Announce Now has already moved to the speaker now playing.

The add-on's notes list what changed on the air.

## 0.1.0-alpha.6

A maintenance release of Alpha 5. The code is 0.1.0-alpha.5's, with example text in code comments and tests
rewritten. The volume slider's screen-reader label now reads "Volume for" and the speaker's name. Added the
ParlorWave Radio icon and logo to the Home Assistant app store. Install the add-on at the same version.
Updating from 0.1.0-alpha.5 keeps your settings.

## 0.1.0-alpha.5

Alpha 5 brings written news read by the DJ, one way to start the radio from any ParlorWave screen, a station that
steps aside for Music Assistant's endless mixes, one conversation with the DJ on the Request Line, a Christmas mix,
calendar reminders without a writing model, and a Settings screen that tells you the truth when something is wrong.
Install the add-on at the same version. If you are on 0.1.0-alpha.4, see "Updating from 0.1.0-alpha.4" in the
README. Existing settings are retained when updating. Some installations may require speaker selection or Music
Assistant Flow Mode configuration.

The limitations at the end of this entry are part of the release.

**Starting the radio**

- **One way to start a station.** The Station tab, the Dial and the Request Line start a station the same way, on
  the Next station speaker, even when nothing is playing yet.
- **One radio.** Starting a station on a DJ speaker takes the DJ and News with it; the Station sheet says so before
  it asks, and names a speaker Music Assistant is not listing instead of showing its id.
- **On Air's empty queue points somewhere.** "Start a station" and "Request Line" are links that open them.
- **End station says what it does.** It stops ParlorWave adding songs; what is queued keeps playing, and the
  confirmation says to press Pause to silence the room.
- **Where the station plays** and what is really playing are said on On Air and Station, including when the
  station is on one speaker and the Next station speaker is another.
- **Flow Mode, and where to switch it on.** On the Next station speaker a station needs Music Assistant's Flow
  Mode. When a start is refused for that, it now says where Music Assistant keeps the setting: Settings → Players,
  the speaker, **Show advanced settings**, **Enable queue flow mode**. ParlorWave never changes it.
- **A station stopped and cleared in Music Assistant ends.** Once its queue has stayed empty for about half a
  minute, the station ends as **End station** would — Music Assistant's Autoplay goes back on where a confirmed
  handover had switched it off — and the speaker no longer reads *Station playing on*. Announce Now and the
  next station then go where the radio really is. The Request Line knows at once: "play some rock" on the cleared
  speaker is offered as a station instead of a mix on a silent queue.

**Settings tells the truth**

- **A speaker that has gone from Music Assistant is *missing*, not Ready.** It is named in the speaker step and the
  speaker list. It is never shown as a bare id.
- **Two or more speakers have one to follow.** Saving two or more speakers names the Next station speaker in the
  same save (nothing starts playing), and the speaker step is only ticked when a speaker is actually followed. A
  speaker group is never chosen for you: while only a group is awake, nobody is chosen and Settings says so, and
  the first individual speaker is chosen once it wakes.
- **Speaker groups.** The speaker list says that a group is followed when you start music in Music Assistant, and
  that a ParlorWave station plays on one individual speaker.
- **Speech that fails is a warning at once.** From the first break, news intro or announcement the voice cannot
  speak until something is spoken again, Settings says *The voice could not speak last time* and points at the
  voice's speech service. The music plays on.
- **A writing model that is silent, failing or never writes is not "Connected".** It reads *Not answering* or
  *Not writing*, and the broadcast carries on with the built-in writer.
- **Saves show at once.** Switching an optional service or the DJ on or off, or choosing a DJ speaker, is reflected
  immediately instead of up to a minute later.
- **An online voice is disclosed.** When the DJ speaks through an online voice such as Google Translate, the Ready
  strip says the words leave your network.
- **The DJ prefers a local voice** (such as Piper) when you have not chosen one.
- **The Music Assistant token** messages point to **Profile → Long-lived access tokens**, the name Music Assistant
  uses.

**A house with more than one person**

- **Changing ParlorWave is for Home Assistant administrators.** Speakers, optional services and their tests, the
  calendar and weather choices, the Newsroom, and every change to voices (adding, replacing, renaming, retuning,
  notes, what a voice is for, DJ shifts, saved recordings) need an administrator — in the panel, over the
  websocket, and through the `parlorwave_radio.voice_*` services. Automations, scripts and scenes that Home
  Assistant runs on its own can still use those services. One that a signed-in person who is not an administrator
  starts runs as that person, and its voice changes are refused.
- **Everyone else can still listen.** Playback, On Air, starting and changing stations, the Request Line, voice
  previews and choosing the DJ's voice work for every signed-in user. Screens they cannot change are drawn
  read-only, with who can change them.
- **A saved key stays with its address.** The writing model's and the voice engine's saved key is only ever sent to
  the address it was saved with: Test Connection with another address on the screen gets none, and a redirect to
  another server never carries it — at a test or at any break.

**Custom voices you can rely on**

- **A new voice is saved only once it has spoken.** If the voice engine cannot speak it, nothing is kept and the
  Booth says why.
- **A voice the engine has lost is not used.** The DJ speaks in the default voice and the Booth says the voice is
  missing.
- **A voice you just made can be chosen at once.**
- **Clearer answers.** A voice engine problem is shown in the Booth's own words, and an engine address typed without
  `/audio/speech` works.
- **Previews give a slow engine time, and say when it is slow.**
- **One voice change at a time.** Making or changing a voice no longer holds up the rest of ParlorWave, and a second
  change while one is still running is refused with a sentence that says so.

**DJ**

- **Calendar reminders work without a writing model.** An upcoming event from a calendar you chose is mentioned
  once, in a break before it starts.
- **Calendar wording.** Times are said the way people say them ("5 PM"), and common abbreviations in titles are read
  as words.
- **Improved DJ introductions for artists with short names.** The built-in writer names both songs in a way the
  station can check, also for artists such as U2 or X.
- **Music facts.** Switch on **Music facts** in Booth → Break style (it is off until you turn it on), and between
  songs the DJ may share a fact from Music Assistant's own artist and album descriptions. The Booth now says that a
  personality shapes the breaks a writing model writes, and that the built-in writer hosts the same way whichever
  personality is on.

- **Abbreviations are said as words.** The DJ, the news and announcements say "40 oz." as "40 ounces",
  "Pt. 1" as "Part 1", "Vol." as "Volume", "feat." as "featuring", "vs." as "versus", and titles such as "Mr.",
  "Dr." and "St." (Saint or Street, by what follows) the way people say them. Names, initials and acronyms
  are left alone, and the titles you see on screen are unchanged.

**Announce Now**

- **Make an announcement now.** With **Announce now** switched on (it is off until you turn it on), the
  `parlorwave_radio.announce_now` service speaks your words on the station's speaker straight away: it pauses the
  music, speaks, and resumes the same song. A calendar event titled `ANNOUNCE NOW …` does the same at its start time.
  Your own Pause, Stop and Next while it fades the music down are kept, apart from the rough edges listed under
  Known limitations. It never pauses a Music Assistant Endless Mix; there it waits up to ten minutes for an album,
  a playlist or a station.
- **From the Request Line.** Type "tell everyone dinner's ready" (or "remind everyone …", "announce …") and the DJ
  queues it for the speaker it is on; "Announced on <speaker>." comes only once it has actually played.

**Newsroom**

- **Written news.** Besides podcast bulletins, the Newsroom takes written RSS sources and turns them into a short
  spoken briefing, read by the DJ's voice and written without a model. Up to five feeds.
- Feeds must be on the public internet: an address on your own network is refused.
- **Recent bulletins** says *Interrupted* or *Unverified* for a bulletin that was cut off or ended without proof
  it finished, never *Skipped*.
- A song starting on another speaker no longer ends a bulletin playing on this one.

**Station and Request Line**

- **One conversation with the DJ.** Ask for a song to play next, ask what is playing or what is coming up, and it
  answers in the same thread. A question the DJ asks ("Do you mean Johnny Cash or Johnny Marr?") is kept when the
  same message also asks for something else. It understands the requests and questions described in this entry.
- **A Christmas mix.** Ask the Request Line, for example *"add a Christmas song every third song"*, or call the
  `parlorwave_radio.mix` service. It never changes the music you queued yourself and stays off Music Assistant's
  endless mixes.
- **Endless mixes.** On a queue that Music Assistant confirms is dynamic, the DJ and News stay off, and On Air says
  *"DJ & News unavailable for this mix"* while that is true.
- **Requests play where you asked.** A request is enqueued on the speaker asked for, also when one speaker's name
  begins another's.

**Support**

- **Diagnostics Export** (Settings → Support details): one ZIP of the DJ's diagnostic records for a bug report, with
  **Mask personal information** ticked by default.

**Updating**

- The *Music stories* switch from 0.1.0-alpha.4 is removed when you update. Music stories are not offered in this
  release.
- **The writing model is Ollama only.** If you saved an "OpenAI-compatible" writer in 0.1.0-alpha.4, nothing breaks:
  your breaks keep coming from the built-in writer and Settings shows the saved choice as not supported.
- **Two or more speakers enabled and none followed** (0.1.0-alpha.4 showed the first as active while the DJ followed
  none): one is named the Next station speaker for you, so the DJ follows it — the speaker a station is playing on,
  else the first of them Music Assistant reports as available, never a speaker group. Nothing is played; pick
  another on On Air if you prefer.

**Known limitations**

- **Announce Now from a service or a calendar event can cut into a news bulletin that is on the air,** and the
  Newsroom does not record that bulletin as interrupted. Announcements from the Request Line wait for the news.
- **The written-news briefing airs only when its feeds have enough new copy it can read,** so with few feeds, or
  feeds of mostly short or older stories, many hours are skipped, and the Newsroom says why.
- **Music facts is available in this release;** the separate Featured Stories feature is not included.
- **Music facts need Music Assistant's descriptions.** Artists and albums Music Assistant has no description for get
  the plain DJ, with the switch on.
- **An artist who appears only as a co-credit is not found** by the Request Line. Ask for the song's main artist.
- `parlorwave_radio.request`, `start_radio_from_current` and the thumbs need a local music catalogue, which this
  release cannot build. They do nothing on a standard install.
- **Test Calendar can under-promise with no writing model.** It never promises a reminder that will not air.
- **After a Home Assistant restart, the Voice select can show the voice's raw entity id** for up to five minutes.
- **On a slower computer, a long Talk break in a custom voice may not air.** The break is dropped and the music plays
  on without a gap.
- **A calendar `ANNOUNCE` event can play a few minutes after its start time** (never more than 40 minutes late).
  Add announcement events at least 10 minutes ahead.
- **Announce Now has small rough edges** around your own controls: Stop pressed while it speaks is carried out only
  after it finishes (press Stop again); a Pause, Play or volume change in the second around the fade can be lost; on
  one speaker an announcement for another speaker waits its turn without saying why; spoken announcements are kept
  as small files on the add-on's disk and not yet cleaned up.
- **Restoring a very recent backup can repeat an announcement** that was waiting when the backup was taken.
- **A Christmas mix needs Christmas-tagged music,** and refuses on a library with too few.
- **Music mix requests are temporary.** A mix lasts four hours unless you ask for another length, such as "for the
  rest of the day", and never more than twelve hours. Scheduled music programming, recurring calendar-based music
  policies and long-term scheduling are not supported in this release.
- **Music Assistant brings queues back stopped after its own restart.** Start the music again.
- **The DJ follows one speaker at a time:** the Next station speaker, or the only DJ-enabled one. Music started in
  Music Assistant on another speaker is not hosted until that speaker becomes the Next station speaker.
- **ParlorWave stations play on individual speakers, and Announce Now is supported on individual speakers.** A
  speaker group chosen as the Next station speaker is followed when you start music on it in Music Assistant, but
  is not offered as a station target. A speaker that belongs to a speaker group (most Google Cast speakers) takes
  a station only as the Next station speaker, so in a home with speaker groups keep an individual speaker selected
  there. On the Next station speaker a station also needs Music Assistant's Flow Mode.
- **Stop without clearing.** A queue stopped in Music Assistant but not cleared keeps its station, so Play carries
  on; for up to about 20 minutes the Request Line treats "play some …" as a mix for that silent speaker, until it
  plays again, its queue is cleared or the station is ended.
- **Stop during a DJ break.** If you press Stop in Music Assistant while the DJ is speaking, On Air can go on
  showing *Speaking now* for a while, and an announcement typed into the Request Line meanwhile can wait and expire.
  The next song clears it.
- **A stopped voice is noticed at the next break.** Home Assistant keeps a local voice such as Piper listed as
  available after its service stops, so ParlorWave learns of it only when a break cannot be spoken.
- **Raspberry Pi and other aarch64 hardware** use an image built under emulation that has not been run on aarch64
  hardware.

## 0.1.0-alpha.4

The second public Alpha. It is a polish and reliability release on top of
0.1.0-alpha.3: calmer screens, a single-song request, a Newsroom that tells
the time right, a station that behaves when a queue runs out, one place to
choose what the DJ may use, and a record of why each break aired. Install the
add-on at the same version; the add-on's changelog lists the service
changes. If you are on 0.1.0-alpha.3, see "Updating from 0.1.0-alpha.3" in
the README: nothing has to be set up again.

The limitations at the end of this entry are part of the release.

**On Air**

- **A DJ chip** beside Speaker, Station and Next break names the voice the
  DJ is using. It follows Automatic DJ shifts, and says *Default voice* when
  the voice you chose cannot host and the station's default is speaking
  instead.
- **History no longer repeats the break shown in the Air Check.**
- **Queue Ended.** When a queue without Repeat plays to its end, On Air says
  *Queue Ended*, with no song, artwork or progress. Before, it showed an old
  song as paused half way through. Pressing Play to start the queue again
  starts a new station pass: the DJ talks again over music it has already
  hosted.
- The thumbs are hidden while there is no local catalogue to learn from
  (they could not do anything), with no divider left behind.
- The idle "Double-click …" hover hints over the console are gone; the
  gestures are unchanged and Settings still explains them.
- The ParlorWave wordmark on the nameplate is a little smaller, and its
  final *e* runs straight into the underline.
- **A problem is said where you are looking.** When something stops the
  station, such as Music Assistant not answering, On Air and Station say so
  in the same words as Settings, with **Open Settings**, instead of
  "standing by" or "start an album".
- **The DJ knob answers at once** and holds until the DJ has really changed,
  instead of showing its old state for several seconds.
- **The knobs are named** on the console (VOLUME · DJ, TUNING · SPEAKERS),
  with one vocabulary across captions, tooltips and hints.
- **A refusal is a sentence.** A refused request or save says why in plain
  words; the service's own message is kept under *Details for support*.
- **On Air no longer flickers.** It keeps its layout when only the progress
  moves, and open Queue and Lyrics drawers keep their place.

**Booth**

- **Music stories** is a new switch under Break style: short true stories
  about the artists you're hearing, from your Music Assistant library.
  Stories do not air in this release yet. The row says so, and keeps your
  choice for when they do.
- **Personality chips answer at once.** Pressing one changes the headline,
  the description and the pressed chip immediately. Two plain lines say what
  the **Next break** will be written as and what the **Last break** was
  written as. With an external writing model, its tone now follows the
  personality too.
- **Switch DJ is gone.** On Air names the DJ, and **Change voice** is the one
  manual control. The current DJ, its *Selected* badge and Preview stay.
- **Preview speaks a natural sentence** from a full-width box that you can
  edit, and the whole line is visible on a phone.
- **Each voice's "Used for" is a compact chip** that opens to the same three
  choices, so a grant can still be given and taken back. Nothing is granted
  by default.
- **Replace says which voice it is replacing** and takes you straight to
  Record, with a line of reading guidance: read naturally, it does not have
  to be word for word.

**Newsroom**

- **"Last aired" tells the right time.** On an installation west or east of
  UTC, a bulletin that aired twenty minutes ago read as hours old.
- **A feed added under Bulletin Sources counts as configured.** On a fresh
  install, the desk said *No feed configured* and Station said *No feed*
  while bulletins were airing.
- While bulletins are on, the desk no longer repeats what its chips say, and
  the *On the Wire* footer is gone.
- **Save refuses a source with no address** and keeps the row, instead of
  dropping it and saying the Newsroom was saved.

**Station**

- **Play a song next.** The Request Line has a row for one song: type a
  title (and, if you like, the artist), press **Play next**, and that song
  from your Music Assistant library plays after the current one, on the
  speaker the DJ is on. The panel says *Up next* only once Music Assistant
  shows the song directly after the one playing. It says plainly when it
  did nothing, and why:
  - the speaker is paused (press play first) or nothing is playing;
  - a DJ break or the news is on the air or up next;
  - Music Assistant has already lined up the next song (ask again once it
    starts);
  - your previous request is still waiting to play;
  - there is more than one match. Several versions are listed, and
    *Title (Version)* chooses one;
  - the song is not in your library, or the library cannot be read.
- **Edit Station Name** is a button of its own, and *No Dial Station running*
  says what *No station on the air* meant.
- The roadmap and *About the Dial* are gone. Music source says what is true:
  Dial Stations and requests play from your Music Assistant library.
- **A Dial Station can take over the DJ's own speaker**, even one that
  belongs to speaker groups or that Music Assistant's Autoplay keeps
  topped up, as long as its queue plays in Flow mode and its groups are
  idle. Station lists the songs queued ahead; you tick the ones to remove,
  and the station waits as *Queued* behind any you keep. When the station
  stops, the speaker's Autoplay setting is put back; if it was changed in
  the meantime, Station asks instead of overwriting it.

**Settings**

- **Music Assistant Autoplay refilling with old breaks is reported**, with
  the fix: see Limitations.
- **Broadcast diagnostics**, for Home Assistant administrators, under
  *Support details*. For each DJ break it shows, from what the station
  recorded, whether the break aired as its writer wrote it, aired as the
  station's own line, or did not air, and why. **Inspect** on the Air Check
  and on a History row opens that break's record. Calendar event titles
  are masked, an announcement's message is withheld, and nothing that could
  play a break's audio is shown. A break written by the built-in writer
  reads *Accepted*.
- **Ready is shown only while it is true.** Settings no longer keeps a
  green *Ready* for up to a minute and a half after something changes. At
  Home Assistant's next check of the service, every ten seconds, it notices
  that the add-on restarted (after a new Music Assistant token is saved, for
  example) or that Music Assistant stopped answering or refused the token,
  and shows the problem with what to do. While it cannot get an answer, it
  says it is checking, or that the service is not answering. Once the
  problem is fixed, *Ready* comes back just as quickly.
- **Home Assistant 2026.10's names.** Instructions say *Settings → Apps* and
  the *App store*, as Home Assistant 2026.10 does, with the older *Add-ons*
  path alongside.
- **What the DJ may use.** One card chooses the speakers ParlorWave may DJ
  on, the weather entity and the calendars, each saved on its own. They are
  the same settings as the integration's options, and changing them no
  longer reloads the integration.
- **Unticking a calendar says what happens** to announcements already
  scheduled from it.
- **Setup is said once.** While setup is not complete, its four steps are
  listed under the verdict; once ready, they fold into the Ready strip. A
  readiness answer older than five minutes is never shown as *Ready*.
- **Settings no longer flashes or jumps** when it refreshes.

**Limitations of this Alpha**

- **Music Assistant 2.10.6, Flow mode, "smart" sample rate.** In Flow mode,
  Music Assistant fixes the stream's sample rate from the first item it
  plays. When a later item needs a higher rate, it ends that stream and opens
  a new one, which can be heard as a gap or a restart at the change. Songs of
  different sample rates are enough to cause it. ParlorWave's breaks and
  bulletins are ordinary MP3s and can be on either side of such a change. A
  possible workaround, per speaker: in that player's settings in Music
  Assistant, change the Flow mode sample rate from *Smart* to a fixed rate
  (for example *48000*), so that Music Assistant resamples everything
  instead of restarting. Which rate a speaker accepts depends on the player.
  ParlorWave Radio does not change this setting, and does not work around it.
- **Music Assistant Autoplay can refill a queue with old breaks.** Music
  Assistant picks what to add from the last items played, and ParlorWave's
  breaks and bulletins are among them. ParlorWave removes what it inserted,
  but the queue can run out of music. Settings warns when it happens. The
  remedy is to set that player's Autoplay mode in Music Assistant to your
  library or a playlist, or to switch Autoplay off.
- **Play a song next** plays one song, from your Music Assistant library,
  on the DJ's speaker. It cannot choose between albums yet, and while one
  request waits, the next is refused. The waiting request is forgotten if
  the add-on restarts.
- **On Air redraws when Home Assistant sends an update**, so parts of it can
  flash briefly. Open lists and the History scroll position are kept.
- The add-on image is multi-architecture (amd64, aarch64); the aarch64 build
  was executed under QEMU emulation and has not been tested on a physical
  Raspberry Pi.
- **Updating from 0.1.0-alpha.3** passed when rehearsed with a staged copy
  of this release (Home Assistant OS 18.3, Home Assistant 2026.10.4, Music
  Assistant 2.10.8). The update from the published repositories, through
  HACS and the App store, cannot be verified until this release is
  published. Settings, devices and entities are kept, as in every update
  since 0.1.0-alpha.1.
- **The version notice in Repairs** compares the add-on and the integration
  when Home Assistant starts ParlorWave Radio. After updating only the
  add-on, it appears or clears at the next restart or **Reload**.
- **Broadcast diagnostics masks a calendar title as the event names it**,
  however its words are spaced. A title the DJ put in other words cannot be
  recognised.
- No music-knowledge pack and no curated voices ship. Pandora sources are not
  qualified. Listening to the station in the browser is not in this release.
- **Custom voices need a voice engine you run yourself**; none ships. They
  were tested with Chatterbox TTS API 2.1.0, and three are held at a time.
  Recording in the browser needs Home Assistant opened over https; otherwise
  choose a recording file.

## 0.1.0-alpha.3

The first public Alpha of ParlorWave Radio. It replaces the 0.1.0-alpha.1
development preview: everything that preview did is in this release,
together with everything since (0.1.0-alpha.2 was an internal release
candidate and was never published). Install the add-on at the same version;
the add-on's changelog lists the service changes. If you installed the
preview, see "Updating from the 0.1.0-alpha.1 preview" in the README.

Alpha still means the product works end to end and its shape may still
change. The limitations at the end of this entry are part of the release.

**Installing and updating**

- **Home Assistant 2026.9 or newer is required.** 0.1.0-alpha.1 declared
  2024.11; nothing older than 2026.9 has been tested, so the release no
  longer offers itself to older installations.
- **First run says what to do.** A fresh install opens on Settings when
  something is still missing, states in one line whether the installation is
  ready, and routes to where each remaining thing is done.
- **The *Discovered* card stays until the add-on answers.** If you confirm it
  while the add-on is still starting, the card says the service could not be
  reached; confirm again a moment later.
- **A rejected API key asks you to reauthenticate** instead of retrying
  forever. With the Home Assistant OS add-on, restarting the add-on sends its
  key again and the entry recovers by itself. If you reinstalled the add-on,
  it is a new installation: delete the old entry and confirm the newly
  discovered one.
- **A different installation at the same address is reported, not used.**
- **Mismatched add-on and integration releases are a Repairs issue** naming
  both versions. Development builds are never judged.
- **Settings says when ParlorWave Radio is not answering**, instead of showing
  the last good state as if it were current.
- **The manual setup form says where the API key is**: the one you configured,
  or the `api_key` file in the service's data directory. The key itself is
  never printed in a log.
- **The panel you installed is the panel you get.** A stale pre-compressed
  `.js.gz` sibling left behind by a previous install is removed at setup;
  before this, a browser could keep running the previous release while every
  command-line check said the new panel was in place.
- **Diagnostics download a fixed, reviewed set of fields**: no addresses, no
  keys, no provider details.
- **Upgrading cleans up after the old build.** The obsolete chattiness entity
  is removed from the entity registry on upgrade; a fresh install never
  creates it.
- Reloading the integration no longer leaves a coordinator listener running.

**On Air**

- **The Broadcast Console.**
  - The DJ switch, whole-home volume, the active DJ speaker, an Air Check and
    the Mouth, in one studio control.
  - The Mouth is driven by Music Assistant's own audio waveform for the item
    that is actually playing, confirmed before it is drawn.
  - The station meter is a synthetic activity display and is never labelled
    as anything else.
  - Both stop moving under prefers-reduced-motion.
- **A calmer, more forgiving console.**
  - The knobs accept a turn and a push the way a real radio does. Turning the
    right knob always tunes the Dial; the speaker list opens on a double push.
  - One LCD status line, with notices that go away by themselves.
  - Knob help, and a smoother first load.
- **A redesigned cabinet**: one recessed grille cloth, a raised metal
  nameplate with the ParlorWave wordmark, and an engraved station plate. A DJ
  break wears the radio's own face.
- **The break on air is the break shown**, labelled as on air; with nothing
  playing the card is history and says so. The countdown and the time it
  names are one calculation.
- **Track and artwork keep up with the music**, and returning to On Air asks
  for a fresh read.
- **Transport**: previous, play/pause and next, as Music Assistant player
  commands, beside thumbs. A control the player does not support is shown
  disabled with the reason. The volume knob steps from the level last asked
  for.
- **Lyrics no longer move the page.** The active line is followed inside the
  lyric pane; scrolling by hand pauses the follow; your place survives a
  refresh.
- **History keeps its scroll** across updates, finished breaks and bulletins
  show their real length, and the queue shows each programme item's
  lifecycle truthfully.
- **The console works on a phone**: the emblem is smaller, long speaker names
  keep their ending, and every opened menu is dark. The panel declares its
  colour scheme so menus, scrollbars and spinners match the room.

**Booth**

- **Three more personalities**: Sarcastic, Humorous and Energetic.
- **Custom voices.** With a Chatterbox-compatible voice engine you run
  yourself (added under Settings > Optional services), Booth makes a DJ voice
  from a 10–30 second recording, recorded in the browser or chosen as a WAV,
  MP3 or FLAC file, once you confirm you may use that person's voice.
  Preview it, make it the DJ, replace its recording, rename or delete it.
  Booth says whether each voice's permission was recorded.
- **Record first.** Booth shows a script to read aloud, a level meter and the
  microphone in use while recording, and a **Microphone** chooser once the
  browser can name its inputs. A silent or too-short take is refused before
  anything is sent; Listen, Record again or Use this recording. A new voice
  speaks a test line you can hear again before you make it the DJ.
- **Saved recordings.** Under My voices, the recordings your custom voices
  were made from, and the ones a replace or delete took away, are kept by
  the add-on: play, rename, use again as a custom voice, archive, and delete
  once archived and unused.
- A voice engine's own default voice is shown as the voice engine's, never
  under My Voices.
- **There is no voice to pick before the DJ can speak.** Until you choose
  one, the DJ speaks with your voice engine's default when one is
  configured, otherwise with one of your Home Assistant voices. A voice you
  choose becomes the DJ only after it has spoken a test phrase; one that
  cannot is refused with the reason, and the DJ stays as it was.
- **Switch DJ.** On Air names the DJ actually speaking. A voice that is
  missing, changed or withdrawn is never spoken; the station's default voice
  speaks instead.
- **DJ shifts.** The DJ voice can follow Morning (05–12), Afternoon (12–17)
  and Night (17–05). Off until you turn on Automatic DJ shifts in Booth;
  choosing a voice by hand holds until the next shift.
- Curated voices whose optional engine is absent are no longer shelved in
  front of you; a voice you selected is always shown, even when unavailable.
  "Add voice" is present and disabled, with the reason.

**Newsroom**

- **More than one source**, each with its own hourly schedule, its own test
  and its own record, plus a list of what actually aired and a Listen Again
  that plays in the browser only and never puts news back into the house.
- The add-on's changelog lists the bulletin fixes behind it, and the DJ's:
  the station frequency said the way radio says it, a news intro that never
  names a clock time it cannot keep, and model-written breaks that no longer
  skip the weather they owe.

**Station**

- **The Station Programmer.**
  - Name a station, and Test Station is a real dry run.
  - Dial presets, and Start Station on one speaker you name, with Stop.
  - The Request Line and the console's dial start stations through the same
    builder.
  - A station identity card holds the on-air name.
  - The Dial has its own stage, with one sheet for a station's
    settings and its own Request Line.
- **Announcements**: a card that enables calendar-driven announcements and
  shows what is scheduled and what aired. An announcement can name a saved
  voice: write `voice: <name>` in the calendar event's description, and that
  voice reads it if you have allowed it for announcements.
- **Station says something true about the queue.** ParlorWave inserts finite
  DJ and news elements and plays what a listener asks for; it never rebuilds
  or reorders the music you queued.

**Settings**

- **One verdict and a Ready strip.** Settings states in one line whether the
  installation is ready; the Ready strip folds away once everything is in
  place, and an incomplete installation is shown as one neutral state, never
  guessed to be a first run.
- **The speakers ParlorWave Radio may DJ on are chosen here**, on a card,
  instead of in the integration's options (which still work). "Output" is now
  "Active DJ speaker" and offers only speakers the DJ may use.
- **Optional services live under Extras**, not in environment variables: a
  Chatterbox-compatible voice engine and an external writing model, each
  with a bounded Test Connection, each optional, and neither ever showing a
  saved credential back to a browser. Changing only the voice engine's
  address now switches Save on.
- **DJ speech can be turned off without turning off the DJ**, with the
  **Speak DJ breaks** switch. Hosting goes quiet; announcements and the Booth
  keep speaking.
- **Test Calendar and Test Weather** report what the station can actually see
  and why each event or reading would or would not reach a break.
- A quiet support drawer holds the diagnostics someone helping you would ask
  for. Every screen name in help text opens that screen; service icons ship
  in `icons.json`; whole-minute settings no longer render as `5.0`.

**Limitations of this Alpha**

- The add-on image is multi-architecture (amd64, aarch64); the aarch64 build
  was executed under QEMU emulation and has not been tested on a physical
  Raspberry Pi.
- The update from the 0.1.0-alpha.1 preview was rehearsed on Home Assistant
  OS by replacing the integration's files the way HACS does, not through
  HACS itself; the add-on's update through the add-on store has not been
  rehearsed (it needs a published version).
- No music-knowledge pack and no curated voices ship. Pandora sources are not
  qualified. Listening to the station in the browser is not in this release.
- **Custom voices need a voice engine you run yourself**; none ships.
  Saved recordings stay in the add-on's data directory until you delete
  them or uninstall the add-on. They
  were tested with Chatterbox TTS API 2.1.0, and three are held at a time.
  Recording in the browser needs Home Assistant opened over https; otherwise
  choose a recording file. A voice uploaded with the 0.1.0-alpha.1 preview
  was stored before the permission step existed; it keeps working, and Booth
  says "Permission not recorded" beside it.

## 0.1.0-alpha.1 (development preview)

The development preview of the ParlorWave Radio Home Assistant integration, before the public Alphas (the first
public Alpha is 0.1.0-alpha.3).

- Installs from HACS as a custom repository, or by hand.
- Finds the ParlorWave Radio add-on by itself: the add-on announces its
  address and key through Supervisor discovery, so setup is one confirmation
  with nothing to type. A manual host/port/key form remains for a backend
  that runs elsewhere.
- The config entry is keyed on the backend's installation id rather than its
  address, so a backend that moves, is rebuilt or regenerates its key keeps
  one entry.
- Adds the **ParlorWave Radio** sidebar panel with five screens: On Air,
  Booth, Newsroom, Station and Settings.
- Adds the DJ switch, the voice, personality, break-length and cadence
  controls, and the station, DJ status and now-playing sensors.
- Publishes grounded weather, sun and calendar facts to the backend from
  entities you choose, so the DJ can mention them. Nothing selected is a
  valid state.
- Options flow chooses the DJ-enabled Music Assistant outputs — the only
  speakers ParlorWave Radio may adopt playback on.

Alpha means the product works end to end and its shape may still change.
