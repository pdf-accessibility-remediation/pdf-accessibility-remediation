---
title: Accessibility evaluation and release
parent: Review and ship
nav_order: 4
has_children: true
has_toc: false
---

# Accessibility evaluation, status and release

This part of the docs explains what has to happen before a remediated PDF ships: the accessibility evaluation a person records by hand, the PDF's status, and how a version is downloaded, marked as shipped, withdrawn or cleared.

- [The accessibility evaluation](evaluation.md): evaluate the PDF with PAC 2026 and a screen reader, record the results, and see how "Ready to ship?" is answered.
- [Downloads and shipping](shipping.md): download a version and its record, mark it as shipped, withdraw it, and free disk space.

## The status

The status follows the requirements in ["Ready to ship?"](evaluation.md#ready-to-ship).

| Status | When |
|---|---|
| **Not Ready** | a requirement among the first three is unsatisfied |
| **Pending Evaluation** | those three are satisfied; the evaluation is not completed for this version |
| **Ready** | all four are satisfied |
| **Shipped** | a shipment exists that is not withdrawn; the status is about the shipped copy |

- **"· N issues noted"** follows any status whose version has Fails in its evaluation: "Pending Evaluation · 1 issue noted", "Ready · 2 issues noted", "Shipped · 2 issues noted". After a shipment they are the shipped file's.
- **A Shipped PDF** has its status in Ready's green; on the report it turns amber, with a warning, when an approval changed after it shipped (see [After shipping](shipping.md#after-shipping)). summary.html counts the two apart: "Ready: N · Shipped: M · Pending Evaluation: P".
- **Withdrawal:** the status falls back to the latest shipment not withdrawn; with none, the statuses before shipping apply.
- **Words not tagged** (#161): words the language finder could not place under one language tag never block the status. Their count is in the "Language Tags" line's details ("Approved (… · 12 words not tagged)"), and a book with nothing to decide but such words reads "Language Tags: Not Applicable (no word forms to decide · 12 words not tagged)" (see [Language tags](languages.md#words-not-tagged)).
- **Where the status is shown:** review.md's Overview (`**Status:** …` above "**Ready to ship?**"), review.html's card, summary.html's Status column, the evaluation page ("Overall Status"), and the run page's evaluation box when it differs from the card. The run page's card, "To-Do" and scorecard follow a newly recorded result or a shipment without a reload (see [The run page](app-run-page.md)).

**After a shipment, a second line** says what comes next:
- "Newer version: Session 7 finished, not applied" (being applied, or its apply failed)
- else "Newer version: Session 7 being reviewed" (an open session, also while the shipped file is still the current one)
- else, when the current file is not the shipped one, that version's own status: "Newer version (Session 7): Pending Evaluation"
