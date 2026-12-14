import numpy as np

from carpet import models


class _Spy:
    def fit(self, X, y):
        self.y = y
        return self

    def predict_proba(self, X):
        return np.tile([0.5, 0.5], (len(X), 1))

    def predict(self, X):
        return np.zeros(len(X), dtype=int)


def test_smote_balances_only_the_rows_it_is_fitted_on():
    X = np.vstack([np.random.default_rng(0).random((20, 3)), np.random.default_rng(1).random((5, 3)) + 5])
    X[0, 0] = np.nan
    y = np.array([0] * 20 + [1] * 5)
    spy = _Spy()
    m = models.Smote(spy).fit(X, y)
    assert (spy.y == 1).sum() == (spy.y == 0).sum() == 20
    assert len(m.predict(X[:3])) == 3
