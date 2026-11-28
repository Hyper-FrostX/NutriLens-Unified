# NutriAI private review verification

The release defaults to the calibrated 36-class MobileNetV3-Large and the dedicated single-class YOLOv8n with the plate segmenter. The `original` profile retains the dedicated detector with the 17-class classifier. The `rollback` profile restores both original models. Follow the [installation and walkthrough guide](../deployment/RELEASE.md).

## Model measurements

| Evaluation | Images | Top-1 | Top-3 | Macro-F1 |
| --- | ---: | ---: | ---: | ---: |
| Expanded classifier, own held-out set | 2,662 | 92.49% | 98.31% | 90.45% |
| Original classifier, own held-out set | 929 | 94.94% | 98.49% | 94.81% |
| Expanded classifier, shared original classes | 457 | 95.62% | 98.69% | 97.05% |
| Original classifier, shared original classes | 457 | 96.06% | 98.03% | 95.88% |

The classifier completed 10 epochs and exported epoch 9 EMA. Temperature scaling was fitted on validation logits. It reduced validation negative log loss from 0.5373 to 0.3414 and held-out negative log loss from 0.5210 to 0.3229. The test set was evaluated after fitting. The [per-class table](verification/classifier-per-class.csv), [confusion matrix](verification/efficientnet_v1_expanded_confusion_matrix.csv), and [paired original-class comparison](verification/original_17_comparison.json) include the underlying class-level measurements.

The detector completed 28 of 30 planned epochs, with best validation results at epoch 18. On 57 held-out images it measured 69.93% precision, 77.44% recall, 79.24% mAP@0.50 and 40.03% mAP@0.50–0.95. At the fixed application threshold, region recall improved from 14.29% to 47.37%, precision from 10.27% to 24.80%, and the number of mixed images with two or more annotated regions recovered from 1 to 15 of 39. The dedicated application configuration missed 70 of 133 annotated regions and produced one duplicate. [Detector test results](verification/food_region_evaluation.json) · [Application comparison](verification/food_region_comparison.json)

## Live application checks

Both Windows CPU and GTX 1650 CUDA passed the 17-fixture release workflow. On the 11 single-dish photos the expanded model got 9 correct and declined 2. The original profile got 7 correct, made 2 incorrect accepted predictions and declined 2. On the eight photos in shared classes the original got 7 correct and the expanded model got 6. This small photo check supports the added coverage and the abstention behavior. It does not establish population accuracy.

One-dish mode returned exactly one review row with a reference serving, without a photo-derived outline or piece count. In Chrome, entering two idli pieces produced 100 g and 132 kcal with 4.2 g protein, 26.4 g carbohydrates and 0.6 g fat. Editing an item to 30 g of jalebi yielded 99 kcal, 0.8 g protein, 15 g carbohydrates and 4.1 g fat. Clearing the previous weight estimate also cleared the stale image-derived uncertainty range. Mixed-plate scan and review worked on all three fixtures. In Chrome, removing one of four suggestions left three items and recomputed the total. Per-dish mixed labels lacked independent fixture ground truth.

Single-dish analysis declined the pasta, uniform image and checkerboard. Mixed-plate mode still returned proposals for pasta and the checkerboard. Blank and malformed uploads received 422 or 400, respectively. All 36 supported labels returned dish-specific reference nutrition, and HEIC upload passed in the clean Windows CPU environment. The CPU and CUDA app benchmarks blocked non-loopback sockets and recorded zero external network attempts.

[Windows CPU from extracted archives](verification/windows-cpu.json) · [Windows CUDA](verification/windows-cuda.json) · [Original classifier through the same app](verification/windows-original-profile.json) · [Chrome workflow](verification/chrome-result.json) · [Idli results screenshot](verification/chrome-idli-result.png)

The final backend suite passed 304 tests. All 21 frontend JavaScript modules and both Windows and macOS script pairs passed syntax checks. The CPU rollback smoke check loaded the original 17-class classifier and generic YOLOv8n and identified the idli photo. [Backend suite summary](verification/backend-regression.txt)

## Deployment scope

The [package checksums](verification/package-checksums.json) give byte counts and SHA-256 for each ZIP. The two model profiles and the rollback weights use the verified classifier and detector manifest. The Apple Silicon dependency graph resolved to 59 binary packages for macOS 14 and native CPython 3.14. Runtime compatibility and MPS performance still need measurement on the actual MacBook. The release guide provides the explicit CPU fallback. [Apple Silicon dependency resolution](verification/macos-apple-silicon-resolved.txt)

The source archive excludes datasets, training state, model weights, local configuration, caches and virtual environments. The 17:16 IST audit recorded 15,907,787,301 bytes across 136,101 workspace files. The largest tracked file was 1,068,876 bytes, and the common credential-pattern scan found no candidates in the bundled source. The free-space check recorded 6,028,873,728 bytes on C: and 61,157,761,024 bytes on D:. No training process was running, and the epoch-10 resume checkpoint still matched its recorded SHA-256. The [workspace audit](workspace-audit.json) lists size categories and large files. See [licensing and redistribution status](../deployment/LICENSE-NOTICES.md) before any public distribution.
