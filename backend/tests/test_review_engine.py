
from backend.app.review.review_engine import MergeMindReviewEngine


engine = MergeMindReviewEngine()

try:
    sample_diff = """
diff --git a/billing.py b/billing.py
--- a/billing.py
+++ b/billing.py
@@ -1,5 +1,8 @@
 def calculate_total(amount, tax):
-    return amount + tax
+    try:
+        return float(amount) + float(tax)
+    except:
+        return 0
"""

    print("Starting MergeMind code review...")

    review = engine.review_diff(
        diff=sample_diff,
        filename="billing.py",
        context="Testing error handling and money calculations.",
    )

    print("\n--- MergeMind Review ---")
    print(review["summary"])

    for index, finding in enumerate(review["findings"], start=1):
        print(f"\nFinding {index}")
        print("Severity:", finding.get("severity"))
        print("Title:", finding.get("title"))
        print("Problem:", finding.get("problem"))
        print("Recommendation:", finding.get("recommendation"))
        print("Basis:", finding.get("basis"))
        print("Historical evidence:", finding.get("historical_evidence"))

    print("\nIntegrated review test completed.")

finally:
    engine.close()
    print("Groq and Hindsight connections closed.")
