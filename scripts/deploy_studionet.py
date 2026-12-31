"""Deploy P2PFiatEscrow to GenLayer Studionet with a throwaway funded account.

The private key is generated in memory and is not written to disk.
"""

from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet
from genlayer_py.transactions import is_successful


CONTRACT_PATH = Path(__file__).resolve().parents[1] / "contracts" / "p2p_fiat_escrow.py"
FUNDING_WEI = 2 * 10**18


def main() -> None:
    account = create_account()
    client = create_client(chain=studionet, account=account)
    print(f"deployer: {account.address}")

    client.fund_account(account.address, FUNDING_WEI)
    fees = client.estimate_transaction_fees()
    code = CONTRACT_PATH.read_text(encoding="utf-8")
    tx_hash = client.deploy_contract(code=code, account=account, fees=fees)
    print(f"deploy tx: {tx_hash}")

    receipt = client.wait_for_finalization(tx_hash, interval=5000, retries=60)
    if not is_successful(receipt):
        raise SystemExit(
            f"deploy failed: {receipt.get('status_name')} / {receipt.get('tx_execution_result_name')}"
        )

    address = receipt.get("recipient") or receipt.get("contract_address")
    if not address:
        tx = client.get_transaction(tx_hash)
        address = tx.get("recipient") or tx.get("contract_address")
    print(f"contract: {address}")

    count = client.read_contract(address=address, function_name="get_escrow_count", args=[])
    print(f"get_escrow_count: {count}")


if __name__ == "__main__":
    main()
