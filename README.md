# Pebble AI

**AI-powered internship & job application automation, recruiter reply intelligence, and pipeline tracking.**

Pebble AI streamlines your job search by turning your resume and job descriptions into tailored outreach emails, extracting structured requirements from job postings (including screenshots), and tracking recruiter replies directly from your Gmail inbox.

---

## Features

- **Email Studio (RAG-Powered Drafting):** Upload your PDF resume once. Pebble AI chunks, embeds, and retrieves relevant experience to draft personalized outreach emails via the Groq API.
- **JD Intelligence (Text & Screenshot):** Paste a job description or upload a screenshot. Uses Groq Vision and text models to extract role requirements, instructions, external form links, and resume-grounded form answers.
- **Gmail Integration:** Connect your Gmail account via OAuth (`gmail.modify`) to send user-approved emails and automatically monitor and classify recruiter replies.
- **Application & Reply Tracking:** Track sent applications, view classified recruiter responses, and receive in-app notifications.
- **Public Legal Pages:** Includes standalone `/privacy` and `/terms` pages for Google OAuth compliance.

---

## Tech Stack

- **Frontend:** Vanilla HTML, CSS, JavaScript (deployed on Vercel)
- **Backend:** FastAPI, Python 3 (deployed on Render)
- **Database & Vector Store:** Supabase PostgreSQL + `pgvector`
- **File Storage:** Supabase Storage (private `resumes` bucket)
- **AI & Embeddings:** Groq API (text & vision) + FastEmbed (384-dimensional embeddings)
- **Security:** Google OAuth 2.0 + Fernet symmetric encryption for stored Gmail credentials

---

## Project Structure

```text
PebbleAI/
├── backend/
│   ├── main.py              # FastAPI app, OAuth, & API endpoints
│   ├── database.py          # SQLAlchemy models & Supabase DB setup
│   ├── gmail.py             # Gmail OAuth, Fernet encryption, send/reply sync
│   ├── rag.py               # Resume chunking, FastEmbed, & pgvector search
│   ├── email_generator.py   # Groq-powered email drafting
│   ├── jd_intelligence.py   # JD text & screenshot analysis (Groq Vision)
│   ├── reply_classifier.py  # Recruiter reply classification
│   └── requirements.txt
└── frontend/
    └── frontend/
        ├── index.html       # Main application shell
        ├── style.css        # Design system & application styles
        ├── legal.css        # Shared styles for legal pages
        ├── app.js           # Frontend application logic
        ├── api.js           # Backend API client
        ├── icons.js         # SVG icon helpers
        ├── privacy/         # Public Privacy Policy (/privacy)
        └── terms/           # Public Terms of Service (/terms)
```

---

## Local Development

### 1. Backend
```bash
cd PebbleAI/backend
python -m venv .venv
.venv\Scripts\activate  # Windows
pip install -r requirements.txt
uvicorn main:app --reload
```

### 2. Frontend
Serve `PebbleAI/frontend/frontend` with any static file server:
```bash
python -m http.server 8080 -d PebbleAI/frontend/frontend
```

---

## Environment Variables

Configure the following in `PebbleAI/.env` (or your hosting provider):

- `SUPABASE_URL` — Your Supabase project URL
- `SUPABASE_SERVICE_ROLE_KEY` — Supabase service role key
- `GROQ_API_KEY` — Groq API key
- `GMAIL_TOKEN_ENCRYPTION_KEY` — Fernet key for encrypting Gmail OAuth tokens
- Google OAuth client credentials (`credentials.json` / environment config)

---

## Legal

- **Privacy Policy:** `/privacy`
- **Terms of Service:** `/terms`
