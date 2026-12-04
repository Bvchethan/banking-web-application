# Banking Web Application - [https://banking-web-application-1.onrender.com](https://banking-web-application-1.onrender.com)

Production-style full-stack digital banking application built with React, Spring Boot, JWT, Spring Security, JPA, Maven, and MySQL.

## Project Structure

```text
banking-web-application/
|-- backend/
|   |-- pom.xml
|   |-- src/main/java/com/banking/app/...
|   |-- src/main/resources/
|-- frontend/
|   |-- package.json
|   |-- src/
|-- database/
|   |-- schema.sql
|   |-- data.sql
|   |-- er-diagram.md
```
## Quick Start

### Backend

1. Create a MySQL database named `banking_app`.
2. Update database credentials in `backend/src/main/resources/application.yml`.
3. Run:

```bash
cd backend
mvn spring-boot:run
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend runs on `http://localhost:5173`.
Backend runs on `http://localhost:8080/api`.

## Local Demo Accounts

- Customer: `john@bank.com` / `Customer@123`

Admin access is not seeded by default. For local development only, opt in to admin seeding with `APP_DEMO_SEED_ADMIN=true` and provide `APP_DEMO_ADMIN_EMAIL` and `APP_DEMO_ADMIN_PASSWORD` through your local environment. Do not enable this in production.

Detailed setup, architecture, ER diagram, and APIs are included in the project files.

## CI/CD

This project uses Jenkins for automated builds and testing.

