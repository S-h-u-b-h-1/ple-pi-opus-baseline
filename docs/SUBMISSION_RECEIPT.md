# PLE submission — 1 December 2026

Kaggle displayed **Submitted!** after the original submission and again after updating the first-person revision and experimental findings on 1 December 2026.

- Entry: https://www.kaggle.com/competitions/physical-engineerings-last-exam/writeups/axis-evidence-linked-delivery-and-independent-rev
- Title: AXIS: from planning to engineering files
- Track: Main Track
- Repository: https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline
- Exact commit: `21bd64d0c3a8682c401755782d7f326dd1f31b17`
- Model declaration: `google-cloud/claude-opus-5-5`
- Edit deadline shown by Kaggle: 6 January 2027, 05:29 IST.

The submitted writeup includes three inline figures, the architecture image in the media gallery, and `verified_evidence.json` as an attachment. Kaggle counted 1,572 words and reported all six required sections complete. All four displayed content images loaded successfully. The updated text corrects the local-model-to-sponsored-model rule, adds a concrete IFC workflow comparison, and retains the exact submitted commit.

The unchanged public organizer template was submitted with clear attribution. The revision improves the writeup and evidence; it does not claim improved agent performance. Its historical 29-task manifest mean is 0.491242. That is not a fresh competition score or ranking. Our three prior AXIS pilots each scored zero on one public task.

Local schema validation passed. Artifact validation accepted 28/29 task folders and warned of an older development-set version. The complete readiness check stopped at missing model-proxy configuration, and this execution environment cannot access Docker. No new model evaluation, build, full smoke check, two-model experiment, or hidden-test result was completed in this session.

The attached evidence generator reads the preserved local reports listed in the script. Those prior paths are not bundled, so reproducing the extraction requires the original experiment directories. The JSON records their hashes and the measured results. The three PNG figures and final Markdown are included directly.

## Evidence-handoff update

The latest save again displayed **Submitted!**. The rendered writeup contains the 39,358-token review finding, the experimental code link and the 116-run plan. The Project Links URL now pins the exact reference commit directly. All six form sections were complete before saving.

Experimental branch: https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline/tree/experiment/axis-evidence-handoff-20261201

Published candidate source: `4e67fbca4ed4d36a80f11a35a4858e75b3be2eeb`; local source snapshot: `69dead2dc9fbdf0eddf417cd5fed0f87400e583a`. The remote harness content matched the tested local file exactly. Software verification: 108 tests run, 106 passed, 2 skipped for local socket restrictions. All four paired configurations passed official schema validation, explicitly as local-only models.

The full prepared design covers 29 tasks, two cached models and two handoff settings: 116 task runs, **zero completed candidate runs**. This is not a new engineering score or an improvement claim. The three historical AXIS task rewards remain zero.

Execution remains blocked by Docker and localhost/Ollama access restrictions in this task. The official full check, two-model engineering comparison, repeated budget/ablation study and final artifact selection remain unfinished. No Top-100 selection or competition rank has been established.
