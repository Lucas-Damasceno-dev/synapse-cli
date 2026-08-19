import math
import re
from collections import Counter
from typing import Dict, List, Tuple


def tokenize(text: str) -> List[str]:
    # Split by camelCase, snake_case, punctuation, words
    cleaned = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    tokens = re.findall(r"[A-Za-z0-9_]{2,}", cleaned.lower())
    return tokens


def compute_tf_vector(text: str, dim: int = 512) -> Dict[str, float]:
    tokens = tokenize(text)
    if not tokens:
        return {}

    counts = Counter(tokens)
    total = len(tokens)
    vector = {}

    for token, count in counts.items():
        # Feature hashing + sublinear TF
        tf = 1.0 + math.log(count)
        vector[token] = tf / total

    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vector.values()))
    if norm > 0:
        return {k: v / norm for k, v in vector.items()}
    return vector


def cosine_similarity(v1: Dict[str, float], v2: Dict[str, float]) -> float:
    if not v1 or not v2:
        return 0.0

    # Dot product of normalized vectors
    score = 0.0
    for k, val in v1.items():
        if k in v2:
            score += val * v2[k]

    return score
