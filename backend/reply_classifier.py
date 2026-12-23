import os
import json
from pathlib import Path
from dotenv import load_dotenv
from groq import Groq

# Load environment variables
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


def classify_recruiter_reply(reply_text):

    prompt = f"""
You are an AI assistant for Pebble AI, an internship application
tracking system.

Analyze the following recruiter email reply.

Classify it into exactly one category:
- Shortlisted
- Interview
- Assessment
- Rejected
- Information Requested
- Uncertain

Also extract:
1. Interview date and time, if mentioned.
2. Assessment deadline, if mentioned.
3. Important instructions.
4. Next action required from the applicant.

Do not invent information. If something is not mentioned,
return null or an empty list.

Return ONLY valid JSON in this format:

{{
    "classification": "Interview",
    "interview_datetime": null,
    "assessment_deadline": null,
    "important_instructions": [],
    "next_actions": []
}}

Recruiter email:
{reply_text}
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.2
    )

    result = response.choices[0].message.content

    try:
        return json.loads(result)
    except json.JSONDecodeError:
        raise ValueError("Groq returned invalid JSON: " + result)