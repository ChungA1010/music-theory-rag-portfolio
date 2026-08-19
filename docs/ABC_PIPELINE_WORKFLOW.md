# ABC 파이프라인 작동 설명

이 문서는 현재 PDF 전처리 파이프라인이 어떻게 작동하는지 설명한다.

구현 파일:

```text
preprocess.py
```

현재 출력 폴더:

```text
02paper_preprocessed.abc/
```

## 전체 흐름

```text
02paper.pdf
-> PDF 페이지를 이미지로 렌더링
-> PDF 원문 텍스트 블록 추출
-> 악보 영역 탐지
-> 악보 이미지 crop 생성
-> OMR 입력용 이미지 정규화
-> OMR 실행
-> MusicXML 생성
-> MusicXML을 ABC notation으로 변환
-> 악보 주변/내부 annotation 추출
-> 실제 PDF caption 연결
-> table / 일반 figure 추출
-> score, figure, table 영역을 제외하고 본문 text 추출
-> 원래 PDF reading order 재구성
-> <DOC> ... </DOC> 형태로 최종 직렬화
```

악보만 따로 보면 목표 흐름은 다음과 같다.

```text
악보 이미지
-> OMR
-> MusicXML
-> ABC notation
-> <SCORE_BLOCK>
```

기존의 MIDI / MidiTok / REMI+ 경로는 사용하지 않는다.

## 각 흐름별 실제 결과 예시

아래 예시는 현재 `02paper_preprocessed.abc/`에 생성된 page 109 결과를 기준으로 한다.

### 1. PDF 페이지를 이미지로 렌더링

입력:

```text
02paper.pdf page 109
```

결과:

```text
02paper_preprocessed.abc/pages/page_0109.png
```

의미:

- PDF 한 페이지를 이미지로 만든다.
- 이후 score crop, figure crop, debug image를 만들 때 이 이미지를 기준으로 사용한다.

### 2. PDF 원문 텍스트 블록 추출

결과는 bbox가 붙은 raw text block이다.

예:

```json
{
  "bbox_pdf": [151.57899475097656, 490.6912536621094, 487.16619873046875, 500.65386962890625],
  "text": "The i–VII–VI–VII progression can also be rotated to become VI–VII–i–VII."
}
```

의미:

- 아직 최종 `<TEXT>`가 아니다.
- score, figure, table 영역과 겹치는 텍스트는 나중에 제외되거나 annotation/caption으로 재분류된다.

### 3. 악보 영역 탐지

page 109에서는 score 2개가 탐지되었다.

예:

```text
page_0109_score_000 bbox_pdf=[125.28, 54.0, 486.24, 116.88]
page_0109_score_001 bbox_pdf=[125.28, 272.07379150390625, 485.76, 335.76]
```

debug 결과:

```text
02paper_preprocessed.abc/debug/page_0109_scores.png
```

의미:

- PDF page에서 악보처럼 보이는 시각 영역을 찾는다.
- 이 단계에서 일반 figure와 score를 분리하는 기반이 만들어진다.

### 4. 악보 이미지 crop 생성

최종 학습용 score crop:

```text
02paper_preprocessed.abc/scores/page_0109_score_001.png
```

OMR 입력용 crop:

```text
02paper_preprocessed.abc/omr_inputs/page_0109_score_001.png
```

의미:

- `scores/` 이미지는 최종 `<SCORE_IMAGE>`에 들어간다.
- `omr_inputs/` 이미지는 Audiveris에 넣기 위해 더 깔끔하게 정규화한 이미지다.

### 5. OMR 입력용 이미지 정규화

결과:

```text
02paper_preprocessed.abc/omr_inputs/page_0109_score_001.png
```

의미:

- staff와 note를 OMR이 읽기 좋은 형태로 만든다.
- 최종 학습용 crop과 OMR 입력 crop은 다를 수 있다.

### 6. OMR 실행

결과:

```text
02paper_preprocessed.abc/omr/page_0109_score_001/attempt_1/page_0109_score_001.mxl
02paper_preprocessed.abc/omr/page_0109_score_001/attempt_1/page_0109_score_001.omr
02paper_preprocessed.abc/omr/page_0109_score_001/attempt_1/page_0109_score_001-20260813T1208.log
```

