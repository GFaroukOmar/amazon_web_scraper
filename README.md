# 🛒 Amazon Scraper API

### ⚡ An asynchronous, job-based Amazon scraping service built with Python, FastAPI & Playwright.

<p align="center">

  ![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
  ![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)
  ![Playwright](https://img.shields.io/badge/Playwright-Automation-2EAD33?style=for-the-badge&logo=playwright&logoColor=white)
  ![Asyncio](https://img.shields.io/badge/Async-IO-6A5ACD?style=for-the-badge)
  ![API](https://img.shields.io/badge/REST-API-orange?style=for-the-badge)

</p>

<p align="center">
  <b>Automate. Scrape. Track. Retrieve.</b>
  <br>
  A complete browser-automation backend with asynchronous job processing and an interactive HTML interface.
</p>

---

## 📌 Overview

**Amazon Scraper API** is a Python-based web scraping service designed to collect structured product information and search results from Amazon.

Powered by **FastAPI** and **Playwright's asynchronous API**, it provides a job-based architecture that allows clients to submit scraping requests without blocking HTTP responses.

Instead of waiting for scraping operations to finish, the API immediately returns a unique `job_id`. A background worker then processes the request while clients can monitor its progress and retrieve the results through dedicated endpoints.

The project also includes an interactive `index.html` frontend for testing and interacting with the API.

## ✨ Features

| Feature | Description |
|---|---|
| ⚡ Async Scraping | Playwright Async API and Python asyncio |
| 📦 Background Jobs | Queue-based job processing |
| 🔍 Amazon Search | Scrape keyword-based search results |
| 🛍️ Product Scraping | Extract detailed Amazon product information |
| 📚 Bulk Scraping | Submit multiple ASINs in one request |
| 📊 Job Tracking | Unique job IDs and execution statuses |
| 🌐 Proxy Management | Proxy pool with failure detection and retries |
| ♻️ Browser Recovery | Automatic browser restart after disconnection |
| 🍪 Session Persistence | Reuse browser storage states and cookies |
| 🚀 Persistent Contexts | Reuse browser contexts per proxy |
| 💾 Data Persistence | Store jobs and scraping results |
| 📄 JSON Export | Save structured scraping results |
| 🧾 HTML Export | Optionally save raw HTML pages |
| ⚙️ Dynamic Configuration | Change scraping settings through API endpoints |
| ⏸️ Browser Controls | Pause and resume background job processing |
| 📡 Monitoring | Browser connectivity and proxy status endpoints |
| 🖥️ Web Interface | HTML frontend for interacting with the API |

## 🧰 Tech Stack

<p>
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" />
  <img src="https://img.shields.io/badge/Playwright-2EAD33?style=flat-square&logo=playwright&logoColor=white" />
  <img src="https://img.shields.io/badge/Pydantic-E92063?style=flat-square&logo=pydantic&logoColor=white" />
  <img src="https://img.shields.io/badge/Asyncio-6A5ACD?style=flat-square" />
  <img src="https://img.shields.io/badge/HTML5-E34F26?style=flat-square&logo=html5&logoColor=white" />
  <img src="https://img.shields.io/badge/JavaScript-F7DF1E?style=flat-square&logo=javascript&logoColor=black" />
</p>

## 🏗️ Architecture

The application follows a background job-processing architecture.

```text
             🖥️ HTML Frontend / API Client
                          |
                          ▼
                    ⚡ FastAPI
                          |
                   Submit Scraping Job
                          |
                          ▼
                    📋 Job Manager
                          |
                          ▼
                    📦 Asyncio Queue
                          |
                          ▼
                 ⚙️ Background Worker
                          |
                          ▼
                 🎭 Playwright Browser
                          |
                          ▼
                    🛒 Amazon
                          |
                          ▼
                   🔍 Scraping Engine
                          |
                          ▼
                  📊 Structured Data
                          |
                    +-----+-----+
                    |           |
                    ▼           ▼
                 💾 Database   📄 JSON / HTML
                    |
                    ▼
                 📡 Results API
```

### 🔄 How Job Processing Works

1. A client submits a product scraping or Amazon search request.
2. FastAPI validates the incoming request.
3. A new job is created and added to the job queue.
4. The API immediately returns a unique `job_id`.
5. The background worker picks up the queued job.
6. Playwright launches the required browser interactions.
7. The scraping engine extracts and structures the requested data.
8. Results and execution statuses are persisted.
9. The client polls the job endpoint to monitor progress.
10. Completed results can be retrieved through the API.

**Note:** The current implementation uses an asyncio queue and a single background worker, processing jobs sequentially.

## 🛠️ API Documentation

### 🔍 Scraping Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/scrape/{asin}` | Scrape a single product |
| `POST` | `/scrape` | Scrape multiple products |
| `POST` | `/jobs/search` | Search Amazon by keyword |

### 📋 Job Management

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/jobs` | List all scraping jobs |
| `GET` | `/jobs/{job_id}` | Get job details and status |

### 🛍️ Product Data

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/products` | List scraped products |
| `GET` | `/products/{asin}` | Retrieve product information |

### 🌐 Browser & Proxy Management

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/browser/status` | Check browser connectivity |
| `POST` | `/browser/disable` | Pause job processing |
| `POST` | `/browser/enable` | Resume job processing |
| `GET` | `/proxy/status` | Check proxy pool status |

### ⚙️ Configuration

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/config` | View current configuration |
| `PUT` | `/config` | Update scraping settings |

---

## 🚀 Getting Started

Follow these steps to run the project locally.

### 📋 Prerequisites

- Python 3.10+
- pip
- Chromium browser support through Playwright

### 1️⃣ Clone the Repository

```bash
git clone YOUR_REPOSITORY_URL
cd YOUR_PROJECT_DIRECTORY
```

### 2️⃣ Create a Virtual Environment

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

### 3️⃣ Install Dependencies

```bash
pip install -r requirements.txt
```

### 4️⃣ Install Playwright Chromium

```bash
playwright install chromium
```

### 5️⃣ Configure the Application

Check the project configuration files and configure:

- Browser settings
- Storage directories
- Proxy settings (if applicable)
- Scraping options

### 6️⃣ Start the API

Run Uvicorn from the directory containing your application package:

```bash
uvicorn app.main:app --reload
```

> 💡 Replace `app.main:app` with your actual Python import path if your package has a different name.

### 🎉 Application is Running!

| Service | URL |
|---|---|
| 🌐 API | http://127.0.0.1:8000 |
| 📚 Swagger Documentation | http://127.0.0.1:8000/docs |
| 📖 ReDoc Documentation | http://127.0.0.1:8000/redoc |

---

## 🧪 Usage Examples

### 🛍️ 1. Scrape a Single Product

**Request:**

```http
GET /scrape/B08P4TW5FD
```

**Response:**

```json
{
  "job_id": "YOUR_JOB_ID",
  "status": "queued"
}
```

### 📦 2. Bulk Product Scraping

Submit multiple ASINs in a single request.

**Request:**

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

### 🔎 3. Search Amazon

Search for products using keywords.

**Request:**

```http
POST /jobs/search?q=mechanical+keyboard&limit=10
```

### 📊 4. Track Job Progress

Use the returned job ID to monitor execution.

**Request:**

```http
GET /jobs/YOUR_JOB_ID
```

### 📄 5. Retrieve Product Data

Once a product has been scraped, retrieve its stored information.

**Request:**

```http
GET /products/B08P4TW5FD
```

### ⚙️ 6. Update Configuration

Modify scraping settings dynamically.

**Request:**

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

---

## 🖥️ Interactive HTML Interface

The project includes an `index.html` frontend that provides a convenient way to interact with the API.

Instead of manually sending HTTP requests, users can use the web interface to test API functionality.

**Frontend capabilities depend on the implemented HTML and JavaScript interface.**

To use it:

1. Start the FastAPI backend.
2. Open or serve `index.html` in your browser.
3. Connect it to the local API.
4. Submit scraping requests and interact with the available functionality.

---

## 📁 Project Structure

```text
Amazon-Scraper/
│
├── app/
│   ├── main.py              # 🚀 FastAPI application
│   ├── browser.py           # 🎭 Browser lifecycle management
│   ├── jobs.py              # 📦 Background job processing
│   ├── models.py            # 📊 Pydantic data models
│   │
│   ├── scraper/
│   │   ├── engine.py        # 🔍 Scraping engine
│   │   ├── proxy.py         # 🌐 Proxy management
│   │   └── stealth.py       # 🥷 Browser configuration
│   │
│   ├── db.py                # 💾 Database operations
│   ├── config.py            # ⚙️ Application configuration
│   └── ...
│
├── index.html               # 🖥️ Interactive frontend
├── requirements.txt         # 📦 Dependencies
└── README.md                # 📖 Documentation
```

*Directory layout is illustrative; update it to match the repository.*

---

## 🧠 Engineering Highlights

This project demonstrates practical backend engineering concepts:

- ⚡ Asynchronous programming with Python asyncio.
- 🔌 REST API development using FastAPI.
- 📦 Background job queues and worker management.
- 🎭 Browser automation with Playwright.
- ♻️ Browser lifecycle and persistent context management.
- 🌐 Proxy pool management and network error recovery.
- 🔁 Retry mechanisms for transient proxy failures.
- 🍪 Browser session persistence and storage-state reuse.
- 📊 Structured data modeling and request validation with Pydantic.
- 💾 Database-backed job and result persistence.
- 🧩 Modular application architecture.

---

## 🔮 Potential Improvements

Future development ideas:

- [ ] Multiple concurrent workers.
- [ ] Persistent job queue with automatic recovery.
- [ ] Redis-based distributed job processing.
- [ ] Docker support.
- [ ] Automated testing with pytest.
- [ ] API authentication and rate limiting.
- [ ] Improved monitoring and logging.
- [ ] Deployment configuration.

---

## ⚠️ Disclaimer

This project is intended for educational and development purposes.

Users are responsible for complying with Amazon's terms of service, applicable laws, website access policies, and rate limits when collecting website data.

---

## 👨‍💻 Author

**Your Name**

Python Backend Developer | Automation Enthusiast

If you find this project interesting, consider giving it a ⭐!

---

<p align="center">
  <b>⚡ Built with Python, FastAPI & Playwright.</b>
  <br>
  <sub>Automating browser workflows, one job at a time.</sub>
</p>
