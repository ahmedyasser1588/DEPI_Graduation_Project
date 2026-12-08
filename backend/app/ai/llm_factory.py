"""
Unified LLM Provider Factory
----------------------------
Centralized factory for creating and configuring resilient LangChain chat models
across all AI employees (Karim, Nora, Tarek, Salma, Youssef, Alex) and RAG generation.

Design highlights:
1. Highest-limit primary routing: prefers Google Gemini Flash models when `GOOGLE_API_KEY`
   is available (high TPM & context budget) before OpenAI and Groq (8,000 TPM free cap).
2. Real multi-model + multi-provider fallback chain that works cleanly WITH `.bind_tools()`
   and `.with_structured_output()` via `ResilientChatModel` (fixing LangChain's
   `RunnableWithFallbacks` missing those methods).
3. Clean OpenAI-compatible Google Gemini `BaseChatModel` adapter preserving Gemini
   `thought_signature` (`extra_content`) across multi-turn ReAct tool loops without
   requiring extra heavyweight packages.
4. Prompt & conversation history trimming helpers to keep token usage lean.
"""

import json
import logging
import re
from enum import Enum
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence, Type, Union

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, Field

from app.core.config import settings

logger = logging.getLogger(__name__)

_GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class LLMProvider(str, Enum):
    """Supported LLM Providers across the AgentSquad AI workforce."""
    GROQ = "groq"
    OPENAI = "openai"
    GOOGLE = "google"
    AUTO = "auto"


# ==============================================================================
# Token-Budget Trimming Helpers
# ==============================================================================

def trim_context_block(text: str, max_chars: int = 3500) -> str:
    """Caps large RAG / memory context blocks so fallback models stay within TPM caps."""
    if not text or len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n...[context trimmed for token budget]"


def trim_history_messages(
    messages: Optional[Sequence[BaseMessage]],
    max_messages: int = 12,
    max_total_chars: int = 6000,
) -> List[BaseMessage]:
    """Keeps the most recent messages within a safe message-count & character budget."""
    if not messages:
        return []
    recent = list(messages)[-max_messages:]
    kept: List[BaseMessage] = []
    running_chars = 0
    for msg in reversed(recent):
        content = msg.content if isinstance(msg.content, str) else str(msg.content or "")
        cost = len(content)
        if kept and running_chars + cost > max_total_chars:
            break
        kept.append(msg)
        running_chars += cost
    kept.reverse()
    return kept


# ==============================================================================
# OpenAI-Compatible Google Gemini BaseChatModel (supports tool thought_signatures)
# ==============================================================================

