# FILE: src/jobs/embed_and_route.py
# LIBRARY: yes — pure transformation job, no hardcoded config
# CONFIG: none — all inputs passed as parameters
# __main__: none
# CALLER: run_pipeline.py

from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from sentence_transformers import SentenceTransformer
import psycopg2
from psycopg2.extras import execute_values


@dataclass
class EmbedRouteResult:
    df_gold: pd.DataFrame
    reference_vectors: dict
    accuracy: float


def _combine_text(df: pd.DataFrame) -> list[str]:
    """Combine subject and body into one string per ticket."""
    return (df["subject"].fillna("") + " " + df["body"].fillna("")).tolist()


def _build_reference_vectors(
    df: pd.DataFrame,
    model: SentenceTransformer,
) -> dict[str, np.ndarray]:
    """
    Build one reference vector per category by averaging
    embeddings of all tickets in that category.
    Uses category_label column — only available in synthetic data.
    """
    reference_vectors = {}
    categories = df["category_label"].dropna().unique()

    for category in categories:
        category_df = df[df["category_label"] == category]
        texts = _combine_text(category_df)
        embeddings = model.encode(texts, show_progress_bar=False)
        reference_vectors[category] = embeddings.mean(axis=0)

    return reference_vectors


def _store_reference_vectors(
    reference_vectors: dict[str, np.ndarray],
    pg_conn_string: str,
) -> None:
    """
    Store reference vectors in PostgreSQL (pgvector).
    Overwrites existing vectors for the same category.
    """
    conn = psycopg2.connect(pg_conn_string)
    cur = conn.cursor()

    cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS category_references (
            category  TEXT PRIMARY KEY,
            embedding vector(384)
        );
    """)

    rows = [
        (category, vector.tolist())
        for category, vector in reference_vectors.items()
    ]
    execute_values(
        cur,
        """
        INSERT INTO category_references (category, embedding)
        VALUES %s
        ON CONFLICT (category) DO UPDATE
            SET embedding = EXCLUDED.embedding
        """,
        rows,
    )

    conn.commit()
    cur.close()
    conn.close()


def _embed_tickets(
    df: pd.DataFrame,
    model: SentenceTransformer,
) -> pd.DataFrame:
    """
    Generate embedding for each ticket.
    Attaches 'embedding' column (list of 384 floats) to DataFrame.
    """
    texts = _combine_text(df)
    embeddings = model.encode(texts, show_progress_bar=True)

    df = df.copy()
    df["embedding"] = [emb.tolist() for emb in embeddings]
    return df


def _cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Compute cosine similarity between two vectors."""
    norm_a = np.linalg.norm(vec_a)
    norm_b = np.linalg.norm(vec_b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(vec_a, vec_b) / (norm_a * norm_b))


def _route_tickets(
    df: pd.DataFrame,
    reference_vectors: dict[str, np.ndarray],
) -> pd.DataFrame:
    """
    Assign predicted_category to each ticket using cosine similarity.
    Compares ticket embedding against all reference vectors.
    Category with highest similarity = predicted_category.
    """
    predicted_categories = []

    for _, row in df.iterrows():
        ticket_vector = np.array(row["embedding"])
        similarities = {
            category: _cosine_similarity(ticket_vector, ref_vector)
            for category, ref_vector in reference_vectors.items()
        }
        predicted = max(similarities, key=similarities.get)
        predicted_categories.append(predicted)

    df = df.copy()
    df["predicted_category"] = predicted_categories
    return df


def run_embed_and_route(
    df_silver: pd.DataFrame,
    model_name: str,
    pg_conn_string: str,
) -> EmbedRouteResult:
    """
    Embedding and routing job.
    Step 1: Load model
    Step 2: Build reference vectors from category_label
    Step 3: Store reference vectors in pgvector
    Step 4: Embed all tickets
    Step 5: Route tickets via cosine similarity
    Step 6: Compute accuracy vs category_label
    """
    # Step 1: load model
    print(f"Loading model: {model_name}")
    model = SentenceTransformer(model_name)

    # Step 2: build reference vectors
    print("Building reference vectors...")
    reference_vectors = _build_reference_vectors(df_silver, model)
    print(f"  Built {len(reference_vectors)} reference vectors")

    # Step 3: store in pgvector
    print("Storing reference vectors in pgvector...")
    _store_reference_vectors(reference_vectors, pg_conn_string)

    # Step 4: embed tickets
    print("Embedding tickets...")
    df_embedded = _embed_tickets(df_silver, model)

    # Step 5: route tickets
    print("Routing tickets...")
    df_gold = _route_tickets(df_embedded, reference_vectors)

    # Step 6: compute accuracy
    valid = df_gold["category_label"].notna()
    accuracy = (
        df_gold.loc[valid, "predicted_category"]
        == df_gold.loc[valid, "category_label"]
    ).mean()
    print(f"Accuracy: {accuracy:.2%}")

    return EmbedRouteResult(
        df_gold=df_gold,
        reference_vectors=reference_vectors,
        accuracy=float(accuracy),
    )