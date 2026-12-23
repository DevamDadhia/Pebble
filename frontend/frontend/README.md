# Pebble AI Frontend

A polished, responsive HTML/CSS/vanilla JavaScript frontend for the existing Pebble AI FastAPI backend.

## File Structure

Located at `PebbleAI/frontend/frontend/`:

```text
frontend/
├── index.html   # Semantic SPA layout across 6 workspace views
├── style.css    # Light indigo SaaS design system, animations & responsive rules
├── icons.js     # Inline SVG icon library
├── api.js       # Fetch client with credentials: "include" for all FastAPI routes
├── app.js       # State management, rendering, filters, composer & OAuth UI
└── README.md
```

## Run Locally

### 1. Start the FastAPI backend
```powershell
cd "C:\Users\Devam Dadhia\OneDrive\Desktop\pebble\PebbleAI\backend"
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload
```

### 2. Serve the frontend
Open a second terminal:
```powershell
cd "C:\Users\Devam Dadhia\OneDrive\Desktop\pebble\PebbleAI\frontend\frontend"
python -m http.server 5500
```

Open http://127.0.0.1:5500 (keep both frontend and backend on the same hostname—either `127.0.0.1` or `localhost`—so the `SameSite=Lax` `pebble_session` cookie is sent with API calls).

## Connected FastAPI Endpoints

- `GET /` — Backend health check
- `GET /auth/google/login` — Google OAuth sign-in flow
- `GET /auth/me` — Current authenticated user profile
- `POST /auth/logout` — Clear active session
- `GET /auth/gmail/connect` — Gmail OAuth connection flow
- `GET /auth/gmail/status` — Gmail connection status & email
- `POST /auth/gmail/disconnect` — Disconnect Gmail credentials
- `POST /upload-resume` — Upload & index PDF/DOCX resume via ChromaDB/FastEmbed
- `POST /preview-email` — Generate personalized draft via Groq
- `POST /send-email` — Send approved email & save application (`approved: true` required)
- `GET /applications` — List tracked applications
- `GET /applications/{application_id}/replies` — Fetch full thread replies for an expanded row
- `GET /replies` — List all processed recruiter replies
- `GET /notifications` — List notifications (`?unread_only=true` supported)
- `GET /notifications/unread-count` — Poll unread badge count every 30 seconds
- `PATCH /notifications/{notification_id}/read` — Mark a notification read
- `POST /notifications/read-all` — Mark all notifications read

## Notes
- No backend files were modified and no frontend frameworks or external JS libraries were added.
- Job Boards provides direct external links only (`rel="noopener noreferrer"`).
- Every email send requires explicit user approval via the composer checkbox.
