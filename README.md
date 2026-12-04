\# Pulse – AI-Enhanced Business Intelligence System



Pulse is an AI-enhanced Business Intelligence (BI) platform designed for Small and Medium-sized Enterprises (SMEs). It combines business management tools, interactive dashboards, automated workflows and an AI-powered assistant to help businesses manage operations and make informed decisions.



Developed as an individual Final Year Project.



\## Live Deployment



The application is deployed on AWS and can be accessed here:



\*\*\[Launch Pulse](https://master.d1zfyfenrlvbl1.amplifyapp.com)\*\*



\## Key Features



\- \*\*Business Intelligence Dashboard:\*\* Interactive dashboards displaying business KPIs, charts and operational insights.

\- \*\*AI-Powered Assistant:\*\* An AI assistant that answers business queries and performs operations through tool calling.

\- \*\*Business Management:\*\* Manage products, sales, purchase orders, customers, suppliers, expenses and returns.

\- \*\*Inventory Automation:\*\* Scheduled background jobs for automatically reordering low-stock inventory.

\- \*\*Automated Business Reports:\*\* Daily business summary emails.

\- \*\*Role-Based Access Control:\*\* Access permissions based on user roles.

\- \*\*Secure AI Operations:\*\* Confirmation required before executing data-modifying actions through the AI assistant.

\- \*\*PDF Invoicing:\*\* Generate PDF invoices for business transactions.



\## Technology Stack



| Component | Technologies |

|---|---|

| Frontend | React, Vite, Tailwind CSS |

| Backend | Python, Flask, SQLAlchemy |

| Database | MySQL |

| AI Integration | Amazon Bedrock |

| Background Jobs | APScheduler |

| Cloud \& Deployment | AWS Elastic Beanstalk, Amplify, RDS, CloudFront |

| Other AWS Services | S3, SES, IAM |



\## System Architecture



Pulse uses a full-stack architecture with a React frontend, Flask backend and MySQL database, deployed using AWS cloud services.



An AI assistant is integrated through Amazon Bedrock, while scheduled background tasks handle inventory automation and daily business reporting.



\*AWS architecture diagram to be added here.\*



\## Screenshots



\*Application screenshots to be added here.\*



\## Demo Access



Demo access is available upon request.



Login credentials are not published in this repository.



\## Local Setup



\### Prerequisites



\- Python

\- Node.js and npm

\- MySQL



\### Backend Setup



1\. Navigate to the backend directory:



&#x20;  ```bash

&#x20;  cd backend

&#x20;  ```



2\. Create a Python virtual environment and install dependencies:



&#x20;  ```bash

&#x20;  pip install -r requirements.txt

&#x20;  ```



3\. Copy `.env.example` to `.env` and configure the required environment variables.



4\. Create the database schema:



&#x20;  ```bash

&#x20;  python scripts/init\_db.py

&#x20;  ```



5\. Apply the database migrations:



&#x20;  ```bash

&#x20;  python scripts/migrate\_returns\_and\_payment\_reference.py

&#x20;  python scripts/migrate\_refund\_method\_nullable.py

&#x20;  python scripts/migrate\_auto\_reorder.py

&#x20;  python scripts/migrate\_po\_payment\_status.py

&#x20;  python scripts/migrate\_low\_stock\_alert\_nullable.py

&#x20;  ```



6\. Create the first business owner account by setting `SEED\_OWNER\_EMAIL` and `SEED\_OWNER\_PASSWORD` in `.env`, then running:



&#x20;  ```bash

&#x20;  python scripts/seed\_owner.py

&#x20;  ```



&#x20;  This is required because the registration endpoint requires an existing business owner session.



7\. Start the backend:



&#x20;  ```bash

&#x20;  python run.py

&#x20;  ```



\### Frontend Setup



1\. Navigate to the frontend directory:



&#x20;  ```bash

&#x20;  cd frontend

&#x20;  ```



2\. Install dependencies:



&#x20;  ```bash

&#x20;  npm install

&#x20;  ```



3\. Copy `.env.example` to `.env`.



4\. Start the development server:



&#x20;  ```bash

&#x20;  npm run dev

&#x20;  ```



\## Project Information



\*\*Project Type:\*\* Final Year Project (Individual)



\*\*Focus Areas:\*\* Business Intelligence, Artificial Intelligence, Full-Stack Development and Cloud Computing.



Developed as part of the Bachelor of Science (Honours) in Information Technology programme, specialising in Business Information Systems.







\## Screenshots



\### Business Dashboard

!\[Pulse Dashboard](screenshots/dashboard.png)



\### Inventory Management

!\[Inventory Management](screenshots/Inventory.png)



\### AI Business Assistant

!\[AI Business Summary](screenshots/ai-business-summary.png)



\### AI-Powered Operations

!\[AI Sales Workflow](screenshots/ai-sales-workflow.png)



\### AWS Cloud Architecture

!\[AWS Architecture](screenshots/aws-architecture.png)

