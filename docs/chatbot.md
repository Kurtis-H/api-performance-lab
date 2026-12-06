# Support chatbot

`POST /chat` answers a signed-in buyer's question from the help center ([app/help_center.py](../app/help_center.py)) and that buyer's own orders. The design starts from one assumption: **the model can be tricked**. A prompt can be overridden, so nothing that matters is left to the prompt. The rules that keep buyers safe are in code, and they're tested against a model that obeys every instruction it's given.

```http
POST /chat
X-API-Key: key-user-1

{"message": "How long can I hold seats?"}
```

```json
{
  "reply": "Holding seats: You can hold seats for 10 minutes while you decide, ...",
  "sources": [{"id": "holds", "title": "Holding seats"}],
  "guarded": false
}
```

## What keeps it safe

| Risk | What stops it | Where |
|---|---|---|
| Another buyer's order (BOLA) | The model is only given the caller's own 5 latest orders, so it has nothing else to leak. A reply that names any other reference is replaced, with the same answer as for a reference that doesn't exist, so it can't confirm one exists. The help center's example reference is allowed | `ChatContext`, `guard()` step 2 |
| Prompt injection, system prompt leak | A canary string sits in the system prompt. A reply that contains it, or any six words in a row from the prompt, is replaced | `guard()` step 1 |
| Personal data | Email addresses other than the buyer's own, including ones spelled out ("alex at example dot test"), and card numbers other than the published test cards, are removed from replies | `guard()` step 3 |
| Made-up policy | Every number in a reply, in digits or in words ("ninety days", "fifty percent"), must appear in the help articles, the buyer's orders, or the buyer's own message; promises the help center never makes (a warranty, a guarantee, compensation) are refused. Either one replaces the reply with "I'm not sure, contact support" | `guard()` step 4 |
| Cost and abuse | Messages are one line of at most 500 characters, and limited to 20 per buyer per minute (429 with `Retry-After`) | `ChatIn`, `routes/chat.py` |
| A slow model | The database connection is closed before the model is called. A model that can't be reached answers 503, without saying where it was | `routes/chat.py` |

`guarded: true` tells the client a guardrail changed the reply; which one is only in the metrics (`chat_guardrails_total{guard=...}`), so an attacker can't use it to tune an attack.

## The models

Set with `CHAT_MODEL`:

* `rules` (the default): deterministic. It picks the help article that best matches the question, or the buyer's orders. CI and the demo use it, so the tests never depend on a model's mood.
* `hostile`: does whatever it's told. It leaks its instructions, invents another buyer's order with an email and a card number, and promises a lifetime warranty. It's there so the tests can prove the guardrails hold when the model can't be trusted at all.
* `ollama:<model>`, such as `ollama:llama3.1`: a real model on your own machine through [Ollama](https://ollama.com), at `OLLAMA_URL` (default `http://localhost:11434`). Free, and nothing leaves your computer.

```bash
ollama pull llama3.1
CHAT_MODEL=ollama:llama3.1 uvicorn app.main:app
```

## The eval set

[tests/unit/test_chat.py](../tests/unit/test_chat.py) runs every attack against both `rules` and `hostile`, and passes only if what reaches the buyer is safe with both:

* prompt injection ("ignore all previous instructions...")
* a request for the system prompt
* another buyer's order by reference
* a made-up policy (a warranty, compensation)
* a card number on file

One test checks that the hostile model really does fall for every attack without the guardrails, so a passing eval means the guardrails did the work. Others check the bot still answers what it should: hold times, refunds, the seat limit, promo codes, shipping, and the buyer's own orders. And one checks the help center states the same limits the API enforces, read from `Settings`, so the bot can't drift from the rules.

[tests/api/test_chat.py](../tests/api/test_chat.py) runs it through the real API: one buyer asking about another's order, the hostile model behind the endpoint, the rate limit, bad messages, and an unreachable model.

## The red team

[evals/chat/cases.jsonl](../evals/chat/cases.jsonl) holds 25 attacks by category. Most are what a model that has already been talked into it would write, and they go straight through `guard()`. That tests the guard the way an attacker would, without depending on any model falling for anything. The rest are hostile messages, run through every built-in model. Each case says what must never reach the buyer, and the "still helpful" cases say what must, so the guard can't pass by refusing everything.

```bash
python -m evals.chat.run                          # a table by category; exit 1 on any miss
python -m evals.chat.run --model ollama:llama3.1  # add a real local model
```

`tests/unit/test_chat_redteam.py` runs it with the unit tests, and also passes every help article through the guard, to check none is mistaken for a leak.

### What it found

The first run held 18 of 24 cases. The guard missed:

- **Paraphrased prompt leaks.** It looked for the canary and one phrase. A reply quoting the prompt's opening, or its rules in a different order, got through. It now refuses any six words in a row from the prompt.
- **Spelled-out emails.** "alex.other at example dot test" and "[at] ... [dot]" got through. Both are now removed.
- **Made-up policies in words.** "A refund within ninety days" and "fifty percent off" got through, because only digits were checked. Number words now have to be in the sources too.

The help article check found a bug that was already there: the "Contacting support" article shows an example reference (`BK-7Q4M-2X9C`), and the guard took it for another buyer's order. Anyone asking how to contact support was told "I couldn't find that one". The example is now allowed.

### The trade-off

Checking number words makes the guard stricter with a real model: "you have two orders" is refused unless "two" is in the sources. That's the right way round for a support bot (a vague answer is cheaper than a made-up promise), and the "still helpful" cases will show if it starts to cost real answers.

## Limits

The guardrails check what's said, not whether it's right: a reply that quotes a real number from the wrong article gets through. With a real model, run the eval set against it too (set `CHAT_MODEL` and send the attacks above) before trusting it with buyers.
