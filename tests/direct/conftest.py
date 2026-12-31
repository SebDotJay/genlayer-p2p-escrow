"""Shared helpers for direct-mode escrow tests."""

import json

from gltest.direct import create_address


CONTRACT = "contracts/p2p_fiat_escrow.py"
AMOUNT = 10**18
BUYER_URL = "https://receipts.example.com/pay/abc"
SELLER_URL = "https://bank.example.com/statements/xyz"
REFERENCE = "ESCROW-REF-42"


def accounts():
    return create_address("seller"), create_address("buyer"), create_address("stranger")


def create_terms(buyer_hex: str) -> tuple:
    return (
        buyer_hex,
        AMOUNT,
        "150000.00",
        "NGN",
        "bank_transfer",
        REFERENCE,
        "Ada Seller / 0123456789",
        "Buyer pays the seller by bank transfer using the reference.",
        3600,
    )


def open_funded(contract, vm, seller, buyer):
    vm.sender = seller
    vm.value = 0
    escrow_id = contract.create_escrow(*create_terms(buyer.as_hex))
    vm.value = AMOUNT
    contract.fund_escrow(escrow_id)
    vm.value = 0
    return escrow_id


def claim(contract, vm, buyer, escrow_id):
    vm.sender = buyer
    contract.claim_payment(
        escrow_id,
        BUYER_URL,
        "I paid 150000.00 NGN with reference ESCROW-REF-42.",
    )


def verdict_json(**overrides) -> str:
    payload = {
        "verdict": "release",
        "confidence": 88,
        "payment_matched": True,
        "amount_matched": True,
        "payee_matched": True,
        "reference_matched": True,
        "injection_detected": False,
        "rationale": "Receipt matches amount, payee, and reference.",
    }
    payload.update(overrides)
    return json.dumps(payload)


def mock_evidence(vm, buyer_body: str, seller_body: str = "No matching credit.") -> None:
    vm.mock_web(r"receipts\.example\.com", {"status": 200, "body": buyer_body})
    vm.mock_web(r"bank\.example\.com", {"status": 200, "body": seller_body})
