# WebCompat

WebCompat is a research repository for studying cross-browser and cross-device incompatibilities in generated web pages. It combines multi-environment artifact collection, rule-based incompatibility detection, human annotation, and quality evaluation in one workspace.

The current repository snapshot contains 203 annotated pages from 16 generation-method and source-dataset combinations. Every page has artifacts for nine browser/device environments.

## Research Scope

The project compares each page rendered in a fixed reference environment, `win_chrome`, with eight target environments:

| Branch | Target environments | Comparison focus |
| --- | --- | --- |
| XBI (cross-browser incompatibility) | `win_edge`, `win_firefox`, `mac_chrome`, `mac_firefox`, `mac_safari` | Browser and desktop-OS differences |
| XDI (cross-device incompatibility) | `iphone13_chrome`, `iphone13_safari`, `pixel7_chrome` | Desktop-to-mobile rendering differences |

Each reference-target pair is assigned a binary compatibility prediction. When sufficient evidence is available, the detector also reasons over the following failure-symptom taxonomy:

- **A. Page-level failures**
  - A1.1 Viewport shrink-to-fit
  - A1.2 Initial-scale mismatch
  - A1.3 Whitespace anomaly
  - A2.1 Overflow
  - A2.2 Overlap
- **B. Element-level failures**
  - B1 Image size distortion
  - B2 Visibility failure
  - B3 Appearance deviation

Parent labels are computed with three-valued OR semantics: a positive child makes its parent positive; otherwise, missing evidence propagates as `null` rather than being silently treated as a negative result.

## Repository Layout

```text
WebCompat/
|-- empirical_set/                # Captured DOM and screenshot artifacts
|   `-- <method>/<page>/<env>/
|       |-- elements.jsonl
|       |-- meta.json
|       `-- screenshot.png
|-- annotation/
|   |-- guideline/                # Annotation protocol and decision boundaries
|   `-- ground_truth/             # Pair-level human annotations
|-- generator/                    # BrowserStack-based artifact collection
|-- xcompat/                      # Compatibility detector and offline evaluator
|   |-- predicates/               # Page- and element-level rules
|   `-- tests/                    # Unit and pipeline tests
|-- metrics/                      # Visual, HTML, fine-grained, and MLMM metrics
`-- requirements.txt              # Minimal dependencies for the core detector tests
```

## Detection Pipeline

The `xcompat` package implements the main compatibility-detection workflow:

1. Discover page directories and load their environment artifacts.
2. Build eight fixed `win_chrome`-to-target pairs per page.
3. Extract signals from DOM snapshots, viewport metadata, and screenshots.
4. Apply branch-aware page-level and element-level predicates.
5. Aggregate leaf labels into parent categories and a final incompatibility decision.
6. Write one compact JSON result per pair and one summary per page.

The detector deliberately ignores page-level annotation JSON during inference. Ground truth is read only by the separate offline evaluation module, which reduces the risk of label leakage.

## Quick Start: Core Detector

Python 3.12 is used in the currently verified local setup.

```bash
python -m pip install -r requirements.txt
python -m pytest xcompat/tests -q
```

Run detection on one method directory:

```bash
python -m xcompat empirical_set/direct_gpt5_dcgen xcompat_output
```

Run detection on one page:

```bash
python -m xcompat empirical_set/direct_gpt5_dcgen/98 xcompat_output
```

Disable a module for an ablation run:

```bash
python -m xcompat empirical_set/direct_gpt5_dcgen xcompat_output --disable-module page
python -m xcompat empirical_set/direct_gpt5_dcgen xcompat_output --disable-module element
```

For each page, the command writes files such as:

```text
xcompat_output/<page_id>/
|-- win_chrome_VS_win_edge.json
|-- win_chrome_VS_win_firefox.json
|-- ...
`-- summary.json
```

Each pair result records the page ID, reference and target environments, XBI/XDI branch, execution status, optional skip reason, and binary prediction. Missing DOM artifacts produce a skipped result instead of a negative prediction.

## Artifact Collection

The `generator` package is designed to collect artifacts from local HTML files or URL lists through BrowserStack. Its default device matrix covers the same nine environments used by the detector. A completed environment directory contains:

- `elements.jsonl`: one JSON record per captured DOM element;
- `meta.json`: URL, title, viewport, element count, timestamp, and screenshot status;
- `screenshot.png` or a stitched long screenshot under `segments/`.

Collection supports custom BrowserStack YAML configuration, environment-variable credentials, BrowserStack Local, resumable execution, device filtering, and concurrent device sessions. Credentials are read from `BROWSERSTACK_USERNAME`, `BROWSERSTACK_ACCESS_KEY`, and, when a Local tunnel is used, `BS_LOCAL_ID` or `BROWSERSTACK_LOCAL_IDENTIFIER`.

## Annotation

The annotation protocol is documented in [`annotation/guideline/WebCompat_Annotation_Guideline.md`](annotation/guideline/WebCompat_Annotation_Guideline.md). It separates three tasks:

1. binary compatibility at the reference-target pair level;
2. visible failure-symptom labeling with the taxonomy above;
3. code-level root-cause analysis with explicit evidence requirements.

The current ground-truth snapshot contains one JSON annotation for each of the 203 pages. These annotations cover the eight target environments relative to `win_chrome`.

## Quality Metrics

The `metrics` directory contains research scripts for evaluating generated pages against source artifacts. Implemented metric families include:

- screenshot similarity: CLIP, SSIM, and OCR-based BLEU;
- HTML similarity: tree BLEU and source-code similarity;
- fine-grained block, text, position, color, and CLIP comparisons;
- multimodal large language model (MLMM) criteria and an aggregate score.

These quality metrics evaluate reconstruction similarity. They are conceptually separate from the `xcompat` detector, which evaluates rendering consistency across environments.

## Current Status and Reproducibility Notes

- The core `xcompat` test suite currently passes all 56 tests under Python 3.12.4.
- `requirements.txt` is sufficient for the core tests in the verified environment, but it is not a complete dependency specification for artifact collection or metric computation.
- The collection code additionally uses packages such as Selenium, PyYAML, NumPy, Pillow, and Loguru, as well as BrowserStack credentials and access.
- The metric scripts additionally depend on packages and models including PyTorch, CLIP, EasyOCR, OpenCV, scikit-image, NLTK, Beautiful Soup, OpenAI, and related utilities.
- `metrics/runner.py` currently imports an `eval` package name and contains machine-specific absolute paths. It must be adapted to `metrics` and the local dataset locations before an end-to-end metric run is reproducible in a fresh checkout.
- `generator/cli.py` defines the collector entry point but does not currently invoke it when run as a module. The collector should be packaged with a stable console entry point before public use.
- Some source comments and CLI help strings show text-encoding corruption. This does not affect the verified core detector tests, but it should be repaired before release.
- No license or citation metadata is present in this snapshot. Reuse terms and a formal citation should therefore be added before public distribution.

## Intended Use

This repository is intended for empirical research on web compatibility, generated-web-page evaluation, detector ablation studies, and taxonomy-guided annotation. Detector predictions are heuristic research outputs, not proof that a page is compatible with every browser version, operating system, device, assistive technology, or interaction state.
