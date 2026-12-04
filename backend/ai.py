"""Bounded Claude calls via LangChain. API key stays on the server."""
import os
from langchain_anthropic import ChatAnthropic


def chat_model(max_tokens=1200, timeout=45):
    if not os.getenv('ANTHROPIC_API_KEY') or not os.getenv('ANTHROPIC_MODEL'):
        raise RuntimeError('AI is not configured')
    return ChatAnthropic(model=os.environ['ANTHROPIC_MODEL'], max_tokens=max_tokens,
                         timeout=timeout, max_retries=0)


def text_response(messages, max_tokens=1200):
    result = chat_model(max_tokens).invoke(messages)
    if isinstance(result.content, str):
        text = result.content
    else:
        text = ''.join(block.get('text', '') for block in result.content
                       if isinstance(block, dict) and block.get('type') == 'text')
    if not text.strip():
        raise RuntimeError('AI returned empty content')
    return text, result.usage_metadata
