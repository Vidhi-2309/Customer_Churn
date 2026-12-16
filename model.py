"""Train, load and query the churn model. Run `python model.py` to retrain."""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "customer_churn.csv"
ARTIFACT = ROOT / "churn_model.joblib"

NUMERIC = ["tenure", "MonthlyCharges", "TotalCharges"]
# gender is left out on purpose: retention offers should not depend on it
CATEGORICAL = [
    "SeniorCitizen", "Partner", "Dependents", "PhoneService", "MultipleLines",
    "InternetService", "OnlineSecurity", "OnlineBackup", "DeviceProtection",
    "TechSupport", "StreamingTV", "StreamingMovies", "Contract",
    "PaperlessBilling", "PaymentMethod",
]
FEATURES = NUMERIC + CATEGORICAL


def load_data():
    df = pd.read_csv(DATA)
    # blank TotalCharges belong to brand-new customers (tenure 0)
    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce").fillna(0)
    return df


def build(estimator):
    prep = ColumnTransformer([
        ("num", StandardScaler(), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
    ], sparse_threshold=0)
    return Pipeline([("prep", prep), ("model", estimator)])


def train():
    df = load_data()
    X, y = df[FEATURES], (df["Churn"] == "Yes").astype(int)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    cv = StratifiedKFold(5, shuffle=True, random_state=42)

    candidates = {
        "Logistic Regression": LogisticRegression(max_iter=2000),
        "Random Forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=5, random_state=42),
        "Gradient Boosting": HistGradientBoostingClassifier(learning_rate=0.03, max_depth=3, max_iter=200, random_state=42),
    }
    results = {}
    for name, est in candidates.items():
        oof = cross_val_predict(build(est), X_tr, y_tr, cv=cv, method="predict_proba")[:, 1]
        results[name] = (roc_auc_score(y_tr, oof), oof)
    best = max(results, key=lambda n: results[n][0])

    # decision threshold chosen on training folds only, never on the test set
    oof = results[best][1]
    grid = np.arange(0.20, 0.61, 0.01)
    threshold = float(grid[np.argmax([f1_score(y_tr, oof >= t) for t in grid])])

    pipe = build(candidates[best]).fit(X_tr, y_tr)
    p = pipe.predict_proba(X_te)[:, 1]
    pred = p >= threshold
    metrics = {
        "model": best,
        "roc_auc": roc_auc_score(y_te, p),
        "accuracy": accuracy_score(y_te, pred),
        "precision": precision_score(y_te, pred),
        "recall": recall_score(y_te, pred),
        "f1": f1_score(y_te, pred),
        "threshold": threshold,
        "test_rows": int(len(y_te)),
        "compared": {n: round(float(r[0]), 4) for n, r in results.items()},
    }
    bundle = {
        "pipeline": pipe,
        "threshold": threshold,
        "metrics": metrics,
        "background": X_tr.sample(200, random_state=0).reset_index(drop=True),
        "sklearn": sklearn.__version__,
    }
    joblib.dump(bundle, ARTIFACT)
    return bundle


def load():
    """Load the saved model, retraining if it is missing or from another sklearn version."""
    if ARTIFACT.exists():
        bundle = joblib.load(ARTIFACT)
        if bundle.get("sklearn") == sklearn.__version__:
            return bundle
    return train()


def predict(bundle, frame):
    return bundle["pipeline"].predict_proba(frame[FEATURES])[:, 1]


def explain(bundle, row):
    """Effect of each feature: this customer's risk minus the average risk
    when that one feature is swapped for values seen in other customers."""
    bg = bundle["background"]
    n = len(bg)
    groups = [f for f in FEATURES if f != "TotalCharges"]
    frames = []
    for feature in groups:
        f = pd.DataFrame([row] * n)[FEATURES]
        f[feature] = bg[feature].values
        frames.append(f)
    probs = predict(bundle, pd.concat(frames, ignore_index=True)).reshape(len(groups), n)
    base = predict(bundle, pd.DataFrame([row]))[0]
    effects = [{"feature": g, "value": row[g], "impact": float(base - probs[i].mean())}
               for i, g in enumerate(groups)]
    return sorted(effects, key=lambda e: -abs(e["impact"]))[:6]


def insights():
    df = load_data()
    df["churned"] = df["Churn"] == "Yes"
    df["Tenure band"] = pd.cut(df["tenure"], [-1, 12, 24, 48, 72],
                               labels=["0-12 mo", "13-24 mo", "25-48 mo", "49-72 mo"])

    def rate(col):
        g = df.groupby(col, observed=True)["churned"].agg(["mean", "size"])
        return [{"label": str(i), "rate": float(r["mean"]), "count": int(r["size"])} for i, r in g.iterrows()]

    return {
        "customers": int(len(df)),
        "churn_rate": float(df["churned"].mean()),
        "revenue_lost": float(df.loc[df["churned"], "MonthlyCharges"].sum()),
        "segments": {c: rate(c) for c in ["Contract", "InternetService", "PaymentMethod", "Tenure band"]},
    }


if __name__ == "__main__":
    for key, value in train()["metrics"].items():
        print(f"{key}: {value}")