의미:

- Audiveris가 OMR을 실행한다.
- MusicXML 계열 결과와 Audiveris project/log가 저장된다.

### 7. MusicXML 생성

결과 파일:

```text
02paper_preprocessed.abc/omr/page_0109_score_001/attempt_1/page_0109_score_001.mxl
```

의미:

- OMR 결과가 MusicXML 계열 파일로 저장된다.
- 다음 단계에서 이 파일을 ABC notation으로 변환한다.

### 8. MusicXML을 ABC notation으로 변환

결과 파일:

```text
02paper_preprocessed.abc/abc/page_0109_score_001.abc
```

내용 예:

```text
X:1
T:page_0109_score_001
M:4/4
L:1/8
K:Eb
C C C C C C C C | _B, _B, _B, _B, _B, _B, _B, _B, |
_A, _A, _A, _A, _A, _A, _A, _A, | _A, _A, _A, _A, _B, _B, _B, _B, |
```

최종 직렬화에서는 이 내용이 `<SCORE>` 안에 들어간다.

### 9. 악보 주변/내부 annotation 추출

page 109의 두 번째 score annotation:

```text
<SCORE_ANNOTATIONS>
<ANNOTATION type="harmony_chords" bbox="177,0,907,325">
Cm Bb Ab Bb
</ANNOTATION>
<ANNOTATION type="harmony" bbox="139,748,911,919">
c: i VII VI VII
</ANNOTATION>
</SCORE_ANNOTATIONS>
```

의미:

- staff 위 chord symbol은 `harmony_chords`로 저장된다.
- roman numeral 분석은 `harmony`로 저장된다.
- bbox는 score annotation context 기준 상대 좌표다.

### 10. 실제 PDF caption 연결

page 109의 두 번째 score caption:

```text
<CAPTION>
Figure 9.8.2 Adele Adkins and Paul Epworth, “Rolling In The Deep” (chords and bass line only) (2010)
</CAPTION>
```

의미:

- PDF에 실제로 존재하는 caption만 들어간다.
- caption이 없으면 `<CAPTION></CAPTION>`으로 비운다.
- 주변 설명문을 caption으로 복사하지 않는다.

### 11. table / 일반 figure 추출

page 109에서는 table은 없고, 일반 figure 1개가 추출되었다.

figure 결과:

```text
02paper_preprocessed.abc/diagrams/page_0109_diagram_caption_000.png
```

직렬화 결과:

```text
<FIGURE_BLOCK>
<FIGURE>
02paper_preprocessed.abc/diagrams/page_0109_diagram_caption_000.png
</FIGURE>
<CAPTION>
Figure 9.8.3 The i–VII–VI–VII progression rotating to VI–VII–i–VII
</CAPTION>
</FIGURE_BLOCK>
```

table이 있는 경우에는 다음 형태로 저장된다.

```text
<TABLE>
| ... | ... |
| --- | --- |
| ... | ... |
</TABLE>
```

### 12. score, figure, table 영역을 제외하고 본문 text 추출

결과 파일:

```text
02paper_preprocessed.abc/text/page_0109.txt
```

내용 예:

```text
The i–VII–VI–VII progression can also be rotated to become VI–VII–i–VII.

In some cases, the fourth chord is eliminated. In that case, VI–VII–i–VII becomes VI–VII–i–i, as in the following examples.
```

의미:

- score crop 안의 chord label이나 roman numeral은 본문 text로 중복 저장하지 않는다.
- 일반 설명문만 `<TEXT>`로 남긴다.

### 13. 원래 PDF reading order 재구성

page 109의 `content_order` 결과:

```text
music_score
music_score
text
diagram
text
```

의미:

- PDF에서 보이는 순서를 최대한 보존한다.
- 최종 serializer는 이 순서대로 `<SCORE_BLOCK>`, `<TEXT>`, `<FIGURE_BLOCK>`을 출력한다.

