# ABC-based music PDF preprocessing format

This pipeline stores score content as ABC notation instead of MIDI, MidiTok, or REMI+ tokens.

## Score Flow

```text
score image
-> OMR backend
-> MusicXML
-> ABC notation
-> <SCORE_BLOCK> ... </SCORE_BLOCK>
```

The current OMR backend is Audiveris. The backend is wrapped behind an OMR abstraction so it can be replaced later without changing score serialization.

## Document Serialization

```text
<DOC>
<PAGE id="14">
<TEXT>
...
</TEXT>
<FIGURE_BLOCK>
<FIGURE>
path/to/image.png
</FIGURE>
<CAPTION>
Original caption text, or empty.
</CAPTION>
</FIGURE_BLOCK>
<SCORE_BLOCK>
<SCORE_IMAGE>
path/to/score_crop.png
</SCORE_IMAGE>
<EMBEDDED_TEXT>
Optional text printed inside the score/visual crop, such as note labels.
</EMBEDDED_TEXT>
<SCORE>
X:1
T:page_0014_score_000
M:4/4
L:1/8
K:C
C D E F | G A B c |
</SCORE>
<SCORE_SOURCE>
omr_musicxml_to_abc
</SCORE_SOURCE>
<CAPTION>
Original caption text, or empty.
</CAPTION>
</SCORE_BLOCK>
</PAGE>
</DOC>
```

## Rules

- General figures are always serialized as `<FIGURE_BLOCK>` containing one `<FIGURE>` and one `<CAPTION>`.
- Scores are always serialized as `<SCORE_BLOCK>` containing `<SCORE_IMAGE>`, optional `<EMBEDDED_TEXT>`, `<SCORE>`, `<SCORE_SOURCE>`, and `<CAPTION>`.
- `<SCORE_SOURCE>` records provenance, such as `omr_musicxml_to_abc` or `source_caption_explicit_middle_c`.
- Text printed inside a score/diagram crop is not emitted as normal `<TEXT>`; it is stored in `<EMBEDDED_TEXT>` and metadata `embedded_text`.
- When the serialized score crop is expanded for visual context, the exact OMR input crop may be stored separately in metadata as `omr_input_image`.
- Captions are never generated during preprocessing. If the source PDF has no caption, use an empty `<CAPTION></CAPTION>`.
- Source text near a score may be recorded as metadata such as `caption_source_text`, but it is not copied into `<CAPTION>` unless explicitly enabled after validation.
- Generated descriptions, if added later, must use a separate field such as `<GENERATED_DESCRIPTION>`.
- Preserve the original PDF reading order as much as possible.
- Tables remain textual Markdown inside `<TABLE>`.
- Extracted image regions are candidates, not final labels. Every image candidate must be classified as figure, score, or other before serialization.

## Initial Special Tokens

```text
<DOC> </DOC>
<PAGE> </PAGE>
<TITLE> </TITLE>
<TEXT> </TEXT>
<FIGURE_BLOCK> </FIGURE_BLOCK>
<FIGURE> </FIGURE>
<CAPTION> </CAPTION>
<TABLE> </TABLE>
<FORMULA> </FORMULA>
<SCORE_BLOCK> </SCORE_BLOCK>
<SCORE_IMAGE> </SCORE_IMAGE>
<EMBEDDED_TEXT> </EMBEDDED_TEXT>
<SCORE> </SCORE>
<SCORE_SOURCE> </SCORE_SOURCE>
```
