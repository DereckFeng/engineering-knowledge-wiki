# Sources and attribution

The original application, plugin workflow, tests and synthetic example use the repository MIT license.

The two CODATA fixtures contain a single factual table row each. They attribute CODATA and NIST and carry the source URL, original line number, and SHA-256. The local fixture preserves the original selected line bytes.

| Fixture | Source | Line in downloaded text |
| --- | --- | --- |
| `codata-2014.txt` | [NIST 2014 CODATA adjustment](https://physics.nist.gov/cuu/Constants/ArchiveASCII/allascii_2014.txt) | 317 |
| `codata-2022.txt` | [NIST Fundamental Physical Constants](https://physics.nist.gov/cuu/Constants/Table/allascii.txt), 2022 adjustment as recorded | 334 |
| `trial.txt` | Original synthetic test fixture for this repository | 1–3 |

The private predecessor used [Knowledge Ingestion Pipeline](https://github.com/monolith/knowledge-ingestion-pipeline) for extraction and drew on [Anthropic's knowledge wiki example](https://github.com/anthropics/claude-quickstarts/tree/main/managed-agents/knowledge-wiki) for organization. This edition implements an independent JSON evidence ingestion interface. It distributes the original SQLite integration and local command, the attributed factual rows and the original fixture.
