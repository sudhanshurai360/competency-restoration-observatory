# Changelog

This dataset is versioned on Zenodo. The **concept DOI** always resolves to the
latest version; **each version** also gets its own immutable DOI for exact citation.
New versions are published as new GitHub releases (which Zenodo archives automatically).

## v1.0.0 — initial public release

**Coverage: Washington and Oregon** — the two states under federal 7-day
competency-restoration admission decrees with developed, source-verified series:

- **Washington** — *Trueblood v. DSHS*, No. C14-1178 (W.D. Wash.); a dense monthly
  panel (2018–2025) from the public *Trueblood* court-monitor reports.
- **Oregon** — *Oregon Advocacy Center v. Mink* / *Bowman*, No. 3:02-cv-00339 (D. Or.);
  a series assembled from the court-monitor and neutral-expert reports.

Includes the harmonized panel, per-state extractors, the re-execution gate
(`verify.py`), and the redistributed public source documents with per-file
provenance (stable landing page + SHA-256).

### Roadmap
Additional court-monitored / court-ordered states are maintained in development and
will be added in **future versions** as each is independently validated and its
source provenance confirmed. Adding a state publishes a new version under the same
concept DOI — earlier versions remain permanently citable and unchanged.