def coerce_message_text(content: Any) -> str:
    """Normalize LangChain/Gemini string or block-list message content into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text_val = item.get("text") or item.get("content")
                if isinstance(text_val, str):
                    parts.append(text_val)
        return "\n".join(p for p in parts if p)
    return str(content)


def _lc_message_to_openai_dict(msg: BaseMessage) -> Dict[str, Any]:
    """Converts a LangChain BaseMessage into an OpenAI-compatible chat message dict."""
    if isinstance(msg, SystemMessage):
        return {"role": "system", "content": coerce_message_text(msg.content)}
    if isinstance(msg, HumanMessage):
        return {"role": "user", "content": coerce_message_text(msg.content)}
    if isinstance(msg, ToolMessage):
        return {
            "role": "tool",
            "tool_call_id": msg.tool_call_id,
            "content": msg.content if isinstance(msg.content, str) else json.dumps(msg.content, default=str),
        }
    if isinstance(msg, AIMessage):
        payload: Dict[str, Any] = {
            "role": "assistant",
            "content": coerce_message_text(msg.content) or None,
        }
        if msg.tool_calls:
            extra_map = (msg.additional_kwargs or {}).get("_tool_call_extra", {})
            tc_list = []
            for tc in msg.tool_calls:
                tc_id = tc.get("id") or "call_0"
                tc_entry: Dict[str, Any] = {
                    "id": tc_id,
                    "type": "function",
                    "function": {
                        "name": tc["name"],
                        "arguments": (
                            tc["args"]
                            if isinstance(tc.get("args"), str)
                            else json.dumps(tc.get("args", {}), ensure_ascii=False)
                        ),
                    },
                }
                if tc_id in extra_map and extra_map[tc_id]:
                    tc_entry["extra_content"] = extra_map[tc_id]
                tc_list.append(tc_entry)
            payload["tool_calls"] = tc_list
        return payload
    return {"role": "user", "content": str(getattr(msg, "content", msg))}


def _extract_tool_calls_from_choice_msg(choice_msg: Any) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    raw_tcs = getattr(choice_msg, "tool_calls", None) or []
    lc_tcs: List[Dict[str, Any]] = []
    extra_map: Dict[str, Any] = {}
    for idx, tc in enumerate(raw_tcs):
        tc_id = getattr(tc, "id", None) or f"call_{idx}"
        fn = getattr(tc, "function", None)
        name = getattr(fn, "name", "") if fn else ""
        raw_args = getattr(fn, "arguments", "{}") if fn else "{}"
        try:
            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
        except json.JSONDecodeError:
            parsed_args = {"raw": raw_args}
        lc_tcs.append({"id": tc_id, "name": name, "args": parsed_args, "type": "tool_call"})
        extra = getattr(tc, "extra_content", None)
        if not extra and hasattr(tc, "model_extra") and isinstance(tc.model_extra, dict):
            extra = tc.model_extra.get("extra_content")
        if extra:
            extra_map[tc_id] = extra
    return lc_tcs, extra_map


def _parse_json_for_schema(text: str, schema: Type[BaseModel]) -> BaseModel:
    cleaned = (text or "").strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return schema.model_validate_json(cleaned)


class GeminiOpenAIChatModel(BaseChatModel):
    """
    Lightweight BaseChatModel backed by `openai.OpenAI` targeting Google's
    OpenAI-compatible Gemini endpoint. Preserves `thought_signature` (`extra_content`)
    for multi-turn ReAct tool calling and supports true async streaming.
    """

    model_name: str = Field(default="gemini-flash-lite-latest")
    api_key: str = Field(...)
    base_url: str = Field(default=_GEMINI_OPENAI_BASE_URL)
    temperature: float = Field(default=0.4)
    max_tokens: int = Field(default=4096)
    bound_tools: Optional[List[Dict[str, Any]]] = Field(default=None)
    response_format: Optional[Dict[str, Any]] = Field(default=None)

    @property
    def _llm_type(self) -> str:
        return "gemini-openai-compat"

    def _build_request_kwargs(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        req: Dict[str, Any] = {
            "model": self.model_name,
            "messages": [_lc_message_to_openai_dict(m) for m in messages],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": stream,
        }
        tools = kwargs.get("tools") or self.bound_tools
        if tools:
            req["tools"] = tools
            if kwargs.get("tool_choice"):
                req["tool_choice"] = kwargs["tool_choice"]
        resp_fmt = kwargs.get("response_format") or self.response_format
        if resp_fmt:
            req["response_format"] = resp_fmt
        if stop:
            req["stop"] = stop
        return req

    def _sync_client(self):
        from openai import OpenAI

        return OpenAI(api_key=self.api_key, base_url=self.base_url, timeout=45.0)

    def _async_client(self):
        from openai import AsyncOpenAI

        return AsyncOpenAI(api_key=self.api_key, base_url=self.base_url, timeout=45.0)

    def _to_chat_result(self, resp: Any) -> ChatResult:
        choice_msg = resp.choices[0].message
        content = getattr(choice_msg, "content", None) or ""
        lc_tcs, extra_map = _extract_tool_calls_from_choice_msg(choice_msg)
        add_kwargs: Dict[str, Any] = {}
        if extra_map:
            add_kwargs["_tool_call_extra"] = extra_map
        ai_msg = AIMessage(content=content, tool_calls=lc_tcs, additional_kwargs=add_kwargs)
        return ChatResult(generations=[ChatGeneration(message=ai_msg)])

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        req = self._build_request_kwargs(messages, stop=stop, stream=False, **kwargs)
        resp = self._sync_client().chat.completions.create(**req)
        return self._to_chat_result(resp)

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        req = self._build_request_kwargs(messages, stop=stop, stream=False, **kwargs)
        resp = await self._async_client().chat.completions.create(**req)
        return self._to_chat_result(resp)

    def _stream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        # If tools are bound, perform non-streamed tool step so thought_signature/tool_calls stay intact
        if kwargs.get("tools") or self.bound_tools:
            res = self._generate(messages, stop=stop, **kwargs)
            msg = res.generations[0].message
            chunk = ChatGenerationChunk(
                message=AIMessageChunk(
                    content=msg.content,
                    tool_calls=getattr(msg, "tool_calls", []),
                    additional_kwargs=getattr(msg, "additional_kwargs", {}),
                )
            )
            if run_manager and isinstance(msg.content, str) and msg.content:
                run_manager.on_llm_new_token(msg.content)
            yield chunk
            return

        req = self._build_request_kwargs(messages, stop=stop, stream=True, **kwargs)
        stream = self._sync_client().chat.completions.create(**req)
        for ev in stream:
            if not getattr(ev, "choices", None):
                continue
            delta = ev.choices[0].delta
            piece = getattr(delta, "content", None) or ""
            if piece:
                if run_manager:
                    run_manager.on_llm_new_token(piece)
                yield ChatGenerationChunk(message=AIMessageChunk(content=piece))

    async def _astream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        if kwargs.get("tools") or self.bound_tools:
            res = await self._agenerate(messages, stop=stop, **kwargs)
            msg = res.generations[0].message
            chunk = ChatGenerationChunk(
                message=AIMessageChunk(
                    content=msg.content,
                    tool_calls=getattr(msg, "tool_calls", []),
                    additional_kwargs=getattr(msg, "additional_kwargs", {}),
                )
            )
            if run_manager and isinstance(msg.content, str) and msg.content:
                await run_manager.on_llm_new_token(msg.content)
            yield chunk
            return

        req = self._build_request_kwargs(messages, stop=stop, stream=True, **kwargs)
        stream = await self._async_client().chat.completions.create(**req)
        async for ev in stream:
            if not getattr(ev, "choices", None):
                continue
            delta = ev.choices[0].delta
            piece = getattr(delta, "content", None) or ""
            if piece:
                if run_manager:
                    await run_manager.on_llm_new_token(piece)
                yield ChatGenerationChunk(message=AIMessageChunk(content=piece))

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "GeminiOpenAIChatModel":
        formatted = [convert_to_openai_tool(t) for t in tools]
        return self.model_copy(update={"bound_tools": formatted})

    def with_structured_output(self, schema: Type[BaseModel], **kwargs: Any) -> Runnable:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        bound = self.model_copy(update={"response_format": {"type": "json_object"}})

        def _invoke_with_schema(inp: Any) -> Any:
            if isinstance(inp, list):
                msgs = [
                    SystemMessage(
                        content=(
                            "Return ONLY a valid JSON object matching this exact JSON Schema (no markdown fences):\n"
                            + schema_json
                        )
                    ),
                    *inp,
                ]
            else:
                msgs = inp
            raw = bound.invoke(msgs)
            return _parse_json_for_schema(str(getattr(raw, "content", raw)), schema)

        async def _ainvoke_with_schema(inp: Any, config: Optional[RunnableConfig] = None) -> Any:
            if isinstance(inp, list):
                msgs = [
                    SystemMessage(
                        content=(
                            "Return ONLY a valid JSON object matching this exact JSON Schema (no markdown fences):\n"
                            + schema_json
                        )
                    ),
                    *inp,
                ]
            else:
                msgs = inp
            raw = await bound.ainvoke(msgs, config=config)
            return _parse_json_for_schema(str(getattr(raw, "content", raw)), schema)

        return RunnableLambda(_invoke_with_schema, afunc=_ainvoke_with_schema)


# ==============================================================================
# Resilient Wrapper (preserves .bind_tools & .with_structured_output across fallbacks)
# ==============================================================================

class ResilientChatModel(Runnable):
    """
    Wraps a primary LLM/Runnable and ordered fallback LLMs/Runnables while
    preserving `.bind_tools()` and `.with_structured_output()` — fixing LangChain's
    native `RunnableWithFallbacks` which lacks both methods.
    """

    def __init__(self, models: Sequence[Any]):
        if not models:
            raise ValueError("ResilientChatModel requires at least one model.")
        self._models = list(models)
        if len(self._models) > 1 and hasattr(self._models[0], "with_fallbacks"):
            self._chain: Any = self._models[0].with_fallbacks(self._models[1:])
        else:
            self._chain = self._models[0]

    @property
    def InputType(self) -> Any:
        return getattr(self._chain, "InputType", Any)

    @property
    def OutputType(self) -> Any:
        return getattr(self._chain, "OutputType", Any)

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ResilientChatModel":
        bound: List[Runnable] = []
        for model in self._models:
            binder = getattr(model, "bind_tools", None)
            if callable(binder):
                try:
                    bound.append(binder(tools, **kwargs))
                except Exception as exc:
                    logger.warning("Skipping candidate model during bind_tools: %s", exc)
        if not bound:
            raise RuntimeError("No candidate model in ResilientChatModel supports bind_tools.")
        return ResilientChatModel(bound)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "ResilientChatModel":
        wrapped: List[Runnable] = []
        for model in self._models:
            fn = getattr(model, "with_structured_output", None)
            if callable(fn):
                try:
                    wrapped.append(fn(schema, **kwargs))
                except Exception as exc:
                    logger.warning("Skipping candidate model during with_structured_output: %s", exc)
        if not wrapped:
            raise RuntimeError("No candidate model in ResilientChatModel supports with_structured_output.")
        return ResilientChatModel(wrapped)

    def invoke(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any) -> Any:
        return self._chain.invoke(input, config=config, **kwargs)

    async def ainvoke(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any) -> Any:
        return await self._chain.ainvoke(input, config=config, **kwargs)

    def stream(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any) -> Iterator[Any]:
        return self._chain.stream(input, config=config, **kwargs)

    async def astream(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any) -> AsyncIterator[Any]:
        async for chunk in self._chain.astream(input, config=config, **kwargs):
            yield chunk

    async def astream_events(self, input: Any, config: Optional[RunnableConfig] = None, **kwargs: Any):
        async for ev in self._chain.astream_events(input, config=config, **kwargs):
            yield ev


# ==============================================================================
# LLMFactory
# ==============================================================================

class LLMFactory:
    """
    Factory class responsible for instantiating Chat Models with highest-limit
    primary selection and multi-provider automatic failover.
    """

    # Highest-capacity / best default model per provider
    DEFAULT_MODELS: Dict[LLMProvider, str] = {
        LLMProvider.GOOGLE: "gemini-flash-lite-latest",
        LLMProvider.OPENAI: "gpt-4o-mini",
        LLMProvider.GROQ: "openai/gpt-oss-120b",
    }

    # Backup / Secondary model per provider
    FALLBACK_MODELS: Dict[LLMProvider, str] = {
        LLMProvider.GOOGLE: "gemini-3.1-flash-lite-preview",
        LLMProvider.OPENAI: "gpt-3.5-turbo",
        LLMProvider.GROQ: "openai/gpt-oss-20b",
    }

    @classmethod
    def detect_available_provider(cls) -> LLMProvider:
        """
        Selects the configured provider with the highest practical rate/token budget:
        Google Gemini -> OpenAI -> Groq.
        """
        if settings.GOOGLE_API_KEY and settings.GOOGLE_API_KEY.strip():
            return LLMProvider.GOOGLE
        if settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip():
            return LLMProvider.OPENAI
        if settings.GROQ_API_KEY and settings.GROQ_API_KEY.strip():
            return LLMProvider.GROQ
        raise ValueError(
            "No LLM credentials detected! Please add GOOGLE_API_KEY, OPENAI_API_KEY, or GROQ_API_KEY in .env"
        )

    @classmethod
    def _configured_providers_in_priority(cls) -> List[LLMProvider]:
        ordered: List[LLMProvider] = []
        if settings.GOOGLE_API_KEY and settings.GOOGLE_API_KEY.strip():
            ordered.append(LLMProvider.GOOGLE)
        if settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip():
            ordered.append(LLMProvider.OPENAI)
        if settings.GROQ_API_KEY and settings.GROQ_API_KEY.strip():
            ordered.append(LLMProvider.GROQ)
        return ordered

    @classmethod
    def create(
        cls,
        provider: Optional[Union[LLMProvider, str]] = None,
        model_name: Optional[str] = None,
        temperature: float = 0.4,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> BaseChatModel:
        """Creates a single BaseChatModel instance for the requested provider."""
        if not provider or provider == LLMProvider.AUTO or str(provider).lower() == "auto":
            active_provider = cls.detect_available_provider()
        elif isinstance(provider, str):
            try:
                active_provider = LLMProvider(provider.lower())
            except ValueError:
                active_provider = cls.detect_available_provider()
        else:
            active_provider = provider

        resolved_model = model_name or cls.DEFAULT_MODELS.get(active_provider)

        if active_provider == LLMProvider.GOOGLE:
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore

                return ChatGoogleGenerativeAI(
                    model=resolved_model,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    google_api_key=settings.GOOGLE_API_KEY,
                    **kwargs,
                )
            except ImportError:
                return GeminiOpenAIChatModel(
                    model_name=resolved_model,
                    api_key=settings.GOOGLE_API_KEY.strip(),
                    temperature=temperature,
                    max_tokens=max_tokens,
                )

        if active_provider == LLMProvider.OPENAI:
            from langchain_openai import ChatOpenAI  # type: ignore

            return ChatOpenAI(
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
                api_key=settings.OPENAI_API_KEY,
                **kwargs,
            )

        if active_provider == LLMProvider.GROQ:
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
                api_key=settings.GROQ_API_KEY,
                **kwargs,
            )

        raise ValueError(f"Unsupported LLM provider: {active_provider}")

    @classmethod
    def create_resilient(
        cls,
        primary_provider: Optional[Union[LLMProvider, str]] = None,
        primary_model: Optional[str] = None,
        temperature: float = 0.4,
        max_tokens: int = 4096,
        **kwargs: Any,
    ) -> Runnable:
        """
        Builds an ordered multi-provider + multi-model fallback chain wrapped in
        `ResilientChatModel`, starting with the highest-limit provider (`GOOGLE` ->
        `OPENAI` -> `GROQ`) unless an explicit primary provider is requested.
        """
        if not primary_provider or primary_provider == LLMProvider.AUTO or str(primary_provider).lower() == "auto":
            resolved_provider = cls.detect_available_provider()
        elif isinstance(primary_provider, str):
            try:
                resolved_provider = LLMProvider(primary_provider.lower())
            except ValueError:
                resolved_provider = cls.detect_available_provider()
        else:
            resolved_provider = primary_provider

        candidates: List[Runnable] = []
        seen_pairs: set[tuple[LLMProvider, str]] = set()

        def _add_candidate(prov: LLMProvider, mod: str) -> None:
            key = (prov, mod)
            if key in seen_pairs:
                return
            try:
                candidates.append(
                    cls.create(
                        provider=prov,
                        model_name=mod,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        **kwargs,
                    )
                )
                seen_pairs.add(key)
            except Exception as exc:
                logger.debug("Skipping candidate %s/%s: %s", prov.value, mod, exc)

        # 1. Primary model + same-provider backup model
        chosen_primary_model = primary_model or cls.DEFAULT_MODELS[resolved_provider]
        _add_candidate(resolved_provider, chosen_primary_model)
        alt_same = cls.FALLBACK_MODELS.get(resolved_provider)
        if alt_same:
            _add_candidate(resolved_provider, alt_same)

        # 2. Cross-provider backups ordered by highest available capacity
        for backup_prov in cls._configured_providers_in_priority():
            if backup_prov == resolved_provider:
                continue
            _add_candidate(backup_prov, cls.DEFAULT_MODELS[backup_prov])
            backup_alt = cls.FALLBACK_MODELS.get(backup_prov)
            if backup_alt:
                _add_candidate(backup_prov, backup_alt)

        if not candidates:
            raise ValueError("No working LLM candidates could be initialized from configured credentials.")
        if len(candidates) == 1:
            return candidates[0]
        return ResilientChatModel(candidates)


# ==============================================================================
# Convenience Helper Function
# ==============================================================================

def get_llm(
    provider: Optional[Union[LLMProvider, str]] = None,
    model_name: Optional[str] = None,
    temperature: float = 0.4,
    max_tokens: int = 4096,
    with_fallback: bool = True,
    **kwargs: Any,
) -> Runnable:
    """Unified entry point to get a resilient LLM instance for any agent."""
    if with_fallback:
        return LLMFactory.create_resilient(
            primary_provider=provider,
            primary_model=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
    return LLMFactory.create(
        provider=provider,
        model_name=model_name,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs,
    )
