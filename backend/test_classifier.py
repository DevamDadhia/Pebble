from reply_classifier import classify_recruiter_reply

test_reply = """
Hello,

Thank you for applying for the Python Developer Intern position.

We are pleased to inform you that you have been shortlisted.
We would like to schedule an interview on 24 December 2026 at 11:00 AM.

Please confirm your availability.

Regards,
HR Team
"""

result = classify_recruiter_reply(test_reply)

print("\nRecruiter Reply Analysis:")
print(result)