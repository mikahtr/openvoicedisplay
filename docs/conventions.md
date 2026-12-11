# Conventions

## Language policy: English only in code

The whole codebase is English: identifiers, module and file names, comments, docstrings, test names,
log messages, internal tool and argument names, option keys, stored data keys.

User-facing German (and any other language) is **content, not code**. It lives only in translation or
text resource files and is never hard-coded in `.py` or `.js`.

### Where text lives

| Kind of text | Where | Language chosen by |
| --- | --- | --- |
| Config flow, options flow, entity names, exceptions, service descriptions | `translations/de.json`, `translations/en.json` (HA standard; a custom integration has no `strings.json`) | HA user language |
| Spoken answers and notifications built at runtime (timers, reminders, tool results) | `texts/<lang>.json` (flat keys, `{placeholder}` templates), read through one helper `text(language, key, **values)` | Pipeline / intent language, else `hass.config.language`; fallback `en` |
| Card labels in the panel (weather conditions, rain sentence, weekday names, ...) | `frontend/texts/<lang>.json`, read by `frontend/cards/i18n.js` | Device option `language`, else HA language; fallback `en` |
| LLM prompts | `prompts/<lang>/<name>.txt` (placeholders `{name}`), display catalog `prompts/<lang>/display_catalog.json` | Pipeline language, fallback `en` (never `de`) |
| German-language parsing data (mail keywords, weekday and number words) | `texts/` or `lang/<lang>.json`, never inline regexes with German words | Language of the processed content |

Why five folders: each has a different reader and format. `translations/` is fixed by Home Assistant.
`texts/` holds flat sentence templates for `text()`. `lang/` holds structured parsing data (word lists,
regular expressions) that code reads as Python values. `prompts/` holds model prompts as plain files, so a
prompt change diffs cleanly. `frontend/texts/` is served to the browser, which cannot read the integration's
Python-side folders. `resources.py` merges `texts/`, `lang/` and `prompts/` across registered roots (an extension
uses the same layout), so they stay separate folders.

Rules:

- Keys are English, dotted, grouped by module: `timers.started`, `music.paused`, `cond.sunny`.
- Every key exists in `de` and `en` (a test checks key parity). A missing translation falls back to `en`.
- Code never builds a sentence by concatenating fragments; use one template per sentence.
- Plural, number and date formatting go through the language helper or `Intl`, not string tricks. Dates in text
  meant for the model (prompts, tool results) are ISO 8601 in every language, as in the memory module.

### How to add a string

1. Pick an English key in the module's namespace, e.g. `music.volume_set`.
2. Add the template to `texts/en.json` and `texts/de.json` (HA-managed UI text: both
   `translations/*.json`).
3. Use `text(language, "music.volume_set", level=40)` (Python) or `t('music.volume_set', {level: 40})` (JS).
4. Write the test against the key or the rendered text of a named language, not against a literal in code.

### What stays German by design

- The German translation files themselves and German LLM prompt files under `prompts/de/`
  (prompts are only changed together with a paid eval run). Every prompt exists in `de` and `en` with
  the same placeholders (`tests/test_prompt_languages.py`). A prompt never names a language, currency,
  unit system, number format or example place: use placeholders filled from Home Assistant
  (`{language}`, `{currency}`, `{units}`, `{country}`, `{wiki_language}`) or say "as in the answer".
  Structured answer keys are English in every language.
- German test data that has to be German to test something (mail bodies, spoken input). Put it into
  `tests/fixtures/` or mark the line with `# german-ok` (`// german-ok` in JS).
- Nothing else. Code, comments, docstrings and identifiers are never German.

### Enforcement

`tests/test_english_only.py` (helper: `tests/english_check.py`) scans `.py`, `.js` and `.mjs` files
(plus file names) outside translation, fixture and vendor directories for umlauts, the sharp s and a list
of common German words.

- Any German found fails the test; there is no allowlist. `uv run python tests/english_check.py` prints the
  per-module inventory.
- The word list is a heuristic. Extend `GERMAN_WORDS` for new words that slip through; use `german-ok`
  only for intentional German test data.

## Architecture principles

Every plan and review checks new work against these.

- **General before specific.** Solve the general case once and derive the feature from it. A second copy of logic
  is a defect: move it to the one place both users can reach.
- **Modules are building blocks.** Every module is optional and builds only on the core, never on another optional
  module. Users switch on what they want.
- **Quality where the data exists.** When a module has better data, it offers it through a core slot (provider hook),
  and the core uses the best registered source with a working fallback. Example: the core `fetch_events` uses the
  events of a richer source an extension registered (with the iCal URL), and HA calendar entities otherwise.
- **Lean core.** Only things with at least two users (or a clear general purpose) go into the core. Nothing that only
  one module needs.
- **Established systems first.** Before fixing behaviour in the voice pipeline, device or display,
  look at how established systems solve it (Alexa, Google, Siri, HA Voice, OVOS, …). Measure our own chain against a
  reference, then build the fix as a general, configurable building block that also works for other satellites and for
  other users, on the most efficient path (little code, low
  running cost). No one-off tuning that only hides a symptom.
- **External services in one place.** Non-AI web services (today Tavily) live in
  `external/` with shared auth, quota and usage reporting. AI providers go through `ai/provider.py`.
- **Clean code.**
  - Code stays simple enough to read without the history.
  - Names say what a thing is or does.
  - Functions are small and do one thing.
  - No abstraction without a second user.
  - Comments only where the code cannot say it (why, not what), and short.
  - Use no more code than the behaviour needs.
