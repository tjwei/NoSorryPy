"""pandas 3, scikit-learn, sqlite3 and plotly together."""
import io, sqlite3
import numpy as np, pandas as pd, plotly.express as px
from sklearn.cluster import KMeans
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

rng = np.random.default_rng(5)
n = 4000
df = pd.DataFrame({"day": pd.date_range("2026-01-01", periods=n, freq="h"), "shop": rng.choice(["北", "中", "南"], n), "qty": rng.integers(1, 50, n), "price": rng.gamma(3, 20, n).round(2)})
df["total"] = df.qty * df.price
print(df.describe().round(4).to_string())
print(df.groupby("shop").agg(q=("qty", "sum"), m=("total", "mean"), hi=("price", lambda s: s.quantile(.9))).round(5).to_string())
w = df.set_index("day").groupby("shop").resample("30D").total.sum().unstack(0)
print(w.round(3).to_string())
print(df.pivot_table(index=df.day.dt.dayofweek, columns="shop", values="qty", aggfunc="median").to_string())
con = sqlite3.connect(":memory:")
df.assign(day=df.day.astype(str)).to_sql("sales", con, index=False)
con.create_function("twice", 1, lambda x: 2 * x)
print(pd.read_sql("select shop, count(*) n, sum(twice(qty)) q from sales where price > ? group by shop order by q", con, params=(60,)).to_string())
back = pd.read_csv(io.StringIO(df.to_csv(index=False)), parse_dates=["day"])
print(back.equals(df), back.rolling(24, on="day").price.mean().tail(3).round(6).tolist())
print(df.merge(pd.DataFrame({"shop": ["北", "南"], "boss": ["a", "b"]}), how="left").boss.value_counts(dropna=False).to_string())
X = df[["qty", "price"]].to_numpy()
y = (df.total > df.total.median()).to_numpy()
print(cross_val_score(make_pipeline(StandardScaler(), LogisticRegression()), X, y, cv=4).round(6))
print(RandomForestClassifier(20, random_state=0).fit(X[:3000], y[:3000]).score(X[3000:], y[3000:]))
print(np.sort(KMeans(3, n_init=2, random_state=0).fit(X).cluster_centers_, 0).round(4))
print(len(px.scatter(df.head(200), x="qty", y="price", color="shop").to_json()))
