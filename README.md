# P2P Fiat Escrow

An Intelligent Contract for peer-to-peer OTC trades where the crypto leg is locked on GenLayer and the fiat leg happens off-chain by bank transfer, mobile money, or a similar rail.

The seller locks GEN. The buyer pays off-chain and submits a public evidence URL plus a statement. The seller can confirm, or dispute with counter-evidence. If the parties disagree, validators fetch the public evidence and reach consensus on a structured payment verdict before GEN is released or refunded.

This is a reusable escrow primitive: one contract holds many independent trades, each with its own parties, terms, deadlines, and evidence.

## Why this needs GenLayer

A normal smart contract can hold GEN and enforce timeouts. It cannot read a bank receipt page or decide whether a mobile-money screenshot matches the agreed payee, amount, currency, and reference. That judgment is non-deterministic: different validators may fetch slightly different page text and different models may word the analysis differently. GenLayer's equivalence principle is what makes the settlement safe to execute on-chain.

## Architecture

- `contracts/p2p_fiat_escrow.py` — the Intelligent Contract
- `tests/direct/` — direct-mode tests with mocked web and LLM calls
- `scripts/deploy_studionet.py` — Studionet deploy with a throwaway account
- `scripts/interact.py` — read a deployment and optionally open a demo escrow

One deployment stores many escrows in a `TreeMap[u256, Escrow]`. Each escrow records the seller, buyer, locked GEN amount, fiat terms, evidence, deadlines, and the last consensus verdict.

Open offers are supported: pass an empty buyer address, fund the escrow, and the first accepting buyer is bound to the trade.

## State machine

```mermaid
stateDiagram-v2
    [*] --> Created: seller creates terms
    Created --> Funded: seller locks exact GEN
    Created --> Cancelled: seller cancels or fund window expires
    Funded --> PaymentClaimed: buyer submits evidence
    Funded --> Refunded: payment window expires
    PaymentClaimed --> Released: seller confirms
    PaymentClaimed --> Disputed: seller disputes
    PaymentClaimed --> Released: seller stays silent past the response window
    Disputed --> Released: consensus verdict is release
    Disputed --> Refunded: consensus verdict is refund
    Disputed --> Disputed: insufficient evidence, retries remain
    Disputed --> Refunded: retries exhausted or dispute window expires
    Released --> [*]
    Refunded --> [*]
    Cancelled --> [*]
```

Deadlines:

| State | Window | Timeout result |
| --- | --- | --- |
| Created | 24 hours to fund | Cancelled |
| Funded | seller-chosen payment window, 60 seconds to 7 days | Refunded to seller |
| PaymentClaimed | 24 hours for the seller to confirm or dispute | Released to buyer |
| Disputed | 48 hours | Refunded to seller if still unresolved |

`poke_timeout` is permissionless, so a stuck trade can be closed by anyone after the deadline.

## Consensus and equivalence

Dispute resolution does not trust the leader's JSON shape. The leader and every validator independently:

1. Fetch the buyer evidence URL, and the seller evidence URL when one was submitted.
2. Run programmatic checks, including whether the locked payment reference appears in the fetched text or the buyer statement.
3. Ask an LLM for a strict verdict object: `release`, `refund`, or `insufficient_evidence`, plus confidence and match flags.
4. Normalize the answer. Confidence below 70, a failed buyer-page fetch, a missing reference, or detected prompt injection becomes `insufficient_evidence`.

The validator re-runs that whole task. It accepts the leader only when:

- the verdict enum matches,
- `injection_detected` and buyer-fetch success match,
- confidence differs by at most 15 points,
- both sides are on the same side of the confidence threshold,
- and a `release` verdict also agrees on the payment, amount, payee, and reference flags.

Rationale text is stored for audit and is not part of the equivalence check. Settlement happens only after consensus, in deterministic code: release pays the buyer, refund pays the seller, and insufficient evidence leaves the escrow disputed until three attempts or the dispute deadline, then refunds the seller so GEN cannot remain locked forever.

This is a custom `gl.vm.run_nondet` leader/validator pair. `strict_eq` is the wrong tool here because independent LLM runs will not produce identical prose. A format-only validator would also be unsafe: it would accept any well-formed leader answer without checking the evidence.

## Security considerations

