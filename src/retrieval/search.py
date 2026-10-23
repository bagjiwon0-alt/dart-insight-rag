"""F2006: merge compulsory company metadata + filtered report evidence."""
from langchain_core.documents import Document


def metadata_document(repo, corp_code, meta_store):
    found = meta_store.get(ids=[corp_code], include=['documents', 'metadatas'])
    if not found['ids']:
        raise RuntimeError('기업 메타데이터 색인이 없습니다. python -m scripts.build_index 실행 후 재시도하세요.')
    if found['metadatas'][0]['corp_code'] != corp_code:
        raise RuntimeError('색인 기업코드가 올바르지 않습니다.')
    return Document(page_content=found['documents'][0], metadata=found['metadatas'][0])


def retrieve_evidence(repo, corp_code, question, meta_store, doc_store, settings):
    meta = metadata_document(repo, corp_code, meta_store)
    k = max(1, settings.top_k - 1)
    query_filter = {'corp_code': corp_code}
    if settings.search_mode == 'mmr':
        chunks = doc_store.max_marginal_relevance_search(
            question, k=k, fetch_k=max(k+1, min(30, k*4)),
            lambda_mult=0.5, filter=query_filter)
    else:
        chunks = doc_store.similarity_search(question, k=k, filter=query_filter)
    results = [meta]
    ids = {meta.metadata['document_id']}
    for doc in chunks:
        cid = doc.metadata.get('chunk_id', doc.metadata.get('document_id', ''))
        if doc.metadata.get('corp_code') != corp_code or cid in ids:
            continue
        ids.add(cid)
        results.append(doc)
    # For financial questions we always include the exact structured statement.
    if any(word in question for word in ('매출', '영업이익', '순이익', '총자산', '자산총계', '부채', '자본총계', '재무', '전년')):
        fid = 'FIN:'+corp_code
        response = doc_store.get(ids=[fid], include=['documents', 'metadatas'])
        if response['ids']:
            fin = Document(page_content=response['documents'][0], metadata=response['metadatas'][0])
            results = ([meta, fin] + [d for d in results[1:] if d.metadata.get('document_id') != fid])[:settings.top_k]
    return [{'number': i+1, 'text': d.page_content,
             'metadata': d.metadata} for i,d in enumerate(results[:settings.top_k])]
