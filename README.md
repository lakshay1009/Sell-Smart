<p align="center">
  <img src="client/public/logo.png" alt="SellSmart logo" width="160" />
</p>

<h1 align="center">SellSmart</h1>

<p align="center">
  <strong>Intelligent Inventory & Sales Management for Small Retailers</strong><br />
  <em>"Your shop, running itself."</em>
</p>

<p align="center">
  <a href="https://sellsmart-india.vercel.app">
    <img src="https://img.shields.io/badge/✦_LIVE_DEMO-Open_SellSmart-111111?style=for-the-badge" alt="Open the live SellSmart demo" />
  </a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/React-18-149ECA?logo=react" alt="React 18" />
  <img src="https://img.shields.io/badge/Vite-5-646CFF?logo=vite&logoColor=white" alt="Vite 5" />
  <img src="https://img.shields.io/badge/Tailwind_CSS-3-06B6D4?logo=tailwindcss&logoColor=white" alt="Tailwind CSS" />
  <img src="https://img.shields.io/badge/Express-4-000000?logo=express" alt="Express" />
  <img src="https://img.shields.io/badge/MongoDB-Mongoose_8-47A248?logo=mongodb&logoColor=white" alt="MongoDB" />
  <img src="https://img.shields.io/badge/FastAPI-ML_service-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/scikit--learn-models-F7931E?logo=scikitlearn&logoColor=white" alt="scikit-learn" />
  <img src="https://img.shields.io/badge/Auth-Clerk-6C47FF?logo=clerk&logoColor=white" alt="Clerk" />
</p>

<p align="center">
  <strong>Stock · Sell · Track Credit · Predict · Restock</strong>
</p>

<p align="center">
  Built by <a href="https://github.com/lakshay1009"><strong>Lakshay</strong></a>
</p>

---

SellSmart is a full-stack shop management app built for small Indian retailers — the kirana store, the hardware shop, the stationery counter. It replaces the paper register with a single dashboard: track inventory, ring up multi-item bills, keep a digital **udhaari (credit) khata**, send bills and reminders on WhatsApp, and print PDF invoices.

On top of that it ships a small **machine-learning service** that reads the last six months of sales, forecasts next month's demand for every product, and tells the shopkeeper whether to **Stock More**, **Stock Same**, or **Stock Less**.

