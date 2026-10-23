"""The OpenAI-compatible SDK is a transport ONLY; all calls target SSAFY GMS.

No client in this project should instantiate ChatOpenAI without base_url.
"""
from __future__ import annotations


def create_gms_chat(settings):
    settings.validate()
    if not settings.gms_key:
        raise RuntimeError('GMS_KEY가 없습니다. 프로젝트 .env에 SSAFY GMS 키를 설정하세요.')
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=settings.chat_model,
        api_key=settings.gms_key,
        base_url=settings.gms_base_url,
        temperature=0,
        timeout=60,
        max_retries=2,
    )


def check_gms_chat(settings):
    """Actual one-turn network test: called only from an explicit diagnostic command."""
    response = create_gms_chat(settings).invoke('한국어로 확인이라고만 답해 주세요.')
    return bool(str(response.content).strip())
