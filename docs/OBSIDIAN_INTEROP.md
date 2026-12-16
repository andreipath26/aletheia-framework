# Obsidian interoperability

Aletheia reads vault files directly from disk. Obsidian does not need to be
installed or running, and the vault remains the user's source of truth.

## Supported inputs

- Markdown and plain-text notes, including YAML frontmatter, tags, aliases,
  wikilink/embed references, and headings.
- Obsidian `%%` comments are omitted from indexed Markdown text.
- HTML files are reduced to visible text while retaining approximate source
  line locations.
- JSON Canvas files are indexed as JSON text. Aletheia can also export the
  Markdown wikilink graph as a standards-compatible `.canvas` file.
- Obsidian Web Clipper output and notes produced by Obsidian Importer are
  ingested when saved inside the indexed folder. Source URL metadata from
  `source`, `source_url`, or `url` frontmatter fields is carried into citations.

Obsidian's Web Clipper can be configured to save into the indexed folder.
Importer remains an independent migration step: convert/export the desired
vault, then point Aletheia at the resulting files. Aletheia does not log in to
third-party note services or fetch web pages itself.

## JSON Canvas export

`aletheia canvas <notes-dir> --output <file.canvas> --key <operator.key> --audit <audit.jsonl>`
creates file nodes for Markdown notes and edges for resolved wikilinks. The
export is deterministic for the same indexed file set and is recorded by hash
in the audit chain. Unresolved links are omitted from the Canvas graph; their
source references remain in the indexed metadata.

## Saved Bases views

`aletheia view <base-file> <notes-dir> [--name <view>] --key <operator.key> --audit <audit.jsonl>`
supports table, list, and card views with note properties, file properties,
filters, sorting, and limits. Filters use a restricted expression parser for
boolean logic, comparisons, `file.hasTag()` and `file.inFolder()`.

Formula expressions, arbitrary function calls, and summary calculations are
not executed. A formula reference causes an explicit error. This boundary keeps
Base files as data rather than executable code.

## Markdown templates

`aletheia render <template.md> <data.json> --output <note.md> --key <operator.key> --audit <audit.jsonl>`
supports scalar `$name` placeholders using Python's standard-library
`string.Template`. It does not evaluate expressions, import modules, or execute
scripts. Missing placeholders fail the command instead of silently producing
partial output.

## Reuse and licensing

The implementation targets open formats and reads output files from the
MIT-licensed Obsidian Web Clipper and Importer. It does not embed either
application, copy Obsidian's proprietary core, or depend on the `UNLICENSED`
Obsidian Headless client. JSON Canvas is an open, MIT-licensed format. The
separate Knap template package is not bundled because Aletheia is a Python
application and the restricted native placeholder renderer meets this use case
without introducing a Node runtime.
