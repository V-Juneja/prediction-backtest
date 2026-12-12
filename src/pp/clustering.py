"""Contract clustering using only static, ex-ante market metadata."""

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class UnionFind:
    """Disjoint sets with path compression; items are arbitrary hashable IDs."""

    def __init__(self) -> None:
        self.parent: dict = {}
        self.rank: dict = {}

    def find(self, item: object) -> object:
        """Find a root, creating a singleton set for a new item."""
        try:
            if item not in self.parent:
                self.parent[item] = item
                self.rank[item] = 0
        except TypeError as exc:
            raise ValueError("union-find IDs must be hashable") from exc
        if self.parent[item] != item:
            self.parent[item] = self.find(self.parent[item])
        return self.parent[item]

    def union(self, a: object, b: object) -> None:
        """Merge two sets by rank."""
        a, b = self.find(a), self.find(b)
        if a == b:
            return
        if self.rank[a] < self.rank[b]:
            a, b = b, a
        self.parent[b] = a
        if self.rank[a] == self.rank[b]:
            self.rank[a] += 1


def cluster_contracts(markets_df: pd.DataFrame, text_threshold: float = 0.6) -> pd.Series:
    """Union shared event IDs or similar text/category within seven scheduled days.

    Only contract_id, event_id, question, category, scheduled_close are accessed.
    Missing event IDs do not match. Missing text, category, or scheduled close
    prevents text-based matches. Cluster IDs are deterministic by input row order.
    An empty frame returns an empty mapping, even without schema columns.
    """
    if not isinstance(markets_df, pd.DataFrame):
        raise ValueError("markets_df must be a DataFrame")  # noqa: TRY004 - public API uses ValueError
    if not np.isfinite(text_threshold) or not 0 <= text_threshold <= 1:
        raise ValueError("text_threshold must be in [0, 1]")
    if markets_df.empty:
        return pd.Series(dtype="int64", name="cluster_id", index=pd.Index([], name="contract_id"))
    fields = ["contract_id", "event_id", "question", "category", "scheduled_close"]
    if not set(fields) <= set(markets_df.columns):
        raise ValueError(f"required columns: {fields}")
    df = markets_df[fields].reset_index(drop=True)
    ids = df.contract_id
    if ids.isna().any() or ids.duplicated().any():
        raise ValueError("contract_id must be unique and non-null")
    if not df.question.dropna().map(lambda x: isinstance(x, str)).all():
        raise ValueError("question must contain text or null")
    try:
        close = pd.to_datetime(df.scheduled_close, utc=True, errors="raise", format="mixed")
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid scheduled_close timestamp") from exc
    uf = UnionFind()
    for i in range(len(df)):
        uf.find(i)
    for indices in df.groupby("event_id", sort=False).indices.values():
        for i in indices[1:]:
            uf.union(int(indices[0]), int(i))
    text = df.question.fillna("")
    vectorizer = TfidfVectorizer()
    analyzer = vectorizer.build_analyzer()
    if any(analyzer(question) for question in text):
        vectors = vectorizer.fit_transform(text)
        for indices in df.groupby("category", sort=False).indices.values():
            similarities = cosine_similarity(vectors[indices])
            for a, i in enumerate(indices):
                for b in range(a + 1, len(indices)):
                    j = indices[b]
                    if (
                        vectors[i].nnz
                        and vectors[j].nnz
                        and pd.notna(close[i])
                        and pd.notna(close[j])
                        and abs(close[i] - close[j]) <= pd.Timedelta(days=7)
                        and similarities[a, b] >= text_threshold - 1e-12
                    ):
                        uf.union(int(i), int(j))
    labels: dict = {}
    result = []
    for i in range(len(df)):
        root = uf.find(i)
        result.append(labels.setdefault(root, len(labels)))
    return pd.Series(result, index=pd.Index(ids, name="contract_id"), name="cluster_id")


def apply_cluster_caps(
    stakes: pd.Series, clusters: pd.Series, bankroll: float, cluster_cap: float
) -> pd.Series:
    """Proportionally scale each cluster's dollar stakes to its bankroll cap."""
    if not isinstance(stakes, pd.Series) or not isinstance(clusters, pd.Series):
        raise ValueError("stakes and clusters must be Series indexed by contract_id")  # noqa: TRY004 - public API uses ValueError
    if (
        not stakes.index.is_unique
        or not clusters.index.is_unique
        or stakes.index.hasnans
        or clusters.index.hasnans
        or not stakes.index.isin(clusters.index).all()
    ):
        raise ValueError("need unique contract IDs and a cluster for every stake")
    if (
        not np.isfinite(bankroll)
        or bankroll < 0
        or not np.isfinite(cluster_cap)
        or not 0 <= cluster_cap <= 1
    ):
        raise ValueError("bankroll must be nonnegative and cluster_cap in [0, 1]")
    values = stakes.astype(float)
    aligned = clusters.reindex(stakes.index)
    if not np.all(np.isfinite(values)) or (values < 0).any() or aligned.isna().any():
        raise ValueError("stakes must be finite/nonnegative and clusters non-null")
    totals = values.groupby(aligned).transform("sum")
    scale = pd.Series(1.0, index=values.index)
    positive = totals > 0
    scale.loc[positive] = np.minimum(1, cluster_cap * bankroll / totals.loc[positive])
    return (values * scale).rename(stakes.name)
