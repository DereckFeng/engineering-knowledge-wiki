# v0.1.0 validation

The package was built as a pure-Python wheel and installed into a fresh Linux CPython 3.12.16 environment. Commands ran outside the repository. SQLite 3.53.1 reported integrity `ok`. Runtime imports work without KIP or the Anthropic SDK.

| Check | Observed result |
| --- | --- |
| Regression suite against installed wheel | 13 passed |
| Offline demo build | 3 candidates imported |
| Chinese alias query | Returned the current CODATA 2022 entry and source line 334 |
| Historical query | Returned both CODATA editions, with the 2014 item linked to source line 317 |
| Repeated demo run | 0 new claims |
| Wrong measurement | Synthetic `< 30%` rejected against the source's `< 3%` |
| Original evidence | Archive bytes recovered with the recorded SHA-256 |
| Export | Current claims, conditions and citations written in Markdown and JSONL |
| Plugin packaging | Marketplace entry, manifest version and skill path verified |
| Native Codex plugin | Installation attempted. The host's marketplace directory is read-only. In-host invocation remains unverified. |
| Windows and Python 3.11 | CI matrix configured. Local execution used Linux and Python 3.12. |

```bash
python -m unittest discover -s tests -v
engineering-wiki --db demo.sqlite demo
engineering-wiki --db demo.sqlite demo
engineering-wiki --db demo.sqlite query "斯蒂芬-玻尔兹曼常数" --include-candidates
engineering-wiki --db demo.sqlite query "Stefan Boltzmann" --include-candidates --history
engineering-wiki --db demo.sqlite status
```

The numerical fixtures check literal evidence and version handling. They do not measure retrieval performance on a broader corpus or validate the correctness of engineering decisions.
