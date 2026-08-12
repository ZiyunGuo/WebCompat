# WebCompat Annotation Guideline

Use this guideline to annotate WebCompat cases. For every assigned case, follow the specified procedure, apply only the available labels, and record the required evidence. Do not introduce new labels or decision criteria during independent annotation. If a case remains ambiguous after you apply all relevant rules, record it for adjudication.

## 1. Annotation Objects and Granularity

You will complete three annotation tasks at two granularities.

| Task | Annotation object | Unit | Output |
|---|---|---|---|
| Binary compatibility | Reference–target rendering pair | Pair level | `COMPATIBLE` or `INCOMPATIBLE` |
| Failure symptom | Incompatible reference–target rendering pair | Pair level, multi-label | One or more labels from A1.1–B3 |
| Code-level root cause | Incompatible AI-generated webpage | Page level, multi-label | One or more root-cause labels |

### 1.1 Pair-level object

For each webpage $p$, treat $R(p,e_r)$ as the reference rendering and $R(p,e_t)$ as the target rendering. Each rendering contains a screenshot $I(p,e)$ and a post-render DOM $D(p,e)$. Use Chrome on Windows as the fixed reference environment. Pair each of the other eight device–browser environments separately with this reference.

For binary compatibility and failure-symptom annotation, annotate one reference–target pair at a time. Do not transfer a label from one target environment to another.

### 1.2 Page-level object

For code-level root-cause annotation, annotate one incompatible AI-generated webpage at a time. Inspect its HTML, CSS, and rendered screenshots together. Assign every supported root-cause label; one webpage may receive multiple labels.

### 1.3 Pre-annotation filtering

Before you annotate a case, confirm that it is suitable for cross-environment comparison. Skip the case and report the exclusion reason if it contains:

- blank content;
- malformed HTML output;
- rendering or screenshot-capture failures; and
- layouts that require unsupported interactive behavior, such as collapsible menus.

Do not assign compatibility, symptom, or root-cause labels to an excluded case.

## 2. Annotation Tasks

### 2.1 Task 1: Binary Compatibility

#### 2.1.1 Input and output

**You receive:** one reference–target rendering pair, consisting of two rendered screenshots and two post-render DOMs.

**You submit:** exactly one label, `COMPATIBLE` or `INCOMPATIBLE`.

#### 2.1.2 Annotation procedure

Apply the following procedure to every rendering pair.

**Case 1: the reference and target share the same device.**

1. Compare corresponding elements in the two rendered DOMs.
2. Compare their position, size, and appearance.
3. If any element differs, label the pair `INCOMPATIBLE`.
4. Otherwise, label the pair `COMPATIBLE`.

**Case 2: the reference and target do not share the same device.**

1. Determine whether the target layout reflows relative to the reference.
2. If reflow occurs, check whether any element is missing, overflows the viewport, or overlaps another element. If so, label the pair `INCOMPATIBLE`.
3. If reflow does not occur, check whether the scaled layout is distorted. If so, label the pair `INCOMPATIBLE`.
4. Otherwise, label the pair `COMPATIBLE`.

#### 2.1.3 Decision boundaries

- **Same-device versus different-device branch:** use the branch determined by whether $e_r$ and $e_t$ share the same device. Do not treat “same viewport” as an equivalent condition.
- **Reflow versus no reflow:** for different-device pairs, first decide whether the target restructures relative to the reference. The test for missing elements, overflow, or overlap applies after reflow. The scaled-distortion test applies when the layout does not reflow.
- **Compatible versus incompatible:** return `INCOMPATIBLE` when any condition in the applicable branch is satisfied; otherwise return `COMPATIBLE`.

Do not apply an extra severity threshold or use an `uncertain` label. If a case cannot be resolved using the rules above, record it for adjudication without changing the independent binary label set.

#### 2.1.4 Quality control

1. Complete the pilot labeling session before formal annotation.
2. Discuss only the pilot cases to align your interpretation of compatibility issues.
3. During formal annotation, label every assigned rendering pair independently.
4. Do not consult the other annotator's labels before you submit your independent labels.
5. Review disagreements only during the separate adjudication round and resolve them through consensus discussion.

### 2.2 Task 2: Failure Symptoms

#### 2.2.1 Input and output

**You receive:** screenshots from rendering pairs labeled `INCOMPATIBLE`.

**You submit:** every applicable failure-symptom label from the eight leaf types below. This is a multi-label task; assign multiple labels when the same rendering pair exhibits multiple symptoms.

#### 2.2.2 Annotation procedure

