# Fixtures

Start with original synthetic cases. Use the same ordered frames and expected
observations for Live and Batch where applicable. Follow the [offline module
boundaries](../docs/architecture.md). Collection happens outside the SDK.

## Authorization and provenance

Before collection, confirm permission to capture, retain, annotate and test
the material. Check publication rights separately for media and derivatives
(including transcripts and labels). Public visibility alone grants no approval.
If permission is missing, disputed or expired, stop use and resolve it with
the rights holder. Follow the [license review](../LICENSE-REVIEW.md) and
record third-party material in the [inventory](../THIRD-PARTY.md) before inclusion.

Keep a record alongside each case with a stable ID and revision, source or
generator and seed, contributor reference, date, game version, input checksum,
transformations, coverage tags and annotation revision. Record the reviewer,
decision date, permission scope, evidence reference, expiry and notices.
Keep identifying evidence private. Recheck rights and labels on each revision.

## Consent and redaction

Obtain documented consent covering the intended use from identifiable
participants before recording. Prefer controlled sessions with aliases.
Strip audio and metadata, mask names, IDs, chat and notifications across
all frames, then inspect the export, labels and logs for leaks. Mark masked
regions as redacted. Reject cases that cannot be sanitized. On withdrawal,
stop use, remove affected copies and derivatives under your control and
notify maintainers to withdraw affected releases.

## Non-redistributable fixtures

For local testing only, keep authorized restricted inputs and all derivatives
outside the checkout in access-controlled storage. Delete them when permission
or retention ends. Exclude them from Git, tickets, CI, caches and packages.
Never upload automatically. Provide a synthetic regression case for CI.
Skip an unavailable optional local case and report its ID. Reject unreadable,
empty or corrupt inputs and inconsistent labels before scoring. Count neither
skips nor rejections as passes.

## Coverage

Track counts by language, layout and battle phase. Start with one clean
synthetic baseline, then vary one dimension at a time. Record gaps explicitly.

| Dimension | Initial sampling targets |
| --- | --- |
| Language | English and Japanese UI, mixed scripts, unreadable text |
| Layout | 1280x720 and 1920x1080, letterboxing, cropped or obscured HUD |
| Battle | Singles and doubles, preview, selection, action, switch, faint, result |

Include a non-battle negative and transitions with repeated or dropped frames.
These targets imply no language or format support guarantee.

## Annotation conventions

Index frames from zero in presentation order. Use integer milliseconds from
clip start and half-open intervals. Record regions in decoded pixels from
the top left as [left, top, right, bottom), excluding right and bottom.
Keep visible text verbatim, including whitespace, separate from interpretation.
Preserve observed confidence when available. Use `unknown` for unavailable
values and record why. Use an empty observation list for confirmed absence.
Have another reviewer replay boundaries and resolve disagreements or retain
the uncertainty. Never reconstruct hidden text.

Synthetic annotation example for the first 40 ms of a 1280x720 English
singles selection screen with an ambiguous label and no confidence reading.
This illustrates review notes and defines no SDK wire format.

```json
{"id":"synthetic-selection-01","frame":0,"start_ms":0,"end_ms":40,
 "region":[0,0,160,40],"raw":"Go? ","interpretation":"unknown","confidence":"unknown"}
```

## Verification

Run `python tests/check_structure.py` and `python -B -m unittest discover -s tests`
from the repository root. CI checks guide links, sections and the example.
Review permissions, privacy and coverage manually before accepting a case.
