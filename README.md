# Amazon Scraper API

**An asynchronous, job-based Amazon web scraping API built with Python, FastAPI, and Playwright.**

Amazon Scraper API is a backend scraping service that automates browser interactions with Amazon to collect product information and search results.

Built around FastAPI and Playwright's asynchronous API, the application allows clients to submit scraping requests through REST endpoints, execute them using a background job-processing system, and retrieve structured results without keeping the original HTTP request waiting for the scraping operation to finish.

The project also includes an HTML frontend for interacting with and testing the API.

## Features

- **Asynchronous scraping:** Browser automation powered by Playwright's Async API and Python asyncio.
- **Background job processing:** Scraping tasks are submitted to an asyncio queue and processed by a background worker.
- **Job tracking:** Every scraping request receives a unique job ID, allowing clients to monitor execution status and retrieve results.
- **Bulk product scraping:** Submit multiple Amazon ASINs in a single job.
- **Amazon search scraping:** Search Amazon using keywords and retrieve structured search results.
- **Product data extraction:** Collect product information such as titles, prices, ratings, reviews counts, availability, brand, images, variants, and other product metadata.
- **Persistent browser contexts:** Reuse browser contexts and sessions to avoid repeatedly creating browser environments.
- **Proxy management:** Proxy pool integration with failure detection and retry handling.
- **Automatic browser recovery:** Detect browser disconnections and initialize a new browser instance.
- **Session persistence:** Save and reuse browser storage states.
- **Configurable scraping:** Adjust navigation timeouts, scrolling behavior, page-loading conditions, ZIP code, and output settings through API endpoints.
- **Data persistence:** Store scraping jobs and results through the database layer.
- **JSON and HTML export:** Save structured JSON results and optionally retain raw HTML pages.
- **Browser controls:** Pause and resume job processing through API endpoints.
- **Monitoring endpoints:** Inspect browser connectivity and proxy pool status.
- **Interactive HTML frontend:** A simple web interface for submitting requests and testing API functionality.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python | Backend development |
| FastAPI | REST API |
| Playwright | Browser automation |
| asyncio | Asynchronous execution |
| Pydantic | Request validation and data schemas |
| Database layer | Job and scraping result persistence |
| HTML / JavaScript | API testing interface |

## Architecture

The application follows a job-based scraping architecture.

```text
             HTML Frontend / API Client
                       |
                       v
                  FastAPI API
                       |
              Submit Scraping Job
                       |
                       v
                  Job Manager
                       |
                       v
                 Asyncio Queue
                       |
                       v
                Background Worker
                       |
                       v
               Playwright Browser
                       |
                       v
                  Amazon Pages
                       |
                       v
                Scraping Engine
                       |
                       v
                Structured Results
                       |
                 +-----+-----+
                 |           |
                 v           v
              Database    JSON / HTML
                 |
                 v
             Results API
```

### Job Processing Workflow

1. A client submits a product scraping or Amazon search request.
2. FastAPI validates the request and creates a new job.
3. The API immediately returns a unique `job_id` with a `queued` status.
4. The background worker retrieves the job from the asyncio queue.
5. Playwright performs the browser automation and scraping operations.
6. Results and job statuses are persisted.
7. The client polls the job endpoint to monitor progress.
8. Once completed, the client retrieves the stored results.

## API Endpoints

### Scraping

| Method | Endpoint | Description |
|---|---|---|
| GET | `/scrape/{asin}` | Submit a single product scraping job |
| POST | `/scrape` | Submit a bulk product scraping job |
| POST | `/jobs/search` | Submit an Amazon keyword search job |

### Job Management

| Method | Endpoint | Description |
|---|---|---|
| GET | `/jobs` | List scraping jobs |
| GET | `/jobs/{job_id}` | Retrieve job status and details |

### Product Results

| Method | Endpoint | Description |
|---|---|---|
| GET | `/products` | List scraped products |
| GET | `/products/{asin}` | Retrieve product information |

### Browser & Proxy Management

| Method | Endpoint | Description |
|---|---|---|
| GET | `/browser/status` | Check browser status |
| POST | `/browser/disable` | Pause job processing |
| POST | `/browser/enable` | Resume job processing |
| GET | `/proxy/status` | Inspect proxy pool status |

### Configuration

| Method | Endpoint | Description |
|---|---|---|
| GET | `/config` | Retrieve scraping configuration |
| PUT | `/config` | Update scraping configuration |

## Getting Started

### Prerequisites

- Python 3.10+
- pip
- Playwright-compatible Chromium installation

### 1. Clone the repository

```bash
git clone YOUR_REPOSITORY_URL
cd YOUR_PROJECT_DIRECTORY
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

Activate it:

**Windows:**
```bash
venv\Scripts\activate
```

**Linux / macOS:**
```bash
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Install Playwright Chromium

```bash
playwright install chromium
```

### 5. Configure the application

Configure the required settings in the project's configuration files, including browser settings, storage directories, and proxy settings if applicable.

### 6. Start the API

From the directory containing the `app` package:

```bash
uvicorn app.main:app --reload
```

The API will be available at:

```text
http://127.0.0.1:8000
```

Interactive Swagger documentation:

```text
http://127.0.0.1:8000/docs
```

> Adjust the Uvicorn import path if your package has a different name.

## Usage Examples

### Scrape a single product

```http
GET /scrape/B08P4TW5FD
```

Example response:

```json
{
  "job_id": "YOUR_JOB_ID",
  "status": "queued"
}
```

### Scrape multiple products

```http
POST /scrape
Content-Type: application/json
```

```json
{
  "asins": [
    "B08P4TW5FD",
    "B07XYZ1234"
  ]
}
```

### Search Amazon

```http
POST /jobs/search?q=mechanical+keyboard&limit=10
```

### Monitor a job

```http
GET /jobs/YOUR_JOB_ID
```

### Retrieve scraped product information

```http
GET /products/B08P4TW5FD
```

### Update scraping configuration

```http
PUT /config
Content-Type: application/json
```

```json
{
  "zip_code": "10001",
  "save_html": true,
  "save_json": true,
  "goto_timeout_ms": 60000,
  "scroll_max_steps": 80
}
```

## HTML Frontend

The project includes an `index.html` interface that allows users to interact with the API without manually constructing HTTP requests.

It can be used to test scraping operations, submit jobs, and interact with the available API functionality.

Start the backend first, then open the frontend in your browser. If necessary, serve the frontend using a local HTTP server.

## Project Structure

```text
project/
│
├── app/
│   ├── main.py
│   ├── browser.py
│   ├── jobs.py
│   ├── models.py
│   │
│   ├── scraper/
│   │   ├── engine.py
│   │   ├── proxy.py
│   │   └── stealth.py
│   │
│   ├── db.py
│   ├── config.py
│   └── ...
│
├── index.html
├── requirements.txt
└── README.md
```

*The structure above is illustrative; adjust it to match the actual repository.*

## Engineering Highlights

This project demonstrates practical backend engineering concepts, including:

- Designing asynchronous REST APIs.
- Implementing background job queues and workers.
- Managing browser resources and application lifecycles.
- Handling network and proxy failures with retry logic.
- Reusing browser contexts and session state.
- Validating API requests using Pydantic.
- Persisting structured scraping results.
- Separating API, job-processing, browser, and data-model responsibilities.

## Disclaimer

This project is intended for educational and development purposes. Users are responsible for respecting Amazon's terms of service, applicable laws, robots directives, and rate limits when accessing website data.