1. Read the complete failure-symptom taxonomy before starting the pilot.
2. Annotate the provided 20% pilot set of incompatible webpages.
3. During the pilot discussion, align your interpretation of the page-level and element-level boundaries.
4. Independently label every assigned incompatible pair after the pilot.
5. If a symptom does not fit an existing label, record the case for adjudication; do not create a new label independently.
6. Do not consult the other annotator's labels before submitting your independent labels.
7. Resolve disagreements and unmatched cases only during adjudication. If the guideline is updated, apply the approved change consistently to the remaining cases.

After submitting your independent labels, do not revise them before adjudication begins.

#### 2.2.3 Scope boundary

Use the visible impact to choose the failure level:

- **Class A—page-level failure:** affects the overall layout structure.
- **Class B—element-level failure:** remains localized to an individual element.

#### 2.2.4 Failure-symptom taxonomy and boundaries

| Label | Type | Definition and boundary |
|---|---|---|
| A1.1 | Shrink-to-Fit | Assign when the page directly shrinks to fit the target screen and the content becomes too small to read. |
| A1.2 | Initial Scale Mismatch | Assign when the initial page scale does not match the device width, causing horizontal cut-off or leaving the viewport width only partially occupied. |
| A1.3 | Whitespace Anomaly | Assign when an unexpected large blank gap appears at the bottom of the target page and is absent from the reference. |
| A2.1 | Overflow | Assign when content extends beyond its container or the viewport, or becomes clipped. |
| A2.2 | Overlap | Assign when elements collide and stack on one another, hiding text or controls. |
| B1 | Image Size Distortion | Assign when an image or placeholder is stretched relative to its intended dimensions. |
| B2 | Visibility Failure | Assign when an element is present in the reference but missing in the target rendering. |
| B3 | Appearance Deviation | Assign when an element remains correctly positioned but missing or altered CSS styles change its visual appearance, such as its color or styling. |

**A1 versus A2.** Use A1 when the page preserves desktop spatial relationships on a smaller viewport and produces a cramped or unreadable result. Use A2 when the page attempts a mobile restructure but the resulting layout is broken.

**A1.1 versus A1.2.** Use A1.1 for direct shrinking that makes content too small to read. Use A1.2 when the initial scale does not match the device width and causes cut-off or partial viewport occupation.

**A2.1 versus A2.2.** Use A2.1 when content crosses a container or viewport boundary or becomes clipped. Use A2.2 when elements occupy conflicting space and hide one another.

**B1 versus B2 versus B3.** Use B1 for distorted image or placeholder dimensions. Use B2 for an element that is missing in the target. Use B3 for changed styling when the element remains correctly positioned.

### 2.3 Task 3: Code-level Root Causes

#### 2.3.1 Input and output

**You receive:** one incompatible AI-generated webpage, including its HTML, CSS, and rendered screenshots.

**You submit:** every supported root-cause label from the table below, together with the required evidence. This is a page-level, multi-label task.

#### 2.3.2 Annotation procedure

1. Inspect the webpage's HTML, CSS, reference screenshot, and incompatible target screenshot together.
2. Locate the source-code pattern that could cause the visible symptom.
3. Confirm that both the code pattern and its corresponding rendered symptom satisfy a category's evidence requirements.
4. Assign every category supported by the evidence. Use multiple labels when the webpage contains multiple supported defects.
5. For each assigned label, record the relevant code snippet or location and the corresponding visible symptom.
6. If the evidence does not fit an existing category, record the case for adjudication; do not create a new root-cause label independently.
7. Do not consult the other annotator's labels before submitting your independent labels.
8. Resolve disagreements only during adjudication.

After submitting your independent labels, do not revise them before adjudication begins.

#### 2.3.3 Root causes and evidence requirements

Assign multiple root-cause labels only when each label has its own supporting code and rendering evidence.

| Root cause | Required evidence |
|---|---|
| Missing viewport meta | Assign only when the viewport meta declaration is omitted or misused and the mobile rendering shows shrink-to-fit or initial-scale mismatch (A1.1 or A1.2). |
| Missing flexible wrapping | Assign only when a flex or grid container lacks `flex-wrap` or an equivalent wrapping rule, forcing children to remain on one line and producing A2. |
| Hard-coded dimensions | Assign only when fixed values such as `min-width` or `width: ...px` exceed the available space or fail to scale, producing A1.2 or A2.1. |
| Hard-coded image size | Assign only when responsive width behavior is combined with a fixed height or a non-scaling aspect-ratio assumption, stretching the image disproportionately and producing B1. |
| Hidden element | Assign only when a responsive visibility rule such as `hidden lg:block` hides an element on mobile without a replacement entry point, producing B2. |
| Browser rendering anomaly | Assign only when browser-specific defaults in styling, spacing, or native-control rendering diverge across browsers and mainly produce B3. |

Do not assign a root-cause label from the screenshot alone. You must identify both the relevant source-code pattern and its corresponding rendered symptom. Use the category names in the table; do not introduce numeric identifiers such as RC1–RC6.
