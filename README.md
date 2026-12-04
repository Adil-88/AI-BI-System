# Pulse – AI-Enhanced Business Intelligence System

Pulse is an AI-enhanced Business Intelligence (BI) platform designed for Small and Medium-sized Enterprises (SMEs). It combines business management tools, interactive dashboards, automated workflows and an AI-powered assistant to help businesses manage operations and make informed decisions.

Developed as an individual Final Year Project.

## Live Deployment

The application is deployed on AWS and can be accessed here:

**[Launch Pulse](https://master.d1zfyfenrlvbl1.amplifyapp.com)**

## Key Features

- **Business Intelligence Dashboard:** Interactive dashboards displaying business KPIs, charts and operational insights.
- **AI-Powered Assistant:** An AI assistant that answers business queries and performs operations through tool calling.
- **Business Management:** Manage products, sales, purchase orders, customers, suppliers, expenses and returns.
- **Inventory Automation:** Scheduled background jobs for automatically reordering low-stock inventory.
- **Automated Business Reports:** Daily business summary emails.
- **Role-Based Access Control:** Access permissions based on user roles.
- **Secure AI Operations:** Confirmation required before executing data-modifying actions through the AI assistant.
- **PDF Invoicing:** Generate PDF invoices for business transactions.

## Technology Stack

| Component | Technologies |
|---|---|
| Frontend | React, Vite, Tailwind CSS |
| Backend | Python, Flask, SQLAlchemy |
| Database | MySQL |
| AI Integration | Amazon Bedrock |
| Background Jobs | APScheduler |
| Cloud & Deployment | AWS Elastic Beanstalk, Amplify, RDS, CloudFront |
| Other AWS Services | S3, SES, IAM |

## System Architecture

Pulse uses a full-stack architecture with a React frontend, Flask backend and MySQL database, deployed using AWS cloud services.

An AI assistant is integrated through Amazon Bedrock, while scheduled background tasks handle inventory automation and daily business reporting.

![Pulse AWS Architecture](Screenshots/aws-architecture.png)

## Application Screenshots

### Business Dashboard

![Pulse Dashboard](Screenshots/dashboard.png)

### Inventory Management

![Inventory Management](Screenshots/Inventory.png)

### AI Business Assistant – Business Summary

![AI Business Summary](Screenshots/ai-business-summary.png)

### AI-Powered Operations – Sales Creation

![AI Sales Workflow](Screenshots/ai-sales-workflow.png)

## Demo Access

Demo access is available upon request.

Login credentials are not published in this repository.

## Local Setup

### Prerequisites

- Python
- Node.js and npm
- MySQL

### Backend Setup

1. Navigate to the backend directory:

   ```bash
   cd backend
   ```

2. Create a Python virtual environment and install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and configure the required environment variables.

4. Create the database schema:

   ```bash
   python scripts/init_db.py
   ```

5. Apply the database migrations:

   ```bash
   python scripts/migrate_returns_and_payment_reference.py
   python scripts/migrate_refund_method_nullable.py
   python scripts/migrate_auto_reorder.py
   python scripts/migrate_po_payment_status.py
   python scripts/migrate_low_stock_alert_nullable.py
   ```

6. Create the first business owner account by setting `SEED_OWNER_EMAIL` and `SEED_OWNER_PASSWORD` in `.env`, then running:

   ```bash
   python scripts/seed_owner.py
   ```

   This is required because the registration endpoint requires an existing business owner session.

7. Start the backend:

   ```bash
   python run.py
   ```

### Frontend Setup

1. Navigate to the frontend directory:

   ```bash
   cd frontend
   ```

2. Install dependencies:

   ```bash
   npm install
   ```

3. Copy `.env.example` to `.env`.

4. Start the development server:

   ```bash
   npm run dev
   ```

## Project Information

**Project Type:** Final Year Project (Individual)

**Focus Areas:** Business Intelligence, Artificial Intelligence, Full-Stack Development and Cloud Computing.

Developed as part of the Bachelor of Science (Honours) in Information Technology programme, specialising in Business Information Systems.
