# Diin landing — design tokens (Persuade)

Marketing home at `/`. Listening tester at `/listen` (Operate; see [web/listener/DESIGN.md](../listener/DESIGN.md)).

## Honesty (hero demo card)

> Both clips come from the **same SapinSapin voice**. We only change spelling or stress marks—not a different TTS engine.

## Artifact alignment

- Navy primary `#1e3a5f` (shared with listener)
- Stress accent `#c45c26` on tuldik and eyebrow
- Display: Source Serif 4; body: Atkinson Hyperlegible
- Demo card: `Pitó` highlight on `--accent-mark-bg`
- Info footnote: `--info-bg`

## Nav anchors

| Link | Section |
| --- | --- |
| How it works | `#how-it-works` |
| Who it helps | `#who-it-helps` |
| Honest limits | `#honest-limits` |

## CTAs

| Control | Target |
| --- | --- |
| Try Diin | `/listen` |
| Hear the difference | `#demo` (scroll) |
| Add a Lola's word | `#lola` |

## ui-ux-pro-max notes (applied selectively)

- SVG play affordances, not emoji icons
- `cursor: pointer` on interactive elements
- 4.5:1 text contrast; focus rings on all controls
- `prefers-reduced-motion`: no smooth-scroll polish