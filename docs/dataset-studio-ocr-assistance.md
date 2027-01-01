# Should Dataset Studio suggest OCR text?

**No-go for adoption (FCT-294, DST-017).** Keep [manual transcription](dataset-studio-browser.md#transcribe-a-crop)
and explicit verification. A replay suggests fewer characters to type,
but even high-confidence readings silently change labels. We have no
human timing or independently reviewed accuracy results and no approval
for the model artifacts. This decision leaves SDK selection open.

## Paired replay

From the repository root with local CPython 3.13, run

```powershell
py -3.13 -I -B tools/dataset-studio/tests/measure_suggestions.py
```

The [replay](../tools/dataset-studio/tests/measure_suggestions.py) checks
the SHA-256 of the entire [published report](ocr-spike-evidence.json)
after CRLF to LF conversion. It accepts only FCT-57 revision 1, the
[original synthetic strings and observations](013-ocr-models.md#synthetic-corpus).
It reads no user media, renders no fonts and runs no inference. A changed
report requires a new provenance and results review before repinning.

Each arm uses the same 19 nonempty lines and one blank. Manual entry
starts empty. Assisted entry accepts an exact offer, rejects and retypes
the whole line on any discrepancy and types manually when OCR emits
nothing. Both empty outputs per run were abstentions, one missed Japanese
line and one blank. The blank still requires a human empty-string choice.
Counts use literal Unicode code points, including spaces.

| Windows x64 arm | Accepted | Rejected | No offer | Characters typed | Wrong offers with confidence ≥ 0.95 | Total warm inference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Manual | 0 | 0 | 20 | 172 | 0 | 0 ms |
| v3 replay | 11 | 7 | 2 | 63 | 2 | 390.1063 ms |
| v4 replay | 10 | 8 | 2 | 96 | 4 | 552.6631 ms |

An alternative that edits in place needs at least 16 or 17 single
code-point edits respectively, using [ADR 013's Levenshtein scores](013-ocr-models.md#measurements).
That bound ignores navigation and error discovery. For example, v3
omitted the space in `HP 128/160` at confidence 0.957. Both runs dropped
the space in `Lv. 50` above 0.98. v4 also added a trailing space to
`Team Preview`. Never use confidence to approve a label.

### Would this save time?

The final column sums the 20 recorded Windows warm calls in sequence.
Initialization adds about 321 or 351 ms per session. The probe excludes
preprocessing and decoding. With a hypothetical five code points per
second and a warm model, the 109 or 76 avoided characters leave about
1.07 or 0.73 seconds per crop for **all extra work** before breaking
even, computed as `(characters saved / 5 - warm seconds) / 20`.
That includes inspecting offers, accepting or rejecting, and any extra
review beyond the common manual checks. Actual typing, IME use, decision
time, latency overlap and anchoring errors are unknown.

The simulation knows every reference and detects every difference by
construction. It cannot estimate human error or prove faster verified
work. Four variants repeat one phrase. Still synthetic strips omit real
layouts, compression, motion and occlusion. The original probe provides
no independent annotation-quality evidence.

## Safety and ownership

The optional trial lives only under Studio tests. Its in-memory suggestion
stays separate from the draft until accepted or edited. Rejecting, missing
the model or receiving empty output leaves manual text intact. Skipping
the request bypasses recognition entirely. There is no Studio switch,
background model check, download, network path or release dependency.
[Regression tests](../tools/dataset-studio/tests/test_suggestions.py)
use a synthetic workspace with media and label evaluation permission.
They exercise the existing save and separate human verification operations.
An offer alone cannot verify a missing label. Accepted and corrected
text saves as pending. Run the [isolated Studio tests](../tools/dataset-studio/README.md#windows-x64-quick-start)
to repeat these checks.

The [inventory](../THIRD-PARTY.md#candidate-ocr-models) marks both
RapidOCR exports unapproved. The Apache-2.0 repository tag leaves weight,
embedded dictionary, conversion and training-data provenance unresolved.
Keep weights, dictionaries, fonts and runtime out of Studio. Require
[license review](../LICENSE-REVIEW.md) of exact artifacts, use and
distribution terms and notices before integration.

Before reconsidering, the owner must decide whether to authorize a
private offline pilot and set minimum time savings and an acceptable
verified error bound. Recheck [fixture rights](../fixtures/README.md#authorization-and-provenance)
and [current permissions](dataset-studio-provenance.md) for capture,
retention, annotation, media and label evaluation, expiry and revocation.
Check export and publication separately. Use independent references and
counterbalance manual and opt-in sessions across reviewers and comparable
unseen crops. Measure elapsed time through verification, exact errors,
exclusions and missed errors by language and layout. Require owner sign-off
on quality, time and licensing before adoption. Preserve default-off,
immediate opt-out and a working manual path without any model.