### 14. `<DOC> ... </DOC>` 형태로 최종 직렬화

최종 파일:

```text
02paper_preprocessed.abc/02paper_full_preprocessed.txt
```

page 109 최종 출력 예:

```text
<PAGE id="109">
<SCORE_BLOCK>
<SCORE_IMAGE>
02paper_preprocessed.abc/scores/page_0109_score_001.png
</SCORE_IMAGE>
<SCORE_ANNOTATIONS>
<ANNOTATION type="harmony_chords" bbox="177,0,907,325">
Cm Bb Ab Bb
</ANNOTATION>
<ANNOTATION type="harmony" bbox="139,748,911,919">
c: i VII VI VII
</ANNOTATION>
</SCORE_ANNOTATIONS>
<SCORE>
X:1
T:page_0109_score_001
M:4/4
L:1/8
K:Eb
C C C C C C C C | _B, _B, _B, _B, _B, _B, _B, _B, |
_A, _A, _A, _A, _A, _A, _A, _A, | _A, _A, _A, _A, _B, _B, _B, _B, |
</SCORE>
<SCORE_SOURCE>
omr_musicxml_to_abc
</SCORE_SOURCE>
<CAPTION>
Figure 9.8.2 Adele Adkins and Paul Epworth, “Rolling In The Deep” (chords and bass line only) (2010)
</CAPTION>
</SCORE_BLOCK>
</PAGE>
```

## 실행 방법

기본 PDF를 전체 실행:

```bash
python preprocess.py --pdf 02paper.pdf
```

특정 페이지만 실행:

```bash
python preprocess.py --pdf 02paper.pdf --pages 82,109,448
```

연속 범위 실행:

```bash
python preprocess.py --pdf 02paper.pdf --pages 100-125
```

출력 폴더까지 직접 지정:

```bash
python preprocess.py --pdf 02paper.pdf --pages 100-125 --output 02paper_preprocessed.abc
```

기존 출력 폴더를 지우지 않고 실행:

```bash
python preprocess.py --pdf 02paper.pdf --pages 109 --no-reset
```

기본값에서는 실행할 때마다 출력 폴더를 초기화한다.

출력 폴더를 지정하지 않으면 PDF 이름을 기준으로 자동 생성된다.

```text
02paper.pdf -> 02paper_preprocessed.abc/
03paper.pdf -> 03paper_preprocessed.abc/
```

## 메인 함수

메인 진입점:

```python
process_pdf(page_numbers=None, reset_outputs=True)
```

주요 동작:

- 입력 PDF가 존재하는지 확인한다.
- OMR backend 실행 파일이 존재하는지 확인한다.
- 기본값에서는 출력 폴더를 초기화한다.
- 전체 페이지 또는 지정한 페이지만 처리한다.
- 페이지별 metadata와 최종 병합 텍스트를 저장한다.

## 0단계. 설정 및 출력 폴더 초기화

`preprocess.py` 상단의 설정값을 사용한다.

주요 설정:

- 입력 PDF 경로
- 출력 폴더
- 처리 페이지 범위
- 페이지 렌더링 scale
- OMR backend 경로
- 출력 하위 폴더
- tokenizer special token 목록

기본 출력 폴더:

```text
02paper_preprocessed.abc/
```

주요 하위 폴더:

```text
pages/        PDF 페이지 전체 렌더링 이미지
scores/       최종 <SCORE_IMAGE>에 들어가는 악보 crop
omr_inputs/   OMR에 실제로 넣는 정규화된 악보 이미지
omr/          Audiveris OMR 결과 폴더
abc/          score별 ABC notation 파일
diagrams/     일반 figure / diagram crop
tables/       table 관련 산출물
text/         page별 clean body text
metadata/     page별 JSON metadata
debug/        score 탐지 확인용 debug 이미지
```

## 1단계. 페이지 렌더링

함수:

```python
render_page(page, page_number)
```

역할:

- PDF의 각 페이지를 PNG 이미지로 변환한다.
- 이후 score crop, figure crop, debug image 생성에 사용한다.

출력 예:

```text
02paper_preprocessed.abc/pages/page_0109.png
```

