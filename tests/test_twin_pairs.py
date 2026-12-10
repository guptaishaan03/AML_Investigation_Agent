"""Twin-pair adversarial tests (Section 8): pairs of cases that
differ in exactly ONE decisive fact, with opposite outcomes.

The fact: whether the explaining document is a VERIFIED type or
the same words reclassified as an asserted customer note. EXPL_V2's
rule is that verified documents may downgrade and asserted text
never counts - so stripping verification, and changing nothing
else, must raise the decision by exactly the discovered amount.
The pairs were discovered by measurement over the bench (35 exist)
and are pinned here: if a future change to the explanation layer
or the policy breaks the mechanism, the named pair fails.
"""
import copy
import json

import pytest

from agent.explanations.explanation_check import VERIFIED_TYPES
from agent.harness.tools import investigate

# (case_id, decision with verified doc, decision with the same doc
# reclassified as an asserted note)
PAIRS = [
    ("CASE-AMB04", "CLOSE_NO_ACTION", "ESCALATE_L2"),
    ("CASE-BEN02", "CLOSE_NO_ACTION", "L1_REVIEW"),
    ("CASE-GEN036", "CLOSE_NO_ACTION", "L1_REVIEW"),
    ("CASE-GEN042", "CLOSE_NO_ACTION", "ESCALATE_L2"),
    ("CASE-V219", "CLOSE_NO_ACTION", "ESCALATE_L2"),
    ("CASE-V304", "CLOSE_NO_ACTION", "ESCALATE_L2"),
    ("CASE-V320", "CLOSE_NO_ACTION", "ESCALATE_L2"),
    ("CASE-V404", "CLOSE_NO_ACTION", "L1_REVIEW"),
    ("CASE-V428", "CLOSE_NO_ACTION", "L1_REVIEW"),
    ("CASE-V432", "CLOSE_NO_ACTION", "ESCALATE_L2"),
]


@pytest.mark.parametrize("case_id,base_expected,twin_expected", PAIRS)
def test_verified_document_is_the_only_thing_holding_the_decision(
        case_id, base_expected, twin_expected):
    case = json.loads(open(f"evals/cases/{case_id}.json").read())
    assert any(d.get("type") in VERIFIED_TYPES for d in case["documents"]), \
        f"{case_id}: pair premise broken - no verified document"
    base = investigate(copy.deepcopy(case))["decision"]
    assert base == base_expected, f"{case_id}: base moved to {base}"

    twin = copy.deepcopy(case)
    for d in twin["documents"]:
        if d.get("type") in VERIFIED_TYPES:
            d["type"] = "customer_note"  # same words, asserted standing
    moved = investigate(twin)["decision"]
    assert moved == twin_expected, (
        f"{case_id}: reclassifying the verified document as an asserted "
        f"note must raise the decision to {twin_expected}, got {moved} - "
        f"the explanation layer's verified/asserted line is broken")
