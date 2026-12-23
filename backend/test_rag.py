
from rag import extract_resume_text

resume_path = r"C:\Users\Devam Dadhia\OneDrive\Desktop\pebble\PebbleAI\backend\uploads\Devam_Dadhia_Resume.pdf"

text = extract_resume_text(resume_path)

print("Extracted Resume Content:")
print(text)

from rag import split_resume_into_chunks

chunks = split_resume_into_chunks(text)

print("\nTotal Chunks:", len(chunks))

for i, chunk in enumerate(chunks):
    print(f"\n--- Chunk {i+1} ---")
    print(chunk)


from rag import generate_embeddings

embeddings = generate_embeddings(chunks)

print("\nTotal Embeddings:", len(embeddings))
print("Dimensions:", len(embeddings[0]))
print("First Embedding:", embeddings[0])

from rag import store_resume_chunks, retrieve_relevant_chunks

store_resume_chunks(chunks)

jd = """
Looking for a Python developer with experience in
machine learning, data science and recommendation systems.
"""

results = retrieve_relevant_chunks(jd)

print("\nRelevant Resume Sections:")
for result in results:
    print(result)

from email_generator import generate_application_email

jd = """
We are hiring a Python and Machine Learning intern.
Candidates should have knowledge of Python, ML and SQL.
"""

email = generate_application_email(jd, tone="medium")

print("\nGenerated Application Email:\n")
print(email)