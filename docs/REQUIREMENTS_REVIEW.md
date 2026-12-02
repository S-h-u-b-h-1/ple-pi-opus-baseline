# PLE requirements review — 1 December 2026

This review compares the supplied competition requirements with the actual submitted entry and preserved experiment evidence. **The entry is submitted, but full Stage 1 eligibility is not established.** A visible Kaggle submission receipt is not a passing technical gate.

Entry: https://www.kaggle.com/competitions/physical-engineerings-last-exam/writeups/axis-evidence-linked-delivery-and-independent-rev
Repository: https://github.com/S-h-u-b-h-1/ple-pi-opus-baseline
Commit: `21bd64d0c3a8682c401755782d7f326dd1f31b17`

## Minimum requirements

| Requirement | Status | Evidence or remaining work |
|---|---|---|
| Submitted Kaggle Writeup | Verified after updating the entry | Kaggle displayed “Submitted!” with the revised title and first-person text |
| At most 2,000 words | Covered | Kaggle counted 1,572 words in the submitted revision; three inline figures retained and loaded |
| All five rubric topics | Addressed, with material evidence gaps | Analysis, engineering workflow, model comparison, efficiency, and readable figures are present; topic coverage does not mean full rubric credit |
| Architecture figure | Covered | Separate Pi/Opus entry and AXIS experiment paths |
| Score-versus-cost figure | Partial empirical coverage | Tokens and runtime are allowed budget measures; figure covers three single-task failures, not a full-dev-set scaling experiment |
| Dev-set failure breakdown | Covered for attributed reference | All 29 reference rewards accounted for; causal explanations available only for AXIS's one-task study and the empty reference export |
| GitHub link and exact 40-character SHA in Project Links | Present in existing entry | Project link URL pins the exact commit; metadata and writeup also contain the SHA |
| Public repo and required root files | Verified | Public repository; submission.yaml, serve.py, harness.py and LICENSE present at the exact SHA |
| Permitted license | Verified | Apache-2.0 retained |
| Unpacked artifacts in the commit | Verified | 100 tracked files, 26,597,206 bytes; includes metadata and 39 native deliverables |
| At most 512 MiB and 10,000 files; no symlinks or LFS | Verified | Within both limits; zero symlinks and zero LFS pointer files |
| Artifact provenance | Attributed organizer reference | Original manifest and harness files retained; not represented as AXIS-generated output |
| Sponsored Stage 2 model | Covered | google-cloud/claude-opus-5-5 is listed; the supplied requirements update the original eight-model statement to eleven |
| Local model and judge disclosure | Covered | qwen3.5:4b; same model as reviewer; file-based task rewards; no paid LLM judge for these pilots |
| Full kit check | **Not passed — qualification blocker** | Prior check stopped at missing MODEL_PROXY_URL / MODEL_PROXY_KEY; current execution environment also denies Docker access |
| kit artifacts | Passed with limitations in prior local check | 28/29 usable task folders, one empty folder, older-dev-set warning; no claim of organizer acceptance |
| Fresh official generation/reproduction of submitted artifacts | Not performed here | Unchanged organizer template allowance used; no fresh model run or build claimed |

The requirements expressly permit local-model artifact generation followed by a sponsored model selection, with disclosure. The previous writeup wrongly implied a model-only switch always required new artifacts. That statement has been corrected. This permission does not establish that untested changes are performant, or that the missing technical check passed.

## Rubric evidence

| Criterion | Points | Current evidence | What remains missing |
|---|---:|---|---|
| Insight and failure analysis | 25 | Three measured zero-reward trials; invalid-ledger guard bug; unchanged IFC; trace accounting and tested, unmeasured handoff candidate | Repeated, controlled ablations and broader failure coverage; no measured score improvement |
| Engineering reasoning | 25 | Concrete IFC workflow table; delivery, representation and engineering checks separated | Workflow reconstructed from task requirements, not validated against a licensed engineer's trajectory; no successful geometry or calculation result |
| Cross-model generalizability | 15 | Clearly attributed external organizer comparison; own model/judge setup disclosed | AXIS on all 29 public tasks with at least two models, same configurations, comparable accuracy and cost |
| Efficiency and scaling | 20 | Actual token/runtime figures and reductions; all zero rewards shown | Repeated budget sweep, full-dev-set scaling, positive-performance plateau and justified headroom estimate |
| Clarity and visuals | 15 | First-person narrative; headline finding near top; three figures; below word limit | No unperformed experiment is marked complete |

## Stage 2 responsibilities and readiness

The organizers run the 56 hidden tasks three times, for 168 scored runs. This is not an experiment that can be completed locally by writing a report.

- The linked template declares its install and serve commands. This review has not verified its container build, 30-minute install limit, 2 GiB compressed harness size, or operation under the final read-only and resource constraints. The kit allows 120 seconds for binding; its smoke and MCP task timeouts are 600 and 420 seconds respectively.
- Stage 2 supplies model access. External model servers, personal API keys and web search cannot be assumed available. No new external service has been added to the unchanged template.
- The artifacts and a live dev sample may be re-scored. Historical reference reward is not a fresh score, reproducibility pass, or leaderboard rank.
- Prize eligibility requires a Stage 2 mean of at least 0.138 and membership of the performance–cost Pareto frontier. Among that frontier, mean score determines the top three, with the stated writeup/timestamp tiebreakers. Neither submission nor historical development performance establishes this.
- The original reference code and artifacts remain attributed and unchanged. No hidden-task solution or hard-coded answer was introduced.

## Writing changes

The revision uses a direct first-person account, grounds the opening in the unchanged 1,098-byte IFC file, replaces generic engineering prose with a workflow table, corrects the model-switch rule, and consolidates the limitations. It preserves attribution and does not claim the reference harness is original AXIS code.

No new engineering run was completed during this review. The unresolved requirements need working execution access and actual measurements, rather than further wording changes.

Later on 1 December, the separate experimental 4B configuration passed all seven required technical stages in the participant's Terminal, including container build, smoke and MCP. It still reported `unready: own-model`, and evaluation stopped before a task ran because Harbor was missing from the execution path. The launcher now finds and validates the existing Harbor 0.20.0 installation. These checks do not qualify the linked Pi/Opus template or establish a new engineering score.

**2 December update:** after the Harbor fix, the first experimental configuration completed one task with a measured reward of 0.000. Its IFC remained the unchanged starter, and its artifact export was refused. The other three configurations did not run. The temporary runtime directory has since disappeared, so execution is blocked again. [Current progress and evidence](PROGRESS_2026-12-02.md) supersede the earlier no-new-score statement; qualification remains unproven.
