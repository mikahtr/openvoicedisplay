# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Setup, tests, lint

```
uv sync
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run mypy custom_components
node --test 'custom_components/openvoicedisplay/frontend/**/*.test.mjs'
```

All of it must pass before you open a pull request.

## English only in code

Identifiers, comments, docstrings, file names, tests and log messages are English. User-facing German (or any
other language) lives only in translation and text files. `tests/test_english_only.py` fails on German in
code. Read [docs/conventions.md](docs/conventions.md) before adding any text.

Where text lives: spoken answers and card labels in `custom_components/openvoicedisplay/texts/<lang>.json` and
`frontend/texts/<lang>.json` (`de`, `en`; fallback `en`), LLM prompts in `prompts/<lang>/`, Home Assistant UI text in
`translations/`.

## Sign-off (Developer Certificate of Origin)

There is no CLA. Every commit carries a `Signed-off-by` line, which states that you wrote the change or
have the right to submit it under the project's licence (the [DCO](https://developercertificate.org)):

```
git commit -s
```

Your contribution is licensed under the same terms as the project, the GNU Affero General Public License
v3.0 only (inbound = outbound). You keep your copyright.

## Third-party material

Do not add code, icons, fonts, sounds or images unless their licence is compatible with redistribution alongside
AGPL code (an open licence). New images must be openly licensed; say where you got each one. List every item in
`NOTICE` with its source and licence. Material under another licence stays under it and is not relicensed as AGPL,
as the default background photo (Unsplash License) shows.

## Security

Do not report vulnerabilities in issues or pull requests; see [SECURITY.md](SECURITY.md).
