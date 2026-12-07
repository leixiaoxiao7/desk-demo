"""Router: maps user text to skill or terminal action.

Implements the routing cascade per TECH_PLAN §7.5:
1. pending - editing a pending action
2. rule - high-precision regex patterns
3. sticky - short response following last skill
4. embedding - cosine similarity with skill examples
5. llm - LLM classification as fallback
6. fallback - clinic_faq if all else fails
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import numpy as np

if TYPE_CHECKING:
    from app.agent.skills import SkillSpec
    from app.protocol.events import Lang
    from app.providers.base import LLMProvider, Message
    from app.voice.language import is_short


# Terminal routes per §7.5
TERMINAL_ROUTES = {
    "medical_advice": "decline_medical_advice",
    "out_of_scope": "decline_out_of_scope",
    "handoff": "handoff_requested",
}

# Service-flow skills whose mid-flow utterances must not fall through to
# clinic_faq: a caller giving a name or picking a time mid-booking is not
# asking an FAQ. The final fallback continues the recent flow instead.
SERVICE_SKILLS = frozenset({"booking", "manage_appointment", "profile"})
FLOW_FALLBACK_MAX_AGE = 5  # turns


# Pending action edit pattern per §7.5
PENDING_EDIT = re.compile(
    r"改|換|换|唔係|不是|actually|change|instead|遲啲|早啲|晚一点|早一点|另一個|另一个|下一個|下一个|next|other",
    re.IGNORECASE,
)


# Rule patterns per §7.5 - order matters!
RULES: list[tuple[str, re.Pattern]] = [
    # 1. Medical advice → terminal
    (
        "medical_advice",
        re.compile(
            r"(食|吃|服)(咩|乜|什么|甚麼)?(藥|药)|what (medicine|medication)|should i (take|give)|dosage|"
            r"劑量|剂量|係咪.{0,6}病|是不是.{0,6}病|診斷|诊断|antibiotics",
            re.IGNORECASE,
        ),
    ),
    # 1.5. Handoff → terminal
    (
        "handoff",
        re.compile(
            r"轉真人|轉人工|转人工|真人|職員|职员|real person|human agent|speak to (a )?(person|human|staff)",
            re.IGNORECASE,
        ),
    ),
    # 2. Forget memory
    (
        "memory_qa",
        re.compile(r"唔好(再)?記|不要(再)?记|别(再)?记|forget|刪除.*記|删除.*记", re.IGNORECASE),
    ),
    # 3. Recall memory (before naming patterns)
    (
        "memory_qa",
        re.compile(
            r"記唔記得|记不记得|还记得|你記得|do you remember|我上次|之前(講|说)過",
            re.IGNORECASE,
        ),
    ),
    # 4. Manage existing appointments (before booking)
    (
        "manage_appointment",
        re.compile(
            r"改期|轉時間|换时间|取消.*預約|取消.*预约|reschedule|cancel my|"
            r"我(嘅|的)預約|我(嘅|的)预约|my appointment|有咩預約|有什么预约|"
            r"下次.{0,8}(幾時|几时|什么时候|甚麼時候)|when is (my|her|his) (next )?appointment",
            re.IGNORECASE,
        ),
    ),
    # 4.4. Doctor introductions / recommendations (before slot-finding)
    (
        "clinic_faq",
        re.compile(
            r"推薦|推荐|介紹|介绍|擅長|擅长|專長|专长|履歷|履历|"
            r"邊個醫生好|邊位醫生|哪位醫生|哪个医生|咩醫生|乜醫生|"
            r"what\s+doctors?|which\s+doctor|recommend.{0,20}doctor|"
            r"doctor.{0,20}(recommend|good\s+at|speciali[sz]e|profile|background|experience)",
            re.IGNORECASE,
        ),
    ),
    # 4.5. Slot-finding patterns (before generic booking) - for sl-zh-01 and similar
    (
        "booking",
        re.compile(
            r"有冇.{0,20}醫生|有没有.{0,20}医生|邊個醫生|边个医生|找.{0,20}医生|"
            r"空檔|空档|時段|时段|最早|"
            r"available\s+(slot|doctor|time)|earliest|any\s+doctor",
            re.IGNORECASE,
        ),
    ),
    # 5. Booking (before naming patterns)
    ("booking", re.compile(r"約|约|\bbook\b|make an appointment", re.IGNORECASE)),
    # 5.5. Clinic FAQ service questions (after booking/manage rules)
    (
        "clinic_faq",
        re.compile(
            r"parking|泊車|停車|停车|保險|保险|insurance|牙科|dental",
            re.IGNORECASE,
        ),
    ),
    # 6. Identity: phone + surname
    (
        "profile",
        re.compile(
            r"(電話|电话|phone|number).{0,30}(姓|surname)|(姓|surname).{0,30}(電話|电话|phone|number)",
            re.IGNORECASE,
        ),
    ),
    # 6.5. New patient registration
    (
        "profile",
        re.compile(
            r"登記|登记|註冊|注册|新病人|新用戶|新用户|"
            r"new\s+(patient|user)|register|sign[ -]?up|第一次(嚟|來|睇|看).{0,10}(診所|诊所|呢度|这里|這裡)",
            re.IGNORECASE,
        ),
    ),
    # 7. Naming patterns
    (
        "profile",
        re.compile(
            r"我(叫|姓)|我嘅名|我的名字|my name is|call me|叫我做|"
            r"[一-鿿]{2,4}[嘅的][一-鿿](字)?[，,。]|"
            r"(阿媽|媽媽|妈妈|阿爸|爸爸|個仔|儿子|個女|女儿|老公|老婆|太太|husband|wife)(叫|嘅名|個名|个名|的名字|'?s name)|"
            r"\b(his|her)\s+name\s+is\b|"
            r"讀做|读作|pronounced|save.{0,20}name",
            re.IGNORECASE,
        ),
    ),
]


@dataclass
class RouteResult:
    """Result of routing."""

    skill: str  # Skill name or terminal route
    method: Literal["pending", "rule", "sticky", "embedding", "llm", "fallback"]
    score: float | None = None  # For embedding/llm methods
    is_terminal: bool = False


@dataclass
class RoutingContext:
    """Context for routing decision."""

    text: str
    pending_action: dict | None  # Pending action if any
    last_skill: str | None  # Previous turn's skill
    is_short: bool  # Whether text is short (from voice.language.is_short)
    offered_slots: bool = False  # True when find_available_slots offered slots awaiting a pick
    last_service_skill: str | None = None  # Last booking/manage_appointment/profile skill
    service_skill_age: int | None = None  # Turns since last_service_skill was routed


class Router:
    """Routes user text to skill using cascade of methods.

    Per §7.5:
    1. pending - if pending action and text matches PENDING_EDIT
    2. rule - high-precision regex
    3. sticky - short text continues last skill
    4. embedding - cosine similarity with skill examples
    5. llm - LLM classification
    6. fallback - clinic_faq
    """

    def __init__(
        self,
        skills: dict[str, SkillSpec],
        embedder,  # Embedder protocol
        llm: LLMProvider | None = None,
        embed_min: float = 0.55,
        embed_margin: float = 0.05,
    ):
        """Initialize router.

        Args:
            skills: Loaded skill specs
            embedder: Embedding provider for skill examples
            llm: LLM provider for fallback classification (optional)
            embed_min: Minimum embedding score threshold
            embed_margin: Minimum margin over second-best score
        """
        self.skills = skills
        self.embedder = embedder
        self.llm = llm
        self.embed_min = embed_min
        self.embed_margin = embed_margin

        # Build embedding index
        self._build_embedding_index()

    def _build_embedding_index(self):
        """Build embedding index from skill examples.

        Creates:
        - self.example_embeddings: numpy array of shape (N, dim)
        - self.example_skills: list of skill names for each example
        """
        # If no embedder, create empty index
        if self.embedder is None:
            self.example_embeddings = np.array([])
            self.example_skills = []
            return

        examples = []
        skills_list = []

        for skill_name, skill in self.skills.items():
            for example in skill.examples:
                examples.append(example)
                skills_list.append(skill_name)

        # Embed all examples
        embeddings = []
        for example in examples:
            emb = self.embedder.embed(example)
            embeddings.append(emb)

        self.example_embeddings = np.array(embeddings)
        self.example_skills = skills_list

    def route(self, ctx: RoutingContext) -> RouteResult:
        """Route user text to skill or terminal.

        Implements cascade per §7.5.
        """
        text_lower = ctx.text.casefold()

        # 1. Pending action edit
        if ctx.pending_action and PENDING_EDIT.search(text_lower):
            skill = self._pending_action_skill(ctx.pending_action)
            return RouteResult(skill=skill, method="pending")

        # 2. Rule-based routing
        for skill_or_terminal, pattern in RULES:
            if pattern.search(text_lower):
                # Check if terminal
                if skill_or_terminal in TERMINAL_ROUTES:
                    return RouteResult(
                        skill=skill_or_terminal,
                        method="rule",
                        is_terminal=True,
                    )
                return RouteResult(skill=skill_or_terminal, method="rule")

        # 2.5. Sticky - short text continues last skill
        if ctx.is_short and ctx.last_skill:
            return RouteResult(skill=ctx.last_skill, method="sticky")

        # 2.6. Booking continuation - collecting details (name, service, time)
        # or picking a offered slot must stay in booking so propose_booking /
        # find_available_slots remain available. Without this, utterances like
        # "His name is Bob, general test" or "Three PM I think" fall through to
        # clinic_faq. RULES above still win for cancel, handoff, profile save, etc.
        if ctx.last_skill == "booking":
            return RouteResult(skill="booking", method="sticky")

        # 3. Embedding-based routing
        emb_result = self._route_embedding(ctx.text)
        if emb_result:
            return emb_result

        # 4. LLM fallback classification
        if self.llm:
            llm_result = self._route_llm(ctx.text)
            if llm_result:
                return llm_result

        # 5. Final fallback - continue an in-flight service flow if one was
        # active recently; only genuine out-of-flow text lands in clinic_faq.
        if (
            ctx.last_service_skill
            and ctx.service_skill_age is not None
            and ctx.service_skill_age <= FLOW_FALLBACK_MAX_AGE
        ):
            return RouteResult(skill=ctx.last_service_skill, method="fallback")
        return RouteResult(skill="clinic_faq", method="fallback")

    def _pending_action_skill(self, action: dict) -> str:
        """Map pending action kind to skill."""
        kind = action.get("kind", "")
        if kind == "book":
            return "booking"
        elif kind in ("reschedule", "cancel"):
            return "manage_appointment"
        elif kind == "profile_update":
            return "profile"
        elif kind == "forget":
            return "memory_qa"
        else:
            # Unknown action, fallback to booking
            return "booking"

    def _route_embedding(self, text: str) -> RouteResult | None:
        """Route using embedding similarity.

        Returns RouteResult if top score >= embed_min and leads second by >= embed_margin.
        """
        # Check if we have any examples
        if len(self.example_embeddings) == 0:
            return None

        # Embed query
        query_emb = self.embedder.embed(text)

        # Compute cosine similarities
        query_norm = query_emb / (np.linalg.norm(query_emb) + 1e-9)
        example_norms = self.example_embeddings / (
            np.linalg.norm(self.example_embeddings, axis=1, keepdims=True) + 1e-9
        )
        similarities = example_norms @ query_norm

        # Find top 2
        if len(similarities) == 0:
            return None

        top_indices = np.argsort(similarities)[-2:][::-1]
        top_score = similarities[top_indices[0]]
        second_score = similarities[top_indices[1]] if len(top_indices) > 1 else 0.0

        # Check thresholds
        if top_score >= self.embed_min and (top_score - second_score) >= self.embed_margin:
            top_skill = self.example_skills[top_indices[0]]
            return RouteResult(skill=top_skill, method="embedding", score=float(top_score))

        return None

    def _route_llm(self, text: str) -> RouteResult | None:
        """Route using LLM classification.

        Categories: 6 skills + medical_advice + out_of_scope + handoff
        Returns None if LLM fails or returns invalid category.
        """
        categories = list(self.skills.keys()) + [
            "medical_advice",
            "out_of_scope",
            "handoff",
        ]

        # Build classification schema
        schema = {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": categories},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["category"],
            "additionalProperties": False,
        }

        # Build messages
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a routing classifier for a clinic voice assistant. "
                    "Classify the user's message into one of these categories:\n"
                    + "\n".join(f"- {cat}" for cat in categories)
                ),
            },
            {"role": "user", "content": text},
        ]

        # Convert dicts to Message objects
        from app.providers.base import Message

        message_objs = [Message(**m) for m in messages]

        try:
            # Call LLM with timeout
            result = self.llm.complete_json(
                message_objs, schema, temperature=0, timeout=3.0
            )

            category = result.get("category")
            if category not in categories:
                return None

            # Check if terminal
            is_terminal = category in TERMINAL_ROUTES

            return RouteResult(
                skill=category,
                method="llm",
                score=result.get("confidence"),
                is_terminal=is_terminal,
            )

        except Exception:
            # LLM failed, return None to trigger fallback
            return None