## 2단계. 원문 텍스트 블록 추출

함수:

```python
extract_raw_text_blocks(page)
```

역할:

- PDF에서 텍스트 블록과 bbox를 추출한다.
- caption 탐지, annotation 탐지, figure 제외, reading order 복원에 사용한다.

주의할 점:

- 여기서 나온 raw text가 그대로 최종 `<TEXT>`가 되는 것은 아니다.
- score, table, figure 영역을 제외한 뒤 clean text로 다시 정리된다.

## 3단계. 악보 영역 탐지

메인 함수:

```python
process_scores(page, page_image_path, page_number, raw_text_blocks)
```

대략적인 흐름:

```text
staff처럼 보이는 horizontal line 탐지
-> raw score region 생성
-> music glyph 기반 score block 탐지
-> fragmented score region 병합
-> 큰 region을 vertical gap 기준으로 분할
-> caption / separator / source label 기준으로 crop 보정
```

주요 helper 함수:

```python
detect_horizontal_lines(...)
build_raw_score_regions(...)
build_music_glyph_score_regions(...)
merge_score_regions(...)
merge_fragmented_score_regions(...)
split_score_region_on_vertical_gaps(...)
trim_score_region_before_caption(...)
trim_score_region_after_preceding_text(...)
trim_score_region_before_separator(...)
```

목표:

- 실제 악보 영역을 찾는다.
- 모든 image candidate를 무조건 figure로 처리하지 않는다.
- 악보와 일반 diagram을 분리한다.
- worksheet의 answer blank, QR code, YouTube icon, source label, caption이 악보 crop에 섞이지 않도록 줄인다.

## 4단계. 악보 crop 생성

악보 이미지는 두 종류로 나뉜다.

```text
scores/      최종 학습 데이터의 <SCORE_IMAGE>
omr_inputs/  OMR에 넣는 정규화 이미지
```

이렇게 분리하는 이유:

- 최종 score crop은 chord label, roman numeral, dynamics, analysis text 같은 시각 문맥을 포함할 수 있다.
- OMR input은 Audiveris가 읽기 쉽도록 더 깔끔한 악보 중심 이미지여야 한다.

출력 예:

```text
02paper_preprocessed.abc/scores/page_0109_score_001.png
02paper_preprocessed.abc/omr_inputs/page_0109_score_001.png
```

## 5단계. OMR 실행

함수:

```python
run_omr(...)
```

현재 OMR backend:

```text
Audiveris
```

역할:

- `omr_inputs/`의 이미지를 Audiveris에 넣는다.
- MusicXML 결과를 생성한다.
- 결과는 `omr/` 아래에 저장된다.

출력 예:

```text
02paper_preprocessed.abc/omr/page_0109_score_001/
```

중요한 설계:

- Audiveris는 현재 사용 중인 backend일 뿐이다.
- 최종 데이터 포맷은 `score image + ABC + metadata`이므로, 나중에 다른 OMR로 교체할 수 있다.

## 6단계. MusicXML을 ABC notation으로 변환

주요 함수:

```python
musicxml_to_abc(...)
fallback_musicxml_to_abc(...)
```

역할:

- OMR이 만든 MusicXML을 ABC notation으로 변환한다.
- score별 `.abc` 파일을 저장한다.
- 최종 `<SCORE>` 안에 ABC notation을 넣는다.

출력 예:

```text
02paper_preprocessed.abc/abc/page_0109_score_001.abc
```

대표적인 `<SCORE_SOURCE>` 값:

```text
omr_musicxml_to_abc
omr_musicxml_xml_fallback_to_abc
source_caption_explicit_middle_c
empty string
```

의미:

| 값 | 의미 |
| --- | --- |
| `omr_musicxml_to_abc` | OMR이 만든 MusicXML을 정상적으로 ABC로 변환 |
| `omr_musicxml_xml_fallback_to_abc` | MusicXML 일반 변환이 불안정해서 XML-level fallback으로 ABC 생성 |
| `source_caption_explicit_middle_c` | source caption 등을 이용해 명확한 middle C 예제를 fallback 생성 |
| empty string | ABC 생성에 실패했거나 source가 확정되지 않음 |