- Only the seller can fund, cancel, confirm, or open a dispute. Only the bound buyer can claim payment. A stranger cannot resolve a dispute during the first hour.
- Funding must equal the declared amount. The contract never treats an unbound open offer as claimed.
- Evidence URLs must be `https`, at most 512 characters, free of credentials and whitespace, and must not point at localhost or private IP ranges.
- Statements, terms, and payee details have explicit length limits.
- Party text and fetched pages are wrapped in `BEGIN_UNTRUSTED` / `END_UNTRUSTED` blocks. Delimiter strings inside that material are neutralized. The prompt tells the model to ignore instructions found in evidence and to set `injection_detected` when it sees them.
- The payment reference check is programmatic and is given to the model as ground truth.
- A buyer statement alone cannot produce a release.
- Timeouts are based on the transaction datetime, which every validator sees identically.
- GEN payouts use `gl.chain.Account(...).emit_transfer` after the escrow amount is cleared, so a second settlement cannot pay twice.

## Limits

- The contract judges public web evidence. It cannot see a private banking app, and a forged public page can still fool a model if the page looks authentic.
- Evidence URLs must stay publicly reachable. A page that changes between leader and validator execution can cause a temporary consensus failure and a retry.
- Mobile-money and bank pages vary widely. The locked reference, amount, currency, and payee details should be specific.
- This is not a licensed money-transmission service, and it does not custody fiat.
- Studionet state is temporary. Direct-mode tests mock web and LLM calls; they do not replace a live consensus run.
- `genlayer-test` 0.31.0rc1 is required for JSON LLM mocks against the current Python runner. The stable 0.30.2 mock returns a parsed object, while the current SDK expects JSON prompt results as text.

## Develop and test

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
genvm-lint download --version v0.6.0-rc20
genvm-lint check contracts/p2p_fiat_escrow.py
pytest tests/direct -v
```

Direct-mode coverage includes the confirm happy path, dispute release, dispute refund, insufficient-evidence retries, validator disagreement, timeouts, role checks, and evidence validation.

## Deploy and interact

### GenLayer Studio

1. Open [studio.genlayer.com](https://studio.genlayer.com/).
2. Load `contracts/p2p_fiat_escrow.py`. The constructor takes no arguments.
3. Deploy, then call `create_escrow` or `create_and_fund`.
4. Fund with GEN equal to the escrow amount, claim with an evidence URL, and confirm or dispute.

### CLI

```bash
genlayer network set studionet
genlayer deploy --contract contracts/p2p_fiat_escrow.py
```

Studionet charges protocol fees. If the CLI or wallet path requires a fee quote, estimate fees before the write.

### Script

```bash
python scripts/deploy_studionet.py
python scripts/interact.py <contract_address>
python scripts/interact.py <contract_address> --create
```

The deploy script creates a throwaway account, funds it through the Studionet faucet RPC, deploys, and reads `get_escrow_count`.

## Studionet deployment

Deployed to Studionet (`https://studio.genlayer.com/api`, chain 61999) with a throwaway account.

- Contract: `0x8B16beE57216180B2e296815e1380bAEC9fDb6B7`
- Deploy transaction: `0x38a1a5bd07c75236adb4c74c473a9aa322ca994efb4cd417dd5cbafe0fa8f7d6`
- Result: finalized, accepted, `FINISHED_WITH_RETURN`
- Post-deploy read: `get_escrow_count` returned `0`, and `get_config` returned the confidence threshold `70`

Studio import: open [studio.genlayer.com](https://studio.genlayer.com/) and load the contract by that address.

## Methods

| Method | Who | Effect |
| --- | --- | --- |
| `create_escrow` | seller | Records terms. Empty buyer means an open offer. |
| `fund_escrow` | seller, payable | Locks the exact GEN amount. |
| `create_and_fund` | seller, payable | Creates and funds in one transaction. |
| `accept_escrow` | buyer | Binds the caller to an open funded offer. |
| `cancel_unfunded` | seller | Cancels before funding. |
| `claim_payment` | buyer | Submits evidence URL and statement. |
| `confirm_payment` | seller | Releases GEN to the buyer. |
| `dispute_payment` | seller | Opens a dispute with optional counter-evidence. |
| `update_dispute_evidence` | buyer or seller | Replaces that party's evidence while disputed. |
| `resolve_dispute` | party, or anyone after 1 hour | Runs consensus judgment and settles or records insufficient evidence. |
| `poke_timeout` | anyone | Applies the deadline for the current state. |
| `get_escrow`, `get_escrow_count`, `list_escrow_ids`, `get_config` | anyone | Read state. |
