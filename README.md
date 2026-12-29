# SellSmart

<img src="client/public/logo.png" alt="SellSmart logo" width="120" />

A web app for small shops in India to track stock, make bills and keep an udhaari (credit) khata. Built by [Lakshay](https://github.com/lakshay1009).

Demo: https://sellsmart-lakshay.vercel.app (free hosting, so the first load can take about a minute)

## What it does

- Products with cost price, selling price and stock, and an alert when stock is low
- Bills with several items. Stock goes down automatically, and you can download a PDF invoice
- Unpaid bills go into the udhaari list, where you can record part payments
- Opens WhatsApp with the bill or a payment reminder already typed
- Weekly earnings, revenue by category and profit margin
- Forecast of next month's sales for each product, with a restock suggestion
- Shop profile (name, owner, phone, address, GST number), used on invoices

Each shop only sees its own data.

## Forecast test

I wanted to know if the linear regression was any good, so I ran it on two years of sales from a UK online shop ([Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), Chen, D., UCI, CC BY 4.0). It wasn't. Just using last month's sales did better, so the app does that now.

The regression also had two bugs: it counted the half-finished current month as a full month, and it skipped months with zero sales. I fixed both and tested it again, but it still lost.

Error as % of units sold, depending on which day of the month the report is run:

| | Day 5 | Day 15 | Day 30 |
| --- | --- | --- | --- |
| Old regression | 94 | 84 | 82 |
| Regression with bugs fixed | 87 | 87 | 86 |
| Last month's sales (used now) | 75 | 74 | 74 |
| 3-month average | 76 | 75 | 75 |

![Forecast error by method](ml-service/evaluation/results.png)

The 3-month average is basically tied with last month's sales. I kept the simpler one.

### Limits

- 75% error is still a lot. Don't order stock from this number alone.
- The data is a UK gift shop with wholesale buyers, not a kirana store.
- It won't see Diwali coming.
- If an item was out of stock all last month, it predicts 0.
- I only tested the quantity, not the Stock More / Same / Less label.

To rerun it, download the dataset and from `ml-service/`:

```bash
pip install -r requirements.txt -r evaluation/requirements.txt
python evaluation/backtest.py path/to/online_retail_II.xlsx --save
```

## How it's put together

| Folder | What it is | Port |
| --- | --- | --- |
| `client/` | React 18, Vite, Tailwind, Recharts, jsPDF | 5173 |
| `server/` | Node, Express 4, MongoDB with Mongoose, Clerk for login | 5000 |
| `ml-service/` | Python, FastAPI | 8000 |

The client talks to the Express server. When you open the forecast report, the server adds up the last six months of sales per product and sends them to the Python service.

MongoDB has four collections: products, sales, udhaari and shopkeepers. All of them store the Clerk `userId`.

## Setup

You need:

- Node.js 20.19+ or 22+
- Python 3.10+
- MongoDB ([Atlas](https://www.mongodb.com/atlas), or local [set up as a replica set](#local-mongodb))
- A free [Clerk](https://clerk.com) app, for login

### 1. Clone

```bash
git clone https://github.com/lakshay1009/Sell-Smart.git
cd Sell-Smart
```

The ML service, server and client each run in their own terminal, starting from the `Sell-Smart` folder.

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
npm run dev               # http://localhost:5000
```

### 4. Start the client

```bash
cd client
cp .env.example .env      # add VITE_CLERK_PUBLISHABLE_KEY
npm install
npm run dev               # http://localhost:5173
```

### 5. Check that both APIs are up

```bash
curl http://localhost:5000/api/health
curl http://localhost:8000/health
```

## Local MongoDB

Saving a bill uses a MongoDB transaction, which only works on a replica set. Atlas is one already, so skip this if you use Atlas. A local MongoDB needs this one-time setup. It keeps your existing data. You also need [`mongosh`](https://www.mongodb.com/docs/mongodb-shell/install/).

1. Open the MongoDB config file:

   | System | File |
   | --- | --- |
   | Windows | `C:\Program Files\MongoDB\Server\<version>\bin\mongod.cfg` |
   | macOS (Apple silicon) | `/opt/homebrew/etc/mongod.conf` |
   | macOS (Intel) | `/usr/local/etc/mongod.conf` |
   | Linux | `/etc/mongod.conf` |

2. Add these lines. If there is already a `#replication:` line, replace it:

   ```yaml
   replication:
     replSetName: rs0
   ```

3. Restart MongoDB:

   ```bash
   # Windows (PowerShell as administrator)
   Restart-Service MongoDB
   # macOS (use the name shown by `brew services list`)
   brew services restart mongodb-community
   # Linux
   sudo systemctl restart mongod
   ```

4. Turn on the replica set (only once):

   ```bash
   mongosh --port 27017 --eval "rs.initiate({ _id: 'rs0', members: [{ _id: 0, host: '127.0.0.1:27017' }] })"
   ```

5. Check it. This should print `PRIMARY` after a few seconds:

   ```bash
   mongosh --port 27017 --quiet --eval "rs.status().members[0].stateStr"
   ```

6. Set this in `server/.env`:

   ```bash
   MONGO_URI=mongodb://127.0.0.1:27017/sellsmart?replicaSet=rs0
   ```

If you see `Transaction numbers are only allowed on a replica set member or mongos` when saving a bill, MongoDB is not running as a replica set yet.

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
| `MONGO_URI` | `mongodb://127.0.0.1:27017/sellsmart?replicaSet=rs0` | MongoDB connection string ([local setup](#local-mongodb)) |
| `CLERK_SECRET_KEY` | `sk_test_...` | Verifies Clerk session tokens |
| `CLERK_PUBLISHABLE_KEY` | `pk_test_...` | Clerk publishable key |
| `ML_SERVICE_URL` | `http://localhost:8000` | FastAPI ML service URL |
| `CLIENT_URL` | `http://localhost:5173` | Address of the website, so the API accepts its requests |

Don't commit the `.env` files.

## Forecast and restock suggestion

The forecast is whatever the product sold in the last full month. It used to be a linear regression, but that [did worse on real sales](#forecast-test).

The suggestion compares the forecast with current stock. If there is no stock, it divides by 1:

| Forecast ÷ stock | Suggestion |
| --- | --- |
| Above 1.3 | Stock More |
| 0.7 to 1.3 (including both) | Stock Same |
| Below 0.7 | Stock Less |

This used to be a small decision tree, but its training labels came from this same rule, and it gave the wrong answer for some products exactly on the 0.7 and 1.3 limits. Now it's just the rule.

## API

Everything except `/api/health` needs a Clerk session token and only returns the signed-in user's data.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Health check |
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
| `GET` | `/api/analytics/dashboard-stats` | Numbers for the dashboard cards |
| `GET` | `/api/analytics/weekly` | Weekly earnings series |
| `GET` | `/api/analytics/categories` | Revenue by category |
| `POST` | `/api/ml/predict` | Forecast + restock recommendation for every product |
| `GET` / `PATCH` | `/api/shopkeeper` | Read / update the shop profile |

The ML service has one main route, `POST /predict`. It takes `{ records: [{ productId, productName, qty, month, year, currentStock, category }], currentMonth, currentYear }` and returns one prediction per product.

## To do

- Barcode scanning
- Hindi and other regional languages
- GST invoice format
- Automatic WhatsApp reminders for overdue udhaari
- Take festivals into account in the forecast
