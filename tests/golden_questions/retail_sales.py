"""Golden questions for data/sample/retail_sales.csv (answers from pandas on the cleaned data)."""

from . import UNANSWERABLE, Golden

R = "revenue"


def _month_max(df, col, value=None):
    months = df[col].dt.to_period("M").dt.start_time
    s = df.groupby(months)[value].sum() if value else df.groupby(months).size()
    return s.idxmax()


QUESTIONS = [
    Golden("How many distinct orders are there?", lambda df: df["order_id"].nunique(),
           'SELECT COUNT(DISTINCT "order_id") AS orders FROM data'),
    Golden("What is the total revenue?", lambda df: df[R].sum(),
           'SELECT SUM("revenue") AS total_revenue FROM data'),
    Golden("What is the total revenue by region?",
           lambda df: df.groupby("region")[R].sum().to_dict(),
           'SELECT "region", SUM("revenue") AS total_revenue FROM data GROUP BY "region" '
           "ORDER BY total_revenue DESC"),
    Golden("Which category has the highest total revenue?",
           lambda df: df.groupby("category")[R].sum().idxmax(),
           'SELECT "category", SUM("revenue") AS total_revenue FROM data GROUP BY "category" '
           "ORDER BY total_revenue DESC LIMIT 1"),
    Golden("What is the average discount?", lambda df: df["discount"].mean(),
           'SELECT AVG("discount") AS average_discount FROM data'),
    Golden("What is the total quantity sold?", lambda df: df["quantity"].sum(),
           'SELECT SUM("quantity") AS total_quantity FROM data'),
    Golden("Which product sold the most units?",
           lambda df: df.groupby("product")["quantity"].sum().idxmax(),
           'SELECT "product", SUM("quantity") AS units FROM data GROUP BY "product" '
           "ORDER BY units DESC LIMIT 1"),
    Golden("What was the total revenue in 2025?",
           lambda df: df.loc[df["order_date"].dt.year == 2025, R].sum(),
           'SELECT SUM("revenue") AS revenue_2025 FROM data WHERE year("order_date") = 2025'),
    Golden("Which month had the highest total revenue?",
           lambda df: _month_max(df, "order_date", R),
           "SELECT date_trunc('month', \"order_date\") AS month, SUM(\"revenue\") AS revenue "
           "FROM data GROUP BY 1 ORDER BY revenue DESC LIMIT 1"),
    Golden("How many distinct customers are there?", lambda df: df["customer_id"].nunique(),
           'SELECT COUNT(DISTINCT "customer_id") AS customers FROM data'),
    Golden("What is the overall gross margin percentage?",
           lambda df: 100 * (df[R].sum() - df["cost"].sum()) / df[R].sum(),
           'SELECT 100.0 * (SUM("revenue") - SUM("cost")) / SUM("revenue") AS gross_margin_pct '
           "FROM data"),
    Golden("What is the total cost?", lambda df: df["cost"].sum(),
           'SELECT SUM("cost") AS total_cost FROM data'),
    Golden("How many orders were placed in the North region?",
           lambda df: int((df["region"] == "North").sum()),
           "SELECT COUNT(*) AS orders FROM data WHERE \"region\" = 'North'"),
    Golden("What is the average unit price in the Electronics category?",
           lambda df: df.loc[df["category"] == "Electronics", "unit_price"].mean(),
           "SELECT AVG(\"unit_price\") AS avg_unit_price FROM data "
           "WHERE \"category\" = 'Electronics'"),
    Golden("Which region, excluding Unknown, has the lowest total revenue?",
           lambda df: df[df["region"] != "Unknown"].groupby("region")[R].sum().idxmin(),
           "SELECT \"region\", SUM(\"revenue\") AS total_revenue FROM data "
           "WHERE \"region\" <> 'Unknown' GROUP BY \"region\" ORDER BY total_revenue LIMIT 1"),
    Golden("What are the top 3 products by total revenue?",
           lambda df: list(df.groupby("product")[R].sum().nlargest(3).index),
           'SELECT "product", SUM("revenue") AS total_revenue FROM data GROUP BY "product" '
           "ORDER BY total_revenue DESC LIMIT 3"),
    Golden("What is the total revenue for each category?",
           lambda df: df.groupby("category")[R].sum().to_dict(),
           'SELECT "category", SUM("revenue") AS total_revenue FROM data GROUP BY "category" '
           "ORDER BY total_revenue DESC"),
    Golden("What was the highest revenue of a single order?", lambda df: df[R].max(),
           'SELECT MAX("revenue") AS max_revenue FROM data'),
    Golden("What is the average customer satisfaction score?", lambda df: UNANSWERABLE, None),
]
