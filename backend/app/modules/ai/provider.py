"""Language-model and embedding ports, with deterministic mocks for development and tests."""

import hashlib
import json
import math
import re
from collections.abc import Callable
from typing import Any, NamedTuple, Protocol

from pydantic import BaseModel

from app.core.util import search_tokens


class ModelRequest(BaseModel):
    """`system` holds trusted rules. `data` is JSON that may contain untrusted text."""

    system: str
    data: dict[str, Any]
    schema_name: str
    json_schema: dict[str, Any]
    model: str | None = None
    max_output_tokens: int = 3000

    def user_text(self) -> str:
        return json.dumps(self.data, ensure_ascii=False)


class ModelResult(BaseModel):
    text: str
    model: str
    input_tokens: int
    output_tokens: int


class Embeddings(NamedTuple):
    vectors: list[list[float]]
    tokens: int


class ChatModel(Protocol):
    """Raise RetryableError for transient failures and ProviderRejected for permanent ones."""

    is_mock: bool

    def generate(self, request: ModelRequest) -> ModelResult: ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> Embeddings: ...


class MockEmbedder:
    """Hashes words into a vector, so texts that share words are similar. Not semantic."""

    def __init__(self, dimensions: int) -> None:
        self._dimensions = dimensions

    def embed(self, texts: list[str]) -> Embeddings:
        return Embeddings([self._vector(t) for t in texts], sum(len(t) // 4 + 1 for t in texts))

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        for token in search_tokens(text, limit=5000):
            if len(token) >= 3:
                digest = hashlib.sha256(token.encode()).digest()
                vector[int.from_bytes(digest[:4], "big") % self._dimensions] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


def detect_language(text: str) -> str:
    sinhala = bool(re.search(r"[\u0D80-\u0DFF]", text))
    tamil = bool(re.search(r"[\u0B80-\u0BFF]", text))
    latin = bool(re.search(r"[A-Za-z]{3,}", text))
    if sinhala + tamil + latin > 1:
        return "mixed"
    return "si" if sinhala else "ta" if tamil else "en"


_INTENTS: list[tuple[str, str]] = [
    ("human_request", r"\b(human|agent|person|manager)\b|කෙනෙක්|மனிதர்"),
    ("complaint", r"\b(complain\w*|broken|damaged|terrible|worst|refund)\b|පැමිණිල්ල|கெட்ட|புகார்"),
    ("not_interested", r"\bnot interested\b|\bno thanks\b"),
    ("order_request", r"\b(order|buy|purchase|take it)\b|ගන්න|ඕන|வாங்க|வேண்டும்"),
    ("pricing_inquiry", r"\b(price|cost|how much|kiyada)\b|මිල|කීයද|விலை|எவ்வளவு"),
    ("availability_inquiry", r"\b(stock|available|size)\b|තියෙනවද|இருக்கா"),
    ("delivery_inquiry", r"\b(deliver\w*|shipping|ship)\b|ඩිලිවරි|டெலிவரி"),
    ("greeting", r"^\s*(hi|hello|hey|ayubowan)\b|ආයුබෝවන්|හෙලෝ|வணக்கம்"),
]


class MockModel:
    """Rule-based stand-in for a real model. It answers only from the facts it receives."""

    is_mock = True

    def __init__(self) -> None:
        # Tests can queue raw outputs or errors, including malformed and hostile ones.
        self.scripted: list[str | Exception | Callable[[ModelRequest], str]] = []
        self.requests: list[ModelRequest] = []

    def generate(self, request: ModelRequest) -> ModelResult:
        self.requests.append(request)
        if self.scripted:
            step = self.scripted.pop(0)
            if isinstance(step, Exception):
                raise step
            text = step if isinstance(step, str) else step(request)
        elif request.schema_name == "summary":
            turns = request.data.get("conversation", [])
            last = turns[-1]["text"] if turns else ""
            text = json.dumps(
                {"summary": f"[Simulated summary] {len(turns)} messages. Latest: {last[:200]}"}, ensure_ascii=False
            )
        else:
            text = json.dumps(self._reply(request.data), ensure_ascii=False)
        return ModelResult(
            text=text, model="mock", input_tokens=len(request.user_text()) // 4, output_tokens=len(text) // 4
        )

    def _reply(self, data: dict[str, Any]) -> dict[str, Any]:
        message = str(data.get("customer_message", ""))
        products = data.get("products", [])
        knowledge = data.get("knowledge", [])
        intent = next((name for name, p in _INTENTS if re.search(p, message, re.IGNORECASE)), "other")
        answered = True
        if intent == "greeting":
            reply = f"Hello! Welcome to {data['business']['name']}. How can we help you today?"
        elif intent == "not_interested":
            reply = "No problem at all. Thank you for letting us know."
        elif intent == "delivery_inquiry" and data["business"].get("delivery"):
            reply = str(data["business"]["delivery"])
        elif products and intent not in ("human_request", "complaint"):
            item = products[0]
            options = ", ".join(o["option"] for o in item["options"] if o["in_stock"]) or "none in stock right now"
            reply = f"{item['name']} is {item['options'][0]['price']}. Available options: {options}."
        elif knowledge and intent not in ("human_request", "complaint"):
            reply = str(knowledge[0]["text"])[:400]
        else:
            answered, reply = False, ""
        return {
            "reply": reply, "language": detect_language(message), "intent": intent,
            "lead_score": {"order_request": 85, "pricing_inquiry": 60}.get(intent, 35),
            "confidence": 0.9 if answered else 0.2, "requires_human": not answered,
            "suggested_action": "send_reply" if answered else "handover",
            "product_ids": [products[0]["id"]] if products else [],
            "customer_details": {"name": None, "email": None, "location": None},
        }
