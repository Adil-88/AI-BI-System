# AI-Enhanced Business Intelligence System

Final Year Project for an office supply SME: a BI system with an agentic AI
chatbot (OpenAI API) and n8n automation on top of business data.

## Stack

- **Frontend**: React (Vite) — `frontend/`
- **Backend**: Flask (Python) — `backend/`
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

Create the MySQL database referenced in `backend/.env` (`DB_NAME`, default
`bi_system`) before starting the backend.

## Project structure

```
AI-BI-System/
├── frontend/          React app (Vite)
└── backend/
    ├── app/
    │   ├── routes/     Flask blueprints (API endpoints)
    │   ├── models/     SQLAlchemy models
    │   ├── services/   OpenAI / business logic services
    │   └── utils/
    ├── tests/
    ├── config.py
    ├── run.py
    └── requirements.txt
```
