"""Test an actual SSAFY GMS chat completion, without displaying the secret.

Usage: python -m scripts.check_gms [--embedding]
The optional embedding check is only relevant to EMBEDDING_PROVIDER=gms.
"""
import argparse
import sys
from src.config import Settings


def main():
    p = argparse.ArgumentParser(description='SSAFY GMS API connectivity diagnostic')
    p.add_argument('--embedding', action='store_true', help='GMS /embeddings 테스트 (지원 여부 미확인)')
    args = p.parse_args()
    s = Settings().validate()
    if not s.gms_key:
        print('실패: .env 파일에 GMS_KEY를 설정하세요.')
        return 1
    print(f'GMS 주소: {s.gms_base_url}')
    print(f'GMS 채팅 모델: {s.chat_model}')
    print('인증키: 설정됨 (내용은 출력하지 않음)')
    try:
        from src.llm.gms import check_gms_chat
        if not check_gms_chat(s):
            print('실패: GMS가 비어 있는 응답을 반환했습니다.')
            return 1
        print('성공: SSAFY GMS 실제 채팅 모델 요청 성공')
        if args.embedding:
            from langchain_openai import OpenAIEmbeddings
            embedding = OpenAIEmbeddings(model=s.gms_embedding_model, api_key=s.gms_key,
                base_url=s.gms_base_url, max_retries=1).embed_query('임베딩 연결 확인')
            if not embedding:
                print('GMS 임베딩: 빈 응답')
                return 1
            print(f'성공: GMS 임베딩 호출 ({len(embedding)}차원)')
        return 0
    except Exception as exc:
        # API exception strings may contain credential fragments; do not print them.
        name = type(exc).__name__
        status = getattr(exc, 'status_code', None)
        safe_status = f' / HTTP {status}' if isinstance(status, int) else ''
        print(f'실패: {name}{safe_status} (키·GMS 모델 권한·학교망·GMS 제공 API 지원 여부를 확인하세요.)')
        return 1


if __name__ == '__main__':
    sys.exit(main())
