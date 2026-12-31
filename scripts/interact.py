"""Read a deployed P2PFiatEscrow, or create one unfunded escrow.

Usage:
  python scripts/interact.py <contract_address>
  python scripts/interact.py <contract_address> --create
"""

import sys

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet
from genlayer_py.transactions import is_successful


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/interact.py <contract_address> [--create]")

    address = sys.argv[1]
    account = create_account()
    client = create_client(chain=studionet, account=account)
    client.fund_account(account.address, 10**18)

    count = client.read_contract(address=address, function_name="get_escrow_count", args=[])
    print(f"escrow count: {count}")
    config = client.read_contract(address=address, function_name="get_config", args=[])
    print(f"config: {config}")

    if "--create" not in sys.argv:
        return

    fees = client.estimate_transaction_fees_for_write(
        address=address,
        function_name="create_escrow",
        args=[
            "",
            10**16,
            "100.00",
            "USD",
            "bank_transfer",
            "DEMO-REF-1",
            "Demo Seller / 000111",
            "Buyer pays the seller by bank transfer.",
            3600,
        ],
    )
    tx_hash = client.write_contract(
        address=address,
        function_name="create_escrow",
        args=[
            "",
            10**16,
            "100.00",
            "USD",
            "bank_transfer",
            "DEMO-REF-1",
            "Demo Seller / 000111",
            "Buyer pays the seller by bank transfer.",
            3600,
        ],
        fees=fees,
    )
    receipt = client.wait_for_finalization(tx_hash)
    if not is_successful(receipt):
        raise SystemExit("create_escrow failed")
    print(f"create tx: {tx_hash}")
    print(client.read_contract(address=address, function_name="get_escrow", args=[1]))


if __name__ == "__main__":
    main()
