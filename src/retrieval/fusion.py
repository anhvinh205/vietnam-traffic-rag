def rrf(rankings, k=60, top_k=None):
    """Reciprocal Rank Fusion: gộp nhiều danh sách xếp hạng (danh sách id) mà không cần chuẩn hoá điểm giữa BM25 và cosine."""
    score = {}
    for ranking in rankings:
        for rank, _id in enumerate(ranking, start=1):
            score[_id] = score.get(_id, 0.0) + 1.0 / (k + rank)
    fused = sorted(score.items(), key=lambda x: (-x[1], x[0]))
    return fused[:top_k] if top_k else fused