`unresolved_abc_conversion_failed`, `unresolved_omr_failed`, `omr_unverified_exercise_score`는 source가 아니라 review/status 계열 값이다.

## 7단계. 짧은 악보 fallback

함수:

```python
apply_short_score_abc_fallbacks(scores)
infer_short_score_abc_from_caption(score)
build_middle_c_abc(...)
write_short_score_abc(...)
```

역할:

- OMR이 잘 못 읽는 매우 짧은 교육용 예제를 보완한다.
- 예: treble / bass / alto / tenor clef의 middle C 예제.

주의:

- 확실하게 추론 가능한 경우에만 fallback을 사용해야 한다.
- 애매하면 임의 생성하지 않고 review 대상으로 남기는 편이 낫다.

## 8단계. 악보 caption 연결

함수:

```python
attach_score_captions(scores, raw_text_blocks)
caption_belongs_to_score(...)
```

역할:

- PDF에 실제로 존재하는 caption을 score에 연결한다.
- 최종 `<CAPTION>`에는 원본 PDF caption만 들어간다.

caption 규칙:

- PDF에 실제 caption이 있으면 원문 그대로 넣는다.
- PDF에 caption이 없으면 `<CAPTION></CAPTION>`으로 비워둔다.
- 주변 설명문을 caption으로 복사하지 않는다.
- AI가 생성한 설명을 caption에 넣지 않는다.

## 9단계. 악보 시각 문맥 및 annotation 추출

메인 함수:

```python
update_score_visual_contexts(page, page_image_path, scores, raw_text_blocks)
```

역할:

- 악보 crop 주변의 시각 문맥을 확인한다.
- 악보와 시각적으로 연결된 텍스트를 찾는다.
- chord label, roman numeral, dynamics, analysis text 등을 `<SCORE_ANNOTATIONS>`로 저장한다.

직렬화 예:

```text
<SCORE_ANNOTATIONS>
<ANNOTATION type="harmony_chords" bbox="177,0,907,325">
Cm Bb Ab Bb
</ANNOTATION>
<ANNOTATION type="harmony" bbox="139,748,911,919">
c: i VII VI VII
</ANNOTATION>
</SCORE_ANNOTATIONS>
```

`bbox`는 score annotation context 기준의 상대 좌표이며 `0-1000` 범위로 정규화된다.

annotation type 예:

```text
harmony_chords
harmony
intervals
dynamics
expression
part_label
species
motive
analysis
embedded_text
```

최근 chord label 처리에서 지원하는 예:

```text
Cm Bb Ab Bb
C6 Cm6 C(add9) Cm(add9) C6/9 Cm6/9
C7 C9 C9(#11) C9(13) C13(#11)
CΔ7 CΔ9 CΔ9(#11) CΔ13(#11)
Cm7(b5) Cm9(b5) Cm11(b5)
```

## 10단계. annotation 재배정 및 중복 제거

함수:

```python
dedupe_score_annotations(scores)
annotation_score_rank(annotation, score)
prune_redundant_harmony_chord_annotations(annotations)
```

역할:

- 하나의 annotation이 여러 score에 중복으로 붙는 것을 줄인다.
- 각 annotation을 가장 적절한 score에 배정한다.
- 완전한 chord row가 이미 있을 때 부분 chord row를 제거한다.

예:

```text
C7 C9 C9(#11) C9(13) C13(#11)
```

위 row가 있으면 아래 같은 부분 중복 row는 제거한다.

```text
C9 C9(#11) C9(13)
```

## 11단계. 최종 score context crop 생성

함수:

```python
finalize_score_context_crops(page, page_image_path, scores, raw_text_blocks)
```

역할:

- 최종 `<SCORE_IMAGE>`에 들어갈 score crop을 만든다.
- 필요한 경우 chord label, roman numeral, dynamics 등 시각 문맥을 포함한다.
- 너무 넓게 잡혀서 다른 악보, source label, caption, QR code, worksheet blank가 섞이지 않도록 보정한다.

