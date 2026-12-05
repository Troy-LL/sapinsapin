# Diin listening tester — design tokens

Operate-mode UI for the phonetics listening test (~10 min). English copy.

## Honesty (always on screen)

> Default and variants use the **same voice**. We only change spelling or stress marks—not a different TTS engine.

## Copy rules

| Avoid | Use |
| --- | --- |
| `lines.csv`, `voice.yaml`, file paths on buttons | “Save my pick”, “Save spellings”; paths only in success status |
| `respell_a`, technical IDs in line picker | `5 · Baka umulan mamaya — maybe (not cow)` |
| Tester name field | (removed; picks save without a name) |
| `local` / `hosted` raw | This laptop (SpeechT5) / Sapin cloud (stress marks) |
| HTTP 429 / stack traces | “Couldn’t generate audio. Check Wi‑Fi or try again in a minute.” |

## Tokens

```css
--color-bg: #f8fafc;
--color-surface: #ffffff;
--color-fg: #0f172a;
--color-muted-fg: #475569;
--color-border: #cbd5e1;
--color-muted: #e9eef5;
--color-primary: #1e3a5f;
--color-on-primary: #ffffff;
--color-success: #15803d;
--color-error: #dc2626;
--color-ring: #1e3a5f;
--radius: 8px;
--space-1: 0.25rem;
--space-2: 0.5rem;
--space-3: 0.75rem;
--space-4: 1rem;
--space-6: 1.5rem;
--font: "Atkinson Hyperlegible", system-ui, sans-serif;
--text-sm: 0.875rem;
--text-base: 1rem;
--text-lg: 1.125rem;
--text-xl: 1.375rem;
--transition: 180ms ease;
```

Typography: Atkinson Hyperlegible (accessibility); no display font in controls.

## Pick labels

**Local:** Default, Spelling A, B, C, No difference, All sound wrong.

**Hosted:** add Stress marks (tuldik).