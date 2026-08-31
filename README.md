\# Pulse - AI-Enhanced Business Intelligence System



\## Live Deployment (AWS)

This project is deployed live on AWS. Access the live application here:



https://master.d1zfyfenrlvbl1.amplifyapp.com



\## Test Credentials

\- Business Owner: adelakram16@gmail.com / 12345678

\- Sales Manager: shaheer@gmail.com / 12345678
- Sales Manager 2: ahmed@gmail.com / 12345678

\- Inventory Manager: bechir@gmail.com / 12345678

\- Financial Manager: umar@gmail.com / 12345678



\## Tech Stack

\- Frontend: React, Vite, Tailwind CSS

\- Backend: Flask, SQLAlchemy, MySQL

\- AI: AWS Bedrock (Claude Sonnet 4.5)

\- Deployment: AWS (Elastic Beanstalk, RDS, CloudFront, Amplify)



\## Local Setup (optional, for development)



\### Backend

1\. cd backend

2\. Create a virtual environment and install dependencies: pip install -r requirements.txt

3\. Copy .env.example to .env and fill in your own values

4\. Create the database schema: python scripts/init_db.py

5\. Apply schema migrations (each is safe to re-run): python scripts/migrate_returns_and_payment_reference.py, python scripts/migrate_refund_method_nullable.py, python scripts/migrate_auto_reorder.py, python scripts/migrate_po_payment_status.py, python scripts/migrate_low_stock_alert_nullable.py

6\. Create the first login: set SEED\_OWNER\_EMAIL and SEED\_OWNER\_PASSWORD in .env, then run python scripts/seed_owner.py - this is needed because /auth/register requires an existing business\_owner session, so a fresh database has no way to create its first user without this script

7\. Run: python run.py



\### Frontend

1\. cd frontend

2\. npm install

3\. Copy .env.example to .env

4\. npm run dev

