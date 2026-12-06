# Design

Landing UI tokens: [web/landing/DESIGN.md](../web/landing/DESIGN.md). Listening tester: [web/listener/DESIGN.md](../web/listener/DESIGN.md).

## Main page

- One text box for input.
- Two play buttons: **Default** and **Diin**.
- Words Diin changed are highlighted on screen after a run.
- Empty: prompt to paste Tagalog/Taglish, or use a prepared homograph line.

## Add a Lola's word

- Small screen for the dictionary loop: record or type → STT draft spelling → native speaker confirms stress → save → replay through Diin.
- Say out loud what is stubbed (full dictionary, accounts).

## Demo honesty on screen

- Before and after always labeled as the same SapinSapin voice.
- Never present a stronger third-party voice as the "after."

## Build stubs (say so out loud)

- Cebuano audio: one prepared clip.
- Accounts.
- The full dictionary.

## Run log

Log every run (input, marks, audio) so the demo can fall back to logged runs if live fails.
