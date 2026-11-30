"""A scripted mock LLM for keyless end-to-end tests (ARC-TEST, T-202).

Built on neuro-san's ChatMockLlm. The input text drives it:
  call <tool> {json args}   -> one tool call with those args
  (a tool result)           -> answers "tool <name>: <result>"
  anything else             -> echoes the input
So a test can make the real server run a real coded tool, with the gateway's sly_data.
Enable with MODEL=scripted (scripts/build.py writes this class into llm_config).
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from neuro_san.message.utils.content_utils import ContentUtils
from neuro_san.test.llms.chat_mock_llm import ChatMockLlm

# Found anywhere in the text: a specialist's input arrives as "The request is '...'",
# with braces doubled.
CALL = re.compile(r"\bcall\s+(\w+)\s*(\{.*\})?", re.S)


def parse_args(text: str | None) -> dict:
    if not text:
        return {}
    for candidate in (text, text.replace("{{", "{").replace("}}", "}")):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        return value if isinstance(value, dict) else {}
    return {}


class ScriptedLlm(ChatMockLlm):
    # Use _generate for streaming too, so tool calls survive (the parent streams an echo).
    _stream = BaseChatModel._stream

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        last = messages[-1]
        text = ContentUtils.flatten_to_text(last.content)
        tool_calls: list[dict[str, Any]] = []
        if isinstance(last, ToolMessage):
            content = f"tool {last.name}: {text}"
        elif match := CALL.search(text):
            content = ""
            args = parse_args(match[2])
            count = sum(isinstance(m, ToolMessage) for m in messages)
            tool_calls = [{"name": match[1], "args": args, "id": f"call_scripted_{count + 1}",
                           "type": "tool_call"}]
        else:
            content = text
        message = AIMessage(content=content, tool_calls=tool_calls,
                            response_metadata={"model_name": self.model_name},
                            usage_metadata={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2})
        return ChatResult(generations=[ChatGeneration(message=message)])

    @property
    def _llm_type(self) -> str:
        return "hearth-scripted-mock"
