# Diin

Diin adds the right stress marks to Filipino text before it reaches an existing voice, so the same voice stops reading our words like a foreigner reading off a card.

Lane: Our languages. Build event with SapinSapin AI, BetterGov.PH, and The Philippine AI Report, December 5, 2026.

## Who it is for

- A Lola who stops listening when a phone butchers her language.
- Her grandkid in Cebu, whose apps only sound right in English.

Stress changes meaning: *buhay* (life) vs *buháy* (alive); *pito* (whistle) vs *pitó* (seven); *batà* (child) vs *batá* (endure).

## How to run

Not wired yet. Target shape:

1. Install and start the web app (commands land here when code exists).
2. Open the page: text box, **Default** and **Diin** play buttons.
3. Voice: whichever passes kill test 2. SpeechT5 (`speecht5_tts-fsc`, CPU, respelling) or Orpheus (`orpheus-3b-0.1-pretrained-char-pld-fil`, GPU, tuldik; halohalo's `finetune_orpheus.py` + SNAC decode). Pre-render prepared lines.
4. Optional: BetterGov MCP at `data.bettergov.ph/mcp` (`claude mcp add --transport http open-data-portal https://data.bettergov.ph/mcp`) to find the DepEd school list and Critical Facilities files for the flood scene.

## Demo

1. Opener: "Pito or pitó. Whistle or seven."
2. Prepared homograph line: Default, then Diin, same voice.
3. Evacuation notice "Lumikas na po" naming a real school from BetterGov Critical Facilities: flat, then fixed.
4. Live proof: judge picks or writes a sentence with a homograph from the card (galit, puno, bukas, buhay, kita: TDR words with both readings well attested); Diin marks, highlights, speaks. No team peek beforehand.
5. Dictionary loop: add one Lola's word and replay.
6. Closing pitch (verbatim):

> So, you know how AI voices read Tagalog? Kind of flat, like a foreigner reading off a card. A Lola hears that on her phone and just tunes out. It's the stress and the glottal stop. Buhay, buháy. Pito, pitó. Different words. We're not building a new model. We add the stress marks before the text hits an existing voice. Listen, same line twice. Flat... then fixed. Next, same method for Bisaya, so a kid in Cebu hears apps that sound like home.

If SapinSapin latency is bad, pre-generate prepared lines; keep live calls to the judge's one sentence.

## Limits

- Tagalog and Taglish first. Cebuano/Bisaya is the same method next, not a working feature today (one prepared clip only).
- SapinSapin PLD-trained voices are research-only (CC-BY-NC). Fine for the demo; deployment needs a license check.
- Orpheus is the only SapinSapin voice trained on stress-marked text. It needs a GPU (~2.7 min/sentence on CPU) and has no live hosted endpoint.
- SpeechT5 voices never saw stress marks; the org calls the PLD ones retired. Free halohalo Space: ~10–20s per request, one at a time. Respelling (`pi-TO`) may well be inert; kill test 2 tries it anyway because it runs on any laptop.
- Zero-shot small LLMs fail Tagalog stress restoration (TDR, arXiv 2610.17597). Kill test 1 decides for our model. See [docs/eval.md](docs/eval.md).
- Neither respelling nor tuldik is proven to move a voice until kill test 2 passes.

## Docs

- [AGENTS.md](AGENTS.md): agent map
- [docs/architecture.md](docs/architecture.md): pipeline and hosts
- [docs/design.md](docs/design.md): screens
- [docs/eval.md](docs/eval.md): kill tests
- [docs/research.md](docs/research.md): verified facts on voices, TDR, BetterGov
- [docs/team-plan.md](docs/team-plan.md): 6-person split, contracts, USB downloads, timeline
- [docs/data.md](docs/data.md): datasets, lexicons, licenses
- [docs/training.md](docs/training.md): stress marker, voice respelling, dictionary format
- [docs/decisions/](docs/decisions/): locked choices
