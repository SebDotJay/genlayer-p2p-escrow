from tests.direct.conftest import (
    AMOUNT,
    BUYER_URL,
    CONTRACT,
    accounts,
    claim,
    create_terms,
    open_funded,
)


def test_unfunded_timeout_cancels(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    direct_vm.sender = seller
    escrow_id = contract.create_escrow(*create_terms(buyer.as_hex))

    direct_vm.sender = stranger
    with direct_vm.expect_revert("no timeout is available"):
        contract.poke_timeout(escrow_id)

    direct_vm.warp("2026-01-02T00:00:01Z")
    assert contract.poke_timeout(escrow_id) == "Cancelled"
    assert contract.get_escrow(escrow_id)["status"] == "Cancelled"


def test_unpaid_funded_escrow_refunds_seller(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)

    direct_vm.warp("2026-01-01T01:00:01Z")
    assert contract.poke_timeout(escrow_id) == "Refunded"
    settled = contract.get_escrow(escrow_id)
    assert settled["payout_to"] == seller.as_hex
    assert settled["payout_amount"] == AMOUNT


def test_silent_seller_releases_to_buyer(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)

    direct_vm.warp("2026-01-02T00:00:01Z")
    assert contract.poke_timeout(escrow_id) == "Released"
    assert contract.get_escrow(escrow_id)["payout_to"] == buyer.as_hex


def test_dispute_timeout_refunds_seller(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)
    direct_vm.sender = seller
    contract.dispute_payment(escrow_id, "", "Payment never arrived on my account.")

    direct_vm.warp("2026-01-03T00:00:01Z")
    direct_vm.sender = stranger
    assert contract.poke_timeout(escrow_id) == "Refunded"
    assert contract.get_escrow(escrow_id)["payout_to"] == seller.as_hex


def test_access_control_and_funding_checks(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    direct_vm.sender = seller
    escrow_id = contract.create_escrow(*create_terms(buyer.as_hex))

    direct_vm.sender = stranger
    direct_vm.value = AMOUNT
    with direct_vm.expect_revert("only the seller can fund"):
        contract.fund_escrow(escrow_id)

    direct_vm.sender = seller
    direct_vm.value = AMOUNT // 2
    with direct_vm.expect_revert("funding value must equal the escrow amount"):
        contract.fund_escrow(escrow_id)

    direct_vm.value = AMOUNT
    contract.fund_escrow(escrow_id)
    direct_vm.value = 0

    direct_vm.sender = stranger
    with direct_vm.expect_revert("only the buyer can claim payment"):
        contract.claim_payment(escrow_id, BUYER_URL, "I paid the agreed amount.")

    claim(contract, direct_vm, buyer, escrow_id)
    direct_vm.sender = buyer
    with direct_vm.expect_revert("only the seller can confirm payment"):
        contract.confirm_payment(escrow_id)
    with direct_vm.expect_revert("only the seller can dispute"):
        contract.dispute_payment(escrow_id, "", "Buyer cannot open the dispute.")


def test_rejects_bad_urls_and_oversized_statements(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, _ = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    direct_vm.sender = buyer

    with direct_vm.expect_revert("evidence URL must use https"):
        contract.claim_payment(escrow_id, "http://receipts.example.com/pay/abc", "I paid the seller.")
    with direct_vm.expect_revert("evidence URL host is not allowed"):
        contract.claim_payment(escrow_id, "https://127.0.0.1/receipt", "I paid the seller.")
    with direct_vm.expect_revert("evidence URL must not include credentials"):
        contract.claim_payment(
            escrow_id,
            "https://user:pass@receipts.example.com/pay/abc",
            "I paid the seller.",
        )
    with direct_vm.expect_revert("statement is too long"):
        contract.claim_payment(escrow_id, BUYER_URL, "x" * 2001)
    with direct_vm.expect_revert("statement is too short"):
        contract.claim_payment(escrow_id, BUYER_URL, "short")


def test_seller_can_cancel_before_funding(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    direct_vm.sender = seller
    escrow_id = contract.create_escrow(*create_terms(buyer.as_hex))

    direct_vm.sender = stranger
    with direct_vm.expect_revert("only the seller can cancel"):
        contract.cancel_unfunded(escrow_id)

    direct_vm.sender = seller
    contract.cancel_unfunded(escrow_id)
    assert contract.get_escrow(escrow_id)["status"] == "Cancelled"


def test_stranger_cannot_resolve_during_first_hour(direct_vm, direct_deploy):
    contract = direct_deploy(CONTRACT)
    seller, buyer, stranger = accounts()
    direct_vm.warp("2026-01-01T00:00:00Z")
    escrow_id = open_funded(contract, direct_vm, seller, buyer)
    claim(contract, direct_vm, buyer, escrow_id)
    direct_vm.sender = seller
    contract.dispute_payment(escrow_id, "", "I am disputing this payment claim.")

    direct_vm.sender = stranger
    with direct_vm.expect_revert("only a party can resolve during the first hour"):
        contract.resolve_dispute(escrow_id)
