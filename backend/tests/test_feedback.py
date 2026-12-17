
from backend.app.review.feedback_engine import MergeMindFeedback


feedback = MergeMindFeedback()

try:
    print("--- Testing developer feedback learning ---")

    # Test 1: Accepted suggestion
    feedback.record_feedback(
        finding_title="Use Decimal for money",
        finding_problem="Float arithmetic can introduce rounding errors.",
        recommendation="Use Python Decimal for monetary calculations.",
        decision="accepted",
        explanation="We require precise monetary calculations in billing.",
        document_id="SYNTHETIC-feedback-accepted-001",
        filename="billing.py",
    )

    print("Accepted feedback stored.")

    # Test 2: Rejected suggestion
    feedback.record_feedback(
        finding_title="Add unnecessary try/except",
        finding_problem="The AI suggested wrapping service calls.",
        recommendation="Wrap every service call in try/except.",
        decision="rejected",
        explanation=(
            "Our global error handler manages these exceptions. "
            "We do not want redundant local exception handling."
        ),
        document_id="SYNTHETIC-feedback-rejected-001",
        filename="services/sync.py",
    )

    print("Rejected feedback stored.")

    print("\nBoth feedback records were submitted to Hindsight.")

finally:
    feedback.close()
    print("Hindsight connection closed.")
