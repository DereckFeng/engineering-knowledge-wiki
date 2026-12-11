# Evidence bundle schema

An evidence bundle consists of a JSON file and UTF-8 text files under the same directory. Start from [the synthetic example](../engineering_wiki/demo/trial.json). The source path is relative to the bundle. The SHA-256 is computed over the exact file bytes. An optional original SHA-256, original page and first original line record the relationship to a full source.

- The top-level schema is `1`. A stable `run_id` identifies the import. IDs support lowercase ASCII letters, digits, underscores, and hyphens.
- A claim has a statement, topic, and one or more citations. A citation identifies a source and one-based inclusive extract lines. The quote must match those entire lines. Multiple citations can carry the result and its scope separately.
- A condition identifies exact quoted text and a zero-based citation index. A measurement identifies the exact value, unit and qualifier string in its citation, such as `< 3%`. With a measurement, put the value in that field and use the statement as its name.
- `aliases` can include original-language and translated search terms. Aliases contribute to search ranking. They are never evidence for a claim.
- The mechanical check verifies anchors, structured quantities and supplied conditions. The producer of a bundle provides source mappings. Any inference, completeness judgment or review of the document's meaning requires a human reviewer.
- By default, claims are candidate records. The `--reviewed-by` flag records approval by an identified operator. A replacement for a reviewed source also requires an approval.
- Get the active digest with `status`. Pass `--supersedes SOURCE=SHA256` with the current digest to activate a new edition. A failed check or replacement rolls back its transaction.
