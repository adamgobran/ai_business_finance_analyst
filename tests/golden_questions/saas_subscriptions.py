"""Golden questions for data/sample/saas_subscriptions.csv (answers from pandas on cleaned data)."""

from . import UNANSWERABLE, Golden


def _top_month(df):
    return df.groupby(df["signup_date"].dt.to_period("M").dt.start_time).size().idxmax()


QUESTIONS = [
    Golden("How many customers are there?", lambda df: df["customer_id"].nunique(),
           'SELECT COUNT(DISTINCT "customer_id") AS customers FROM data'),
    Golden("What is the total MRR?", lambda df: df["mrr"].sum(),
           'SELECT SUM("mrr") AS total_mrr FROM data'),
    Golden("What is the average MRR per customer?", lambda df: df["mrr"].mean(),
           'SELECT AVG("mrr") AS average_mrr FROM data'),
    Golden("What is the total MRR by plan?", lambda df: df.groupby("plan")["mrr"].sum().to_dict(),
           'SELECT "plan", SUM("mrr") AS total_mrr FROM data GROUP BY "plan" '
           "ORDER BY total_mrr DESC"),
    Golden("How many customers are there in each country?",
           lambda df: df.groupby("country").size().to_dict(),
           'SELECT "country", COUNT(*) AS customers FROM data GROUP BY "country" '
           "ORDER BY customers DESC"),
    Golden("Which country has the most customers?",
           lambda df: df.groupby("country").size().idxmax(),
           'SELECT "country", COUNT(*) AS customers FROM data GROUP BY "country" '
           "ORDER BY customers DESC LIMIT 1"),
    Golden("What percentage of customers churned?", lambda df: 100 * df["churned"].mean(),
           'SELECT 100.0 * AVG(CAST("churned" AS DOUBLE)) AS churn_pct FROM data'),
    Golden("What is the churn rate for each plan?",
           lambda df: (100 * df.groupby("plan")["churned"].mean()).to_dict(),
           'SELECT "plan", 100.0 * AVG(CAST("churned" AS DOUBLE)) AS churn_pct FROM data '
           'GROUP BY "plan" ORDER BY churn_pct DESC'),
    Golden("Which plan has the highest average MRR?",
           lambda df: df.groupby("plan")["mrr"].mean().idxmax(),
           'SELECT "plan", AVG("mrr") AS average_mrr FROM data GROUP BY "plan" '
           "ORDER BY average_mrr DESC LIMIT 1"),
    Golden("How many customers signed up in 2024?",
           lambda df: int((df["signup_date"].dt.year == 2024).sum()),
           'SELECT COUNT(*) AS signups FROM data WHERE year("signup_date") = 2024'),
    Golden("What is the total MRR of customers who have not churned?",
           lambda df: df.loc[~df["churned"], "mrr"].sum(),
           'SELECT SUM("mrr") AS active_mrr FROM data WHERE NOT "churned"'),
    Golden("How many customers churned?", lambda df: int(df["churned"].sum()),
           'SELECT COUNT(*) AS churned_customers FROM data WHERE "churned"'),
    Golden("Which month had the most signups?", _top_month,
           "SELECT date_trunc('month', \"signup_date\") AS month, COUNT(*) AS signups "
           "FROM data GROUP BY 1 ORDER BY signups DESC LIMIT 1"),
    Golden("What is the highest MRR of any customer?", lambda df: df["mrr"].max(),
           'SELECT MAX("mrr") AS max_mrr FROM data'),
    Golden("What is the average MRR of customers in the US?",
           lambda df: df.loc[df["country"] == "US", "mrr"].mean(),
           "SELECT AVG(\"mrr\") AS average_mrr FROM data WHERE \"country\" = 'US'"),
    Golden("How many Enterprise plan customers are in Germany?",
           lambda df: int(((df["plan"] == "Enterprise") & (df["country"] == "Germany")).sum()),
           "SELECT COUNT(*) AS customers FROM data WHERE \"plan\" = 'Enterprise' "
           "AND \"country\" = 'Germany'"),
    Golden("What is the average age of our customers?", lambda df: UNANSWERABLE, None),
]
