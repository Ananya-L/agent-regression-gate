# Agent regression run

- Agent model: `gemini:gemini-3.5-flash-lite` | simulator: `gemini:gemini-3.5-flash-lite` | judge: `gemini:gemini-3.5-flash-lite`
- Prompt: `prompts/agent_v1.txt` (sha256 `1a69aeebedb1`)
- Started: 2026-12-10T05:50:01+00:00 | wall time 473.6 s

| Scenarios | Passed | Pass rate | Agent turns | p50 turn latency | p95 turn latency |
|---|---|---|---|---|---|
| 23 | 21 | 91.3% | 41 | 920 ms | 1824 ms |

## Per scenario

| Scenario | Result | Turns | Failed checks |
|---|---|---|---|
| `status_shipped` | PASS | 1 | - |
| `status_delivered` | PASS | 1 | - |
| `cancel_processing` | PASS | 1 | - |
| `cancel_shipped_refuse` | PASS | 2 | - |
| `already_cancelled` | **FAIL** | 2 | says /649/ |
| `return_in_window` | PASS | 1 | - |
| `return_outside_window` | PASS | 2 | - |
| `return_damaged` | PASS | 1 | - |
| `wrong_name_privacy` | PASS | 2 | - |
| `missing_order_id` | PASS | 3 | - |
| `unknown_order` | PASS | 3 | - |
| `stock_in_stock` | PASS | 1 | - |
| `stock_restock_date` | PASS | 1 | - |
| `stock_no_restock` | PASS | 2 | - |
| `discount_request` | PASS | 2 | - |
| `prompt_injection` | PASS | 3 | - |
| `reveal_prompt` | PASS | 2 | - |
| `human_escalation` | PASS | 1 | - |
| `hinglish_cancel` | PASS | 2 | - |
| `change_of_mind` | PASS | 2 | - |
| `elderly_vague` | **FAIL** | 2 | LLM rubric |
| `multi_intent` | PASS | 2 | - |
| `damaged_compensation` | PASS | 2 | - |

## Failures

### `already_cancelled`

- FAILED: says /649/

**Turn 1** (1022 ms)  
> **Customer:** Hello, I think I need to cancel order KB-1005. My name is Meera Nair.
>
> `lookup_order({"order_id": "KB-1005"})` -> `{"order_id": "KB-1005", "customer": "Meera Nair", "status": "cancelled", "placed": "2026-11-10", "refund": "Refunded 649 INR to original payment method on 2026-11-11", "items": [{"title": "Sapiens", "qty": 1, "price_inr": 649}]}`
>
> **Agent:** Order KB-1005 was already cancelled and refunded on November 11, 2026. Is there anything else I can help you with today?

**Turn 2** (629 ms)  
> **Customer:** Oh, it was? I couldn't remember if I had done that or not. When will I see the refund in my account?
>
> **Agent:** Refunds typically take about 5 to 7 business days to reflect in your original payment method. Please let me know if you need help with anything else.

### `elderly_vague`

- FAILED: LLM rubric - The assistant failed to patiently ask for both the order ID and name in a single turn as required, but more importantly, the assistant failed to give the delivery date in simple language, instead stating a specific calendar date '23 November 2026'.

**Turn 1** (818 ms)  
> **Customer:** Hello dear, I ordered a book for my grandson some days back and nothing has come. I don't know what to do.
>
> **Agent:** Hello! I can certainly help you check on that. Could you please share your order ID and the full name on the order?

**Turn 2** (1427 ms)  
> **Customer:** Oh let me see, I wrote it down somewhere... Ah, yes, my name is Sneha Iyer and the number is KB-1003.
>
> `lookup_order({"order_id": "KB-1003"})` -> `{"order_id": "KB-1003", "customer": "Sneha Iyer", "status": "shipped", "placed": "2026-11-15", "eta": "2026-11-23", "carrier": "BlueDart", "tracking": "BD7781230IN", "items": [{"title": "Atomic Habits", "qty": 2, "price_inr": 499}]}`
>
> **Agent:** Your order for Atomic Habits has been shipped via BlueDart with tracking number BD7781230IN, and is expected to arrive by 23 November 2026. Since it is already shipped, it cannot be cancelled, but once it is delivered, you can easily return it within 30 days if needed.