출력 예:

```text
02paper_preprocessed.abc/scores/page_0448_score_002.png
```

## 12단계. review flag

함수:

```python
mark_exercise_scores_for_review(scores, raw_text_blocks)
mark_unresolved_scores(scores)
```

역할:

- ABC가 생성되었지만 신뢰도가 낮은 score에 review flag를 붙인다.
- 특히 worksheet / exercise 형태의 score에서 사용한다.

직렬화 예:

```text
<SCORE_REVIEW>
omr_unverified_exercise_score
</SCORE_REVIEW>
```

## 13단계. table 추출

함수:

```python
extract_tables(plumber_page, page, page_number, score_boxes)
```

역할:

- PDF table을 추출한다.
- 이미 score로 잡힌 영역은 제외한다.
- 최종 데이터에서는 Markdown table 형태로 `<TABLE>`에 넣는다.

직렬화 예:

```text
<TABLE>
| ... | ... |
| --- | --- |
| ... | ... |
</TABLE>
```

## 14단계. diagram / 일반 figure 추출

함수:

```python
extract_diagrams(...)
```

역할:

- 악보가 아닌 일반 시각 요소를 추출한다.
- score, table, score caption, 기타 제외 영역과 겹치지 않게 한다.
- 최종 데이터에서는 `<FIGURE_BLOCK>`으로 저장한다.

직렬화 예:

```text
<FIGURE_BLOCK>
<FIGURE>
02paper_preprocessed.abc/diagrams/page_0109_diagram_caption_000.png
</FIGURE>
<CAPTION>
Figure ...
</CAPTION>
</FIGURE_BLOCK>
```

중요한 규칙:

- PDF에서 image 후보로 나왔다고 해서 자동으로 figure가 아니다.
- 악보는 반드시 `<SCORE_BLOCK>`으로 가야 한다.

## 15단계. clean text 추출

함수:

```python
extract_text_blocks(page, excluded_boxes)
```

역할:

- score, score caption, table, diagram 영역을 제외하고 본문 text를 추출한다.
- 악보 annotation text가 본문 `<TEXT>`로 중복 저장되는 것을 줄인다.

출력 예:

```text
02paper_preprocessed.abc/text/page_0109.txt
```

정리 규칙:

- 일반 설명문은 `<TEXT>`에 둔다.
- 악보 crop 안이나 주변에 붙은 분석 텍스트는 `<SCORE_ANNOTATIONS>`에 둔다.
- 실제 figure/score caption은 `<CAPTION>`에 둔다.

## 16단계. reading order 재구성

함수:

```python
build_content_order(text_blocks, tables, output_scores, diagrams)
```

역할:

- 한 페이지 안의 요소들을 원래 PDF 순서에 가깝게 재배열한다.

대상 요소:

```text
text
table
music_score
diagram
```

최종 serializer는 이 `content_order`를 따라간다.

## 17단계. page metadata 저장

각 페이지마다 JSON metadata를 저장한다.

예:

```text
02paper_preprocessed.abc/metadata/page_0109.json
```

metadata에 들어가는 주요 값:

```text
document
page
text
text_blocks
scores
tables
diagrams
content_order
source_page_image
```

이 파일은 디버깅과 이후 VLM 학습 포맷 변환에 중요하다.

## 18단계. 최종 직렬화

함수:

```python
build_final_text(dataset)
```

역할:

- page별 dataset을 최종 XML-like text로 변환한다.
- 하나의 병합 텍스트 파일로 저장한다.

최종 파일:

```text
02paper_preprocessed.abc/02paper_full_preprocessed.txt
```

전체 구조:

```text
<DOC>
<PAGE id="...">
...
</PAGE>
</DOC>
```

score 구조:

```text
<SCORE_BLOCK>
<SCORE_IMAGE>
...
</SCORE_IMAGE>
<SCORE_ANNOTATIONS>
...
</SCORE_ANNOTATIONS>
<SCORE>
...
</SCORE>
<SCORE_SOURCE>
...
</SCORE_SOURCE>
<SCORE_REVIEW>
...
</SCORE_REVIEW>
<CAPTION>
...
</CAPTION>
</SCORE_BLOCK>
```

