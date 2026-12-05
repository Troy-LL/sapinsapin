# Play a Grokbot reply on the robot

Run `diin.device` on the machine connected to the speaker. It takes the **final text of one turn**, posts it to the private `POST /speak` relay, and plays one complete WAV on the robot’s default audio output. Use this in place of Grokbot’s existing speech call; leaving both enabled will speak the reply twice. Don’t call it on streaming text deltas.

The device client needs Python 3.10+ and an OS player: `aplay` (ALSA on Linux), `afplay` (macOS), or Windows PowerShell with `System.Media.SoundPlayer`. It needs no Python packages, model weights, or `SAPIN_API_KEY`. The provider key stays on the relay.

## Try it from the checkout

```sh
# Default: a local relay or local tunnel at http://127.0.0.1:8766
python -m diin.device --turn-id demo:1 "Magandang umaga po."
printf '%s\n' 'Salamat sa tulong!' | python -m diin.device --turn-id demo:2
```

For another relay, set `GROKBOT_SERVICE_URL` (or `--service-url`) to its private base URL. A path prefix or the full `/speak` URL works. If the relay uses authentication, provision its **relay token** as `GROKBOT_TOKEN` on the robot; the client sends `Authorization: Bearer …` only to the configured endpoint. Use HTTPS or a trusted tunnel for a network hop: HTTP does not encrypt the token or reply text.

The default `--mode diin` requests the pronunciation-prepared reading. Use `--mode default` to request the unmodified reading from the same relay voice. The device does not choose a speaker, compare two samples, or synthesize fallback audio. Stdin is one entire reply through EOF, not one turn per line.

## Connect a running loop

```python
from diin.device import GrokbotClient

speaker = GrokbotClient()  # reuse for this physical output

def on_final_reply(conversation_id, message_id, text):
    turn = f"{conversation_id}:{message_id}"  # stable on redelivery
    result = speaker.speak(text, turn_id=turn)
    if result.status == "played":
        print(f"turn={turn} player_launch_ms={result.launch_delay_ms}")
```

`speak` blocks until the player exits. In an async loop, `await asyncio.to_thread(speaker.speak, text, turn_id=turn)` instead. One client serializes playback of different turns; feed it turns in order from one worker per physical speaker if ordering matters. Surface relay/player errors to the loop’s normal error handler. The device buffers at most 16 MiB per reply (about 5 minutes 49 seconds of speech). It checks the HTTP response, RIFF/chunk lengths and complete 24 kHz mono PCM16 samples before launching the player.

The CLI prints a JSON result, e.g. `{"turn_id":"demo:1","status":"played","launch_delay_ms":384.6}`. Delay is measured from entry to `speak` through successful **player process launch**, including queuing, synthesis, download, validation and file preparation. It excludes time waiting for the player to finish and is not a measurement of first audible sound. A duplicate has `status: "duplicate"` and a null delay; an error exits nonzero.

## What survives a reconnect

- Use the **same turn ID for the same final reply** across redeliveries and restarts. Two different replies need different IDs, even if they have the same text. In a one-off CLI invocation omitting `--turn-id` creates a fresh UUID.
- A local SQLite ledger claims the ID before contacting the relay. Concurrent calls and other processes sharing that file skip a claimed ID immediately; a duplicate result does **not** certify that the first attempt was audible. The ledger contains IDs only. Set `GROKBOT_STATE_PATH` (or `--state-path`) to a persistent local file; the default is `$XDG_STATE_HOME/grokbot/turns.sqlite3`, falling back to `~/.local/state/grokbot/turns.sqlite3`.
- A handled request, validation, or temp-file failure before launch releases the claim; a later delivery may retry. A crash with an outstanding claim or any attempted player launch leaves the ID consumed, even if no sound was heard or playback stopped midway. This is **at-most-once launch**, not guaranteed delivery. IDs are not automatically expired. Deleting the ledger or using a different one loses that history.

For an offline check with a local fake relay and a stand-in player, run `python -m unittest discover -s tests -p test_device.py -v`. This exercises the robot path without using audio hardware or contacting the provider.
