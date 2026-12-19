"""AI matching engine tests: weighted scoring, missing-factor renormalization, real model similarity."""
from __future__ import annotations

import numpy as np

from app.ai.image_encoder import encode_images
from app.ai.scoring import combine
from app.ai.similarity import cosine, location_similarity
from app.ai.text_encoder import encode


def test_weighted_scoring_and_renormalization():
    # Full formula: 45% text + 30% image + 15% category + 10% location
    score, weights = combine({"text": 0.8, "image": 0.6, "category": 1.0, "location": 0.5})
    assert abs(score - (0.45 * 0.8 + 0.30 * 0.6 + 0.15 * 1.0 + 0.10 * 0.5)) < 1e-5
    assert abs(sum(weights.values()) - 1.0) < 1e-3

    # Missing image -> image dropped, remaining weights rescaled (0.45/0.70, 0.15/0.70, 0.10/0.70)
    score_no_img, w_no_img = combine({"text": 1.0, "image": None, "category": 1.0, "location": 1.0})
    assert score_no_img == 1.0
    assert "image" not in w_no_img
    assert abs(w_no_img["text"] - 0.45 / 0.70) < 1e-3


def test_location_similarity_same_and_distance():
    same, _ = location_similarity(3, None, 3, None, 300.0)
    assert same == 1.0
    unk, _ = location_similarity(3, None, 4, None, 300.0)
    assert unk is None
    near, d = location_similarity(1, (31.5204, 74.3587), 2, (31.5205, 74.3588), 300.0)
    assert near is not None and near > 0.9 and d < 30


def test_real_sentence_transformer_and_mobilenet_similarity(app, tmp_path):
    with app.app_context():
        vecs = encode([
            "Black leather bifold wallet lost near the main library",
            "Dark leather wallet found on a table in the library",
            "Silver Apple MacBook Pro laptop charger cable",
        ])
        assert vecs.shape == (3, 384)
        sim_same = cosine(vecs[0], vecs[1])
        sim_diff = cosine(vecs[0], vecs[2])
        assert sim_same > sim_diff + 0.25

        # MobileNetV2: identical solid/patterned image vs different image
        from PIL import Image, ImageDraw

        p1, p2, p3 = tmp_path / "a.jpg", tmp_path / "b.jpg", tmp_path / "c.jpg"
        for p, col in ((p1, (20, 20, 20)), (p2, (25, 25, 25))):
            im = Image.new("RGB", (224, 224), (240, 240, 240))
            ImageDraw.Draw(im).rectangle([40, 60, 180, 160], fill=col)
            im.save(p)
        im3 = Image.new("RGB", (224, 224), (20, 180, 90))
        ImageDraw.Draw(im3).ellipse([50, 50, 170, 170], fill=(240, 220, 40))
        im3.save(p3)

        feats = encode_images([p1, p2, p3])
        assert feats.shape == (3, 1280)
        assert float(np.dot(feats[0], feats[1])) > float(np.dot(feats[0], feats[2]))
