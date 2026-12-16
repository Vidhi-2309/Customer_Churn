"""Generative AI layer: turns a prediction into a retention plan.
Uses Claude when ANTHROPIC_API_KEY is set, otherwise a rule-based plan."""
import json
import logging
import os

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

SYSTEM = (
    "You are a telecom customer retention strategist. Using only the data given, write: "
    "1) a two-sentence risk summary, 2) three concrete retention actions, "
    "3) a short friendly outreach message to the customer. Plain text, under 220 words. "
    "Do not invent prices or discounts; mark any offer as needing approval. "
    "Never mention churn scores to the customer."
)


def rule_based(result, actions):
    lines = [f"Risk level: {result['risk']} ({result['probability']:.0%} chance of churn).", ""]
    drivers = [d for d in result["drivers"] if d["impact"] > 0][:3]
    if drivers:
        lines.append("Main risk drivers: " + ", ".join(f"{d['feature']} = {d['value']}" for d in drivers) + ".")
    if actions:
        lines += ["", "Suggested actions:"]
        lines += [f"- {a['label']} (estimated risk after: {a['probability']:.0%})" for a in actions[:3]]
    else:
        lines += ["", "No single change lowers risk much. Keep up regular check-ins."]
    return "\n".join(lines)


def advise(customer, result, actions):
    if not os.getenv("ANTHROPIC_API_KEY"):
        return {"source": "rules", "text": rule_based(result, actions)}
    try:
        from anthropic import Anthropic

        payload = {"customer": customer, "prediction": result, "tested_actions": actions[:4]}
        msg = Anthropic().messages.create(
            model=MODEL, max_tokens=1500, system=SYSTEM,
            messages=[{"role": "user", "content": json.dumps(payload)}],
        )
        text = "".join(b.text for b in msg.content if b.type == "text")
        return {"source": "claude", "text": text}
    except Exception:
        logging.exception("Claude request failed")
        return {"source": "rules (Claude request failed, see server log)", "text": rule_based(result, actions)}
