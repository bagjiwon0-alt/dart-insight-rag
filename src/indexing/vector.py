"""Two persistent Chroma collections with reproducible, stable IDs."""
from __future__ import annotations
from src.indexing.hash_embed import HashEmbeddings


def create_stores(settings):
    """Use isolated collections per embedding model/provider/chunk configuration."""
    settings.validate()
    import hashlib
    from langchain_chroma import Chroma
    if settings.embed_provider == 'gms':
        # This path requires /embeddings access in the SSAFY GMS account.
        # GMS embeddings are NOT assumed to be enabled for every student.
        from langchain_openai import OpenAIEmbeddings
        embeddings = OpenAIEmbeddings(
            model=settings.gms_embedding_model,
            api_key=settings.gms_key,
            base_url=settings.gms_base_url,
            max_retries=2,
            request_timeout=60,
        )
        model_id = settings.gms_embedding_model + '@' + settings.gms_base_url
    elif settings.embed_provider == 'local':
        from src.indexing.local_embed import LocalSemanticEmbeddings
        embeddings = LocalSemanticEmbeddings(settings.local_embedding_model)
        model_id = settings.local_embedding_model
    else:
        embeddings = HashEmbeddings()
        model_id = 'sha256-384-testing-only'
    settings.vector_path.mkdir(parents=True, exist_ok=True)
    # Do not mix incompatible embedding dimensions or chunk configurations.
    fingerprint = hashlib.sha256((settings.embed_provider + ':' + model_id + ':' +
          str(settings.chunk_size) + ':' + str(settings.chunk_overlap)).encode()).hexdigest()[:16]
    path = str(settings.vector_path / (settings.embed_provider + '_' + fingerprint))
    meta = Chroma(collection_name='dart_company_meta', embedding_function=embeddings,
                  persist_directory=path)
    docs = Chroma(collection_name='dart_report_chunks', embedding_function=embeddings,
                  persist_directory=path)
    return meta, docs


def index_metadata(repo, meta_store):
    from langchain_core.documents import Document
    ids = list(repo.company_by_id.keys())
    for start in range(0, len(ids), 50):
        chunk_ids = ids[start:start+50]
        # Avoid redundant paid GMS embeddings or local re-encoding.
        existing = set(meta_store.get(ids=chunk_ids, include=[])['ids'])
        new_ids = [cid for cid in chunk_ids if cid not in existing]
        if not new_ids:
            continue
        documents = []
        for cid in new_ids:
            c = repo.company(cid)
            documents.append(Document(page_content=repo.meta_text(cid), metadata={
                'corp_code': cid, 'corp_name': c['corp_name'], 'document_id': 'META:' + cid,
                'title': f"{c['corp_name']} 기업 기본정보", 'url': c['report_url'],
                'rcept_no': c['rcept_no'], 'business_year': '2025', 'source_type': '기업 메타데이터'}))
        meta_store.add_documents(documents, ids=new_ids)
    return meta_store._collection.count()


def split_section(section: dict, settings):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    from langchain_core.documents import Document
    splitter = RecursiveCharacterTextSplitter(chunk_size=settings.chunk_size,
             chunk_overlap=settings.chunk_overlap, separators=['\n\n', '\n', '。', '. ', ' ', ''])
    content = section.get('text', '').strip()
    if not content:
        return [], []
    pieces = splitter.split_text(content)
    ds, ids = [], []
    for i, piece in enumerate(pieces):
        cid = f"{section['corp_code']}:{section['id']}:{i:05d}:s{settings.chunk_size}o{settings.chunk_overlap}"
        ids.append(cid)
        ds.append(Document(page_content=piece, metadata={
            'corp_code': section['corp_code'], 'corp_name': section['corp_name'],
            'document_id': section['id'], 'chunk_id': cid,
            'title': section['section_title'], 'section_title': section['section_title'],
            'url': section['report_url'], 'rcept_no': section['rcept_no'],
            'business_year': str(section['business_year']),
            'source_type': section.get('source_type', 'OpenDART 공시원문')}))
    return ds, ids


def index_sections(sections: list[dict], doc_store, settings, batch_size=80):
    all_docs, all_ids = [], []
    for section in sections:
        ds, ids = split_section(section, settings)
        all_docs.extend(ds)
        all_ids.extend(ids)
    # Skip existing stable IDs; avoid paid re-embedding for cache hits.
    for n in range(0, len(all_ids), batch_size):
        ids = all_ids[n:n+batch_size]
        existing = set(doc_store.get(ids=ids, include=[])['ids'])
        keep = [i for i, x in enumerate(ids) if x not in existing]
        if keep:
            doc_store.add_documents([all_docs[n+i] for i in keep], ids=[ids[i] for i in keep])
    return len(all_ids)


def finance_evidence(repo, corp_code):
    """Actual machine-readable OpenDART statements, for exact financial answers."""
    from langchain_core.documents import Document
    c = repo.company(corp_code)
    lines = [f"회사: {c['corp_name']} / 사업연도: 2025 / 공시접수번호: {c['rcept_no']}"]
    for metric in ('매출액', '영업이익', '당기순이익', '자산총계', '부채총계', '자본총계'):
        for year in (2025, 2024):
            r = repo.metric(corp_code, metric, year)
            if r:
                lines.append(f"{year}년 {metric}: {r['value']:,} KRW; 재무제표: {r['fs_div']}; 계정명: {r['account_nm']}")
    return Document(page_content='\n'.join(lines), metadata={
        'corp_code': corp_code, 'corp_name': c['corp_name'],
        'document_id': 'FIN:'+corp_code, 'chunk_id': 'FIN:'+corp_code,
        'title': f"{c['corp_name']} 2025 사업보고서 재무정보 (2024 비교 포함)",
        'url': c['report_url'], 'rcept_no': c['rcept_no'], 'business_year': '2025',
        'source_type': 'OpenDART 구조화 재무정보 (CFS 우선, OFS 대체)'})


def index_finance(repo, corp_code, doc_store):
    cid = 'FIN:' + corp_code
    if cid not in set(doc_store.get(ids=[cid], include=[])['ids']):
        doc_store.add_documents([finance_evidence(repo, corp_code)], ids=[cid])
