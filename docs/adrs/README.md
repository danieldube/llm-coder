# Architecture Decision Records

## When an ADR is required

Developers and agents must include an ADR for each design decision in the
same change. Write an ADR if either question applies.

* Would you explain the decision to the reviewer of this change?
* Would you add a code comment to explain why you made the decision?

Use code comments only to explain why. Keep design rationale and any
explanation that takes more than one line in an ADR. Refer to the ADR by
number in the comment, for example `# See ADR 0019`. If the behavior needs
explaining, improve the names or structure of the code.

## Writing a new ADR

* Use the [MADR template](template.md) for every new ADR.
* Record one small decision per ADR. Describe the alternatives you considered,
  their relevant trade-offs, and why you chose the selected option.
* Aim for 30 Markdown lines total, including headings, metadata, and blank
  lines. Go longer only to preserve essential rationale or trade-offs.
* Prefer short bullets and link to relevant implementation details. Remove
  unused optional sections and template comments.
* Choose the next four-digit number starting at `0001`, name the file
  `NNNN-short-title.md`, and add a link to the index below.

## Review and acceptance

* Before requesting review, verify that the change includes every required
  ADR and that relevant code comments reference the correct ADR numbers.
* Reviewers must check coverage, scope, alternatives, rationale, and comment
  references before approving the change.
* Before merging to `main`, check the line count, cut unnecessary wording,
  and mark each approved ADR as accepted.
* Treat accepted ADRs on `main` as immutable, including their status and
  formatting.
* To replace a decision, add a **Supersedes** link under **Links** in the new
  ADR. Note any lost historical information in the replacement and update
  the index when the replacement is accepted.

## Index

Add records here as new design decisions are made.

- [0001 Use the RunPod v2 Pod lifecycle contract](0001-runpod-v2-lifecycle.md)
- [0002 Read every Pod list page before name adoption](0002-pod-list-pagination.md)
- [0003 Use the direct SSH endpoint within the startup budget](0003-direct-ssh-readiness.md)
- [0004 Declare persistent storage at Pod creation](0004-explicit-pod-storage.md)
- [0005 Preserve saved Pod fingerprints across API versions](0005-preserve-pod-fingerprint.md)
- [0006 Reconcile ambiguous initial create results by name](0006-reconcile-ambiguous-create.md)
- [0007 Wrap the pinned Muse Glimmer image for SSH](0007-muse-glimmer-runtime.md)
- [0008 Bind Muse Glimmer to the RTX PRO 4500 request](0008-muse-glimmer-placement.md)
- [0009 Pin the Muse Glimmer DFlash2 drafter](0009-muse-glimmer-dflash.md)
- [0010 Configure Muse Glimmer reasoning in OpenCode](0010-muse-glimmer-reasoning.md)
