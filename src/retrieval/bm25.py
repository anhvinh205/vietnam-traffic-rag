import collections
import math
import pickle

class BM25:
    """BM25 Okapi với idf kiểu Lucene (luôn >= 0). k1, b là giá trị mặc định chuẩn, chưa chỉnh trên eval."""
    def __init__(self, k1=1.5, b=0.75):
        self.k1, self.b = k1, b

    def fit(self, docs_tokens):
        self.N = len(docs_tokens)
        self.doc_len = [len(d) for d in docs_tokens]
        self.avgdl = sum(self.doc_len) / max(self.N, 1)
        post = collections.defaultdict(list)
        for i, toks in enumerate(docs_tokens):
            for t, tf in collections.Counter(toks).items():
                post[t].append((i, tf))
        self.post = dict(post)
        self.idf = {t: math.log(1 + (self.N - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.post.items()}
        return self

    def search(self, query_tokens, top_k=10):
        scores = collections.defaultdict(float)
        for t in dict.fromkeys(query_tokens):          # mỗi từ truy vấn tính một lần, giữ thứ tự
            for i, tf in self.post.get(t, ()):
                norm = tf + self.k1 * (1 - self.b + self.b * self.doc_len[i] / self.avgdl)
                scores[i] += self.idf[t] * tf * (self.k1 + 1) / norm
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:top_k]   # hoà điểm: theo thứ tự chunk, ổn định

    def to_bytes(self):
        return pickle.dumps(self.__dict__, protocol=4)
