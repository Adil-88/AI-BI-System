# Pulse

An AI-enhanced business intelligence system, built as a Final Year Project
for an office supply SME: a BI system with an agentic AI chatbot (OpenAI
API) and n8n automation on top of business data.

## Stack

- **Frontend**: React (Vite) - `frontend/`
- **Backend**: Flask (Python) - `backend/`
- **Database**: MySQL
- **AI**: OpenAI API (agentic chatbot)
- **Automation**: n8n

## Getting started

### Backend

```
cd backend
python -m venv venv
venv\Scripts\activate      # Windows
pip install -r requirements.txt
copy .env.example .env     # then fill in DB / OpenAI credentials
python run.py
```

Runs on http://localhost:5000. Health check: `GET /api/health/`.

### Frontend

```
cd frontend
npm install
npm run dev
```

Runs on http://localhost:5173.

### Database

1. Create the database and a user (or point `DB_USER`/`DB_PASSWORD` in
   `backend/.env` at your existing MySQL account):

   ```sql
   CREATE DATABASE bi_system;
   ```

2. Fill in `DB_USER` / `DB_PASSWORD` in `backend/.env` to match your local
   MySQL setup (the default `root` with no password will not work on most
   installs).

3. Create the tables from the SQLAlchemy models:

   ```
   cd backend
   venv\Scripts\python.exe scripts\init_db.py
   ```

   This only creates tables (via `db.create_all()`) - it does not insert any
   data, and it's safe to re-run (existing tables are left as-is).

## Project structure

```
AI-BI-System/
├── frontend/          React app (Vite)
└── backend/
    ├── app/
    │   ├── routes/     Flask blueprints (API endpoints)
    │   ├── models/     SQLAlchemy models (users, products, sales, ...)
    │   ├── services/   OpenAI / business logic services
    │   └── utils/
    ├── scripts/
    │   └── init_db.py  Creates all tables in the configured MySQL database
    ├── tests/
    ├── config.py
    ├── run.py
    └── requirements.txt
```
