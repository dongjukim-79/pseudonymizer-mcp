"""탐지 성능 회귀 방지: 1등급 번호류는 재현율 0.99 이상, 음성 문장 오탐은 2건 이하."""

from pseudonymizer.bench import run


def test_detection_benchmark():
    res = run(n=200, seed=3)
    for k, s in res.scores.items():
        if k.startswith("이름"):
            continue
        assert s.recall >= 0.99, (k, s)
        assert s.precision >= 0.95, (k, s)
    assert res.negatives_fp <= 2, res.notes
    assert res.scores["이름(의심 표시)"].recall >= 0.95  # 검토 화면 힌트는 놓치지 않는 쪽으로
