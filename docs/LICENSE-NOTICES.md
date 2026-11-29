# Distribution and attribution

LabelLens combines the LabelLens project with source and model assets from the verified NutriAI release. The project owner confirmed rights-holder permission for public distribution of the NutriAI-derived application source, trained models and inference ZIP, demo assets, and optional PortionNet materials. The original inference archive retains its filename and embedded notices to preserve its verified digest and provenance. Applicable upstream terms and attributions still apply.

The original unified source ZIP, model ZIP, benchmark ZIP, and screenshots were prepared for private academic review. The following notes record that review. The separately packaged benchmark fixtures remain outside this release.

- NutriAI has no declared project-wide license in the release materials. Confirm permission from the project rightsholders for both source and derivative work.
- Ultralytics terms apply to the generic and food-region YOLOv8n models and associated software. Confirm a distribution path with the project rightsholders before publishing.
- Classifier training datasets, detected-region datasets, and pretrained weights have separate terms. Dataset declarations do not resolve the underlying rights of every source image or the permissions needed to redistribute trained weights.
- The food module retains its original nutrition references and source-specific citations. The label module retains its curated ingredient and additive evidence and FSSAI references.
- The benchmark images are separately packaged for private use. The synthetic biscuit label is included for testing OCR.

## Original GitHub publication review

The original review recorded the items below before the public release permission described above. [NutriLens-Unified repository metadata](https://api.github.com/repos/Hyper-FrostX/NutriLens-Unified)

| Material | Original review items |
| --- | --- |
| NutriAI-derived source and demo assets | The upstream release is for private project review and includes no project-wide redistribution license. Public distribution requires a grant covering the incorporated material. [Upstream notices](../food/deployment/LICENSE-NOTICES.md) |
| Ultralytics YOLO code and weights | Ultralytics describes AGPL-3.0 and Enterprise licensing paths. The integration has no documented Enterprise grant or confirmed authority to release the complete applicable source under AGPL-3.0. Excluding weight files from Git leaves questions about the integrated project’s distribution terms. [Ultralytics license](https://www.ultralytics.com/license) |
| Training datasets and images | The pinned SOHL classification dataset declares CC BY 4.0, the pinned Bharat dataset declares CC0 and the pinned SOHL detector dataset declares MIT. The declarations leave provenance and underlying image rights to verify. [SOHL classifier metadata](https://huggingface.co/api/datasets/SohlHealth/enhanced-indian-food-classification/revision/f2dd4e889747daaa49d95f74beb9b94b75a77161) · [Bharat dataset](https://huggingface.co/datasets/bharat-raghunathan/indian-foods-dataset/tree/ef509a8b4bfd46b76530ad329f81586faf904aad) · [SOHL detector dataset](https://huggingface.co/datasets/SohlHealth/sohl-multidish-yolo-dataset/tree/ef83f6636e5d9e0593aeaecae49ef05ef418693a) |
| Trained weights | Clear the initial pretrained weights, fine-tuned derivatives and applicable training-data terms before distributing the inference bundle beyond authorized private access. The Git asset contains inference weights. Training checkpoints and private benchmark fixtures stay outside Git. [TorchVision pretrained weights](https://docs.pytorch.org/vision/stable/models.html#general-information-on-pre-trained-weights) |
| PortionNet source and diagram | The imported optional implementation retains its author credits and paper citation. The upstream GitHub metadata reports no detected license. Verify a grant for the code and diagram before public redistribution. [PortionNet repository metadata](https://api.github.com/repos/darrinbright/PortionNet) |

[Upstream model, nutrition, dataset and fixture notices](../food/deployment/LICENSE-NOTICES.md) · [LabelLens ingredient evidence](../backend/docs/ingredient-evidence-sources.md)
