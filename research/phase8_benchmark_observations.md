# Phase 8 local RAG experiment (24 December 2026, IST)

Results reported by the developer on the Asus Windows laptop for repository ID 8, indexed synthetic Phase 8 demo.

| Mode | Model | Expected-file retrieval | Complete expected-file citation rate | Median retrieval (ms) | Median total (ms) |
|---|---|---:|---:|---:|---:|
| Lexical evidence only | None | 4/4 | N/A | 1.4 | 1.85 |
| Hybrid | Qwen 2.5 1.5B | 4/4 | 3/4 | 851.2 | 1726.75 |
| Hybrid | Qwen 2.5 3B | 4/4 | 3/4 | 229.35 | 1504.55 |

Both models returned four answers with structurally validated source IDs. All three runs passed the lexical no-hit control. Complete citation coverage is a different metric from factual support or answer accuracy.

Manual review:
- Both models correctly state 15 minutes for password reset token expiry.
- The 1.5B model incorrectly claims rounding up to a whole number for the cart total. The code subtracts discount and floors at zero with max(Decimal("0"), ...), without rounding. The 3B answer mentions subtracting discount but omits the detailed subtotal calculation and zero floor.
- The 1.5B correctly names mailer.send but omits the recipient, subject and order ID. The 3B names the wrapper function but lacks implementation details.
- The 1.5B checkout answer covers only cart calculation, not payment or confirmation. The 3B mentions both imported helper functions but omits checkout.py citation, payment charge, return value and details.
- Both models missed complete expected-file citations for the multi-file question.

Four manually authored questions and four indexed code chunks are too small for general RAG accuracy, latency or model superiority conclusions. The observed 3B median total time was smaller in these particular runs, not proof the larger model is generally faster. Repeat controlled warm/cold experiments on larger repositories in Phase 10.
