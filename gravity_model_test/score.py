"""Score Markdown text with the frozen AISec gravity classifier."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.special import expit, logsumexp
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.preprocessing import normalize


class GravityScorer:
    def __init__(self, model_path):
        with np.load(model_path, allow_pickle=False) as assets:
            terms = assets["terms"]
            self.vectorizer = CountVectorizer(
                ngram_range=(1, 2),
                strip_accents="unicode",
                vocabulary={word: index for index, word in enumerate(terms.tolist())},
            )
            self.idf = assets["idf"]
            self.weights = assets["weights"]
            self.weighted_prototypes = assets["weighted_prototypes"]
            self.prototype_norms = assets["prototype_norms"]
            self.log_mass = assets["log_mass"]
            self.alpha = float(assets["alpha"])
            self.epsilon = float(assets["epsilon"])
            self.scale = float(assets["scale"])

    def score(self, texts):
        x = self.vectorizer.transform(texts).astype(np.float32)
        np.log(x.data, out=x.data)
        x.data += 1.0
        x = normalize(x.multiply(self.idf).tocsr(), copy=False)
        norm = np.asarray(x.multiply(x).dot(self.weights)).ravel()
        inner = x @ self.weighted_prototypes.T
        d2 = np.maximum(norm[:, None] + self.prototype_norms - 2 * inner, 0)
        energy = self.log_mass - 0.5 * self.alpha * np.log(
            d2.reshape(-1, 2, 16) + self.epsilon**2
        )
        logits = self.scale * logsumexp(energy, axis=-1)
        return logits[:, 1] - logits[:, 0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="UTF-8 Markdown files")
    args = parser.parse_args()
    model = GravityScorer(Path(__file__).with_name("gravity_model.npz"))
    margins = model.score([path.read_text(encoding="utf-8") for path in args.paths])
    for path, margin in zip(args.paths, margins):
        print(json.dumps({
            "path": str(path),
            "verdict": "malicious" if margin >= 0 else "benign",
            "margin": float(margin),
            "malicious_score": float(expit(margin)),
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