**[Try the live demo →](https://sellsmart-india.vercel.app)**

## Table of Contents

1. [What SellSmart solves](#what-sellsmart-solves)
2. [Features](#features)
3. [Architecture](#architecture)
4. [ML pipeline](#ml-pipeline)
5. [Tech stack](#tech-stack)
6. [Quick start](#quick-start)
7. [Environment variables](#environment-variables)
8. [API reference](#api-reference)
9. [Data model](#data-model)
10. [Repository layout](#repository-layout)
11. [Design](#design)
12. [Roadmap](#roadmap)

## What SellSmart solves

| Shopkeeper problem | How SellSmart handles it |
| --- | --- |
| Stock runs out without warning | Every product has a **low-stock threshold**; a banner flags items that need attention. |
| Bills are written by hand | Create **multi-item bills** that auto-decrement stock and export as **PDF invoices**. |
| Credit customers are tracked in a notebook | Unpaid bills automatically open an **udhaari** entry; partial payments are recorded. |
| Chasing payments is awkward | Send a pre-filled **WhatsApp** bill or reminder in one tap. |
| No idea what to reorder | **Linear Regression** forecasts demand and a **Decision Tree** recommends a restock action. |
| No visibility into profit | Dashboard stats, a **weekly earnings chart**, and a **category revenue breakdown**. |

## Features

| Area | Feature |
| --- | --- |
| 🔐 **Auth** | Clerk sign-in; every record is scoped to the signed-in shopkeeper |
| 📦 **Inventory** | Add / edit / delete products, cost & selling price, add-stock action, low-stock alerts |
| 🧾 **Sales** | Multi-item bills with stock validation, date-wise sales history, paid / unpaid flag |
| 💸 **Udhaari ledger** | Auto-created from unpaid bills, record payments, track outstanding balance |
| 📲 **WhatsApp** | Send bill summaries and payment reminders through `wa.me` deep links |
| 📄 **Invoices** | PDF invoices generated in the browser with jsPDF + AutoTable |
| 📊 **Analytics** | Dashboard KPIs, weekly earnings, revenue by category, profit-margin tracking |
| 🤖 **ML report** | Next-month demand forecast + restock recommendation per product |
| ⚙️ **Settings** | Shop profile — shop name, owner, phone, address, GST number (used on invoices) |

## Architecture

```mermaid
flowchart LR
    U(["Shopkeeper"]) --> C["React + Vite client<br/>Tailwind · Recharts · jsPDF"]
    C -- "Clerk session token" --> S["Express API<br/>/api/*"]
    C -. "sign in" .-> K["Clerk"]
    S -- "verify token" --> K
    S <--> M[("MongoDB<br/>Products · Sales · Udhaari · Shopkeeper")]
    S -- "POST /predict<br/>6 months of sales" --> ML["FastAPI ML service<br/>scikit-learn"]
    ML -- "forecast + restock label" --> S
    C -. "wa.me links" .-> W["WhatsApp"]
```

The app is split into three independently deployable services:

| Service | Folder | Port | Role |
| --- | --- | --- | --- |
| **Client** | `client/` | `5173` | React SPA — dashboard, billing, ledger, charts, PDF generation |
| **Server** | `server/` | `5000` | Express REST API — auth, business logic, MongoDB persistence, ML gateway |
| **ML service** | `ml-service/` | `8000` | FastAPI — demand forecasting and restock classification |

### Billing flow

```mermaid
sequenceDiagram
    participant UI as Client
    participant API as Express
    participant DB as MongoDB
    UI->>API: POST /api/sales { items, isPaid, customer }
    loop each item
        API->>DB: find product (scoped to user)
        API->>API: check stock ≥ qty
        API->>DB: decrement stock
    end
    API->>DB: create Sale (bill)
    alt bill is unpaid
        API->>DB: create Udhaari entry
    end
    API-->>UI: 201 Created (bill)
    UI->>UI: Generate PDF / open WhatsApp
```

## ML pipeline

```mermaid
flowchart TD
    A[("Sales history<br/>last 6 months")] --> B["Express /api/ml/predict<br/>aggregate qty per product per month"]
    B --> C["FastAPI /predict"]
    C --> D["Linear Regression per product<br/>→ predicted qty next month"]
    C --> E{"≥ 3 months of<br/>shop data?"}
    E -- yes --> F["Train Decision Tree<br/>on the shop's own data"]
    E -- no --> G["Use pre-trained<br/>synthetic fallback tree"]
    D --> H["Classify restock<br/>features: predicted · stock · ratio"]
    F --> H
    G --> H
    H --> I(["Stock More · Stock Same · Stock Less"])
```

1. **Aggregate** — the Express server collects month-wise sold quantity for every product over the last six months.
2. **Forecast** — a `LinearRegression` model is fit per product on a time index and predicts next month's quantity (never negative).
3. **Classify** — a `DecisionTreeClassifier` (max depth 5) uses `[predicted_qty, current_stock, predicted/stock]`:
   - ratio **> 1.3** → **Stock More**
   - ratio **0.7 – 1.3** → **Stock Same**
   - ratio **< 0.7** → **Stock Less**
4. **Cold start** — new shops with fewer than three months of data use a tree pre-trained on 600 synthetic samples. Responses include `modelType: "real" | "synthetic"` so the UI can show which model was used.

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | React 18, Vite 5, React Router 6, Tailwind CSS 3 |
| Charts & documents | Recharts, jsPDF, jspdf-autotable |
| Auth | Clerk (`@clerk/clerk-react`, `@clerk/express`) |
| Backend | Node.js, Express 4, Mongoose 8, Morgan |
| Database | MongoDB (local or Atlas) |
| ML service | Python, FastAPI, scikit-learn, NumPy, pandas, Pydantic |
| Hosting | Vercel (client) |

## Quick start

### Requirements

- Node.js 18+
- Python 3.10+
- MongoDB (local or [Atlas](https://www.mongodb.com/atlas))
- A free [Clerk](https://clerk.com) application

### 1. Clone

```bash
git clone https://github.com/lakshay1009/Sell-Smart.git
cd Sell-Smart
```

### 2. Start the ML service

```bash
cd ml-service
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

### 3. Start the server

```bash
cd server
cp .env.example .env      # add MONGO_URI and Clerk keys
npm install
npm run dev               # → http://localhost:5000
```

### 4. Start the client

```bash
cd client
cp .env.example .env      # add VITE_CLERK_PUBLISHABLE_KEY
npm install
npm run dev               # → http://localhost:5173
```

### 5. Check health

```bash
curl http://localhost:5000/api/health
curl http://localhost:8000/health
```

## Environment variables

### `client/.env`

| Variable | Example | Purpose |
| --- | --- | --- |
| `VITE_CLERK_PUBLISHABLE_KEY` | `pk_test_...` | Clerk publishable key |
| `VITE_API_URL` | `http://localhost:5000` | Express API base URL |

### `server/.env`

| Variable | Example | Purpose |
| --- | --- | --- |
| `PORT` | `5000` | API port |
| `MONGO_URI` | `mongodb://localhost:27017/sellsmart` | MongoDB connection string |
| `CLERK_SECRET_KEY` | `sk_test_...` | Verifies Clerk session tokens |
| `CLERK_PUBLISHABLE_KEY` | `pk_test_...` | Clerk publishable key |
| `ML_SERVICE_URL` | `http://localhost:8000` | FastAPI ML service URL |

Never commit `.env` files — only the `.env.example` templates belong in Git.

## API reference

All `/api/*` routes except `/api/health` require a valid Clerk session token and only return the signed-in shopkeeper's data.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Liveness check |
| `GET` | `/api/products` | List products |
| `POST` | `/api/products` | Create a product |
| `PATCH` | `/api/products/:id` | Update a product |
| `PATCH` | `/api/products/:id/add-stock` | Increase stock |
| `DELETE` | `/api/products/:id` | Delete a product |
| `GET` | `/api/sales` | List sales (date filters supported) |
| `POST` | `/api/sales` | Create a multi-item bill; unpaid bills create an udhaari entry |
| `GET` | `/api/sales/monthly-by-product` | Monthly quantity per product |
| `GET` | `/api/sales/historical` | Historical sales |
| `GET` | `/api/udhaari` | List credit entries |
| `POST` | `/api/udhaari` | Add a credit entry |
| `PATCH` | `/api/udhaari/:id/pay` | Record a payment |
| `DELETE` | `/api/udhaari/:id` | Remove an entry |
| `GET` | `/api/analytics/dashboard-stats` | KPI cards |
| `GET` | `/api/analytics/weekly` | Weekly earnings series |
| `GET` | `/api/analytics/categories` | Revenue by category |
| `POST` | `/api/ml/predict` | Forecast + restock recommendation for every product |
| `GET` / `PATCH` | `/api/shopkeeper` | Read / update the shop profile |

**ML service:** `POST /predict` accepts `{ records: [{ productId, productName, qty, month, year, currentStock, category }] }` and returns one prediction per product.

## Data model

```mermaid
erDiagram
    SHOPKEEPER ||--o{ PRODUCT : owns
    SHOPKEEPER ||--o{ SALE : records
    SHOPKEEPER ||--o{ UDHAARI : tracks
    SALE ||--|{ SALE_ITEM : contains
    PRODUCT ||--o{ SALE_ITEM : "sold as"

    SHOPKEEPER {
        string userId
        string shopName
        string ownerName
        string phone
        string gstNumber
    }
    PRODUCT {
        string name
        string category
        number stock
        number costPrice
        number sellingPrice
        number threshold
    }
    SALE {
        string date
        number totalAmount
        boolean isPaid
        string customerName
        string customerPhone
    }
    SALE_ITEM {
        ObjectId productId
        number qty
        number sellingPrice
    }
    UDHAARI {
        string customerName
        string phone
        string items
        number totalAmount
        number paidAmount
    }
```

Every collection is keyed by the Clerk `userId`, so each shop only sees its own data.

## Repository layout

```text
Sell-Smart/
├── client/                     # React + Vite + Tailwind SPA
│   └── src/
│       ├── pages/              # Home, Dashboard, Inventory, Sales, Udhaari, MLReport, Analytics, Settings
│       ├── components/         # Layout, Navbar, Sidebar, StatCard, SalesChart, CategoryPieChart, LowStockBanner
│       └── utils/              # api.js (Axios + Clerk token), formatters.js, generatePDF.js
├── server/                     # Express + MongoDB API
│   ├── models/                 # Product, Sale, Udhaari, Shopkeeper
│   ├── routes/                 # products, sales, udhaari, analytics, ml, shopkeeper
│   └── middleware/             # clerkAuth, errorHandler
└── ml-service/                 # FastAPI + scikit-learn
    ├── models/                 # linear_regression.py, decision_tree.py
    ├── routers/                # predict.py
    └── schemas/                # request.py (Pydantic)
```

## Design

- **Theme:** monochrome — black, grey and white only
- **Font:** Inter
- **UI:** glassmorphism cards, micro-animations, dark tables
- **Charts:** Recharts with custom dark tooltips

## Roadmap

- [ ] Barcode scanning for faster billing
- [ ] Hindi / regional-language UI
- [ ] GST-ready invoice formats
- [ ] Scheduled WhatsApp reminders for overdue udhaari
- [ ] Seasonality-aware forecasting (festival demand)

---

<p align="center">
  If SellSmart helped you, consider giving it a ⭐
</p>