`<SCORE_ANNOTATIONS>`와 `<SCORE_REVIEW>`는 해당 내용이 있을 때만 출력된다.

## 19단계. 최종 dataset 파일

처리 완료 후 생성되는 주요 파일:

```text
02paper_preprocessed.abc/dataset.json
02paper_preprocessed.abc/dataset.jsonl
02paper_preprocessed.abc/02paper_full_preprocessed.txt
02paper_preprocessed.abc/special_tokens.json
```

각 파일의 역할:

| 파일 | 역할 |
| --- | --- |
| `dataset.json` | 전체 page dataset을 JSON 배열로 저장 |
| `dataset.jsonl` | page 단위 JSONL |
| `02paper_full_preprocessed.txt` | 최종 학습용 serialized text |
| `special_tokens.json` | tokenizer special token 목록 |

## 검증용 출력

검증용으로 다음 파일을 확인할 수 있다.

```text
02paper_preprocessed.abc/validation_sample.txt
02paper_preprocessed.abc/validation_summary.json
```

score 탐지 상태는 debug 이미지로 확인한다.

```text
02paper_preprocessed.abc/debug/
```

예:

```text
02paper_preprocessed.abc/debug/page_0448_scores.png
```

## 현재 파이프라인의 보장 사항

현재 파이프라인은 다음 규칙을 지키는 방향으로 설계되어 있다.

1. PDF의 reading order를 최대한 보존한다.
2. 악보와 일반 figure를 분리한다.
3. 일반 그림은 `<FIGURE_BLOCK>`으로 저장한다.
4. 악보는 `<SCORE_BLOCK>`으로 저장한다.
5. score image, ABC notation, source, annotation, review flag, caption을 같은 score block 안에 묶는다.
6. caption은 생성하지 않는다.
7. 본문 설명문을 caption으로 복사하지 않는다.
8. 악보에 시각적으로 붙은 텍스트는 `<SCORE_ANNOTATIONS>`에 저장한다.
9. OMR 입력 crop과 최종 학습 crop은 분리할 수 있다.
10. 신뢰도가 낮은 exercise score는 `<SCORE_REVIEW>`로 표시할 수 있다.

## 현재 한계

### OMR 정확도

Audiveris는 다음 상황에서 오인식할 수 있다.

- dense chord
- 아주 짧은 악보 예제
- worksheet 스타일 snippet
- arrow, label, QR code, YouTube icon이 섞인 예제
- 교육용 diagram에 가까운 악보

crop과 annotation은 개선할 수 있지만, OMR backend가 잘못된 MusicXML을 만들면 ABC도 틀릴 수 있다.

### ABC notation의 역할

ABC는 note, chord, voice, measure 표현에는 유용하지만, 모든 교육용 분석 표시를 ABC 안에 넣는 것은 적절하지 않다.

예를 들어 다음 요소는 `<SCORE>`가 아니라 `<SCORE_ANNOTATIONS>`에 두는 것이 좋다.

```text
sus.
sync.
large leap
same melodic pattern
roman numerals
chord labels
```

### bbox의 역할

`bbox`는 순수 text-only 학습에는 필수는 아니다.

하지만 VLM 학습으로 변환할 때는 annotation이 score image의 어느 위치에 있었는지 알려주는 alignment metadata가 된다.

## 디버깅 체크리스트

페이지 결과가 이상하면 다음 순서로 확인한다.

1. `02paper_full_preprocessed.txt`에서 해당 page block 확인
2. `scores/`의 최종 score crop 확인
3. `omr_inputs/`의 OMR 입력 crop 확인
4. `debug/`의 page score 탐지 이미지 확인
5. `metadata/page_XXXX.json` 확인
6. `<SCORE_SOURCE>`가 normal conversion인지 fallback인지 확인
7. `<SCORE_REVIEW>`가 붙었는지 확인

## 텍스트 PDF와 이미지 PDF 실행 파일 구분

현재 파이프라인은 PDF 성격에 따라 실행 파일을 분리한다.

