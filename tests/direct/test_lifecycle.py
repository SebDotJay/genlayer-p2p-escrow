from tests.direct.conftest import (
    AMOUNT,
    BUYER_URL,
    CONTRACT,
    REFERENCE,
    SELLER_URL,
    accounts,
    claim,
    create_terms,
    mock_evidence,
    open_funded,
    verdict_json,
)


def test_create_fund_claim_and_confirm(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")

    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    escrow = contract.get_escrow(escrow_id)
    assert escrow["status"] == "Funded"
    assert escrow["amount"] == AMOUNT
    assert contract.get_escrow_count() == 1

    claim(contract, direct_vm, buyer, escrow_id)
    assert contract.get_escrow(escrow_id)["status"] == "PaymentClaimed"

    direct_vm.sender = seller
    contract.confirm_payment(escrow_id)
    settled = contract.get_escrow(escrow_id)
    assert settled["status"] == "Released"
    assert settled["payout_to"] == buyer.as_hex
    assert settled["payout_amount"] == AMOUNT
    assert settled["amount"] == 0


def test_open_offer_can_be_accepted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    direct_vm.sender = seller
    escrow_id = contract.create_escrow(*create_terms(""))
    direct_vm.value = AMOUNT
    contract.fund_escrow(escrow_id)
    direct_vm.value = 0

    direct_vm.sender = buyer
    contract.accept_escrow(escrow_id)
    assert contract.get_escrow(escrow_id)["buyer"] == buyer.as_hex

    direct_vm.sender = stranger
    with direct_vm.expect_revert("only the buyer can claim payment"):
        contract.claim_payment(escrow_id, BUYER_URL, "I paid the seller in full.")


def test_multiple_escrows_are_independent(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")

    first = open_funded(contract, direct_vm, seller, buyer)
    direct_vm.sender = seller
    second = contract.create_escrow(*create_terms(stranger.as_hex))
    assert contract.list_escrow_ids() == [first, second]
    assert contract.get_escrow(first)["status"] == "Funded"
    assert contract.get_escrow(second)["status"] == "Created"


def test_dispute_release_when_evidence_matches(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)

    direct_vm.sender = seller
    contract.dispute_payment(
        escrow_id,
        SELLER_URL,
        "I cannot find the credit on my statement.",
    )

    mock_evidence(
        direct_vm,
        "Transfer successful. Amount 150000.00 NGN. Ref ESCROW-REF-42. Payee Ada Seller.",
        "Statement shows no credit for ESCROW-REF-42.",
    )
    direct_vm.mock_llm(r"impartial escrow adjudicator", verdict_json())

    direct_vm.sender = buyer
    status = contract.resolve_dispute(escrow_id)
    assert status == "Released"
    settled = contract.get_escrow(escrow_id)
    assert settled["status"] == "Released"
    assert settled["verdict"] == "release"
    assert settled["payout_to"] == buyer.as_hex
    assert direct_vm.run_validator() is True


def test_dispute_refund_when_payment_missing(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)

    direct_vm.sender = seller
    contract.dispute_payment(escrow_id, SELLER_URL, "No funds arrived for this reference.")

    mock_evidence(direct_vm, "Receipt page is blank.", "No credit posted.")
    direct_vm.mock_llm(
        r"impartial escrow adjudicator",
        verdict_json(
            verdict="refund",
            confidence=91,
            payment_matched=False,
            amount_matched=False,
            payee_matched=False,
            reference_matched=False,
            rationale="No matching payment is visible.",
        ),
    )

    direct_vm.sender = seller
    assert contract.resolve_dispute(escrow_id) == "Refunded"
    settled = contract.get_escrow(escrow_id)
    assert settled["status"] == "Refunded"
    assert settled["payout_to"] == seller.as_hex


def test_insufficient_evidence_stays_disputed_until_attempts_exhausted(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)

    direct_vm.sender = seller
    contract.dispute_payment(escrow_id, "", "The receipt image is unreadable.")

    direct_vm.mock_web(r"receipts\.example\.com", {"status": 200, "body": "maybe paid"})
    direct_vm.mock_llm(
        r"impartial escrow adjudicator",
        verdict_json(
            verdict="insufficient_evidence",
            confidence=40,
            payment_matched=False,
            rationale="The page does not show a completed transfer.",
        ),
    )

    direct_vm.sender = buyer
    assert contract.resolve_dispute(escrow_id) == "Disputed"
    assert contract.get_escrow(escrow_id)["resolution_attempts"] == 1
    assert contract.resolve_dispute(escrow_id) == "Disputed"
    assert contract.resolve_dispute(escrow_id) == "Refunded"
    settled = contract.get_escrow(escrow_id)
    assert settled["status"] == "Refunded"
    assert settled["payout_to"] == seller.as_hex


def test_validator_rejects_divergent_verdict(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)
    direct_vm.sender = seller
    contract.dispute_payment(escrow_id, SELLER_URL, "I dispute this payment claim.")

    mock_evidence(direct_vm, "Paid ESCROW-REF-42 to Ada Seller 150000.00 NGN")
    direct_vm.mock_llm(r"impartial escrow adjudicator", verdict_json())
    direct_vm.sender = buyer
    contract.resolve_dispute(escrow_id)

    direct_vm.clear_mocks()
    mock_evidence(direct_vm, "Paid ESCROW-REF-42 to Ada Seller 150000.00 NGN")
    direct_vm.mock_llm(
        r"impartial escrow adjudicator",
        verdict_json(verdict="refund", payment_matched=False, rationale="Disagree."),
    )
    assert direct_vm.run_validator() is False


def test_low_confidence_release_is_treated_as_insufficient(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)
    direct_vm.sender = seller
    contract.dispute_payment(escrow_id, SELLER_URL, "The proof looks incomplete to me.")

    mock_evidence(direct_vm, "Possible transfer ESCROW-REF-42")
    direct_vm.mock_llm(
        r"impartial escrow adjudicator",
        verdict_json(verdict="release", confidence=55),
    )
    direct_vm.sender = buyer
    assert contract.resolve_dispute(escrow_id) == "Disputed"
    assert contract.get_escrow(escrow_id)["verdict"] == "insufficient_evidence"