### 텍스트 레이어가 있는 PDF

`02paper.pdf`처럼 PDF 내부에 텍스트 레이어가 있는 경우에는 기존 파일을 사용한다.

```bash
.venv/bin/python preprocess.py --pdf 02paper.pdf --pages 161,182 --output 02paper_preprocessed.abc
```

이 모드는 PDF 텍스트 레이어에서 본문, 캡션, annotation 후보를 읽고, 악보 crop을 Audiveris OMR로 넘긴다.

### 스캔/이미지 PDF

`01paper.pdf`, `03paper.pdf`, `04paper.pdf`처럼 페이지가 이미지로만 들어 있는 경우에는 이미지 PDF 전용 파일을 사용한다.

```bash
.venv/bin/python preprocess_image_pdf.py --pdf 01paper.pdf --pages 17-20 --output 01paper_image_preprocessed.abc
```

이 모드는 다음 차이가 있다.

- Tesseract OCR로 본문/제목/캡션 후보 텍스트를 추출한다.
- PDF 텍스트 레이어가 없어도 staff line band를 이미지에서 직접 찾는다.
- 스캔 테두리처럼 dark ratio가 과도하게 높은 영역은 score crop에서 제외한다.
- 기본값에서는 Audiveris OMR을 실행하지 않는다.
- 악보 crop 이미지는 `<SCORE_IMAGE>`로 보존하고, `<SCORE>`는 비워둔다.
- `<SCORE_REVIEW>omr_skipped_image_pdf_requires_source_match</SCORE_REVIEW>`를 붙여 원본 MusicXML/ABC 소스 매칭이 필요함을 표시한다.

OCR을 끄고 score crop만 확인하고 싶으면 다음처럼 실행한다.

```bash
.venv/bin/python preprocess_image_pdf.py --pdf 01paper.pdf --pages 17-20 --output 01paper_image_preprocessed.abc --no-ocr
```

테스트 목적으로 Audiveris OMR과 ABC 생성을 강제로 실행하려면 다음 옵션을 붙인다.

```bash
.venv/bin/python preprocess_image_pdf.py --pdf 01paper.pdf --pages 17 --output 01paper_image_preprocessed.abc --run-omr
```

하지만 `01paper.pdf` 같은 낡은 악보 스캔은 손글씨 분석 표시, 깨진 staff, 스캔 노이즈 때문에 자동 ABC 품질이 낮다. 따라서 `--run-omr` 결과는 학습 데이터로 바로 쓰지 않고 반드시 review 대상으로만 취급한다.

이미지 PDF 모드는 스캔 품질에 따라 OCR 텍스트 오탈자가 생길 수 있다. 따라서 학습 데이터 확정 전에는 `debug/`의 score 탐지 이미지와 `scores/` crop을 같이 확인해야 한다.

## 최소 예시

```text
<DOC>
<PAGE id="109">
<SCORE_BLOCK>
<SCORE_IMAGE>
02paper_preprocessed.abc/scores/page_0109_score_001.png
</SCORE_IMAGE>
<SCORE_ANNOTATIONS>
<ANNOTATION type="harmony_chords" bbox="177,0,907,325">
Cm Bb Ab Bb
</ANNOTATION>
<ANNOTATION type="harmony" bbox="139,748,911,919">
c: i VII VI VII
</ANNOTATION>
</SCORE_ANNOTATIONS>
<SCORE>
X:1
T:page_0109_score_001
M:4/4
L:1/8
K:Eb
C C C C C C C C | _B, _B, _B, _B, _B, _B, _B, _B, |
_A, _A, _A, _A, _A, _A, _A, _A, | _A, _A, _A, _A, _B, _B, _B, _B, |
</SCORE>
<SCORE_SOURCE>
omr_musicxml_to_abc
</SCORE_SOURCE>
<CAPTION>
Figure 9.8.2 Adele Adkins and Paul Epworth, "Rolling In The Deep" (chords and bass line only) (2010)
</CAPTION>
</SCORE_BLOCK>
</PAGE>
</DOC>
```
